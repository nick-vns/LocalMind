from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QListWidget, QListWidgetItem, QPushButton, QVBoxLayout, QWidget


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
        self.history = QListWidget()
        layout.addWidget(self.history, 1)
        self.rename = QPushButton("Rename Chat")
        self.delete = QPushButton("Delete Chat")
        self.memory = QPushButton("Memory")
        self.settings = QPushButton("Settings")
        for button in (self.rename, self.delete, self.memory, self.settings):
            layout.addWidget(button)

    def populate(self, chats, selected):
        self.history.blockSignals(True)
        try:
            self.history.clear()
            for chat in chats:
                item = QListWidgetItem(chat["title"])
                item.setToolTip(chat["title"])
                item.setData(Qt.ItemDataRole.UserRole, chat["id"])
                self.history.addItem(item)
                if chat["id"] == selected:
                    self.history.setCurrentItem(item)
        finally:
            self.history.blockSignals(False)
