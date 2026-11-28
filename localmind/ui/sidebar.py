from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget,
)

from .theme import UI


class Sidebar(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("sidebar")
        self.setMinimumWidth(208)
        self.setMaximumWidth(320)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(UI.lg, UI.lg, UI.lg, UI.lg)
        layout.setSpacing(UI.sm)
        brand = QLabel("LocalMind")
        brand.setObjectName("brand")
        layout.addWidget(brand)
        self.new = QPushButton("+  New Chat")
        self.new.setProperty("primary", True)
        layout.addWidget(self.new)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search conversations…")
        self.search.setAccessibleName("Search conversation titles")
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        heading = QLabel("Conversations")
        heading.setObjectName("sectionHeading")
        layout.addWidget(heading)
        self.history = QListWidget()
        self.history.setObjectName("conversationList")
        self.history.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.history.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.history.setAccessibleName("Conversations")
        layout.addWidget(self.history, 1)
        self.empty = QLabel()
        self.empty.setObjectName("sidebarEmpty")
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty)
        self.rename = QPushButton("Rename")
        self.delete = QPushButton("Delete")
        self.export = QPushButton("Export…")
        self.rename.setToolTip("Rename selected conversation")
        self.export.setToolTip("Export selected conversation")
        self.delete.setToolTip("Delete selected conversation")
        self.delete.setProperty("destructive", True)
        self.memory = QPushButton("Memory")
        self.settings = QPushButton("Settings")
        for buttons in ((self.rename, self.export, self.delete), (self.memory, self.settings)):
            row = QHBoxLayout()
            row.setSpacing(UI.xs)
            for button in buttons:
                button.setProperty("quiet", True)
                row.addWidget(button, 1)
            layout.addLayout(row)

    def populate(self, chats, selected):
        self.history.blockSignals(True)
        try:
            self.history.clear()
            query = self.search.text().strip().casefold()
            for chat in chats:
                if query and query not in chat["title"].casefold():
                    continue
                item = QListWidgetItem(chat["title"])
                item.setToolTip(f"<qt>{escape(chat['title'])}</qt>")
                item.setData(Qt.ItemDataRole.UserRole, chat["id"])
                self.history.addItem(item)
                if chat["id"] == selected:
                    self.history.setCurrentItem(item)
            self.empty.setText("No matching conversations" if query else "No conversations yet")
            self.empty.setVisible(self.history.count() == 0)
        finally:
            self.history.blockSignals(False)
