from PySide6.QtCore import Qt
from PySide6.QtWidgets import QDialog, QScrollArea


class ScreenDialog(QDialog):
    def showEvent(self, event):
        parent = self.parentWidget()
        screen = parent.screen() if parent else self.screen()
        available = screen.availableGeometry().adjusted(16, 16, -16, -16)
        self.resize(self.size().boundedTo(available.size()))
        super().showEvent(event)
        frame = self.frameGeometry()
        if not available.contains(frame):
            frame.moveCenter(available.center())
            self.move(frame.topLeft())


def scroll_page(widget):
    scroll = QScrollArea()
    scroll.setObjectName("dialogScroll")
    scroll.setWidgetResizable(True)
    scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
    scroll.setWidget(widget)
    return scroll
