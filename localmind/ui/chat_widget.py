import re
from html import escape

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QFontDatabase, QPainter, QPalette, QTextCharFormat, QTextCursor, QTextDocument, QTextFormat
from PySide6.QtWidgets import (
    QApplication, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QScrollArea,
    QSizePolicy, QVBoxLayout, QWidget,
)

from .theme import UI

SELECTABLE = Qt.TextInteractionFlag.TextSelectableByMouse | Qt.TextInteractionFlag.TextSelectableByKeyboard
EXAMPLES = (
    ("Plan my week", "Help me plan my week. Start by asking about my priorities and deadlines."),
    ("Draft a follow-up", "Help me draft a concise follow-up email. Ask me what the recipient needs to know."),
    ("Learn something new", "Explain a topic from first principles with a concrete example. Ask me for the topic."),
)


class LocalMarkdownDocument(QTextDocument):
    def loadResource(self, resource_type, url):
        return None


def safe_markdown(text):
    """Render Markdown formatting with inert links and textual image placeholders."""
    document = LocalMarkdownDocument()
    document.setMarkdown(text, QTextDocument.MarkdownFeature.MarkdownDialectGitHub |
                         QTextDocument.MarkdownFeature.MarkdownNoHTML)
    edits = []
    code = []
    block = document.begin()
    while block.isValid():
        if block.blockFormat().hasProperty(QTextFormat.Property.BlockCodeFence):
            code.append((block.position(), block.length() - 1))
        fragments = block.begin()
        while not fragments.atEnd():
            fragment = fragments.fragment()
            style = fragment.charFormat()
            if style.isImageFormat() or style.isAnchor():
                edits.append((fragment.position(), fragment.length(), style))
            fragments += 1
        block = block.next()
    cursor = QTextCursor(document)
    monospace = QTextCharFormat()
    monospace.setFontFamilies([QFontDatabase.systemFont(QFontDatabase.SystemFont.FixedFont).family()])
    for start, length in code:
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        cursor.mergeCharFormat(monospace)
    for start, length, style in reversed(edits):
        cursor.setPosition(start)
        cursor.setPosition(start + length, QTextCursor.MoveMode.KeepAnchor)
        if style.isImageFormat():
            image = style.toImageFormat()
            alt = image.stringProperty(QTextCharFormat.Property.ImageAltText)
            cursor.insertText(alt or "Image", QTextCharFormat())
        else:
            style.setAnchor(False)
            style.setAnchorHref("")
            style.setAnchorNames([])
            cursor.setCharFormat(style)
    return re.sub(r"<body\b[^>]*>", "<body>", document.toHtml(), count=1)


class GrowingEditor(QPlainTextEdit):
    def __init__(self, minimum, maximum):
        super().__init__()
        self.minimum_editor_height = minimum
        self.maximum_editor_height = maximum
        self.setFixedHeight(minimum)
        self.resize_timer = QTimer(self)
        self.resize_timer.setSingleShot(True)
        self.resize_timer.timeout.connect(self.adjust_editor_height)
        self.document().documentLayout().documentSizeChanged.connect(self.schedule_height)

    def schedule_height(self):
        if not self.resize_timer.isActive():
            self.resize_timer.start(0)

    def adjust_editor_height(self):
        lines = max(self.blockCount(), int(self.document().documentLayout().documentSize().height()))
        height = lines * self.fontMetrics().lineSpacing() + 2 * (int(self.document().documentMargin()) + UI.sm)
        height = max(self.minimum_editor_height, min(height, self.maximum_editor_height))
        if height != self.height():
            self.setFixedHeight(height)


class Composer(GrowingEditor):
    def __init__(self, send):
        super().__init__(UI.composer_min, UI.composer_max)
        self.send = send

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter) and event.modifiers() in (
            Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.ControlModifier,
            Qt.KeyboardModifier.KeypadModifier,
        ):
            if self.send.isEnabled() and not event.isAutoRepeat():
                self.send.click()
            event.accept()
            return
        super().keyPressEvent(event)


