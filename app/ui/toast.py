"""Nonblocking bottom-right notifications."""

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QLabel, QWidget

from ..config import BASE, GREEN, TEXT


class Toast(QLabel):
    """Display a temporary message without taking focus."""

    def __init__(self, parent: QWidget) -> None:
        """Keep a single timer so a new event replaces the old one."""
        super().__init__(parent)
        self.setWordWrap(True)
        self.setMaximumWidth(380)
        self.setTextFormat(Qt.PlainText)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def notify(self, message: str, error: bool = False) -> None:
        """Show the most recent message above the transfer card."""
        self.setText(message)
        self.setStyleSheet(f"background:{BASE};color:{TEXT};border:1px solid "
                           f"{'#E47764' if error else GREEN};border-radius:13px;padding:14px;")
        self.adjustSize()
        self.reposition()
        self.raise_()
        self.show()
        self.timer.start(5500 if error else 3000)

    def reposition(self) -> None:
        """Follow the corner of the resizable window."""
        self.move(self.parentWidget().width()-self.width()-22,
                  self.parentWidget().height()-self.height()-22)
