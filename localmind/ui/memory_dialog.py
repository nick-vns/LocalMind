import logging
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QInputDialog, QLabel, QListWidget, QListWidgetItem,
    QMessageBox, QPushButton, QVBoxLayout,
)

from .dialog_layout import ScreenDialog
from .theme import UI


class MemoryDialog(ScreenDialog):
    def __init__(self, repo, parent, is_closing):
        super().__init__(parent)
        self.repo = repo
        self.is_closing = is_closing
        self.setWindowTitle("Personal Memory")
        self.resize(530, 380)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(UI.lg, UI.lg, UI.lg, UI.lg)
        layout.setSpacing(UI.sm)
        heading = QLabel("Personal Memory")
        heading.setObjectName("dialogHeading")
        layout.addWidget(heading)
        description = QLabel("Checked entries are included in your AI instructions for new replies.")
        description.setWordWrap(True)
        layout.addWidget(description)
        self.entries = QListWidget()
        self.entries.setAccessibleName("Saved memories")
        self.entries.setWordWrap(True)
        self.entries.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.entries)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.setObjectName("chatStatus")
        layout.addWidget(self.notice)
        actions = QHBoxLayout()
        add = QPushButton("Add Memory")
        add.setProperty("primary", True)
        add.clicked.connect(self.add)
        self.edit_button = QPushButton("Edit")
        self.edit_button.clicked.connect(self.edit)
        self.delete_button = QPushButton("Delete")
        self.delete_button.setProperty("destructive", True)
        self.delete_button.clicked.connect(self.delete)
        close = QPushButton("Done")
        close.clicked.connect(self.accept)
        for button in (add, self.edit_button, self.delete_button):
            actions.addWidget(button)
        actions.addStretch()
        actions.addWidget(close)
        layout.addLayout(actions)
        self.entries.itemChanged.connect(self.toggle)
        self.entries.currentItemChanged.connect(self.update_actions)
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
        self.notice.setText("" if self.entries.count() else "No memories yet. Add details you want LocalMind to remember.")
        self.update_actions()

    def update_actions(self):
        selected = self.entries.currentItem() is not None
        self.edit_button.setEnabled(selected)
        self.delete_button.setEnabled(selected)

    def update(self, action):
        try:
            action()
            self.refresh()
        except (OSError, sqlite3.Error):
            logging.warning("Memory database operation failed")
            try:
                self.refresh()
            except (OSError, sqlite3.Error):
                logging.warning("Could not reload memory")
                self.entries.clear()
            self.notice.setText("LocalMind could not update memory.")

    def add(self):
        text, accepted = QInputDialog.getMultiLineText(self, "Add Memory", "Memory")
        if accepted and text.strip() and not self.is_closing():
            self.update(lambda: self.repo.save_memory(text.strip(), True))

    def edit(self):
        item = self.entries.currentItem()
        if item is None:
            return
        enabled = item.checkState() == Qt.CheckState.Checked
        memory_id = item.data(Qt.ItemDataRole.UserRole)
        text, accepted = QInputDialog.getMultiLineText(self, "Edit Memory", "Memory", item.text())
        if accepted and text.strip() and not self.is_closing():
            self.update(lambda: self.repo.save_memory(
                text.strip(), enabled, memory_id,
            ))

    def delete(self):
        item = self.entries.currentItem()
        if item is None:
            return
        memory_id = item.data(Qt.ItemDataRole.UserRole)
        answer = QMessageBox.question(self, "Delete Memory", "Delete this memory entry?")
        if answer == QMessageBox.StandardButton.Yes and not self.is_closing():
            self.update(lambda: self.repo.delete_memory(memory_id))

    def toggle(self, item):
        if self.is_closing():
            return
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
            self.notice.setText("LocalMind could not update this memory.")
        else:
            self.notice.clear()
