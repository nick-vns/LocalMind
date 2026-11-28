from dataclasses import dataclass
from typing import NamedTuple

from PySide6.QtGui import QColor, QFontDatabase, QPalette
from PySide6.QtWidgets import QApplication


@dataclass(frozen=True)
class Metrics:
    xs: int = 4
    sm: int = 8
    md: int = 12
    lg: int = 16
    xl: int = 24
    radius: int = 8
    card_radius: int = 14
    border: int = 1
    control_height: int = 20
    composer_min: int = 54
    composer_max: int = 160
    stream_max: int = 280
    message_width: int = 800
    title_px: int = 20
    brand_px: int = 18
    body_px: int = 14


class Colors(NamedTuple):
    window: str
    sidebar: str
    panel: str
    border: str
    ink: str
    subdued: str
    accent: str
    accent_ink: str
    hover: str
    tint: str
    selected: str
    warning: str


UI = Metrics()
THEMES = {
    "dark": Colors("#181a1d", "#1e2124", "#24272b", "#3b4046", "#eef0f1", "#aeb7bf",
                   "#85d5bb", "#102b22", "#2d3438", "#253a34", "#2b453c", "#ffcd8a"),
    "light": Colors("#faf9f7", "#f0f0ed", "#ffffff", "#d0d7d2", "#1a2623", "#4f625b",
                    "#17654e", "#ffffff", "#e7efeb", "#e5f0ea", "#d9eae2", "#855016"),
}


