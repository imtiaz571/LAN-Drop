"""Native file drops with a keyboard-accessible picker and animated illustration."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEasingCurve, QEvent, QRectF, Qt, QVariantAnimation
from PySide6.QtGui import (QColor, QDragEnterEvent, QDragLeaveEvent, QDropEvent, QEnterEvent, QKeyEvent,
                           QMouseEvent, QPaintEvent, QPainter, QPen, QRadialGradient)
from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QListWidget,
                               QListWidgetItem, QVBoxLayout, QWidget)

from ..config import ACCENT, BASE, LINE, MUTED
from . import button, label
from .art import draw_folder, icon


class DropZone(QWidget):
    """Support choosing a file before or after choosing a device."""

    def __init__(self, send: Callable[[list[Path]], None], error: Callable[[str], None]) -> None:
        """Set up the illustration and the real, focusable action buttons."""
        super().__init__()
        self.send = send
        self.error = error
        self.pending: list[Path] = []
        self.ready = False
        self.setAcceptDrops(True)
        self.setCursor(Qt.PointingHandCursor)
        self.motion = QVariantAnimation(self)
        self.motion.setDuration(320)
        self.motion.setEasingCurve(QEasingCurve.OutBack)
        self.motion.valueChanged.connect(lambda _: self.update())
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 0, 20, 0)
        layout.setSpacing(0)
        layout.addStretch(11)
        self.files = QListWidget()
        self.files.setAccessibleName("Selected files")
        self.files.setSelectionMode(QListWidget.NoSelection)
        self.files.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.files.setTextElideMode(Qt.ElideMiddle)
        self.files.setFixedWidth(440)
        self.files.setStyleSheet(f"""
            QListWidget {{background:white; border:1px solid {LINE}; border-radius:12px; padding:5px;}}
            QListWidget::item {{padding:7px 10px;}}
        """)
        layout.addWidget(self.files, 1, Qt.AlignHCenter)
        self.gap = QWidget()
        self.gap.setFixedHeight(12)
        layout.addWidget(self.gap)
        self.title = label("", 28, weight=700)
        self.hint = label("", 14, MUTED)
        layout.addWidget(self.title, alignment=Qt.AlignCenter)
        layout.addSpacing(5)
        layout.addWidget(self.hint, alignment=Qt.AlignCenter)
        layout.addSpacing(21)
        actions = QHBoxLayout()
        actions.addStretch()
        self.action = button("", True)
        self.action.setMinimumWidth(152)
        self.action.clicked.connect(self.choose)
        self.remove = button("Remove")
        self.remove.clicked.connect(self.clear)
        actions.addWidget(self.action)
        actions.setSpacing(8)
        actions.addWidget(self.remove)
        actions.addStretch()
        layout.addLayout(actions)
        layout.addStretch(3)
        self.stage([])

    def stage(self, paths: list[Path]) -> None:
        """Show the exact send queue and preserve its order across device changes."""
        self.pending = list(dict.fromkeys(paths))
        self.files.clear()
        for path in self.pending:
            row = QListWidgetItem(icon("file-text", 18, ACCENT), path.name, self.files)
            row.setToolTip(str(path))
        if self.pending:
            height = self.files.sizeHintForRow(0) * len(self.pending) + 2 * self.files.frameWidth()
            self.files.setMaximumHeight(min(height, 10000))
        self.files.setVisible(bool(self.pending))
        self.gap.setVisible(bool(self.pending))
        self.layout().setStretch(0, 3 if self.pending else 11)
        self.layout().setStretch(1, 24 if self.pending else 0)
        self.refresh()

    def refresh(self) -> None:
        """Require an explicit send for a file staged before peer selection."""
        self.setCursor(Qt.ArrowCursor if self.pending else Qt.PointingHandCursor)
        count = len(self.pending)
        title = "1 file selected" if count == 1 else f"{count} files selected"
        self.title.setText(title if count else "Drop files here")
        self.remove.setText("Remove all" if count > 1 else "Remove")
        self.hint.setText(("Ready to send" if self.ready else "Select one or more nearby devices")
                          if self.pending else "Drag from your desktop or browse your files")
        self.action.setText(("  Send file" if len(self.pending) == 1 else "  Send files")
                            if self.pending else "  Choose files")
        self.action.setIcon(icon("send" if self.pending else "upload", 18, BASE))
        self.action.setEnabled(not self.pending or self.ready)
        self.remove.setVisible(bool(self.pending))

    def choose(self) -> None:
        """Open the platform picker or send the staged file."""
        if self.pending:
            if self.ready:
                self.send(self.pending)
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "Choose files to send")
        if paths:
            self.stage([Path(path) for path in paths])

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        """Click anywhere on an empty drop zone to browse, never to confirm a send."""
        if (not self.pending and event.button() == Qt.LeftButton
                and self.rect().contains(event.position().toPoint())):
            self.choose()

    def clear(self) -> None:
        """Forget the staged path without modifying the file."""
        self.stage([])

    def keyPressEvent(self, event: QKeyEvent) -> None:
        """Clear a staged file with Escape."""
        if event.key() == Qt.Key_Escape:
            self.clear()
        else:
            super().keyPressEvent(event)

    def dragEnterEvent(self, event: QDragEnterEvent) -> None:
        """Only accept desktop file URLs as copies."""
        if event.mimeData().hasUrls() and event.possibleActions() & Qt.CopyAction:
            self.animate(1.0)
            event.setDropAction(Qt.CopyAction)
            event.accept()

    def dragLeaveEvent(self, event: QDragLeaveEvent) -> None:
        """Close the folder after a cancelled drag."""
        self.animate(0.0)
        event.accept()

    def dropEvent(self, event: QDropEvent) -> None:
        """Never move or delete the source after a desktop drop."""
        self.animate(0.0)
        urls = event.mimeData().urls()
        if not urls or not all(url.isLocalFile() for url in urls):
            self.error("Drop local files only.")
            return
        paths = [Path(url.toLocalFile()) for url in urls]
        if any(path.is_dir() for path in paths):
            self.error("Folders are unsupported. Drop files only.")
            return
        event.setDropAction(Qt.CopyAction)
        event.accept()
        self.stage(self.pending + paths)

    def enterEvent(self, event: QEnterEvent) -> None:
        """Fan the file previews out on hover."""
        self.animate(1.0)

    def leaveEvent(self, event: QEvent) -> None:
        """Let the files settle back into the folder."""
        self.animate(0.0)

    def animate(self, target: float) -> None:
        """Reverse from the current position on quick pointer movements."""
        self.motion.stop()
        self.motion.setStartValue(self.motion.currentValue() or 0.0)
        self.motion.setEndValue(target)
        self.motion.start()

    def paintEvent(self, event: QPaintEvent) -> None:
        """Paint a pale drop surface and keep artwork clear of the controls."""
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        bounds = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        lift = self.motion.currentValue() or 0.0
        x = bounds.center().x()
        y = self.title.y() * 0.57
        glow = QRadialGradient(x, y, self.width() * 0.54)
        glow.setColorAt(0, QColor("#E4EFFF"))
        glow.setColorAt(1, QColor("#F8FAFF"))
        p.setBrush(glow)
        edge = QPen(QColor(69, 125, 240, int(115+100*lift)), 1.4)
        edge.setDashPattern([5, 5])
        p.setPen(edge)
        p.drawRoundedRect(bounds, 22, 22)
        p.setPen(QPen(QColor(74, 128, 222, 35), 2, Qt.SolidLine, Qt.RoundCap))
        for i in range(0, self.width()//2-18, 22):
            for j in range(20, self.height()-18, 22):
                if i < 174 and j > self.title.y()-12:
                    continue
                p.drawPoint(int(x+i), j)
                if i:
                    p.drawPoint(int(x-i), j)
        if self.pending:
            p.end()
            return
        p.translate(x, y)
        scale = min(1.3, self.title.y()/193)
        p.scale(scale, scale)
        draw_folder(p, lift)
        p.end()
