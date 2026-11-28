import logging
import os
import sqlite3

from PySide6.QtCore import QEvent, QObject, QTimer, Qt
from PySide6.QtWidgets import (
    QDialog, QDialogButtonBox, QFormLayout, QLabel, QLineEdit,
)

from localmind.core.config import Config
from localmind.storage.repositories import Repository
from localmind.storage.secure import (
    LEGACY_NAME, VAULT_NAME, UnlockError, initialize, unlock, validate_passphrase,
)
from .main_window import MainWindow
from .theme import apply_theme


class PassphraseDialog(QDialog):
    def __init__(self, title, description, fields, action, parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumWidth(440)
        self.action = action
        form = QFormLayout(self)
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
        self.notice.setTextFormat(Qt.TextFormat.PlainText)
        self.notice.setWordWrap(True)
        form.addRow(self.notice)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok |
                                   QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Ok).setText(title)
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
                "Could not complete the storage operation. Check free space, folder permissions, "
                "and whether another process is using the original database. See SECURITY.md."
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
        self.path = directory / VAULT_NAME
        self.legacy = directory / LEGACY_NAME
        self.window = None
        self.vault = None
        self.dialog = None
        self.locking = False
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
        else:
            migration = (
                " Setup will copy and verify your existing chats, memories and settings. "
                "The original plaintext database and a verified plaintext backup will remain."
                if os.path.lexists(self.legacy) else ""
            )
            self.dialog = PassphraseDialog(
                "Protect LocalMind", "Create a passphrase of at least 16 characters. "
                "Losing it can permanently prevent data recovery." + migration,
                ("Passphrase", "Confirm passphrase"), self.create_vault,
            )
        self.dialog.finished.connect(self.finish_unlock)
        self.dialog.show()

    def create_vault(self, passphrase, confirmation):
        if not os.path.lexists(self.path):
            initialize(self.path, confirmed(passphrase, confirmation),
                       self.legacy if os.path.lexists(self.legacy) else None)
        self.open_vault(passphrase)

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
            QTimer.singleShot(0, self.show_unlock)
        else:
            self.app.quit()

    def close(self):
        if self.vault is not None:
            self.vault.close()
            self.vault = None
