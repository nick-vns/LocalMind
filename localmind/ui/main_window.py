import logging
import sqlite3
from dataclasses import replace
from pathlib import Path

from PySide6.QtCore import Qt, QTimer, Signal, Slot
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication,
    QComboBox,
    QFileDialog,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QMainWindow,
    QMessageBox,
    QPushButton,
    QSplitter,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from localmind import __version__
from localmind.core.config import GIB, LOW_MEMORY_MODEL, physical_memory
from localmind.core.paths import data_directory
from localmind.services.chat_service import build_context
from localmind.services.conversation_export import export_conversation
from localmind.services.ollama_client import OllamaClient, OllamaUnavailable

from .chat_widget import ChatWidget
from .memory_dialog import MemoryDialog
from .settings_dialog import SHORTCUTS, SettingsDialog, native_shortcut
from .sidebar import Sidebar
from .theme import UI, apply_theme
from .worker import AsyncWorker

HISTORY_PAGE_SIZE = 30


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
        self.unloading = None
        self.older_than = None
        self.next_older = None
        self.model_selection_notice = ""
        self.replace_id = None
        self.closing = False
        self.locking = False
        self.expanded_sidebar_width = 248
        self.setWindowTitle(f"LocalMind v{__version__}")
        self.setMinimumSize(800, 540)
        self.resize(1120, 760)

        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        header = QWidget()
        header.setObjectName("appHeader")
        header_layout = QHBoxLayout(header)
        header_layout.setContentsMargins(UI.lg, UI.sm, UI.lg, UI.sm)
        header_layout.setSpacing(UI.sm)
        self.sidebar_toggle = QPushButton("Hide Sidebar")
        self.sidebar_toggle.setCheckable(True)
        self.sidebar_toggle.setChecked(True)
        header_layout.addWidget(self.sidebar_toggle)
        header_layout.addStretch()
        privacy = QLabel("Local only")
        privacy.setObjectName("privacyStatus")
        privacy.setToolTip("LocalMind sends prompts over loopback only and requires Ollama cloud to be disabled.")
        header_layout.addWidget(privacy)
        self.connection = QLabel()
        self.connection.setObjectName("connectionStatus")
        self.connection.setWordWrap(True)
        header_layout.addWidget(self.connection)
        self.set_connection("Ollama: Checking…", "checking")
        self.lock_button = QPushButton("Lock")
        self.lock_button.setToolTip("Lock LocalMind and cancel any active generation")
        self.lock_button.clicked.connect(self.lock_requested.emit)
        header_layout.addWidget(self.lock_button)

        splitter = self.splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setObjectName("workspaceSplitter")
        splitter.setChildrenCollapsible(False)
        layout.addWidget(splitter, 1)
        self.sidebar = Sidebar()
        splitter.addWidget(self.sidebar)
        self.sidebar_toggle.toggled.connect(self.set_sidebar_visible)
        workspace = QWidget()
        workspace.setObjectName("workspace")
        splitter.addWidget(workspace)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([self.expanded_sidebar_width, 872])
        main = QVBoxLayout(workspace)
        main.setContentsMargins(0, 0, 0, 0)
        main.setSpacing(0)
        main.addWidget(header)
        toolbar = QWidget()
        toolbar.setObjectName("modelToolbar")
        top = QHBoxLayout(toolbar)
        top.setContentsMargins(UI.xl, UI.sm, UI.xl, UI.sm)
        top.setSpacing(UI.sm)
        self.models = QComboBox()
        self.models.setAccessibleName("Ollama model")
        self.models.setMinimumContentsLength(4)
        self.models.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.models.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.models.setPlaceholderText("Choose model")
        self.models.view().setTextElideMode(Qt.TextElideMode.ElideRight)
        self.models.setToolTip("Choose an installed local Ollama model")
        self.refresh = QPushButton("Refresh")
        self.refresh.setToolTip("Check Ollama and refresh the list of installed models")
        self.unload_button = QPushButton("Unload Model")
        self.unload_button.setToolTip("Free the memory used by the selected model")
        model_label = QLabel("Model")
        model_label.setBuddy(self.models)
        top.addWidget(model_label)
        top.addWidget(self.models, 1)
        top.addWidget(self.refresh)
        top.addWidget(self.unload_button)
        self.chat = ChatWidget()
        main.addWidget(self.chat.heading)
        main.addWidget(toolbar)
        self.setup_help = QLabel()
        self.setup_help.setObjectName("modelNotice")
        self.setup_help.setTextFormat(Qt.TextFormat.PlainText)
        self.setup_help.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setup_help.setWordWrap(True)
        self.setup_help.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        main.addWidget(self.setup_help)
        self.setup_help.hide()
        self.model_notice = QLabel()
        self.model_notice.setObjectName("modelNotice")
        self.model_notice.setTextFormat(Qt.TextFormat.PlainText)
        self.model_notice.setWordWrap(True)
        self.model_notice.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        main.addWidget(self.model_notice)
        self.model_notice.hide()
        main.addWidget(self.chat, 1)

        self.sidebar.new.clicked.connect(self.new_chat)
        self.sidebar.history.currentItemChanged.connect(self.select_chat)
        self.sidebar.search.textChanged.connect(self.filter_chats)
        self.sidebar.rename.triggered.connect(self.rename_chat)
        self.sidebar.export.triggered.connect(self.export_chat)
        self.sidebar.delete.triggered.connect(self.delete_chat)
        self.sidebar.settings.clicked.connect(self.settings)
        self.sidebar.memory.clicked.connect(self.memory)
        self.chat.send.clicked.connect(self.send)
        self.chat.composer.textChanged.connect(self.update_controls)
        self.chat.stop.clicked.connect(self.stop)
        self.chat.regenerate.clicked.connect(self.regenerate)
        self.chat.older.clicked.connect(self.show_older)
        self.chat.latest.clicked.connect(self.show_latest)
        self.models.activated.connect(self.model_changed)
        self.refresh.clicked.connect(self.refresh_models)
        self.unload_button.clicked.connect(self.unload_model)
        self.install_shortcuts()
        self.stream_timer = QTimer(self)
        self.stream_timer.setInterval(50)
        self.stream_timer.timeout.connect(self.flush_stream)
        self.reload_chats(choose_first=config.reopen_last_chat)
        self.render_chat()
        if invalid_settings:
            self.chat.status.setText("Saved settings were invalid. Open Settings and save to use the defaults.")
        self.timer = QTimer(self)
        self.timer.setInterval(12000)
        self.timer.timeout.connect(self.refresh_models)
        self.timer.start()
        self.refresh_models()

    def set_sidebar_visible(self, visible):
        if not visible:
            self.expanded_sidebar_width = self.sidebar.width()
        self.sidebar.set_collapsed(not visible)
        active_width = self.expanded_sidebar_width if visible else self.sidebar.minimumWidth()
        self.splitter.setSizes([active_width, self.splitter.width() - active_width])
        self.sidebar_toggle.setText("Hide Sidebar" if visible else "Show Sidebar")

    def focus_search(self):
        if self.sidebar.search.isEnabled():
            self.sidebar_toggle.setChecked(True)
            self.sidebar.search.setFocus()
            self.sidebar.search.selectAll()

    def install_shortcuts(self):
        for (label, key), action in zip(
            SHORTCUTS, (self.sidebar.new.click, self.focus_search, self.sidebar.settings.click,
                        self.chat.composer.setFocus),
        ):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.setWhatsThis(label)
            shortcut.setAutoRepeat(False)
            shortcut.activated.connect(action)
        self.sidebar.new.setToolTip(f"New conversation ({native_shortcut('Ctrl+N')})")
        self.sidebar.search.setToolTip(f"Search conversations ({native_shortcut('Ctrl+K')})")
        self.sidebar.settings.setToolTip(f"Settings ({native_shortcut('Ctrl+,')})")
        self.chat.composer.setToolTip(f"Focus message input ({native_shortcut('Ctrl+L')})")
        self.stop_shortcut = QShortcut(QKeySequence(Qt.Key.Key_Escape), self)
        self.stop_shortcut.activated.connect(self.chat.stop.click)
        self.chat.stop.setToolTip("Stop generation (Esc)")

    def reload_chats(self, choose_first=True):
        self.chats = {row["id"]: row for row in self.repo.conversations()}
        if self.chat_id not in self.chats:
            self.chat_id = next(iter(self.chats), None) if choose_first else None
        self.filter_chats()

    def filter_chats(self):
        self.sidebar.populate(self.chats.values(), self.chat_id)

    def render_chat(self, omit=None, *, before=None):
        row = self.chats.get(self.chat_id)
        self.older_than = before
        if before is None:
            messages = self.repo.messages(self.chat_id, HISTORY_PAGE_SIZE + 1)
            self.last_role = messages[-1]["role"] if messages else None
        else:
            messages = self.repo.older_messages(self.chat_id, before, HISTORY_PAGE_SIZE + 1)
        self.next_older = messages[1]["id"] if len(messages) > HISTORY_PAGE_SIZE else None
        self.chat.title.setText(row["title"] if row else "New chat")
        self.chat.render([message for message in messages[-HISTORY_PAGE_SIZE:] if message["id"] != omit],
                         row is not None, latest=before is None)
        self.update_controls()

    def show_older(self):
        if self.next_older is not None:
            try:
                self.render_chat(before=self.next_older)
            except (OSError, sqlite3.Error):
                self.database_error()

    @Slot()
    def show_latest(self):
        try:
            self.render_chat()
        except (OSError, sqlite3.Error):
            self.database_error()

    def database_error(self):
        logging.warning("LocalMind database operation failed")
        self.chat.status.setText("LocalMind could not access your saved data.")

    def update_controls(self):
        idle = self.generation is None and self.unloading is None and not self.closing
        can_chat = idle and self.discovery is None and bool(self.models.currentText())
        selected = self.chat_id is not None
        self.chat.send.setEnabled(can_chat and bool(self.chat.composer.toPlainText().strip()))
        self.chat.regenerate.setEnabled(can_chat and self.last_role is not None)
        self.chat.regenerate.setText("Retry" if self.last_role == "user" else "Regenerate")
        self.chat.stop.setVisible(self.generation is not None)
        self.chat.stop.setEnabled(self.generation is not None and not self.generation.stopped)
        self.stop_shortcut.setEnabled(self.chat.stop.isEnabled())
        for widget in (self.sidebar.new, self.sidebar.search, self.sidebar.history, self.sidebar.settings,
                       self.sidebar.memory):
            widget.setEnabled(idle)
        self.sidebar.rename.setEnabled(idle and selected)
        self.sidebar.export.setEnabled(idle and selected)
        self.sidebar.delete.setEnabled(idle and selected)
        self.sidebar.actions.setEnabled(idle and selected)
        self.models.setEnabled(idle and self.discovery is None and bool(self.models.count()))
        self.refresh.setEnabled(idle and self.discovery is None)
        self.unload_button.setEnabled(can_chat)
        self.chat.older.setEnabled(idle and self.next_older is not None)
        self.chat.latest.setEnabled(idle and self.older_than is not None)
        self.chat.older.setVisible(self.next_older is not None)
        self.chat.latest.setVisible(self.older_than is not None)

    def set_connection(self, text, state):
        self.connection.setText(text)
        self.connection.setProperty("state", state)
        self.connection.style().unpolish(self.connection)
        self.connection.style().polish(self.connection)

    def refresh_models(self):
        if self.discovery is not None or self.generation is not None or self.unloading is not None or self.closing:
            return
        client = self.client
        self.discovery = AsyncWorker(lambda _: client.models(), self)
        self.discovery.finished.connect(self.on_models)
        if not self.models.count():
            self.set_connection("Ollama: Checking…", "checking")
        self.update_controls()
        self.discovery.start()

    @Slot()
    def on_models(self):
        worker = self.discovery
        worker.wait()
        self.discovery = None
        worker.release()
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
        if names != [self.models.itemText(index) for index in range(self.models.count())]:
            self.models.clear()
            self.models.addItems(names)
            self.models.setCurrentIndex(-1)
        self.select_model(names, active=active)
        if worker.error:
            self.set_connection("Ollama: Not Running" if isinstance(worker.error, OllamaUnavailable)
                                else "Ollama: API Error", "unavailable")
            self.setup_help.setText(
                "Open Ollama from Applications and click Refresh. If it is missing, install it from "
                "https://ollama.com/download/mac."
                if isinstance(worker.error, OllamaUnavailable) else str(worker.error)
            )
        elif not names:
            self.set_connection("Ollama: Connected", "connected")
            self.setup_help.setText(
                f"No local chat models found. In Terminal, run ollama pull {self.config.preferred_model} "
                "to download a model, then click Refresh."
            )
        else:
            self.set_connection("Ollama: Connected", "connected")
            self.setup_help.clear()
        self.setup_help.setVisible(bool(self.setup_help.text()))
        self.update_controls()

    def select_model(self, names=None, *, active=""):
        if names is None:
            names = [self.models.itemText(index) for index in range(self.models.count())]
        chat = self.chats.get(self.chat_id)
        saved = (chat["model"] if chat else "") or self.config.model
        choice = active or saved or self.config.preferred_model
        if not active and not saved and self.config.low_memory and choice not in names:
            sizes = getattr(self.client, "model_sizes", {})
            small = [(sizes[name], name) for name in names if 0 < sizes.get(name, 0) <= 1.5 * GIB]
            if small:
                _, choice = min(small)
        if choice in names:
            if not active and not saved:
                self.model_selection_notice = f"Default model: {choice}. "
            elif not active and choice != self.models.currentText():
                self.model_selection_notice = f"Selected saved model: {choice}. "
            self.models.setCurrentIndex(names.index(choice))
        else:
            self.model_selection_notice = ""
            self.models.setCurrentIndex(-1)
        self.update_model_notice()
        self.update_controls()

    def update_model_notice(self):
        model = self.models.currentText()
        self.models.setToolTip(model or "Choose an installed local Ollama model")
        mode = "Low Memory Mode is on. " if self.config.low_memory else ""
        if not model and self.models.count():
            notice = f"{mode}Choose an installed model before sending."
        elif model:
            notice = mode + self.model_selection_notice
            size = getattr(self.client, "model_sizes", {}).get(model)
            ram = physical_memory() or 8 * GIB
            threshold = min(ram / 4, 2 * GIB) if self.config.low_memory else ram / 4
            if (size is not None and size >= threshold) or (
                self.config.low_memory and size is None and model != LOW_MEMORY_MODEL
            ):
                notice += "This model may exceed available memory. "
                if self.models.findText(LOW_MEMORY_MODEL) >= 0:
                    notice += f"Consider selecting {LOW_MEMORY_MODEL}. "
        else:
            notice = mode
        self.model_notice.setText(notice.strip())
        self.model_notice.setVisible(bool(notice.strip()))

    def model_changed(self):
        model = self.models.currentText()
        self.model_selection_notice = ""
        try:
            if self.chat_id is not None:
                self.repo.set_model(self.chat_id, model)
                self.reload_chats()
            else:
                self.save_config(replace(self.config, model=model))
        except (OSError, sqlite3.Error):
            self.database_error()
            self.select_model()
        self.update_model_notice()
        self.update_controls()

    def new_chat(self):
        try:
            self.chat_id = self.repo.create_conversation()
            self.sidebar.search.clear()
            self.reload_chats()
            self.render_chat()
            self.select_model()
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
        if accepted and title.strip() and not self.closing:
            try:
                self.repo.rename(self.chat_id, title.strip())
                self.reload_chats()
                self.chat.title.setText(title.strip())
            except (OSError, sqlite3.Error):
                self.database_error()

    def export_chat(self):
        if self.chat_id is None or self.closing:
            return
        answer = QMessageBox.warning(
            self, "Export conversation",
            "The export is an unencrypted text file. Anyone with access to that file "
            "can read the conversation. Choose a private destination.",
            QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer != QMessageBox.StandardButton.Save or self.closing:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save unencrypted conversation", "conversation.localmind-export.txt",
            "Text files (*.txt)", options=QFileDialog.Option.DontUseNativeDialog |
            QFileDialog.Option.DontConfirmOverwrite,
        )
        if not filename or self.closing:
            return
        path = Path(filename)
        if not path.suffix:
            path = path.with_suffix(".txt")
        try:
            export_conversation(path, self.chats[self.chat_id]["title"],
                                self.repo.messages(self.chat_id), data_directory())
        except FileExistsError:
            self.chat.status.setText("That file already exists. Choose a new filename.")
        except ValueError as error:
            self.chat.status.setText(str(error))
        except (OSError, sqlite3.Error):
            self.chat.status.setText("Could not export the conversation. Check the destination and try again.")
        else:
            self.chat.status.setText("Conversation exported as unencrypted text.")

    def delete_chat(self):
        if QMessageBox.question(self, "Delete Chat", "Permanently delete this conversation and its messages?") != QMessageBox.StandardButton.Yes:
            return
        if self.closing:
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
        models = [self.models.itemText(index) for index in range(self.models.count())]
        dialog = SettingsDialog(self.config, self, models)
        dialog.appearance_preview.connect(apply_theme)
        dialog.change_passphrase.clicked.connect(self.passphrase_requested.emit)
        dialog.lock_now.clicked.connect(self.lock_requested.emit)
        dialog.manage_memory.clicked.connect(lambda: self.memory(parent=dialog))
        try:
            if dialog.exec() and not self.closing:
                self.save_config(dialog.config)
                self.select_model()
                self.chat.status.setText("Settings saved.")
        except (OSError, sqlite3.Error):
            self.database_error()
        finally:
            if not self.closing:
                apply_theme(self.config)
            dialog.deleteLater()

    def memory(self, *, parent=None):
        dialog = None
        try:
            dialog = MemoryDialog(self.repo, parent or self, lambda: self.closing)
            dialog.exec()
        except (OSError, sqlite3.Error):
            self.database_error()
        finally:
            if dialog is not None:
                dialog.deleteLater()

    def send(self):
        text = self.chat.composer.toPlainText().strip()
        model = self.models.currentText()
        if not self.chat.send.isEnabled() or not text or not model:
            return
        try:
            history = self.repo.context_messages(
                self.chat_id, self.config.context_messages, self.config.prompt_char_limit,
            )
            messages = self.context([*history, {"role": "user", "content": text}])
            new_conversation = self.chat_id is None
            self.chat_id = self.repo.add_user(self.chat_id, text, model)
            if new_conversation:
                self.sidebar.search.clear()
            self.chat.composer.clear()
            self.reload_chats()
            self.generate(model, messages)
        except ValueError as error:
            self.chat.status.setText(str(error))
        except (OSError, sqlite3.Error):
            self.database_error()

    def context(self, history):
        memories = self.repo.memories(enabled_only=True) if self.config.memory_enabled else ()
        return build_context(self.config, history, memories)

    def regenerate(self):
        model = self.models.currentText()
        if not self.chat.regenerate.isEnabled() or not model or self.chat_id is None:
            return
        try:
            history = self.repo.context_messages(
                self.chat_id, self.config.context_messages + 1, self.config.prompt_char_limit,
            )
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
        if self.closing or self.generation is not None or self.unloading is not None or self.discovery is not None:
            return
        self.render_chat(omit=replace_id)
        self.replace_id = replace_id
        self.generation_model = model
        client, config = self.client, self.config
        self.generation = AsyncWorker(
            lambda publish: client.chat(model, messages, config.temperature, publish,
                                        num_ctx=config.request_tokens, keep_alive=config.request_keep_alive), self,
        )
        self.generation.finished.connect(self.on_generated)
        self.chat.add_message("assistant", "", pending=True)
        self.chat.status.setText(f"Sending to Ollama · loading {model} if needed…")
        self.update_controls()
        self.generation.start()
        self.stream_timer.start()

    @Slot()
    def flush_stream(self):
        if self.generation is not None and not self.generation.stopped:
            text = self.generation.take_pending()
            if text:
                if self.chat.status.text() != "Generating…":
                    self.chat.status.setText("Generating…")
                self.chat.append_text(text)

    def stop(self):
        if self.generation is not None:
            self.stream_timer.stop()
            self.generation.cancel()
            self.chat.status.setText("Stopping…")
            self.update_controls()

    @Slot()
    def on_generated(self):
        worker = self.generation
        worker.wait()
        self.stream_timer.stop()
        self.generation = None
        worker.deleteLater()
        if self.locking:
            worker.release()
            self.finish_close()
            return
        text = worker.output.getvalue()
        worker.release()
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
                notice = "Reply saved."
            self.chat.status.setText(notice)
        except (OSError, sqlite3.Error):
            self.database_error()
            self.update_controls()
        if self.closing:
            self.finish_close()

    def unload_model(self):
        if not self.unload_button.isEnabled():
            return
        model = self.models.currentText()
        self.unloading = AsyncWorker(lambda _: self.client.unload(model), self)
        self.unloading.finished.connect(self.on_unloaded)
        self.chat.status.setText(f"Unloading {model}…")
        self.update_controls()
        self.unloading.start()

    @Slot()
    def on_unloaded(self):
        worker = self.unloading
        worker.wait()
        self.unloading = None
        worker.release()
        worker.deleteLater()
        if self.closing:
            self.finish_close()
            return
        self.chat.status.setText(str(worker.error) if worker.error else "Ollama accepted the unload request.")
        self.update_controls()

    def finish_close(self):
        if self.generation is None and self.discovery is None and self.unloading is None:
            QTimer.singleShot(0, self, self.close)

    def begin_lock(self):
        self.locking = True
        self.closing = True
        apply_theme(self.config)
        self.timer.stop()
        self.stop()
        if self.discovery is not None:
            self.discovery.cancel()
        if self.unloading is not None:
            self.unloading.cancel()
        modal = QApplication.activeModalWidget()
        while modal is not None:
            modal.reject()
            next_modal = QApplication.activeModalWidget()
            if next_modal is modal:
                break
            modal = next_modal
        self.hide()
        self.chat.composer.clear()
        self.chat.title.setText("")
        self.chat.status.clear()
        self.chat.render([], False)
        self.chats.clear()
        self.sidebar.search.clear()
        self.filter_chats()
        self.config = None
        self.finish_close()

    def closeEvent(self, event):
        self.closing = True
        self.timer.stop()
        if self.generation is not None or self.discovery is not None or self.unloading is not None:
            event.ignore()
            self.stop()
            if self.discovery is not None:
                self.discovery.cancel()
            if self.unloading is not None:
                self.unloading.cancel()
            self.update_controls()
            return
        event.accept()
        self.session_ended.emit()
