from dataclasses import dataclass, replace
from typing import NamedTuple

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtGui import QColor, QFontDatabase, QPalette
from PySide6.QtWidgets import QAbstractButton, QApplication, QComboBox, QTabBar

from localmind.core.config import ACCENTS


@dataclass(frozen=True)
class Metrics:
    xs: int = 4
    sm: int = 8
    md: int = 12
    lg: int = 16
    xl: int = 24
    composer_min: int = 54
    composer_max: int = 160
    stream_max: int = 280
    message_width: int = 790


class Colors(NamedTuple):
    window: str
    sidebar: str
    panel: str
    border: str
    ink: str
    muted: str
    hover: str


@dataclass(frozen=True)
class Appearance:
    theme: str = "dark"
    accent: str = "Ocean Blue"
    button_style: str = "Rounded"
    density: str = "Comfortable"
    font_size: str = "Medium"


UI = Metrics()
THEMES = {
    "dark": Colors("#181c23", "#212834", "#222731", "#414a59", "#f0f3f9", "#b3bfce", "#333c4c"),
    "light": Colors("#faf9f6", "#eaeef3", "#ffffff", "#bfc8d4", "#1d293d", "#526176", "#dce5f0"),
}


def mix(first, second, ratio):
    return QColor.fromRgbF(*(a + (b - a) * ratio for a, b in zip(
        QColor(first).getRgbF()[:3], QColor(second).getRgbF()[:3],
    ))).name()


def luminance(value):
    channels = QColor(value).getRgbF()[:3]
    linear = [c / 12.92 if c <= .04045 else ((c + .055) / 1.055) ** 2.4 for c in channels]
    return sum(c * weight for c, weight in zip(linear, (.2126, .7152, .0722)))


def contrast(first, second):
    dark, light = sorted((luminance(first), luminance(second)))
    return (light + .05) / (dark + .05)


def readable_accent(accent, *surfaces):
    target = max(("#000000", "#ffffff"), key=lambda ink: min(contrast(ink, s) for s in surfaces))
    for step in range(21):
        candidate = mix(accent, target, step / 20)
        if all(contrast(candidate, surface) >= 4.5 for surface in surfaces):
            return candidate
    return target


class ThemeManager(QObject):
    def __init__(self, app):
        super().__init__(app)
        self.app = app
        self.appearance = None
        self.scheme = Qt.ColorScheme.Unknown
        self.app.installEventFilter(self)
        self.app.styleHints().colorSchemeChanged.connect(self.system_changed)

    def eventFilter(self, obj, event):
        if event.type() in (QEvent.Type.Polish, QEvent.Type.EnabledChange) and isinstance(
            obj, (QAbstractButton, QComboBox, QTabBar),
        ):
            obj.setCursor(Qt.CursorShape.PointingHandCursor if obj.isEnabled() else Qt.CursorShape.ArrowCursor)
        return False

    def system_changed(self, scheme):
        if self.appearance is not None and self.appearance.theme == "system":
            self.render(self.appearance, scheme)

    def apply(self, appearance):
        self.render(appearance, self.app.styleHints().colorScheme())

    def render(self, appearance, scheme):
        if (appearance, scheme) == (self.appearance, self.scheme):
            return
        self.appearance, self.scheme = appearance, scheme
        mode = appearance.theme
        if mode == "system":
            mode = "dark" if scheme == Qt.ColorScheme.Dark else "light"
        colors = THEMES[mode]
        accent = QColor(ACCENTS.get(appearance.accent, appearance.accent)).name()
        accent_ink = max(("#000000", "#ffffff"), key=lambda ink: contrast(ink, accent))
        self.app.setProperty("localmindTheme", mode)
        self.app.setProperty("localmindAccent", accent)
        self.app.setProperty("localmindButtonStyle", appearance.button_style)
        palette = QPalette()
        for role, color in {
            "Window": colors.window, "Base": colors.panel, "AlternateBase": colors.sidebar,
            "WindowText": colors.ink, "Text": colors.ink, "Button": colors.panel,
            "ButtonText": colors.ink, "Highlight": accent, "HighlightedText": accent_ink,
            "PlaceholderText": colors.muted, "Link": readable_accent(accent, colors.panel),
        }.items():
            palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
        for role in (QPalette.ColorRole.ButtonText, QPalette.ColorRole.Text):
            palette.setColor(QPalette.ColorGroup.Disabled, role, QColor(colors.muted))
        font = QFontDatabase.systemFont(QFontDatabase.SystemFont.GeneralFont)
        font.setPixelSize({"Small": 12, "Medium": 14, "Large": 16}[appearance.font_size])
        self.app.setPalette(palette)
        self.app.setFont(font)
        self.app.setStyleSheet(stylesheet(appearance, colors, accent, accent_ink))


