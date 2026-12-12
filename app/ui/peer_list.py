"""Nearby devices with focusable selection and painted gradient avatars."""

from collections import Counter
from collections.abc import Callable
from dataclasses import replace
from html import escape

from PySide6.QtCore import QRectF, QSize, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPaintEvent, QPainter, QPen
from PySide6.QtWidgets import (QHBoxLayout, QListWidget, QListWidgetItem,
                               QPushButton, QVBoxLayout, QWidget)

from ..config import ACCENT, BASE, BG, GREEN, LINE, MUTED, TEXT
from ..peer import Peer
from . import label, shorten
from .art import icon


class PeerButton(QPushButton):
    """A native button with a custom high-DPI avatar, IP and presence dot."""

    def __init__(self, peer: Peer) -> None:
        """Keep the full name accessible even when the displayed label is elided."""
        super().__init__()
        self.peer = peer
        self.setFixedHeight(72)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setToolTip(f"<qt>{escape(peer.name)} · {peer.ip}</qt>")
        self.setAccessibleName(f"{peer.name} · {peer.ip}")
        self.setStyleSheet(f"""
            QPushButton {{border: 1px solid transparent; border-radius: 15px;}}
            QPushButton:hover {{background: {BG};}}
            QPushButton:focus {{border-color: {LINE};}}
            QPushButton:checked {{background: #EDF4FF; border-color: {ACCENT};}}
        """)

    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint crisp initials and text over the button's native states."""
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        colors = [("#D3C6FF", "#BDACFC"), ("#ADF2DB", "#7DDEBF"),
                  ("#FFCEBD", "#FFA89A"), ("#B8D9FF", "#99BCFA")]
        a, b = colors[ord(self.peer.name[0]) % len(colors)]
        gradient = QLinearGradient(13, 15, 56, 56)
        gradient.setColorAt(0, QColor(a))
        gradient.setColorAt(1, QColor(b))
        p.setPen(Qt.NoPen)
        p.setBrush(gradient)
        p.drawEllipse(QRectF(13, 15, 42, 42))
        font = self.font()
        font.setPixelSize(17)
        font.setBold(True)
        p.setFont(font)
        p.setPen(QColor(TEXT))
        p.drawText(QRectF(13, 15, 42, 42), Qt.AlignCenter, self.peer.name[0].upper())
        p.setBrush(QColor(GREEN))
        p.setPen(QPen(QColor(BASE), 2))
        p.drawEllipse(QRectF(44, 45, 12, 12))
        font.setPixelSize(15)
        p.setFont(font)
        p.setPen(QColor(TEXT))
        p.drawText(68, 32, p.fontMetrics().elidedText(self.peer.name, Qt.ElideMiddle, self.width()-104))
        font.setPixelSize(12)
        font.setBold(False)
        p.setFont(font)
        p.setPen(QColor(MUTED))
        p.drawText(68, 51, self.peer.ip)
        if self.isChecked():
            icon("check", 17, ACCENT).paint(p, self.width()-30, 27, 17, 17)
        p.end()


