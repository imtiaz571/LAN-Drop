"""Bundled Lucide icons and the layered file drop illustration."""

from functools import lru_cache
from pathlib import Path

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (QColor, QIcon, QLinearGradient, QPainter, QPainterPath,
                           QPen, QPixmap, QPolygonF, QRadialGradient)
from PySide6.QtSvg import QSvgRenderer

from ..config import ACCENT, BASE, TEXT


@lru_cache(maxsize=24)
def vector(name: str, color: str) -> QSvgRenderer:
    """Load a local Lucide SVG once per color."""
    file = Path(__file__).parent / "lucide" / "icons" / f"{name}.svg"
    data = file.read_bytes().replace(b"currentColor", color.encode())
    return QSvgRenderer(data)


@lru_cache(maxsize=32)
def icon(name: str, size: int = 20, color: str = TEXT) -> QIcon:
    """Render scalable artwork for native Qt buttons and labels."""
    pixmap = QPixmap(size*3, size*3)
    pixmap.fill(Qt.transparent)
    painter = QPainter(pixmap)
    vector(name, color).render(painter, QRectF(pixmap.rect()))
    painter.end()
    pixmap.setDevicePixelRatio(3)
    return QIcon(pixmap)


def preview(p: QPainter, side: int, lift: float) -> None:
    """Fan out a landscape, sheet of paper and audio cover around a shared pivot."""
    p.save()
    p.translate(side * (36 + 22*lift), -11 - (9 if side else 19)*lift)
    p.rotate(side * (15 + 11*lift))
    p.setPen(Qt.NoPen)
    for radius in range(7, 0, -1):
        p.setBrush(QColor(26, 64, 146, 6))
        p.drawRoundedRect(QRectF(-31-radius, -48-radius, 62+2*radius, 87+2*radius), 9, 9)
    p.setBrush(QColor(BASE))
    p.drawRoundedRect(QRectF(-31, -51, 62, 87), 8, 8)
    if side:
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(-27, -47, 54, 69), 5, 5)
        p.setClipPath(clip)
        sky = QLinearGradient(-27, -47, 20, 12)
        sky.setColorAt(0, QColor("#FFA565" if side < 0 else "#BA92FF"))
        sky.setColorAt(1, QColor("#FFE59E" if side < 0 else "#6553E4"))
        p.fillPath(clip, sky)
        if side < 0:
            p.setBrush(QColor("#FFF5CC"))
            p.drawEllipse(QPointF(-10, -32), 6, 6)
            p.setBrush(QColor("#E6704D"))
            p.drawPolygon(QPolygonF([QPointF(-28, -6), QPointF(6, -32), QPointF(30, -9),
                                     QPointF(30, 24), QPointF(-28, 24)]))
            p.setBrush(QColor("#9D4473"))
            p.drawEllipse(QRectF(-48, -16, 70, 56))
        else:
            vector("music", BASE).render(p, QRectF(-12, -38, 24, 24))
    else:
        for i, width in enumerate((22, 42, 36, 42, 28)):
            p.setBrush(QColor(ACCENT if not i else "#CDDDF8"))
            p.drawRoundedRect(QRectF(-21, -41 + i*9, width, 4), 2, 2)
    p.restore()


def draw_folder(p: QPainter, lift: float) -> None:
    """Draw the folder in local coordinates, opening the lip as files rise."""
    p.save()
    p.setPen(Qt.NoPen)
    p.save()
    p.translate(0, 60)
    p.scale(1, 0.19)
    shadow = QRadialGradient(0, 0, 90)
    shadow.setColorAt(0, QColor(37, 98, 218, 97))
    shadow.setColorAt(1, QColor(37, 98, 218, 0))
    p.setBrush(shadow)
    p.drawEllipse(QPointF(0, 0), 90, 90)
    p.restore()
    p.setBrush(QColor("#2764E7"))
    p.drawRoundedRect(QRectF(-68, -33, 136, 91), 13, 13)
    p.drawRoundedRect(QRectF(-68, -43, 61, 38), 11, 11)
    for side in (-1, 1, 0):
        preview(p, side, lift)
    top = -16 + 6*lift
    lip = QPainterPath()
    lip.moveTo(-60, top)
    lip.lineTo(60, top)
    lip.quadTo(75, top, 73, top+15)
    lip.lineTo(67, 46)
    lip.quadTo(65, 59, 53, 59)
    lip.lineTo(-53, 59)
    lip.quadTo(-65, 59, -67, 46)
    lip.lineTo(-73, top+15)
    lip.quadTo(-75, top, -60, top)
    front = QLinearGradient(-12, top, 8, 61)
    front.setColorAt(0, QColor("#8CCAFF"))
    front.setColorAt(0.35, QColor("#569CFF"))
    front.setColorAt(1, QColor("#2361EB"))
    p.setBrush(front)
    p.setPen(QPen(QColor("#97CEFF"), 1.2))
    p.drawPath(lip)
    vector("arrow-up", BASE).render(p, QRectF(-17, 6, 34, 34))
    p.restore()
