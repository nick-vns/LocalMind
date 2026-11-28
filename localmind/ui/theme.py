from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication


def apply_theme(theme):
    dark = theme == "dark"
    window, sidebar, panel, border, ink, subdued, accent, hover = (
        ("#171a20", "#1e232c", "#222833", "#343d4c", "#f0f3fa", "#aeb9cb", "#365fd0", "#30415a")
        if dark else
        ("#f7f8fc", "#ecf0f8", "#ffffff", "#cbd4e3", "#202a3d", "#4a586d", "#3155bd", "#dce6fb")
    )
    app = QApplication.instance()
    palette = QPalette()
    for role, color in {
        "Window": window, "Base": panel, "AlternateBase": sidebar, "WindowText": ink,
        "Text": ink, "Button": panel, "ButtonText": ink, "Highlight": accent,
        "HighlightedText": "#ffffff", "PlaceholderText": subdued,
    }.items():
        palette.setColor(getattr(QPalette.ColorRole, role), QColor(color))
    palette.setColor(QPalette.ColorGroup.Disabled, QPalette.ColorRole.ButtonText, QColor(subdued))
    app.setPalette(palette)
    app.setStyleSheet(f"""
        QWidget#sidebar {{ background: {sidebar}; border-right: 1px solid {border}; }}
        QLabel#brand {{ font-size: 24px; font-weight: 700; margin: 4px 2px 12px; }}
        QLabel#chatTitle {{ font-size: 19px; font-weight: 600; margin: 4px 0; }}
        QLabel#empty {{ color: {subdued}; font-size: 18px; font-weight: 500; }}
        QLabel#sidebarEmpty, QLabel#connectionStatus {{ color: {subdued}; }}
        QLineEdit, QComboBox {{ border: 1px solid {border}; border-radius: 6px;
                               background: {panel}; padding: 5px 8px; }}
        QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {accent}; }}
        QLabel[messageAuthor="true"] {{ font-weight: 600; }}
        QWidget[role="user"] {{ background: {sidebar}; border-radius: 10px; }}
        QWidget[role="assistant"] {{ background: {panel}; border-radius: 10px; }}
        QScrollArea {{ border: 0; }}
        QListWidget, QPlainTextEdit {{ border: 1px solid {border}; border-radius: 8px; padding: 5px; }}
        QListWidget::item {{ padding: 8px 6px; border-radius: 4px; }}
        QPushButton {{ padding: 6px 10px; border: 1px solid {border}; border-radius: 6px; background: {panel}; }}
        QPushButton:hover:enabled {{ background: {hover}; }}
        QPushButton[primary="true"]:enabled {{ background: {accent}; color: white; font-weight: 600; }}
    """)
