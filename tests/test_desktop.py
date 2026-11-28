"""Drive the actual widgets and on-disk store with a deterministic Ollama double."""

import asyncio
import os
import time
from dataclasses import replace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox
from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QPalette
from PySide6.QtTest import QTest

from localmind import __version__
from localmind.core.config import LOW_MEMORY_MODEL
from localmind.storage.database import open_database
from localmind.storage.repositories import Repository
from localmind.ui.chat_widget import Composer, safe_markdown
from localmind.ui.main_window import MainWindow
from localmind.ui.settings_dialog import SettingsDialog
from localmind.ui.theme import THEMES, UI, apply_theme


def wait_for(app, predicate):
    deadline = time.monotonic() + 5
    while not predicate():
        if time.monotonic() > deadline:
            pytest.fail("Qt operation did not finish")
        app.processEvents()
        time.sleep(0.005)


def test_forgot_passphrase_requires_confirmation(tmp_path, monkeypatch):
    from PySide6.QtWidgets import QComboBox, QPushButton

    from localmind.storage.secure import VAULT_NAME, initialize
    from localmind.ui.session import PassphraseDialog, Session

    app = QApplication.instance() or QApplication([])
    quit_on_close = app.quitOnLastWindowClosed()
    old = tmp_path / VAULT_NAME
    initialize(old, "old synthetic passphrase")
    original = old.read_bytes()
    session = Session(app, tmp_path)
    try:
        session.show_unlock()
        unlock = session.dialog
        unlock.finished.disconnect(session.finish_unlock)
        recovery = next(button for button in unlock.findChildren(QPushButton)
                        if button.text() == "Forgot passphrase?")

        def cancel(dialog):
            dialog.reject()
            return dialog.result()

        monkeypatch.setattr(PassphraseDialog, "exec", cancel)
        recovery.click()
        assert session.path == old
        assert list(tmp_path.iterdir()) == [old]

        def confirm(dialog):
            assert dialog.findChild(QComboBox).currentData() is None
            for field in dialog.fields:
                field.setText("new synthetic passphrase")
            dialog.submit()
            return dialog.result()

        monkeypatch.setattr(PassphraseDialog, "exec", confirm)
        recovery.click()
        assert session.vault is not None
        assert session.path != old
        assert old.read_bytes() == original
    finally:
        session.close()
        if session.dialog is not None:
            session.dialog.close()
        app.removeEventFilter(session)
        app.setQuitOnLastWindowClosed(quit_on_close)


def test_desktop_chat_stream_restart_and_stop(tmp_path, monkeypatch):
    prompts = []
    requests = []

    class FakeOllama:
        def __init__(self, endpoint):
            pass

        async def models(self):
            return [LOW_MEMORY_MODEL, "qwen3.5:4b"]

        async def chat(self, model, messages, temperature, publish, **options):
            prompts.append(messages)
            requests.append(options)
            publish("First")
            await asyncio.sleep(30 if messages[-1]["content"] == "Stop this" else 0.15)
            publish(" second")

    monkeypatch.setattr("localmind.ui.main_window.OllamaClient", FakeOllama)
    app = QApplication.instance() or QApplication([])
    path = tmp_path / "chat.sqlite3"
    db = open_database(path)
    repo = Repository(db)
    repo.save_memory("Use concise language.", True)
    repo.save_memory("Disabled.", False)
    repo.save_config(replace(repo.config(), low_memory=True))
    window = MainWindow(repo, repo.config())
    window.show()
    try:
        wait_for(app, lambda: window.models.currentText() == LOW_MEMORY_MODEL)
        assert window.connection.text() == "Ollama: Connected"
        assert "Default model:" in window.model_notice.text()
        window.sidebar.new.click()
        window.chat.composer.setPlainText("Hello")
        QTest.keyClick(window.chat.composer, Qt.Key.Key_Return)
        wait_for(app, lambda: window.chat.pending is not None and "First" in window.chat.pending.toPlainText())
        assert not window.unload_button.isEnabled()
        assert not window.chat.regenerate.isEnabled()
        wait_for(app, lambda: window.generation is None)
        assert repo.messages(window.chat_id)[-1]["content"] == "First second"
        assert requests == [{"num_ctx": 2048, "keep_alive": 0}]
        assert "Use concise language." in prompts[0][0]["content"]
        assert "Disabled." not in prompts[0][0]["content"]
        monkeypatch.setattr("localmind.ui.main_window.QInputDialog.getText", lambda *a, **k: ("Renamed", True))
        window.sidebar.rename.click()
        window.chat.regenerate.click()
        wait_for(app, lambda: window.generation is None)
        assert len(repo.messages(window.chat_id)) == 2
        window.chat.composer.setPlainText("Stop this")
        window.chat.send.click()
        wait_for(app, lambda: window.chat.pending is not None and "First" in window.chat.pending.toPlainText())
        assert window.chat.stop.isEnabled()
        QTest.keyClick(window, Qt.Key.Key_Escape)
        wait_for(app, lambda: window.generation is None)
        assert repo.messages(window.chat_id)[-1]["content"] == "First"
    finally:
        window.close()
        wait_for(app, lambda: not window.isVisible())
        db.close()

    db = open_database(path)
    repo = Repository(db)
    reopened = MainWindow(repo, repo.config())
    try:
        wait_for(app, lambda: reopened.discovery is None)
        assert reopened.chat.title.text() == "Renamed"
        assert len(repo.messages(reopened.chat_id)) == 4
        monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
        reopened.sidebar.delete.click()
        assert repo.conversations() == []
    finally:
        reopened.close()
        db.close()


