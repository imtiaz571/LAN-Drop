"""Transfer progress and incoming file consent controls."""

from html import escape

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QProgressBar, QVBoxLayout

from ..config import ACCENT, BASE, CARD, GREEN, LINE, MUTED, TEXT
from ..transfer import Offer
from . import button, label, shorten
from .art import icon


def file_size(size: int) -> str:
    """Format a byte count in decimal units matching the speed display."""
    if size < 1000:
        return f"{size} B"
    value = float(size)
    for unit in ("KB", "MB", "GB", "TB", "PB", "EB"):
        value /= 1000
        if value < 1000:
            return f"{value:.2f} {unit}"
    return f"{size} B"


class TransferCard(QFrame):
    """Show the latest transfer with a compact progress track."""

    def __init__(self) -> None:
        """Create an empty state without a misleading zero progress bar."""
        super().__init__()
        self.setObjectName("transfer")
        self.setStyleSheet(f"#transfer {{ background:{BASE}; border:1px solid {LINE}; border-radius:18px; }}")
        grid = QGridLayout(self)
        grid.setContentsMargins(18, 17, 20, 17)
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(4)
        grid.setColumnStretch(1, 1)
        self.symbol = label("")
        self.symbol.setFixedSize(46, 46)
        self.symbol.setStyleSheet(f"background:{CARD}; border-radius:13px;")
        self.symbol.setAlignment(Qt.AlignCenter)
        self.symbol.setPixmap(icon("history", 22, ACCENT).pixmap(22, 22))
        grid.addWidget(self.symbol, 0, 0, 2, 1)
        self.title = label("No transfers yet", 15, weight=600)
        self.size = label("", 13, MUTED)
        self.status = label("Your latest transfer will appear here.", 13, MUTED)
        self.rate = label("", 13, MUTED)
        grid.addWidget(self.title, 0, 1)
        grid.addWidget(self.size, 0, 2, Qt.AlignRight)
        grid.addWidget(self.status, 1, 1)
        grid.addWidget(self.rate, 1, 2, Qt.AlignRight)
        self.bar = QProgressBar()
        self.bar.setFixedHeight(6)
        self.bar.setTextVisible(False)
        self.bar.setStyleSheet(f"QProgressBar {{border:0; background:{LINE}; border-radius:3px;}}"
                               f"QProgressBar::chunk {{background:{ACCENT}; border-radius:3px;}}")
        grid.setRowMinimumHeight(2, 3)
        grid.addWidget(self.bar, 3, 0, 1, 3)
        self.bar.hide()

    def start(self, filename: str, size: int, status: str) -> None:
        """Reset the current transfer and reveal its metadata."""
        self.title.setText(self.title.fontMetrics().elidedText(filename, Qt.ElideMiddle, 285))
        self.title.setToolTip(f"<qt>{escape(filename)}</qt>")
        self.size.setText(file_size(size))
        self.status.setToolTip("")
        self.status.setText(shorten(status, 30))
        self.symbol.setPixmap(icon("file-text", 23, ACCENT).pixmap(23, 23))
        self.bar.show()
        self.progress(0, 0)

    def progress(self, fraction: float, speed: float) -> None:
        """Display average throughput in decimal megabytes per second."""
        percent = int(fraction * 100)
        self.rate.setText(f"{speed:.2f} MB/s    ·    {percent}%")
        self.bar.setValue(percent)

    def finish(self, success: bool) -> None:
        """Mark completion only after the receiver has acknowledged the file."""
        if not self.status.toolTip():
            self.status.setText("Complete" if success else "Transfer stopped")
        self.rate.setText("100%" if success else "")
        if success:
            self.symbol.setPixmap(icon("check", 23, GREEN).pixmap(23, 23))
        self.bar.hide()


class Incoming(QFrame):
    """Replace the drop zone until the recipient decides or the offer expires."""

    def __init__(self, offer: Offer) -> None:
        """Show the full claimed name, source address and filename as plain text."""
        super().__init__()
        self.offer = offer
        self.setObjectName("offer")
        self.setStyleSheet(f"#offer {{background:{BASE};border:1px solid {LINE};border-radius:22px;}}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(30, 16, 30, 16)
        layout.addStretch()
        symbol = label("")
        symbol.setPixmap(icon("file-text", 38, ACCENT).pixmap(38, 38))
        layout.addWidget(symbol, alignment=Qt.AlignCenter)
        layout.addWidget(label("Incoming file", 24, weight=700), alignment=Qt.AlignCenter)
        for text, size, color in [(f"{offer.sender}  ·  {offer.ip}", 14, MUTED),
                                  (offer.filename, 16, TEXT), (file_size(offer.size), 14, MUTED)]:
            field = label(text, size, color)
            field.setText(field.fontMetrics().elidedText(text, Qt.ElideMiddle, 475))
            field.setToolTip(f"<qt>{escape(text)}</qt>")
            field.setAlignment(Qt.AlignCenter)
            layout.addWidget(field)
        layout.addSpacing(14)
        actions = QHBoxLayout()
        self.reject = button("Reject")
        self.accept = button("Accept", True)
        actions.addStretch()
        for control in (self.reject, self.accept):
            control.setFixedWidth(130)
            actions.addWidget(control)
        actions.addStretch()
        layout.addLayout(actions)
        layout.addStretch()
        self.reject.clicked.connect(lambda: self.answer(False))
        self.accept.clicked.connect(lambda: self.answer(True))

    def answer(self, accepted: bool) -> None:
        """Publish one decision and prevent repeated submissions."""
        self.setEnabled(False)
        self.offer.answer(accepted)
