from dataclasses import replace
import logging
import sqlite3

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtWidgets import (
    QApplication, QComboBox, QHBoxLayout, QInputDialog, QLabel, QMainWindow, QMessageBox, QPushButton,
    QVBoxLayout, QWidget,
)

from localmind.core.config import PREFERRED_MODEL
from localmind.services.chat_service import build_context
from localmind.services.ollama_client import OllamaClient, OllamaUnavailable
from .chat_widget import ChatWidget
from .memory_dialog import MemoryDialog
from .settings_dialog import SettingsDialog
from .sidebar import Sidebar
from .theme import apply_theme
from .worker import AsyncWorker


class MainWindow(QMainWindow):
    lock_requested = Signal()
    passphrase_requested = Signal()
    session_ended = Signal()
    config_changed = Signal()

    def __init__(self, repo, config, invalid_settings=False):
        super().__init__()
        self.repo = repo
        self.config = config
        self.client = OllamaClient(config.endpoint)
        self.chat_id = None
        self.chats = {}
        self.last_role = None
        self.discovery = None
        self.generation = None
        self.replace_id = None
        self.closing = False
        self.locking = False
        self.setWindowTitle("LocalMind")
        self.setMinimumSize(720, 470)
        self.resize(1060, 720)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QHBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        self.sidebar = Sidebar()
        layout.addWidget(self.sidebar)
        main = QVBoxLayout()
        layout.addLayout(main, 1)
        top = QHBoxLayout()
        top.setContentsMargins(24, 12, 24, 0)
        self.models = QComboBox()
        self.models.setAccessibleName("Ollama model")
        self.models.setMinimumContentsLength(18)
        self.models.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.connection = QLabel("Ollama: Checking…")
        self.refresh = QPushButton("Refresh")
        top.addWidget(QLabel("Model"))
        top.addWidget(self.models)
        top.addStretch()
        top.addWidget(self.connection)
        top.addWidget(self.refresh)
        self.lock_button = QPushButton("Lock")
        self.lock_button.clicked.connect(self.lock_requested.emit)
        top.addWidget(self.lock_button)
        main.addLayout(top)
        self.setup_help = QLabel()
        self.setup_help.setTextFormat(Qt.TextFormat.PlainText)
        self.setup_help.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setup_help.setWordWrap(True)
        main.addWidget(self.setup_help)
        main.setAlignment(self.setup_help, Qt.AlignmentFlag.AlignHCenter)
        self.chat = ChatWidget()
        main.addWidget(self.chat, 1)

        self.sidebar.new.clicked.connect(self.new_chat)
        self.sidebar.history.currentItemChanged.connect(self.select_chat)
        self.sidebar.rename.clicked.connect(self.rename_chat)
        self.sidebar.delete.clicked.connect(self.delete_chat)
        self.sidebar.settings.clicked.connect(self.settings)
        self.sidebar.memory.clicked.connect(self.memory)
        self.chat.send.clicked.connect(self.send)
        self.chat.composer.textChanged.connect(self.update_controls)
        self.chat.stop.clicked.connect(self.stop)
        self.chat.regenerate.clicked.connect(self.regenerate)
        self.models.activated.connect(self.model_changed)
        self.refresh.clicked.connect(self.refresh_models)
        self.reload_chats()
        self.render_chat()
        if invalid_settings:
            self.chat.status.setText("Saved settings were invalid. Open Settings and save to use the defaults.")
        self.timer = QTimer(self)
        self.timer.setInterval(12000)
        self.timer.timeout.connect(self.refresh_models)
        self.timer.start()
        self.refresh_models()

    def reload_chats(self, choose_first=True):
        self.chats = {row["id"]: row for row in self.repo.conversations()}
        if self.chat_id not in self.chats:
            self.chat_id = next(iter(self.chats), None) if choose_first else None
        self.sidebar.populate(self.chats.values(), self.chat_id)

    def render_chat(self, omit=None):
        row = self.chats.get(self.chat_id)
        messages = self.repo.messages(self.chat_id) if self.chat_id is not None else []
        self.last_role = messages[-1]["role"] if messages else None
        self.chat.title.setText(row["title"] if row else "Chat")
        self.chat.render([message for message in messages if message["id"] != omit], row is not None)
        self.update_controls()

    def database_error(self):
        logging.warning("LocalMind database operation failed")
        self.chat.status.setText("LocalMind could not access your saved data.")

    def update_controls(self):
        idle = self.generation is None and not self.closing
        can_chat = idle and bool(self.models.currentText())
        selected = self.chat_id is not None
        self.chat.send.setEnabled(can_chat and bool(self.chat.composer.toPlainText().strip()))
        self.chat.regenerate.setEnabled(can_chat and self.last_role is not None)
        self.chat.stop.setVisible(self.generation is not None)
        self.chat.stop.setEnabled(self.generation is not None and not self.generation.stopped)
        for widget in (self.sidebar.new, self.sidebar.history, self.sidebar.settings, self.sidebar.memory):
            widget.setEnabled(idle)
        self.sidebar.rename.setEnabled(idle and selected)
        self.sidebar.delete.setEnabled(idle and selected)
        self.models.setEnabled(can_chat)
        self.refresh.setEnabled(idle and self.discovery is None)

    def refresh_models(self):
        if self.discovery is not None or self.generation is not None or self.closing:
            return
        client = self.client
        self.discovery = AsyncWorker(lambda _: client.models(), self)
        self.discovery.finished.connect(self.on_models)
        if not self.models.count():
            self.connection.setText("Ollama: Checking…")
        self.update_controls()
        self.discovery.start()

    @Slot()
    def on_models(self):
        worker = self.discovery
        worker.wait()
        self.discovery = None
        worker.deleteLater()
        if self.closing:
            self.finish_close()
            return
        if worker.stopped:
            self.refresh_models()
            return
        names = worker.result or []
        active = self.models.currentText()
        if active and active not in names and not worker.error:
            self.chat.status.setText("The previous model is unavailable. Check the current model before sending.")
        self.models.clear()
        self.models.addItems(names)
        self.select_model(names)
        if worker.error:
            self.connection.setText("Ollama: Not Running" if isinstance(worker.error, OllamaUnavailable)
                                    else "Ollama: API Error")
            self.setup_help.setText(
                "Open Ollama from Applications and click Refresh. If it is missing, install it from "
                "https://ollama.com/download/mac."
                if isinstance(worker.error, OllamaUnavailable) else str(worker.error)
            )
        elif not names:
            self.connection.setText("Ollama: Connected")
            self.setup_help.setText(
                f"No local chat models found. In Terminal, run ollama pull {PREFERRED_MODEL} "
                "to download a model, then click Refresh."
            )
        else:
            self.connection.setText("Ollama: Connected")
            self.setup_help.clear()
        self.setup_help.setVisible(bool(self.setup_help.text()))
        self.update_controls()

    def select_model(self, names=None):
        if names is None:
            names = [self.models.itemText(index) for index in range(self.models.count())]
        chat = self.chats.get(self.chat_id)
        choices = (chat["model"] if chat else "", self.config.model, PREFERRED_MODEL, *names)
        for choice in choices:
            if choice in names:
                self.models.setCurrentText(choice)
                break

    def model_changed(self):
        model = self.models.currentText()
        try:
            self.save_config(replace(self.config, model=model))
            if self.chat_id is not None:
                self.repo.set_model(self.chat_id, model)
                self.reload_chats()
        except (OSError, sqlite3.Error):
            self.database_error()

    def new_chat(self):
        try:
            self.chat_id = self.repo.create_conversation(self.models.currentText())
            self.reload_chats()
            self.render_chat()
            self.chat.status.clear()
            self.chat.composer.setFocus()
        except (OSError, sqlite3.Error):
            self.database_error()

    def select_chat(self, item, _previous):
        if item is None:
            return
        self.chat_id = item.data(Qt.ItemDataRole.UserRole)
        try:
            self.render_chat()
            self.select_model()
            self.chat.status.clear()
        except (OSError, sqlite3.Error):
            self.database_error()

    def rename_chat(self):
        row = self.chats[self.chat_id]
        title, accepted = QInputDialog.getText(self, "Rename Chat", "Title", text=row["title"])
        if accepted and title.strip():
            try:
                self.repo.rename(self.chat_id, title.strip())
                self.reload_chats()
                self.chat.title.setText(title.strip())
            except (OSError, sqlite3.Error):
                self.database_error()

    def delete_chat(self):
        if QMessageBox.question(self, "Delete Chat", "Permanently delete this conversation and its messages?") != QMessageBox.StandardButton.Yes:
            return
        try:
            self.repo.delete(self.chat_id)
            self.reload_chats()
            self.render_chat()
            self.select_model()
            self.chat.status.clear()
        except (OSError, sqlite3.Error):
            self.database_error()

    def save_config(self, config):
        self.repo.save_config(config)
        self.config = config
        self.config_changed.emit()

    def settings(self):
        dialog = SettingsDialog(self.config, self)
        dialog.change_passphrase.clicked.connect(self.passphrase_requested.emit)
        try:
            if dialog.exec() and not self.closing:
                self.save_config(dialog.config)
                apply_theme(self.config.theme)
                self.chat.status.clear()
        except (OSError, sqlite3.Error):
            self.database_error()
        finally:
            dialog.deleteLater()

    def memory(self):
        dialog = None
        try:
            dialog = MemoryDialog(self.repo, self)
            dialog.exec()
        except (OSError, sqlite3.Error):
            self.database_error()
        finally:
            if dialog is not None:
                dialog.deleteLater()

    def send(self):
        text = self.chat.composer.toPlainText().strip()
        model = self.models.currentText()
        if self.generation is not None or not text or not model:
            return
        try:
            history = self.repo.messages(self.chat_id, self.config.context_messages)
            messages = self.context([*history, {"role": "user", "content": text}])
            if self.chat_id is None:
                self.chat_id = self.repo.create_conversation(model)
            self.repo.add_user(self.chat_id, text, model)
            self.chat.composer.clear()
            self.reload_chats()
            self.generate(model, messages)
        except ValueError as error:
            self.chat.status.setText(str(error))
        except (OSError, sqlite3.Error):
            self.database_error()

    def context(self, history):
        return build_context(self.config, history, self.repo.memories(enabled_only=True))

    def regenerate(self):
        model = self.models.currentText()
        if self.generation is not None or not model or self.chat_id is None:
            return
        try:
            history = self.repo.messages(self.chat_id, self.config.context_messages + 1)
            replace_id = None
            if history and history[-1]["role"] == "assistant":
                replace_id = history.pop()["id"]
            if history:
                self.generate(model, self.context(history), replace_id)
        except ValueError as error:
            self.chat.status.setText(str(error))
        except (OSError, sqlite3.Error):
            self.database_error()

    def generate(self, model, messages, replace_id=None):
        self.render_chat(omit=replace_id)
        self.replace_id = replace_id
        self.generation_model = model
        client, temperature = self.client, self.config.temperature
        self.generation = AsyncWorker(
            lambda publish: client.chat(model, messages, temperature, publish), self,
        )
        self.generation.chunk.connect(self.on_chunk)
        self.generation.finished.connect(self.on_generated)
        self.chat.add_message("assistant", "", pending=True)
        self.chat.status.setText("Waiting for Ollama…")
        self.update_controls()
        self.generation.start()

    @Slot(str)
    def on_chunk(self, text):
        if self.generation is not None and not self.generation.stopped:
            self.chat.status.setText("Generating…")
            self.chat.append_text(text)

    def stop(self):
        if self.generation is not None:
            self.generation.cancel()
            self.chat.status.setText("Stopping…")
            self.update_controls()

    @Slot()
    def on_generated(self):
        worker = self.generation
        worker.wait()
        self.generation = None
        worker.deleteLater()
        if self.locking:
            worker.parts.clear()
            worker.operation = None
            self.finish_close()
            return
        text = "".join(worker.parts)
        try:
            # Keep the previous reply if a regeneration is stopped or fails.
            if text.strip() and (not worker.stopped and not worker.error or self.replace_id is None):
                self.repo.save_reply(self.chat_id, text, self.generation_model, self.replace_id)
            self.reload_chats()
            self.render_chat()
            if worker.stopped:
                notice = "Generation stopped. The previous reply was kept." if self.replace_id is not None else "Generation stopped."
            elif worker.error:
                notice = str(worker.error)
            else:
                notice = ""
            self.chat.status.setText(notice)
        except (OSError, sqlite3.Error):
            self.database_error()
            self.update_controls()
        if self.closing:
            self.finish_close()
        elif worker.error:
            self.refresh_models()

    def finish_close(self):
        if self.generation is None and self.discovery is None:
            QTimer.singleShot(0, self, self.close)

    def begin_lock(self):
        self.locking = True
        self.closing = True
        self.timer.stop()
        self.stop()
        if self.discovery is not None:
            self.discovery.cancel()
        modal = QApplication.activeModalWidget()
        while modal is not None:
            modal.reject()
            next_modal = QApplication.activeModalWidget()
            if next_modal is modal:
                break
            modal = next_modal
        self.hide()
        self.chat.composer.clear()
        self.chat.title.clear()
        self.chat.status.clear()
        self.chat.render([], False)
        self.chats.clear()
        self.sidebar.populate([], None)
        self.config = None
        self.finish_close()

    def closeEvent(self, event):
        self.closing = True
        self.timer.stop()
        if self.generation is not None or self.discovery is not None:
            event.ignore()
            self.stop()
            if self.discovery is not None:
                self.discovery.cancel()
            self.update_controls()
            return
        event.accept()
        self.session_ended.emit()