class PeerList(QWidget):
    """Keep the local identity anchored below the scrollable device list."""

    def __init__(self, name: str, select: Callable[[], None]) -> None:
        """Build the brand, discovery state and local device footer."""
        super().__init__()
        self.select = select
        self.cards: dict[str, PeerButton] = {}
        self.setFixedWidth(268)
        self.setObjectName("sidebar")
        self.setAttribute(Qt.WA_StyledBackground)
        self.setStyleSheet(f"#sidebar {{background: #F9FAFD; border-right: 1px solid {LINE};}}")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 30, 18, 26)
        layout.setSpacing(0)
        brand = QHBoxLayout()
        brand.setContentsMargins(8, 0, 0, 0)
        mark = label("")
        mark.setFixedSize(38, 38)
        mark.setAlignment(Qt.AlignCenter)
        mark.setStyleSheet("border-radius:12px;background:qlineargradient("
                           "x1:0,y1:0,x2:1,y2:1,stop:0 #599AFF,stop:1 #184FE9);")
        mark.setPixmap(icon("send", 22, BASE).pixmap(22, 22))
        brand.addWidget(mark)
        brand.addSpacing(11)
        brand.addWidget(label("LAN Drop", 23, weight=700))
        brand.addStretch()
        layout.addLayout(brand)
        layout.addSpacing(47)
        heading = QHBoxLayout()
        heading.setContentsMargins(8, 0, 8, 0)
        heading.addWidget(label("Online nearby", 15, weight=600))
        heading.addStretch()
        self.count = label("")
        self.count.setAlignment(Qt.AlignCenter)
        self.count.setFixedSize(28, 22)
        self.count.setStyleSheet(f"background:#E7EEFE; color:{ACCENT}; border-radius:11px; font-size:12px;")
        heading.addWidget(self.count)
        layout.addLayout(heading)
        layout.addSpacing(14)
        self.toggle = QPushButton("Select all")
        self.toggle.setCursor(Qt.PointingHandCursor)
        self.toggle.setStyleSheet(f"color:{ACCENT}; border:0; padding:6px; font-weight:600;")
        self.toggle.clicked.connect(self.toggle_all)
        layout.addWidget(self.toggle, alignment=Qt.AlignLeft)
        self.listing = QListWidget()
        self.listing.setSelectionMode(QListWidget.NoSelection)
        self.listing.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.listing.setFocusPolicy(Qt.NoFocus)
        self.listing.setStyleSheet("QListWidget {border:0; background:transparent;}"
                                   "QListWidget::item:hover {background:transparent;}")
        layout.addWidget(self.listing, 1)
        self.empty = QWidget()
        empty = QVBoxLayout(self.empty)
        empty.setContentsMargins(0, 32, 0, 0)
        signal = label("")
        signal.setPixmap(icon("radio", 32, ACCENT).pixmap(32, 32))
        empty.addWidget(signal, alignment=Qt.AlignCenter)
        empty.addSpacing(8)
        empty.addWidget(label("Looking for devices", 15, weight=600), alignment=Qt.AlignCenter)
        hint = label("Connect PCs to the same\nLAN or Wi-Fi hotspot.\nOpen LAN Drop on each.", 13, MUTED)
        hint.setAlignment(Qt.AlignCenter)
        empty.addWidget(hint)
        empty.addStretch()
        layout.addWidget(self.empty, 1)
        footer = QHBoxLayout()
        footer.setContentsMargins(8, 20, 0, 0)
        pc = label("")
        pc.setPixmap(icon("laptop", 22, ACCENT).pixmap(22, 22))
        pc.setFixedSize(42, 42)
        pc.setAlignment(Qt.AlignCenter)
        pc.setStyleSheet(f"background:{BASE};border:1px solid {LINE}; border-radius:13px;")
        footer.addWidget(pc)
        footer.addSpacing(12)
        identity = QVBoxLayout()
        identity.addWidget(label(shorten(name, 16), 15, weight=600))
        identity.addWidget(label("This device", 13, MUTED))
        footer.addLayout(identity)
        footer.addStretch()
        divider = label("")
        divider.setFixedHeight(1)
        divider.setStyleSheet(f"background:{LINE}")
        layout.addWidget(divider)
        layout.addLayout(footer)
        self.render([])

    def render(self, peers: list[Peer]) -> None:
        """Refresh rows on membership changes and preserve selection across route changes."""
        selected = {p.instance or p.ip for p in self.selected()}
        self.toggle.setVisible(bool(peers))
        self.listing.clear()
        self.cards.clear()
        self.listing.setVisible(bool(peers))
        self.empty.setVisible(not peers)
        self.count.setText(str(len(peers)))
        names = Counter(p.name.casefold() for p in peers)
        used = set(names)
        for peer in sorted(peers, key=lambda p: (p.name.casefold(), p.ip)):
            if names[peer.name.casefold()] > 1:
                name = f"{peer.name} #{peer.ip.rsplit('.', 1)[-1]}"
                if name.casefold() in used:
                    name = f"{peer.name} #{peer.ip}"
                while name.casefold() in used:
                    name += "#"
                used.add(name.casefold())
                peer = replace(peer, name=name)
            item = QListWidgetItem(self.listing)
            item.setSizeHint(QSize(0, 80))
            row = PeerButton(peer)
            row.setChecked((peer.instance or peer.ip) in selected)
            row.clicked.connect(self.select)
            self.listing.setItemWidget(item, row)
            self.cards[peer.ip] = row

    def selected(self) -> list[Peer]:
        return [row.peer for row in self.cards.values() if row.isChecked()]

    def toggle_all(self) -> None:
        checked = len(self.selected()) != len(self.cards)
        for row in self.cards.values():
            row.setChecked(checked)
        self.select()
