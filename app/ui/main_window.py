"""Qt desktop window and main-thread event dispatch."""

import secrets
from html import escape
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread

from PySide6.QtCore import QSettings, Qt, QTimer, QUrl
from PySide6.QtGui import QCloseEvent, QDesktopServices, QResizeEvent
from PySide6.QtWidgets import QHBoxLayout, QStackedWidget, QVBoxLayout, QWidget

from ..config import ACCENT, BASE, FONT, RECEIVED, TEXT
from ..discovery import discover
from ..peer import FIRST, LAST, Peer, nickname
from ..transfer import Transfers
from . import button, label
from .art import icon
from .drop_zone import DropZone
from .peer_list import PeerList
from .toast import Toast
from .transfer_card import Incoming, TransferCard


class MainWindow(QWidget):
    """Keep all widget changes on the Qt application thread."""

    def __init__(self) -> None:
        """Build the interface before starting either network service."""
        super().__init__()
        self.setWindowTitle("LAN Drop")
        self.setWindowIcon(icon("send", 64, ACCENT))
        self.resize(1040, 710)
        self.setMinimumSize(900, 600)
        self.setObjectName("window")
        self.setStyleSheet(f"""#window {{background:{BASE};}}
            QToolTip {{background:white; color:{TEXT}; border:1px solid #D2DAEB; padding:6px;}}
            QWidget {{color:{TEXT};font-family:"{FONT}";font-size:14px;}}
            QScrollBar:vertical {{width:6px;background:transparent;}}
            QScrollBar::handle:vertical {{background:#C6D1E3;border-radius:3px;}}
            QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical {{height:0;}}
        """)
        self.events: Queue[tuple] = Queue()
        self.stop = Event()
        self.selected: list[Peer] = []
        self.prompt: Incoming | None = None
        self.active = False
        settings = QSettings("LAN Drop", "LAN Drop")
        index = settings.value("nickname", -1, type=int)
        if index < 0:
            index = secrets.randbelow(len(FIRST) * len(LAST))
            settings.setValue("nickname", index)
        self.name = nickname(index)
        self.transfers = Transfers(self.name, self.post, self.stop)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.sidebar = PeerList(self.name, self.select)
        layout.addWidget(self.sidebar)
        panel = QVBoxLayout()
        panel.setContentsMargins(34, 28, 34, 30)
        panel.setSpacing(0)
        layout.addLayout(panel, 1)
        header = QHBoxLayout()
        self.recipient = label("Send a file", 28, weight=700)
        header.addWidget(self.recipient)
        header.addStretch()
        inbox = button("  Received files")
        inbox.setIcon(icon("folder-open", 18, ACCENT))
        inbox.clicked.connect(self.open_folder)
        header.addWidget(inbox)
        panel.addLayout(header)
        panel.addSpacing(23)
        self.stack = QStackedWidget()
        self.zone = DropZone(self.send, lambda msg: self.toast.notify(msg, True))
        self.setAcceptDrops(True)
        self.stack.addWidget(self.zone)
        panel.addWidget(self.stack, 1)
        panel.addSpacing(23)
        latest = QHBoxLayout()
        latest.addWidget(label("Latest transfer", 16, weight=600))
        latest.addStretch()
        self.cancel = button("Cancel send")
        self.cancel.clicked.connect(self.cancel_send)
        self.cancel.hide()
        latest.addWidget(self.cancel)
        panel.addLayout(latest)
        panel.addSpacing(12)
        self.card = TransferCard()
        panel.addWidget(self.card)
        self.toast = Toast(self)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.timer.start(40)
        Thread(target=self.transfers.listen, daemon=True).start()
        Thread(target=discover, args=(self.name, lambda peers: self.post("peers", peers),
                                      lambda msg: self.post("error", msg), self.stop),
               daemon=True).start()

    def open_folder(self) -> None:
        """Open the inbox using the operating system's file manager."""
        try:
            RECEIVED.mkdir(exist_ok=True)
            if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(RECEIVED))):
                self.toast.notify("Could not open the received folder.", True)
        except OSError as exc:
            self.toast.notify(str(exc), True)

    def resizeEvent(self, event: QResizeEvent) -> None:
        """Keep the notification aligned after window resizing."""
        super().resizeEvent(event)
        if hasattr(self, "toast"):
            self.toast.reposition()

    def dragEnterEvent(self, event) -> None:
        if self.prompt is None:
            self.zone.dragEnterEvent(event)

    def dragLeaveEvent(self, event) -> None:
        self.zone.dragLeaveEvent(event)

    def dropEvent(self, event) -> None:
        if self.prompt is None:
            self.zone.dropEvent(event)

    def select(self) -> None:
        """Keep the sidebar and destination heading synchronized."""
        self.selected = self.sidebar.selected()
        count = len(self.selected)
        self.sidebar.toggle.setText("Clear selection" if count == len(self.sidebar.cards) else "Select all")
        self.zone.ready = bool(count)
        self.zone.refresh()
        if self.prompt is None:
            title = "Send a file"
            if count:
                title = f"Send to {self.selected[0].name}" if count == 1 else f"Send to {count} devices"
            self.recipient.setText(self.recipient.fontMetrics().elidedText(title, Qt.ElideMiddle, 370))

    def send(self, paths: list[Path]) -> None:
        """Send the reviewed list to the currently selected devices."""
        if self.selected and self.cancel.isHidden() and self.transfers.send(self.selected, paths):
            self.zone.clear()
            self.cancel.setText("Cancel send")
            self.cancel.setEnabled(True)
            self.cancel.show()

    def cancel_send(self) -> None:
        self.cancel.setEnabled(False)
        self.cancel.setText("Cancelling…")
        self.transfers.cancel_send()

    def post(self, kind: str, *values: object) -> None:
        """Workers only write to this queue and never touch Qt widgets."""
        self.events.put((kind, *values))

    def dismiss_offer(self) -> None:
        """Restore the file picker after approval, timeout or rejection."""
        if self.prompt:
            self.stack.removeWidget(self.prompt)
            self.prompt.deleteLater()
            self.prompt = None
            self.select()

    def poll(self) -> None:
        """Drain a bounded batch on the Qt thread so rendering stays responsive."""
        for _ in range(64):
            try:
                kind, *values = self.events.get_nowait()
            except Empty:
                break
            match kind:
                case "peers":
                    peers = values[0]
                    previous = len(self.selected)
                    self.sidebar.render(peers)
                    self.select()
                    if len(self.selected) < previous:
                        self.toast.notify("A selected device went offline.", True)
                case "offer":
                    self.recipient.setText("Receive a file")
                    self.prompt = Incoming(values[0])
                    self.stack.addWidget(self.prompt)
                    self.stack.setCurrentWidget(self.prompt)
                case "start":
                    self.dismiss_offer()
                    self.active = True
                    self.card.start(*values)
                case "batch":
                    completed, total, failed = values
                    self.card.size.setText(f"{completed - failed} of {total} sent")
                    self.card.rate.setText(f"{failed} failed" if failed else "In progress")
                    self.card.bar.setValue(int(100 * completed / total))
                case "progress":
                    self.card.progress(*values)
                case "failed" | "done" | "cancelled":
                    self.cancel.hide()
                    self.dismiss_offer()
                    if self.active:
                        self.card.finish(kind == "done")
                        if kind == "cancelled":
                            self.card.status.setText("Send cancelled")
                        self.active = False
                    self.toast.notify(values[0], kind == "failed")
                case "failures":
                    self.card.status.setText("Some files failed. Hover for details.")
                    self.card.status.setToolTip("<qt>" + escape(values[0]).replace("\n", "<br>") + "</qt>")
                case "error":
                    self.toast.notify(values[0], True)

    def closeEvent(self, event: QCloseEvent) -> None:
        """Signal the workers and dismiss any outstanding decision."""
        self.stop.set()
        self.transfers.cancel_send()
        if self.prompt and not self.prompt.offer.decision.is_set():
            self.prompt.answer(False)
        super().closeEvent(event)
