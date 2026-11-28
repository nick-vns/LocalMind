import logging
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog, QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QVBoxLayout,
)


class MemoryDialog(QDialog):
    def __init__(self, repo, parent):
        super().__init__(parent)
        self.repo = repo
        self.setWindowTitle("Personal Memory")
        self.resize(530, 380)
        layout = QVBoxLayout(self)
        description = QLabel("Checked entries are included in your AI instructions for new replies.")
        description.setWordWrap(True)
        layout.addWidget(description)
        self.entries = QListWidget()
        layout.addWidget(self.entries)
        actions = QHBoxLayout()
        for label, callback in (
            ("Add", self.add), ("Edit", self.edit), ("Delete", self.delete), ("Close", self.accept),
        ):
            button = QPushButton(label)
            button.clicked.connect(callback)
            actions.addWidget(button)
        layout.addLayout(actions)
        self.entries.itemChanged.connect(self.toggle)
        self.refresh()

    def refresh(self):
        self.entries.blockSignals(True)
        try:
            self.entries.clear()
            for memory in self.repo.memories():
                item = QListWidgetItem(memory["content"])
                item.setData(Qt.ItemDataRole.UserRole, memory["id"])
                item.setCheckState(Qt.CheckState.Checked if memory["enabled"] else Qt.CheckState.Unchecked)
                self.entries.addItem(item)
        finally:
            self.entries.blockSignals(False)

    def update(self, action):
        try:
            action()
            self.refresh()
        except (OSError, sqlite3.Error):
            logging.warning("Memory database operation failed")
            QMessageBox.warning(self, "Memory", "LocalMind could not update memory.")
            try:
                self.refresh()
            except (OSError, sqlite3.Error):
                logging.warning("Could not reload memory")
                self.entries.clear()

    def add(self):
        text, accepted = QInputDialog.getMultiLineText(self, "Add Memory", "Memory")
        if accepted and text.strip() and not self.parent().closing:
            self.update(lambda: self.repo.save_memory(text.strip(), True))

    def edit(self):
        item = self.entries.currentItem()
        if item is None:
            return
        enabled = item.checkState() == Qt.CheckState.Checked
        memory_id = item.data(Qt.ItemDataRole.UserRole)
        text, accepted = QInputDialog.getMultiLineText(self, "Edit Memory", "Memory", item.text())
        if accepted and text.strip() and not self.parent().closing:
            self.update(lambda: self.repo.save_memory(
                text.strip(), enabled, memory_id,
            ))

    def delete(self):
        item = self.entries.currentItem()
        if item is None:
            return
        memory_id = item.data(Qt.ItemDataRole.UserRole)
        answer = QMessageBox.question(self, "Delete Memory", "Delete this memory entry?")
        if answer == QMessageBox.StandardButton.Yes and not self.parent().closing:
            self.update(lambda: self.repo.delete_memory(memory_id))

    def toggle(self, item):
        try:
            self.repo.save_memory(item.text(), item.checkState() == Qt.CheckState.Checked,
                                  item.data(Qt.ItemDataRole.UserRole))
        except (OSError, sqlite3.Error):
            logging.warning("Memory toggle failed")
            self.entries.blockSignals(True)
            try:
                item.setCheckState(Qt.CheckState.Unchecked if item.checkState() == Qt.CheckState.Checked
                                   else Qt.CheckState.Checked)
            finally:
                self.entries.blockSignals(False)
            QMessageBox.warning(self, "Memory", "LocalMind could not update this memory.")
