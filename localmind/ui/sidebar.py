from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QLineEdit, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget


class Sidebar(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("sidebar")
        self.setFixedWidth(230)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(14, 18, 14, 14)
        brand = QLabel("LocalMind")
        brand.setObjectName("brand")
        layout.addWidget(brand)
        self.new = QPushButton("New Chat")
        self.new.setProperty("primary", True)
        layout.addWidget(self.new)
        layout.addWidget(QLabel("Conversations"))
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search conversations…")
        self.search.setAccessibleName("Search conversation titles")
        self.search.setClearButtonEnabled(True)
        layout.addWidget(self.search)
        self.history = QListWidget()
        self.history.setAccessibleName("Conversations")
        layout.addWidget(self.history, 1)
        self.empty = QLabel()
        self.empty.setObjectName("sidebarEmpty")
        self.empty.setWordWrap(True)
        layout.addWidget(self.empty)
        self.rename = QPushButton("Rename Chat")
        self.delete = QPushButton("Delete Chat")
        self.export = QPushButton("Export Chat…")
        self.memory = QPushButton("Memory")
        self.settings = QPushButton("Settings")
        for button in (self.rename, self.export, self.delete, self.memory, self.settings):
            layout.addWidget(button)

    def populate(self, chats, selected):
        self.history.blockSignals(True)
        try:
            self.history.clear()
            query = self.search.text().strip().casefold()
            for chat in chats:
                if query and query not in chat["title"].casefold():
                    continue
                item = QListWidgetItem(chat["title"])
                item.setData(Qt.ItemDataRole.UserRole, chat["id"])
                self.history.addItem(item)
                if chat["id"] == selected:
                    self.history.setCurrentItem(item)
            self.empty.setText("No matching conversations" if query else "No conversations yet")
            self.empty.setVisible(self.history.count() == 0)
        finally:
            self.history.blockSignals(False)
