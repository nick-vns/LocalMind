import logging
import os
import sys

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox

from localmind import __version__
from localmind.core.paths import data_directory
from localmind.storage.secure import private_path
from localmind.ui.session import Session
from localmind.ui.theme import apply_theme


def main():
    # Applies to new files, including Qt's process lock.
    os.umask(0o077)
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    app = QApplication(sys.argv)
    app.setApplicationName("LocalMind")
    app.setApplicationVersion(__version__)
    app.setStyle("Fusion")
    directory = data_directory()
    lock = QLockFile(str(directory / "localmind.lock"))
    lock.setStaleLockTime(0)
    acquired = False
    session = None
    try:
        private_path(directory, directory=True)
        acquired = lock.tryLock(0)
        if not acquired:
            QMessageBox.warning(None, "LocalMind", "Close other LocalMind windows and check access to the data folder.")
            return 1
        logs = directory / "logs"
        if os.path.lexists(logs):
            private_path(logs, directory=True)
            for old_log in logs.glob("localmind.log*"):
                private_path(old_log)
        apply_theme("system")
        session = Session(app, directory)
        session.show_unlock()
        return app.exec()
    except (OSError, RuntimeError):
        logging.warning("LocalMind failed to start")
        QMessageBox.critical(None, "LocalMind", f"Check permissions for the LocalMind data folder.\n\n{directory}")
        return 1
    finally:
        if session is not None:
            session.close()
        if acquired:
            lock.unlock()
