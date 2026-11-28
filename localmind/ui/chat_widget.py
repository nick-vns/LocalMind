from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QTextCursor
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)


class Composer(QPlainTextEdit):
    def __init__(self, send):
        super().__init__()
        self.send = send

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and event.modifiers() == Qt.KeyboardModifier.ControlModifier:
            if self.send.isEnabled():
                self.send.click()
            return
        super().keyPressEvent(event)


class ChatWidget(QWidget):
    def __init__(self):
        super().__init__()
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 12, 24, 18)
        self.title = QLabel()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setWordWrap(True)
        self.title.setObjectName("chatTitle")
        layout.addWidget(self.title)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        layout.addWidget(self.scroll, 1)
        self.status = QLabel()
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        self.send = QPushButton("Send")
        self.send.setProperty("primary", True)
        self.send.setToolTip("Send with ⌘ Return on macOS or Ctrl+Return on other platforms")
        self.stop = QPushButton("Stop")
        self.regenerate = QPushButton("Regenerate")
        self.composer = Composer(self.send)
        self.composer.setPlaceholderText("Write a message…")
        self.composer.setFixedHeight(92)
        layout.addWidget(self.composer)
        actions = QHBoxLayout()
        actions.addWidget(self.regenerate)
        actions.addStretch()
        actions.addWidget(self.stop)
        actions.addWidget(self.send)
        layout.addLayout(actions)
        self.pending = None

    def render(self, messages, has_chat):
        feed = QWidget()
        self.feed = QVBoxLayout(feed)
        self.feed.setContentsMargins(6, 12, 6, 12)
        self.feed.setSpacing(14)
        self.feed.addStretch()
        self.scroll.setWidget(feed)
        self.pending = None
        if not messages:
            empty = QLabel("Start the conversation" if has_chat else "Create a chat to get started")
            empty.setObjectName("empty")
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.feed.insertWidget(0, empty, 1)
        for message in messages:
            self.add_message(message["role"], message["content"])
        self.scroll_to_end()

    def add_message(self, role, text, pending=False):
        card = QWidget()
        card.setProperty("role", role)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(14, 9, 14, 12)
        header = QHBoxLayout()
        name = QLabel("You" if role == "user" else "Assistant")
        name.setProperty("messageAuthor", True)
        header.addWidget(name)
        header.addStretch()
        if role == "assistant" and not pending:
            copy = QPushButton("Copy")
            copy.clicked.connect(lambda: QApplication.clipboard().setText(text))
            header.addWidget(copy)
        layout.addLayout(header)
        if pending:
            body = QPlainTextEdit()
            body.setReadOnly(True)
            body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse |
                                         Qt.TextInteractionFlag.TextSelectableByKeyboard)
            body.setMinimumHeight(130)
            self.pending = body
        else:
            body = QLabel(text)
            body.setTextFormat(Qt.TextFormat.PlainText)
            body.setWordWrap(True)
            body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse |
                                         Qt.TextInteractionFlag.TextSelectableByKeyboard)
        layout.addWidget(body)
        self.feed.insertWidget(self.feed.count() - 1, card)
        self.scroll_to_end()

    def scroll_to_end(self):
        bar = self.scroll.verticalScrollBar()
        QTimer.singleShot(0, self, lambda: bar.setValue(bar.maximum()))

    def append_text(self, text):
        if self.pending is not None:
            self.pending.moveCursor(QTextCursor.MoveOperation.End)
            self.pending.insertPlainText(text)
            self.pending.ensureCursorVisible()
