import logging
import os
import sqlite3

from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
    QPushButton,
)

from localmind.core.config import Config
from localmind.storage.recovery import (
    active_vault, initialize_from_source, legacy_sources, reset_vault,
)
from localmind.storage.repositories import Repository
from localmind.storage.secure import UnlockError, unlock, validate_passphrase
from .main_window import MainWindow
from .theme import UI, apply_theme


class PassphraseDialog(QDialog):
    def __init__(self, title, description, fields, action, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        self.action = action
        form = QFormLayout(self)
        form.setContentsMargins(UI.xl, UI.lg, UI.xl, UI.lg)
        form.setVerticalSpacing(UI.sm)
        description = QLabel(description)
        description.setWordWrap(True)
        form.addRow(description)
        self.fields = []
        for name in fields:
            field = QLineEdit()
            field.setEchoMode(QLineEdit.EchoMode.Password)
            field.setInputMethodHints(Qt.InputMethodHint.ImhSensitiveData |
                                      Qt.InputMethodHint.ImhNoPredictiveText)
            form.addRow(name, field)
            self.fields.append(field)
        self.notice = QLabel()
        self.notice.setObjectName("lockNotice")
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setWordWrap(True)
        form.addRow(self.notice)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                   QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(title)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setProperty("primary", True)
        buttons.accepted.connect(self.submit)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.finished.connect(self.clear_fields)

    def clear_fields(self):
        for field in self.fields:
            field.clear()

    def submit(self):
        values = [field.text() for field in self.fields]
        self.clear_fields()
        try:
            self.action(*values)
        except (UnlockError, ValueError) as error:
            self.notice.setText(str(error))
            self.fields[0].setFocus()
            return
        except (OSError, sqlite3.Error, RuntimeError):
            logging.warning("LocalMind could not complete the encrypted storage operation")
            self.notice.setText(
                "Could not complete the storage operation. Check that the selected database is "
                "readable, that other copies of LocalMind are closed, and that the data folder "
                "has enough free space. See SECURITY.md."
            )
            self.fields[0].setFocus()
            return
        self.accept()


def confirmed(passphrase, confirmation):
    if passphrase != confirmation:
        raise ValueError("The passphrases do not match.")
    validate_passphrase(passphrase)
    return passphrase


class Session(QObject):
    def __init__(self, app, directory):
        super().__init__(app)
        self.app = app
        self.path = active_vault(directory)
        self.window = None
        self.vault = None
        self.dialog = None
        self.locking = False
        self.just_locked = False
        self.inactivity = QTimer(self)
        self.inactivity.setSingleShot(True)
        self.inactivity.timeout.connect(self.lock)
        app.setQuitOnLastWindowClosed(False)
        app.installEventFilter(self)

    def show_unlock(self):
        if os.path.lexists(self.path):
            self.dialog = PassphraseDialog(
                "Unlock", "Enter your LocalMind passphrase.",
                ("Passphrase",), self.open_vault,
            )
            recovery = QPushButton("Forgot passphrase?")
            recovery.setAutoDefault(False)
            recovery.clicked.connect(self.show_recovery)
            self.dialog.layout().addRow(recovery)
            if self.just_locked:
                self.dialog.notice.setText("LocalMind is locked.")
        else:
            sources = self.source_picker()
            self.dialog = PassphraseDialog(
                "Protect LocalMind", "Create a passphrase of at least 16 characters. "
                "Losing it can permanently prevent data recovery.",
                ("Passphrase", "Confirm passphrase"),
                lambda phrase, repeat: self.create_vault(phrase, repeat, sources.currentData()),
            )
            if sources.count() > 1:
                self.dialog.layout().insertRow(1, "Starting data", sources)
            else:
                sources.setParent(self.dialog)
                sources.hide()
        self.dialog.finished.connect(self.finish_unlock)
        self.dialog.show()
        self.just_locked = False

    def source_picker(self):
        picker = QComboBox()
        picker.addItem("Start with an empty vault")
        for source in legacy_sources(self.path.parent):
            picker.addItem(f"Import {source.relative_to(self.path.parent)}", source)
        return picker

    def create_vault(self, passphrase, confirmation, legacy=None):
        initialize_from_source(self.path, confirmed(passphrase, confirmation), self.path.parent, legacy)
        self.open_vault(passphrase)

    def show_recovery(self):
        unlock_dialog = self.dialog
        unlock_dialog.clear_fields()
        sources = self.source_picker()
        archive = QCheckBox("Also save a private copy of the locked vault in vault-archives")
        archive.setChecked(True)

        def reset(passphrase, confirmation):
            replacement = confirmed(passphrase, confirmation)
            self.path = reset_vault(self.path, replacement, legacy=sources.currentData(),
                                    archive=archive.isChecked())
            self.open_vault(replacement)

        dialog = PassphraseDialog(
            "Create replacement vault",
            "Your current encrypted vault stays at its existing path. Data stored only there "
            "requires the original passphrase or another legitimate recovery key. Choose an "
            "available plaintext source to copy its saved chats, memories and settings, or "
            "start empty. Use at least 16 characters for the new passphrase.",
            ("New passphrase", "Confirm new passphrase"), reset, unlock_dialog,
        )
        dialog.layout().insertRow(1, "Starting data", sources)
        dialog.layout().insertRow(2, archive)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            unlock_dialog.accept()
        dialog.deleteLater()

    def open_vault(self, passphrase):
        self.vault = unlock(self.path, passphrase)

    def finish_unlock(self, result):
        self.dialog.deleteLater()
        self.dialog = None
        if result != QDialog.DialogCode.Accepted:
            self.app.quit()
            return
        repo = Repository(self.vault)
        try:
            config = repo.config()
            invalid_settings = False
        except ValueError:
            config = Config()
            invalid_settings = True
            logging.warning("Saved settings failed validation")
        except sqlite3.Error:
            logging.warning("Could not load encrypted settings")
            self.close()
            self.app.exit(1)
            return
        apply_theme(config.theme)
        self.window = MainWindow(repo, config, invalid_settings)
        self.window.lock_requested.connect(self.lock)
        self.window.passphrase_requested.connect(self.change_passphrase)
        self.window.session_ended.connect(self.finish_window)
        self.window.config_changed.connect(self.reset_inactivity)
        self.window.show()
        self.reset_inactivity()

    def reset_inactivity(self):
        if self.window is not None and not self.window.closing:
            self.inactivity.start(self.window.config.lock_minutes * 60_000)

    def eventFilter(self, watched, event):
        if event.type() in (QEvent.Type.KeyPress, QEvent.Type.MouseButtonPress,
                            QEvent.Type.MouseMove, QEvent.Type.Wheel, QEvent.Type.TouchBegin):
            self.reset_inactivity()
        return False

    def change_passphrase(self):
        def change(current, replacement, confirmation):
            self.vault.change_passphrase(current, confirmed(replacement, confirmation))

        dialog = PassphraseDialog(
            "Change passphrase", "Use at least 16 characters for the new passphrase. "
            "Your existing backups still require their previous passphrase.",
            ("Current passphrase", "New passphrase", "Confirm new passphrase"), change, self.window,
        )
        dialog.exec()
        dialog.deleteLater()

    def lock(self):
        if self.window is None or self.window.closing:
            return
        self.locking = True
        self.inactivity.stop()
        self.window.begin_lock()

    def finish_window(self):
        self.inactivity.stop()
        window, self.window = self.window, None
        self.close()
        window.deleteLater()
        if self.locking:
            self.locking = False
            self.just_locked = True
            QTimer.singleShot(0, self.show_unlock)
        else:
            self.app.quit()

    def close(self):
        if self.vault is not None:
            self.vault.close()
            self.vault = None
