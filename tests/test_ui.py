"""Exercise Qt events without opening network ports or a visible window."""

import os
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

from PySide6.QtCore import QLibraryInfo, QMimeData, QPoint, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDropEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QFileDialog

from app.peer import Peer
from app.transfer import Offer
from app.ui.main_window import MainWindow


class WindowTests(unittest.TestCase):
    """Use real widget signals and simulated network callbacks."""

    @classmethod
    def setUpClass(cls) -> None:
        """Create a single application for the Qt test process."""
        if sys.platform.startswith("linux") and not os.getenv("DISPLAY"):
            os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self) -> None:
        """Start each test with one nearby device at minimum window size."""
        with patch("app.ui.main_window.discover"), patch("app.transfer.Transfers.listen"), \
                patch("app.ui.main_window.QSettings") as settings:
            settings.return_value.value.return_value = 0
            self.window = MainWindow()
        self.addCleanup(self.window.close)
        self.window.setAttribute(Qt.WA_DontShowOnScreen)
        self.window.resize(900, 600)
        self.window.show()
        self.peer = Peer("Taylor", "127.0.0.1", 1)
        self.window.post("peers", [self.peer])
        self.window.poll()
        self.app.processEvents()
        self.row = self.window.sidebar.cards[self.peer.ip]

    def test_drop_before_selection(self) -> None:
        """A copy drop remains local until the explicit send button is clicked."""
        zone = self.window.zone
        path = Path("Field notes.pdf").absolute()
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path))])
        point = QPointF if QLibraryInfo.version().minorVersion() >= 12 else QPoint
        enter = QDragEnterEvent(point(50, 50), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        drop = QDropEvent(QPointF(50, 50), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        with patch.object(self.window.transfers, "send") as send:
            self.app.sendEvent(zone, enter)
            self.app.sendEvent(zone, drop)
            self.assertTrue(drop.isAccepted())
            self.assertEqual(zone.pending, [path])
            self.assertFalse(zone.action.isEnabled())
            QTest.mouseClick(self.row, Qt.LeftButton)
            send.assert_not_called()
            QTest.mouseClick(zone.action, Qt.LeftButton)
            send.assert_called_once_with([self.peer], [path])
            self.assertFalse(zone.pending)

    def test_picker_and_remove(self) -> None:
        """Removing a staged file never sends it, and the device-first flow still works."""
        zone = self.window.zone
        with patch.object(self.window.transfers, "send") as send, \
                patch.object(QFileDialog, "getOpenFileNames", return_value=(["notes.txt", "data.csv"], "")):
            QTest.mouseClick(zone, Qt.LeftButton, pos=QPoint(40, 40))
            self.assertEqual(zone.pending, [Path("notes.txt"), Path("data.csv")])
            self.assertTrue(zone.files.isVisible())
            self.assertEqual([zone.files.item(i).text() for i in range(zone.files.count())],
                             ["notes.txt", "data.csv"])
            zone.remove.click()
            self.assertTrue(zone.files.isHidden())
            self.assertEqual(zone.files.count(), 0)
            self.row.click()
            send.assert_not_called()
            zone.action.click()
            send.assert_not_called()
            zone.action.click()
            send.assert_called_once_with([self.peer], [Path("notes.txt"), Path("data.csv")])

    def test_decision_and_progress(self) -> None:
        """Exercise both approval buttons and ensure progress restores the main view."""
        for accepted in (True, False):
            offer = Offer("sample.pdf", 120, "Taylor", self.peer.ip)
            self.window.post("offer", offer)
            self.window.poll()
            prompt = self.window.prompt
            self.assertFalse(offer.decision.is_set())
            (prompt.accept if accepted else prompt.reject).click()
            self.assertTrue(offer.decision.is_set())
            self.assertEqual(offer.accepted, accepted)
            if accepted:
                self.window.post("start", offer.filename, offer.size, "Receiving from Taylor")
                self.window.post("progress", 0.5, 2.5)
                self.window.poll()
                self.assertIsNone(self.window.prompt)
                self.assertEqual(self.window.card.bar.value(), 50)
                self.assertIn("2.50 MB/s", self.window.card.rate.text())
            self.window.post("done" if accepted else "failed", "Finished")
            self.window.poll()
            self.assertIsNone(self.window.prompt)

    def test_peer_expiry_during_offer(self) -> None:
        """Losing the selection must not override an incoming request."""
        self.row.click()
        self.window.post("offer", Offer("sample.txt", 0, "Sam", "127.0.0.2"))
        self.window.post("peers", [])
        self.window.poll()
        self.assertFalse(self.window.selected)
        self.assertEqual(self.window.recipient.text(), "Receive a file")
        self.window.post("failed", "Expired")
        self.window.poll()
        self.assertEqual(self.window.recipient.text(), "Send a file")

    def test_group_drop(self) -> None:
        window = self.window
        peers = [Peer("Student", f"10.0.0.{i}", 0) for i in range(1, 5)]
        window.post("peers", peers[:3])
        window.poll()
        sidebar = window.sidebar
        sidebar.toggle.click()
        self.assertEqual(len({p.name for p in window.selected}), 3)
        sidebar.cards[peers[1].ip].click()
        window.post("peers", peers)
        window.poll()
        self.assertEqual([p.ip for p in window.selected], ["10.0.0.1", "10.0.0.3"])
        files = [Path("main.py").absolute(), Path("README.md").absolute()]
        mime = QMimeData()
        mime.setUrls([QUrl.fromLocalFile(str(path)) for path in files])
        point = QPointF if QLibraryInfo.version().minorVersion() >= 12 else QPoint
        enter = QDragEnterEvent(point(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        drop = QDropEvent(QPointF(5, 5), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
        with patch.object(window.transfers, "send") as send:
            self.app.sendEvent(window, enter)
            self.app.sendEvent(window, drop)
            self.assertTrue(drop.isAccepted())
            send.assert_not_called()
            self.assertEqual(window.zone.files.count(), 2)
            window.zone.action.click()
            send.assert_called_once_with(window.selected, files)
        sidebar.toggle.click()
        self.assertEqual(len(window.selected), 4)
        sidebar.toggle.click()
        self.assertFalse(window.selected)

    def test_selection_moves_to_wifi(self) -> None:
        wired = Peer("Lab", "10.0.0.2", 0, "a" * 32)
        wifi = Peer("Lab", "192.168.1.2", 1, wired.instance)
        self.window.post("peers", [wired])
        self.window.poll()
        self.window.sidebar.cards[wired.ip].click()
        self.window.post("peers", [wifi])
        self.window.poll()
        self.assertEqual(self.window.selected, [wifi])

    def test_cancel_button(self) -> None:
        self.row.click()
        with patch.object(self.window.transfers, "send", return_value=True):
            self.window.send([Path("sample.txt")])
        self.assertTrue(self.window.cancel.isVisible())
        self.window.cancel.click()
        self.assertTrue(self.window.transfers.cancelled.is_set())
        self.window.post("cancelled", "Send cancelled.")
        self.window.poll()
        self.assertTrue(self.window.cancel.isHidden())

    def test_saved_nickname(self) -> None:
        self.assertEqual(self.window.name, "Mochi Panda")
        self.assertEqual(self.window.transfers.name, "Mochi Panda")