def apply_theme(theme):
    window, sidebar, panel, border, ink, subdued, accent, accent_ink, hover, tint, selected, warning = THEMES[theme]
    focus = accent
    app = QApplication.instance()
    palette = QPalette()
    for role, color in {
        "Window": window, "Base": panel, "AlternateBase": sidebar, "WindowText": ink,
        "Text": ink, "Button": panel, "ButtonText": ink, "Highlight": accent,
        "HighlightedText": accent_ink, "PlaceholderText": subdued, "Link": focus,
    }.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(subdued))
    app.setPalette(palette)
    app.setFont(QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont))
    app.setStyleSheet(f"""
        QWidget#appHeader {{ background: {panel}; border-bottom: {UI.border}px solid {border}; }}
        QWidget#modelToolbar, QWidget#conversationHeader {{
            background: {window}; border-bottom: {UI.border}px solid {border};
        }}
        QWidget#sidebar {{ background: {sidebar}; }}
        QSplitter#workspaceSplitter::handle {{ background: {border}; width: 2px; }}
        QLabel#brand {{ font-size: {UI.brand_px}px; font-weight: 700; color: {ink}; }}
        QLabel#chatTitle, QLabel#dialogHeading {{ font-size: {UI.title_px}px; font-weight: 650; color: {ink}; }}
        QLabel#sectionHeading {{ font-weight: 650; color: {subdued}; padding-top: 6px; }}
        QLabel#sidebarEmpty, QLabel#chatStatus {{ color: {subdued}; }}
        QLabel#chatStatus {{ min-height: 16px; }}
        QLabel#empty {{ color: {subdued}; font-size: {UI.title_px}px; font-weight: 600; }}
        QLabel#connectionStatus {{
            color: {subdued}; background: {sidebar}; border-radius: 13px;
            padding: 5px 10px; font-weight: 600;
        }}
        QLabel#connectionStatus[state="connected"] {{ color: {focus}; background: {tint}; }}
        QLabel#connectionStatus[state="unavailable"] {{ color: {warning}; }}
        QLabel#modelNotice {{ color: {subdued}; padding: 5px 22px; background: {sidebar}; }}
        QLabel#privacyStatus {{ color: {subdued}; }}
        QLabel#lockNotice {{ color: {warning}; }}
        QLabel#emptyIntro {{ color: {subdued}; }}
        QWidget#settingsPage {{ background: {window}; }}
        QTabWidget::pane {{ border: {UI.border}px solid {border}; border-radius: {UI.radius}px; }}
        QTabBar::tab {{ padding: {UI.sm}px {UI.md}px; color: {subdued}; }}
        QTabBar::tab:selected {{ background: {tint}; color: {ink}; }}
        QTabBar::tab:hover:!selected {{ background: {hover}; }}
        QLabel#streamingIndicator {{ color: {focus}; font-weight: 650; }}
        QLabel[messageAuthor="true"] {{ font-weight: 700; }}
        QWidget[role="user"] {{ background: {tint}; border-radius: {UI.card_radius}px; }}
        QWidget[role="assistant"] {{
            background: {panel}; border: {UI.border}px solid {border}; border-radius: {UI.card_radius}px;
        }}
        QWidget#composerSurface {{ background: {panel}; border: {UI.border}px solid {border}; border-radius: {UI.card_radius}px; }}
        QScrollArea#chatScroll {{ border: 0; }}
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget, QPlainTextEdit {{
            border: {UI.border}px solid {border}; border-radius: {UI.radius}px; background: {panel}; padding: {UI.xs}px {UI.sm}px; min-height: {UI.control_height}px;
        }}
        QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QListWidget:focus {{
            border-color: {focus};
        }}
        QPlainTextEdit#messageInput, QPlainTextEdit#streamingText {{
            border-color: transparent; padding: 4px; font-size: {UI.body_px}px;
        }}
        QPlainTextEdit#messageInput:focus {{ border-color: {focus}; }}
        QListWidget::item {{ padding: 9px 8px; border-radius: 5px; }}
        QListWidget#conversationList {{ background: {sidebar}; padding: 2px; }}
        QListWidget#conversationList::item:hover {{ background: {hover}; }}
        QListWidget#conversationList::item:selected {{ color: {ink}; background: {selected}; }}
        QScrollArea#chatScroll QScrollBar:vertical, QListWidget#conversationList QScrollBar:vertical {{
            background: transparent; width: 9px; margin: 2px 1px;
        }}
        QScrollArea#chatScroll QScrollBar::handle:vertical,
        QListWidget#conversationList QScrollBar::handle:vertical {{
            background: {border}; border-radius: 3px; min-height: 28px;
        }}
        QScrollArea#chatScroll QScrollBar::add-line:vertical, QScrollArea#chatScroll QScrollBar::sub-line:vertical,
        QListWidget#conversationList QScrollBar::add-line:vertical,
        QListWidget#conversationList QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollArea#chatScroll QScrollBar::add-page:vertical, QScrollArea#chatScroll QScrollBar::sub-page:vertical,
        QListWidget#conversationList QScrollBar::add-page:vertical,
        QListWidget#conversationList QScrollBar::sub-page:vertical {{ background: transparent; }}
        QPushButton {{
            padding: {UI.xs}px {UI.sm}px; min-height: {UI.control_height}px; border: {UI.border}px solid {border}; border-radius: {UI.radius}px; background: {panel};
        }}
        QPushButton:hover:enabled {{ background: {hover}; }}
        QPushButton:focus {{ border-color: {focus}; }}
        QPushButton:disabled {{ color: {subdued}; background: {sidebar}; }}
        QPushButton[quiet="true"] {{ border-color: transparent; background: transparent; }}
        QPushButton[quiet="true"]:focus {{ border-color: {focus}; }}
        QPushButton[quiet="true"]:hover:enabled {{ background: {hover}; }}
        QPushButton[destructive="true"]:enabled {{ color: {warning}; }}
        QPushButton[primary="true"]:enabled {{
            background: {accent}; border-color: {accent}; color: {accent_ink}; font-weight: 700;
        }}
        QPushButton[primary="true"]:focus {{ border-color: {ink}; }}
        QPushButton[primary="true"]:hover:enabled {{ border-color: {ink}; }}
    """)