def test_encrypted_session_locks_and_cancels_generation(tmp_path, monkeypatch):
    from localmind.storage.secure import VAULT_NAME, initialize
    from localmind.ui.session import Session

    monkeypatch.setattr("localmind.core.config.physical_memory", lambda: 8 * 1024 ** 3)
    cancelled = []

    class FakeOllama:
        def __init__(self, endpoint):
            pass

        async def models(self):
            return [LOW_MEMORY_MODEL, "qwen3.5:4b"]

        async def chat(self, model, messages, temperature, publish, **options):
            publish("Unsaved partial reply")
            try:
                await asyncio.sleep(30)
            finally:
                cancelled.append(True)

    monkeypatch.setattr("localmind.ui.main_window.OllamaClient", FakeOllama)
    app = QApplication.instance() or QApplication([])
    passphrase = "synthetic desktop test passphrase"
    initialize(tmp_path / VAULT_NAME, passphrase)
    quit_on_close = app.quitOnLastWindowClosed()
    session = Session(app, tmp_path)
    try:
        session.show_unlock()
        assert session.window is None and session.vault is None
        session.dialog.fields[0].setText("wrong passphrase")
        session.dialog.submit()
        assert session.vault is None
        assert "Incorrect passphrase" in session.dialog.notice.text()
        session.dialog.fields[0].setText(passphrase)
        session.dialog.submit()
        window = session.window
        old_vault = session.vault
        wait_for(app, lambda: window.models.currentText() == LOW_MEMORY_MODEL)
        assert session.inactivity.isActive()
        window.chat.composer.setPlainText("Persist this prompt")
        window.chat.send.click()
        wait_for(app, lambda: window.chat.pending is not None and
                 "Unsaved" in window.chat.pending.toPlainText())
        window.chat.composer.setPlainText("Clear this draft")
        window.lock_button.click()
        assert not window.isVisible()
        assert window.chat.composer.toPlainText() == ""
        assert window.chat.pending is None
        assert not window.chats
        wait_for(app, lambda: session.dialog is not None)
        assert cancelled == [True]
        assert session.window is None and session.vault is None
        assert old_vault._key is None
        assert session.dialog.notice.text() == "LocalMind is locked."
        session.dialog.fields[0].setText(passphrase)
        session.dialog.submit()
        repo = session.window.repo
        assert [row["content"] for row in repo.messages(repo.conversations()[0]["id"])] == [
            "Persist this prompt"
        ]
        session.inactivity.start(1)
        wait_for(app, lambda: session.dialog is not None and session.window is None)
    finally:
        if session.window is not None:
            session.lock()
            wait_for(app, lambda: session.window is None)
        if session.dialog is not None:
            session.dialog.reject()
        session.close()
        app.removeEventFilter(session)
        app.setQuitOnLastWindowClosed(quit_on_close)
        session.deleteLater()


