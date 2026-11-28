"""Drive the actual widgets and on-disk store with a deterministic Ollama double."""

import asyncio
import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
pytest.importorskip("PySide6")
from PySide6.QtWidgets import QApplication, QMessageBox

from localmind.storage.database import open_database
from localmind.storage.repositories import Repository
from localmind.ui.main_window import MainWindow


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

    class FakeOllama:
        def __init__(self, endpoint):
            pass

        async def models(self):
            return ["test:latest"]

        async def chat(self, model, messages, temperature, publish):
            prompts.append(messages)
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
    window = MainWindow(repo, repo.config())
    window.show()
    try:
        wait_for(app, lambda: window.models.currentText() == "test:latest")
        assert window.connection.text() == "Ollama: Connected"
        window.sidebar.new.click()
        window.chat.composer.setPlainText("Hello")
        window.chat.send.click()
        wait_for(app, lambda: window.chat.pending is not None and "First" in window.chat.pending.toPlainText())
        wait_for(app, lambda: window.generation is None)
        assert repo.messages(window.chat_id)[-1]["content"] == "First second"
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
        window.chat.stop.click()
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

    cancelled = []

    class FakeOllama:
        def __init__(self, endpoint):
            pass

        async def models(self):
            return ["test:latest"]

        async def chat(self, model, messages, temperature, publish):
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
        wait_for(app, lambda: window.models.currentText() == "test:latest")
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
