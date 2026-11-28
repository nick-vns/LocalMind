from html import escape
from pathlib import Path

from PySide6.QtCore import QSize, Qt
from PySide6.QtGui import QAction, QIcon
from PySide6.QtWidgets import (
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMenu, QPushButton, QSizePolicy,
    QToolButton, QVBoxLayout, QWidget,
)

from .theme import UI


class Sidebar(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("sidebar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Expanding)
        self.layout_box = QVBoxLayout(self)
        self.layout_box.setContentsMargins(UI.lg, UI.lg, UI.lg, UI.lg)
        self.layout_box.setSpacing(UI.sm)
        self.controls = QWidget()
        layout = QVBoxLayout(self.controls)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(UI.sm)
        self.layout_box.addWidget(self.controls, 1)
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

        self.actions = QToolButton()
        self.actions.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.actions.setText("Chat Actions")
        self.actions.setToolTip("Rename, export, or delete the selected conversation")
        self.actions.setPopupMode(QToolButton.ToolButtonPopupMode.InstantPopup)
        self.actions.setMenu(QMenu(self.actions))
        self.rename = QAction("Rename Conversation…", self)
        self.export = QAction("Export Conversation…", self)
        self.delete = QAction("Delete Conversation…", self)
        self.actions.menu().addActions([self.rename, self.export, self.delete])
        layout.addWidget(self.actions)
        self.memory = QPushButton("Memory")
        self.memory.setToolTip("Manage personal memories")
        layout.addWidget(self.memory)

        self.rail_spacer = QWidget()
        self.layout_box.addWidget(self.rail_spacer, 1)
        self.settings = QPushButton(QIcon(str(Path(__file__).parent / "assets" / "settings.png")), "Settings")
        self.settings.setObjectName("settingsButton")
        self.settings.setIconSize(QSize(20, 20))
        self.settings.setAccessibleName("Settings")
        self.layout_box.addWidget(self.settings)
        self.set_collapsed(False)

    def set_collapsed(self, collapsed):
        self.controls.setVisible(not collapsed)
        self.rail_spacer.setVisible(collapsed)
        self.settings.setText("" if collapsed else "Settings")
        margin = UI.sm if collapsed else UI.lg
        self.layout_box.setContentsMargins(margin, UI.lg, margin, UI.lg)
        if collapsed:
            self.setFixedWidth(self.settings.sizeHint().width() + 2 * margin)
        else:
            self.setMinimumWidth(0)
            self.setMaximumWidth(16777215)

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