def apply_theme(config):
    if isinstance(config, str):
        appearance = replace(Appearance(), theme=config)
    elif isinstance(config, Appearance):
        appearance = config
    else:
        appearance = Appearance(config.theme, config.accent, config.button_style, config.density, config.font_size)
    app = QApplication.instance()
    manager = getattr(app, "localmind_theme_manager", None)
    if manager is None:
        manager = app.localmind_theme_manager = ThemeManager(app)
    manager.apply(appearance)


def stylesheet(config, colors, accent, accent_ink):
    window, sidebar, panel, border, ink, muted, hover = colors
    selection = mix(sidebar, accent, .20)
    selection_ink = ink if contrast(ink, selection) >= 4.5 else readable_accent(ink, selection)
    bubble = mix(panel, accent, .12)
    bubble_ink = ink if contrast(ink, bubble) >= 4.5 else readable_accent(ink, bubble)
    focus = readable_accent(accent, window, sidebar, panel, selection, bubble)
    pressed = mix(panel, accent, .23)
    primary_hover = mix(accent, accent_ink, .08)
    primary_pressed = mix(accent, accent_ink, .16)
    def primary_ink(background):
        return max(("#000000", "#ffffff"), key=lambda foreground: contrast(foreground, background))
    compact = config.density == "Compact"
    py, height = (3, 17) if compact else (5, 22)
    radius = {"Rounded": 8, "Square": 2, "Pill": (height + 2 * py) // 2}[config.button_style]
    title = {"Small": 21, "Medium": 24, "Large": 27}[config.font_size]
    warning = "#ffc990" if window == THEMES["dark"].window else "#883c23"
    return f"""
        QWidget#appHeader, QWidget#conversationHeader, QWidget#modelToolbar {{ background: {window}; }}
        QWidget#appHeader {{ border-bottom: 1px solid {border}; }}
        QWidget#sidebar {{ background: {sidebar}; }}
        QSplitter#workspaceSplitter::handle {{ background: {border}; width: 2px; }}
        QLabel#brand {{ font-size: {title}px; font-weight: 750; color: {ink}; }}
        QLabel#chatTitle, QLabel#dialogHeading, QLabel#empty {{
            font-size: {title}px; font-weight: 700; color: {ink};
        }}
        QLabel#sectionHeading {{ color: {muted}; font-weight: 700; }}
        QLabel#sidebarEmpty, QLabel#chatStatus, QLabel#privacyStatus, QLabel#emptyIntro {{ color: {muted}; }}
        QLabel#chatStatus {{ min-height: 16px; }}
        QLabel#connectionStatus, QLabel#streamingIndicator {{
            color: {muted}; background: {sidebar}; border-radius: 10px;
            padding: 2px 8px; font-weight: 650;
        }}
        QLabel#connectionStatus[state="connected"], QLabel#streamingIndicator {{
            color: {selection_ink}; background: {selection}; border-left: 2px solid {focus};
        }}
        QLabel#connectionStatus[state="unavailable"], QLabel#lockNotice {{ color: {warning}; }}
        QLabel#modelNotice {{ color: {muted}; padding: 3px 20px; background: {window}; }}
        QTabWidget::pane {{ border: 1px solid {border}; border-radius: 8px; }}
        QTabBar::tab {{ margin: 0 2px; padding: {py + 3}px 10px; color: {muted}; }}
        QTabBar::tab:selected {{ background: {selection}; color: {selection_ink}; border-bottom: 2px solid {focus}; }}
        QTabBar::tab:hover:!selected {{ background: {hover}; }}
        QTabBar:focus {{ border-bottom: 1px solid {focus}; }}
        QLabel[messageAuthor="true"] {{ color: {focus}; font-weight: 700; }}
        QWidget[role="user"] {{ background: {bubble}; border: 1px solid {border}; border-radius: 16px; }}
        QLabel#userMessage {{ color: {bubble_ink}; }}
        QWidget[role="assistant"] {{ border-left: 2px solid {focus}; }}
        QWidget#composerSurface {{ background: {panel}; border: 1px solid {border}; border-radius: 12px; }}
        QScrollArea#chatScroll, QScrollArea#dialogScroll {{ border: 0; }}
        QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox, QListWidget, QPlainTextEdit {{
            border: 1px solid {border}; border-radius: 8px; background: {panel};
            padding: {py}px 9px; min-height: {height}px;
        }}
        QComboBox:enabled:hover, QLineEdit:enabled:hover {{ border-color: {focus}; }}
        QComboBox:on {{ background: {pressed}; }}
        QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QListWidget:focus, QCheckBox:focus {{
            border: 1px solid {focus};
        }}
        QPlainTextEdit#messageInput, QPlainTextEdit#streamingText {{ border-color: transparent; padding: 4px; }}
        QPlainTextEdit#messageInput:focus {{ border-color: {focus}; }}
        QComboBox:disabled {{ color: {muted}; background: {sidebar}; }}
        QListWidget::item {{ padding: {py + 2}px 8px; border-radius: 6px; }}
        QListWidget#conversationList {{ background: {sidebar}; border: 1px solid transparent; padding: 2px; }}
        QListWidget#conversationList:focus {{ border-color: {focus}; }}
        QListWidget#conversationList::item:hover {{ background: {hover}; }}
        QListWidget#conversationList::item:selected {{
            color: {selection_ink}; background: {selection}; border-left: 3px solid {focus};
        }}
        QScrollBar:vertical {{ background: transparent; width: 9px; margin: 2px 1px; }}
        QScrollBar::handle:vertical {{ background: {border}; border-radius: 3px; min-height: 28px; }}
        QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
        QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
        QPushButton, QToolButton {{
            padding: {py}px 10px; min-height: {height}px; border: 1px solid {border};
            border-radius: {radius}px; background: {panel};
        }}
        QPushButton[quiet="true"] {{ border-color: transparent; background: transparent; }}
        QPushButton:enabled:hover, QToolButton:enabled:hover {{ background: {hover}; border-color: {focus}; }}
        QPushButton:enabled:pressed, QToolButton:enabled:pressed, QToolButton:checked {{
            background: {pressed}; border-color: {focus};
        }}
        QPushButton:focus, QToolButton:focus {{ border: 1px solid {focus}; }}
        QPushButton[destructive="true"]:enabled {{ color: {warning}; }}
        QPushButton[primary="true"]:enabled {{
            background: {accent}; border-color: {accent}; color: {accent_ink}; font-weight: 700;
        }}
        QPushButton[primary="true"]:enabled:hover {{ background: {primary_hover}; color: {primary_ink(primary_hover)}; }}
        QPushButton[primary="true"]:enabled:pressed {{
            background: {primary_pressed}; color: {primary_ink(primary_pressed)};
        }}
        QPushButton[primary="true"]:focus {{ border: 1px solid {accent_ink}; }}
        QPushButton:disabled, QToolButton:disabled {{ color: {muted}; background: {sidebar}; border-color: {border}; }}
    """