def test_sidebar_title_search():
    from localmind.ui.sidebar import Sidebar

    app = QApplication.instance() or QApplication([])
    sidebar = Sidebar()
    chats = [{"id": 1, "title": "Desk setup"}, {"id": 2, "title": "Straße walk"}]
    sidebar.search.setText("STRASSE")
    sidebar.populate(chats, 2)
    assert sidebar.history.count() == 1
    assert sidebar.history.currentItem().text() == "Straße walk"
    sidebar.search.setText("missing")
    sidebar.populate(chats, 2)
    assert sidebar.history.count() == 0
    assert sidebar.empty.text() == "No matching conversations"
    sidebar.close()
    app.processEvents()


def test_v2_version_composer_shortcuts_and_safe_markdown():
    from PySide6.QtWidgets import QPushButton

    from localmind.core.config import Config

    app = QApplication.instance() or QApplication([])
    button = QPushButton("Send")
    editor = Composer(button)
    sent = []
    button.clicked.connect(lambda: sent.append(editor.toPlainText()))
    QTest.keyClicks(editor, "First")
    QTest.keyClick(editor, Qt.Key.Key_Return, Qt.KeyboardModifier.ShiftModifier)
    QTest.keyClicks(editor, "second")
    QTest.keyClick(editor, Qt.Key.Key_Return)
    assert sent == ["First\nsecond"]
    button.setEnabled(False)
    QTest.keyClick(editor, Qt.Key.Key_Return)
    assert editor.toPlainText() == sent[0]
    assert len(sent) == 1

    html = safe_markdown(
        "# Heading\n\n**Strong** `code` [label](https://example.com/target) "
        "![photo](https://example.com/image)\n\n"
        '<img src="file:///tmp/private.png">\n\n[local](file:///tmp/private.txt)',
    )
    assert "<h1" in html and "font-weight:" in html
    assert all(text in html for text in ("Strong", "code", "label", "local"))
    assert "<img" not in html and "href=" not in html and "https://example.com" not in html
    settings = SettingsDialog(Config(), None)
    assert settings.findChild(QLabel, "dialogHeading").text() == f"LocalMind v{__version__}"
    settings.close()
    app.processEvents()


def test_history_pages_and_explicit_model_actions(tmp_path, monkeypatch):
    unloaded = []
    available = [LOW_MEMORY_MODEL, "qwen3.5:4b"]

    class FakeOllama:
        def __init__(self, endpoint):
            self.model_sizes = {"qwen3.5:4b": 3 * 1024 ** 3}

        async def models(self):
            return list(available)

        async def unload(self, model):
            unloaded.append(model)

    monkeypatch.setattr("localmind.ui.main_window.OllamaClient", FakeOllama)
    app = QApplication.instance() or QApplication([])
    db = open_database(tmp_path / "history.sqlite3")
    repo = Repository(db)
    repo.save_config(replace(repo.config(), low_memory=True))
    chat_id = repo.create_conversation("qwen3.5:4b")
    for number in range(65):
        repo.add_user(chat_id, f"Message {number}", "qwen3.5:4b")
    shown = []
    original = repo.messages

    def bounded_messages(chat_id, limit):
        assert limit == 31
        return original(chat_id, limit)

    monkeypatch.setattr(repo, "messages", bounded_messages)
    window = MainWindow(repo, repo.config())
    def displayed():
        return [label.text() for label in window.chat.scroll.widget().findChildren(QLabel)
                if label.text().startswith("Message ")]

    try:
        wait_for(app, lambda: window.discovery is None)
        assert window.models.currentText() == "qwen3.5:4b"
        assert "exceed available memory" in window.model_notice.text()
        window.unload_button.click()
        wait_for(app, lambda: window.unloading is None)
        assert unloaded == ["qwen3.5:4b"]
        shown.extend(displayed())
        window.chat.older.click()
        shown.extend(displayed())
        window.chat.older.click()
        shown.extend(displayed())
        assert sorted(shown) == sorted(f"Message {number}" for number in range(65))
        assert not window.chat.older.isEnabled()
        window.chat.latest.click()
        assert displayed() == [f"Message {number}" for number in range(35, 65)]
        available.remove("qwen3.5:4b")
        window.refresh_models()
        wait_for(app, lambda: window.discovery is None)
        assert not window.models.currentText()
        assert LOW_MEMORY_MODEL in available
        assert len(original(chat_id)) == 65
    finally:
        window.close()
        wait_for(app, lambda: window.closing and window.discovery is None and window.unloading is None)
        db.close()


