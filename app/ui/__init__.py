"""Shared Qt controls and typography."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QLabel, QPushButton

from ..config import ACCENT, BASE, HOVER, LINE, MUTED, TEXT


def label(text: str, size: int = 14, color: str = TEXT, weight: int = 400) -> QLabel:
    """Treat all peer and file names as plain text."""
    result = QLabel()
    result.setTextFormat(Qt.PlainText)
    result.setText(text)
    result.setStyleSheet(f"color:{color}; font-size:{size}px; font-weight:{weight};")
    return result


def button(text: str, primary: bool = False) -> QPushButton:
    """Build a keyboard-accessible action with a visible focus state."""
    control = QPushButton(text)
    control.setCursor(Qt.PointingHandCursor)
    control.setFixedHeight(44 if primary else 40)
    control.setStyleSheet(f"""
        QPushButton {{
            background: {ACCENT if primary else BASE};
            border: 1px solid {ACCENT if primary else LINE};
            color: {BASE if primary else TEXT}; padding: 0 18px;
            border-radius: {13}px; font-weight: 600;
        }}
        QPushButton:hover {{ background: {HOVER if primary else LINE}; }}
        QPushButton:focus {{ border-color: #0E3995; }}
        QPushButton:pressed {{ background: {ACCENT if primary else BASE}; }}
        QPushButton:disabled {{ color: {MUTED}; background: {LINE}; border-color: {LINE}; }}
    """)
    return control


def shorten(text: str, limit: int = 32) -> str:
    """Keep the extension visible when shortening long filenames."""
    if len(text) <= limit:
        return text
    tail = min(10, limit // 2)
    return text[:limit-tail-1] + "…" + text[-tail:]