class ConversationTitle(QLabel):
    def setText(self, text):
        super().setText(text)
        self.setToolTip(f"<qt>{escape(text)}</qt>" if text else "")

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setPen(self.palette().color(QPalette.ColorRole.WindowText))
        area = self.contentsRect()
        title = self.fontMetrics().elidedText(self.text(), Qt.TextElideMode.ElideRight, area.width())
        painter.drawText(area, Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, title)


class ChatWidget(QWidget):
    def __init__(self):
        super().__init__()
        self.setObjectName("chatWorkspace")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.heading = QWidget(self)
        self.heading.setObjectName("conversationHeader")
        navigation = QHBoxLayout(self.heading)
        navigation.setContentsMargins(UI.xl, UI.md, UI.xl, UI.md)
        self.title = ConversationTitle()
        self.title.setTextFormat(Qt.TextFormat.PlainText)
        self.title.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.title.setObjectName("chatTitle")
        navigation.addWidget(self.title, 1)
        self.older = QPushButton("Older messages")
        self.latest = QPushButton("Latest messages")
        for button in (self.older, self.latest):
            button.setProperty("quiet", True)
            navigation.addWidget(button)
        self.scroll = QScrollArea()
        self.scroll.setObjectName("chatScroll")
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        layout.addWidget(self.scroll, 1)
        self.scroll_timer = QTimer(self)
        self.scroll_timer.setSingleShot(True)
        self.scroll_timer.timeout.connect(self.scroll_to_end)
        self.status = QLabel()
        self.status.setObjectName("chatStatus")
        self.status.setTextFormat(Qt.TextFormat.PlainText)
        self.status.setWordWrap(True)
        self.send = QPushButton("Send")
        self.send.setProperty("primary", True)
        self.send.setToolTip("Enter to send · Shift+Enter for a new line")
        self.stop = QPushButton("Stop")
        self.regenerate = QPushButton("Regenerate")
        self.regenerate.setToolTip("Retry the latest prompt")
        self.regenerate.setProperty("quiet", True)
        self.composer = Composer(self.send)
        self.composer.setAccessibleName("Message")
        self.composer.setObjectName("messageInput")
        self.composer.setPlaceholderText("Message LocalMind…")

        footer = QWidget()
        footer.setObjectName("chatFooter")
        footer_layout = QHBoxLayout(footer)
        footer_layout.setContentsMargins(UI.lg, UI.xs, UI.lg, UI.lg)
        controls = self.centered_content(footer_layout)
        controls.setSpacing(UI.xs)
        controls.addWidget(self.status)
        surface = QWidget()
        surface.setObjectName("composerSurface")
        composer_layout = QVBoxLayout(surface)
        composer_layout.setContentsMargins(UI.sm, UI.sm, UI.sm, UI.sm)
        composer_layout.setSpacing(UI.xs)
        composer_layout.addWidget(self.composer)
        actions = QHBoxLayout()
        actions.addWidget(self.regenerate)
        actions.addStretch()
        actions.addWidget(self.stop)
        actions.addWidget(self.send)
        composer_layout.addLayout(actions)
        controls.addWidget(surface)
        layout.addWidget(footer)
        self.pending = None
        self.empty = None

    @staticmethod
    def centered_content(layout):
        canvas = QWidget()
        canvas.setMaximumWidth(UI.message_width)
        body = QVBoxLayout(canvas)
        body.setContentsMargins(0, 0, 0, 0)
        layout.addStretch(1)
        layout.addWidget(canvas, 100)
        layout.addStretch(1)
        return body

    def render(self, messages, has_chat, *, latest=True):
        self.scroll_timer.stop()
        page = QWidget()
        shell = QHBoxLayout(page)
        shell.setContentsMargins(UI.lg, UI.lg, UI.lg, UI.lg)
        self.feed = self.centered_content(shell)
        self.feed.setSpacing(UI.lg)
        self.feed.addStretch()
        self.scroll.setWidget(page)
        self.pending = None
        self.empty = None
        if not messages:
            self.empty = QWidget()
            welcome = QVBoxLayout(self.empty)
            welcome.setAlignment(Qt.AlignmentFlag.AlignCenter)
            welcome.setSpacing(UI.sm)
            title = QLabel("Start the conversation" if has_chat else "What would you like to work on?")
            title.setObjectName("empty")
            title.setWordWrap(True)
            title.setAlignment(Qt.AlignmentFlag.AlignCenter)
            welcome.addWidget(title)
            intro = QLabel("Write a message below or start with an example.")
            intro.setObjectName("emptyIntro")
            intro.setAlignment(Qt.AlignmentFlag.AlignCenter)
            intro.setWordWrap(True)
            welcome.addWidget(intro)
            for label, prompt in EXAMPLES:
                button = QPushButton(label)
                button.clicked.connect(lambda checked=False, text=prompt: self.use_prompt(text))
                welcome.addWidget(button)
            self.feed.insertWidget(0, self.empty, 1)
        for message in messages:
            self.add_message(message["role"], message["content"])
        if latest:
            self.scroll_timer.start(0)

    def use_prompt(self, text):
        cursor = self.composer.textCursor()
        cursor.movePosition(QTextCursor.MoveOperation.End)
        cursor.insertText(("\n\n" if not self.composer.document().isEmpty() else "") + text)
        self.composer.setTextCursor(cursor)
        self.composer.setFocus()

    def add_message(self, role, text, pending=False):
        if self.empty is not None:
            self.empty.hide()
            self.empty.deleteLater()
            self.empty = None
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        card = QWidget()
        card.setProperty("role", role)
        layout = QVBoxLayout(card)
        layout.setContentsMargins(UI.lg, UI.sm, UI.lg, UI.md)
        layout.setSpacing(UI.xs)
        header = QHBoxLayout()
        name = QLabel("You" if role == "user" else "LocalMind")
        name.setProperty("messageAuthor", True)
        header.addWidget(name)
        header.addStretch()
        if pending:
            indicator = QLabel("Streaming")
            indicator.setObjectName("streamingIndicator")
            header.addWidget(indicator)
        elif role == "assistant":
            copy = QPushButton("Copy")
            copy.setProperty("quiet", True)
            copy.setAccessibleName("Copy response")
            copy.setToolTip("Copy this response as text")
            copy.clicked.connect(lambda: self.copy_response(copy, text))
            header.addWidget(copy)
        layout.addLayout(header)
        if pending:
            body = GrowingEditor(UI.composer_min, UI.stream_max)
            body.setObjectName("streamingText")
            body.setReadOnly(True)
            body.setUndoRedoEnabled(False)
            body.setTextInteractionFlags(SELECTABLE)
            self.pending = body
        else:
            body = QLabel()
            if role == "user":
                body.setObjectName("userMessage")
            body.setTextFormat(Qt.TextFormat.RichText if role == "assistant" else Qt.TextFormat.PlainText)
            body.setText(safe_markdown(text) if role == "assistant" else text)
            body.setWordWrap(True)
            body.setOpenExternalLinks(False)
            body.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
            body.setTextInteractionFlags(SELECTABLE)
        layout.addWidget(body)
        if role == "user":
            row.addStretch(1)
            row.addWidget(card, 4)
        else:
            row.addWidget(card, 9)
            row.addStretch(1)
        self.feed.insertLayout(self.feed.count() - 1, row)
        if pending:
            self.scroll_timer.start(0)

    @staticmethod
    def copy_response(button, text):
        QApplication.clipboard().setText(text)
        button.setText("Copied")
        QTimer.singleShot(1500, button, lambda: button.setText("Copy"))

    def scroll_to_end(self):
        bar = self.scroll.verticalScrollBar()
        bar.setValue(bar.maximum())

    def append_text(self, text):
        if self.pending is not None:
            bar = self.scroll.verticalScrollBar()
            follow = bar.maximum() - bar.value() <= UI.lg
            self.pending.moveCursor(QTextCursor.MoveOperation.End)
            self.pending.insertPlainText(text)
            self.pending.ensureCursorVisible()
            if follow:
                self.scroll_timer.start(0)