def test_workspace_shortcuts_resize_and_settings_persist(tmp_path, monkeypatch):
    class FakeOllama:
        model_sizes = {LOW_MEMORY_MODEL: 1_000_000_000, "small:latest": 600_000_000}

        def __init__(self, endpoint):
            pass

        async def models(self):
            return [LOW_MEMORY_MODEL, "small:latest"]

    monkeypatch.setattr("localmind.ui.main_window.OllamaClient", FakeOllama)
    app = QApplication.instance() or QApplication([])
    apply_theme("dark")
    db = open_database(tmp_path / "workspace.sqlite3")
    repo = Repository(db)
    first = repo.create_conversation(LOW_MEMORY_MODEL)
    repo.rename(first, "First conversation")
    repo.save_config(replace(repo.config(), low_memory=True))
    window = MainWindow(repo, repo.config())
    window.show()
    window.activateWindow()
    try:
        wait_for(app, lambda: window.discovery is None and window.isActiveWindow())
        assert window.chat_id == first
        window.resize(window.minimumSize())
        app.processEvents()
        assert window.chat.scroll.height() > 100
        assert window.chat.composer.isVisible()
        window.sidebar_toggle.click()
        assert window.sidebar.isHidden()
        QTest.keyClick(window, Qt.Key.Key_K, Qt.KeyboardModifier.ControlModifier)
        assert window.sidebar.isVisible() and window.sidebar.search.hasFocus()
        QTest.keyClick(window, Qt.Key.Key_N, Qt.KeyboardModifier.ControlModifier)
        second = window.chat_id
        assert second != first and len(repo.conversations()) == 2
        window.sidebar.history.setCurrentRow(1)
        assert window.chat_id == first
        window.models.setCurrentIndex(window.models.findText("small:latest"))
        window.models.activated.emit(window.models.currentIndex())
        assert window.chats[first]["model"] == "small:latest"
        assert repo.config().model == ""
        window.sidebar.history.setFocus()
        QTest.keyClick(window, Qt.Key.Key_L, Qt.KeyboardModifier.ControlModifier)
        assert window.chat.composer.hasFocus()

        from PySide6.QtWidgets import QPushButton

        example = next(button for button in window.chat.scroll.findChildren(QPushButton)
                       if button.text() == "Plan my week")
        example.click()
        assert "plan my week" in window.chat.composer.toPlainText()
        window.chat.composer.setPlainText("Line\n" * 25)
        wait_for(app, lambda: window.chat.composer.height() == UI.composer_max)
        window.chat.composer.clear()
        wait_for(app, lambda: window.chat.composer.height() == UI.composer_min)

        seen = []

        def configure():
            dialog = app.activeModalWidget()
            if isinstance(dialog, SettingsDialog):
                seen.extend(dialog.tabs.tabText(i) for i in range(dialog.tabs.count()))
                dialog.theme.setCurrentText("Light")
                dialog.startup.setChecked(False)
                dialog.default_model.setCurrentIndex(dialog.default_model.findData("small:latest"))
                dialog.accept()

        QTimer.singleShot(0, configure)
        QTest.keyClick(window, Qt.Key.Key_Comma, Qt.KeyboardModifier.ControlModifier)
        assert seen == ["General", "AI Models", "Privacy & Security", "Memory", "About"]
        assert repo.config().theme == "light" and repo.config().model == "small:latest"
        assert not repo.config().reopen_last_chat
        assert app.palette().color(QPalette.ColorRole.Window).name() == THEMES["light"].window
        reopened = MainWindow(repo, repo.config())
        try:
            wait_for(app, lambda: reopened.discovery is None)
            assert reopened.chat_id is None
            assert reopened.models.currentText() == "small:latest"
        finally:
            reopened.close()
    finally:
        window.close()
        wait_for(app, lambda: window.discovery is None)
        db.close()
        apply_theme("dark")
