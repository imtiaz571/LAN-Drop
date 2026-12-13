"""Exercise the real protocol over local sockets without broadcasting on the LAN."""

import socket
import tempfile
import unittest
from pathlib import Path
from queue import Queue
from threading import Event, Thread
from unittest.mock import patch

from app.config import CHUNK_SIZE
from app.discovery import devices, discover
from app.peer import Peer, display_name, nickname
from app.transfer import Transfers, parse_offer


class NetworkTests(unittest.TestCase):
    """Isolate file writes and use ephemeral ports for each test."""

    def setUp(self) -> None:
        """Set up a temporary inbox and independent sender and receiver."""
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.inbox = self.root / "received"
        self.events: Queue[tuple] = Queue()
        self.stop = Event()
        self.addCleanup(self.stop.set)
        self.receiver = Transfers("Sam", self.post, self.stop, self.inbox)
        self.sender = Transfers("Lee", self.post, self.stop)
        self.peer = Peer("Sam", "127.0.0.1", 0)

    def post(self, *event: object) -> None:
        """Collect callbacks from worker threads."""
        self.events.put(event)

    def wait_for(self, kind: str) -> tuple:
        """Wait for a specific event with a bounded timeout."""
        while True:
            event = self.events.get(timeout=3)
            if event[0] == kind:
                return event[1:]
            if event[0] == "failed":
                self.fail(event[1])

    def test_round_trip(self) -> None:
        """Transfer several chunks, a duplicate and a zero-length file."""
        with socket.create_server(("127.0.0.1", 0)) as server:
            server.settimeout(3)
            with patch("app.transfer.TCP_PORT", server.getsockname()[1]):
                source = self.root / "two words.txt"
                for n, payload in enumerate((b"a" * (2 * CHUNK_SIZE + 3), b"b", b"")):
                    source.write_bytes(payload)
                    self.sender.send([self.peer], [source])
                    conn, (ip, _) = server.accept()
                    worker = Thread(target=self.receiver._receive, args=(conn, ip))
                    worker.start()
                    offer, = self.wait_for("offer")
                    self.assertEqual(offer.sender, display_name("Lee", self.peer.ip))
                    offer.answer(True)
                    self.wait_for("done")
                    self.assertTrue(self.sender.busy.acquire(timeout=2))
                    self.sender.busy.release()
                    worker.join(3)
                    self.assertFalse(worker.is_alive())
                    target = source.name if not n else f"two words ({n}).txt"
                    self.assertEqual((self.inbox / target).read_bytes(), payload)
                self.assertEqual((self.inbox / source.name).stat().st_size, 2 * CHUNK_SIZE + 3)

    def test_concurrent_batch(self) -> None:
        """Both peers get an offer before either answers. One refusal stays isolated."""
        files = [self.root / "a.txt", self.root / "b.txt"]
        for path in files:
            path.write_bytes(path.name.encode())
        peers = [self.peer, Peer("Other", "127.0.0.1", 0)]
        with socket.create_server(("127.0.0.1", 0)) as server:
            server.settimeout(3)
            with patch("app.transfer.TCP_PORT", server.getsockname()[1]):
                self.assertTrue(self.sender.send(peers, files))
                first = [server.accept()[0] for _ in peers]
                for conn in first:
                    conn.settimeout(3)
                    self.assertIn(b"a.txt", conn.recv(4096))
                for i in range(4):
                    with first[i] if i < 2 else server.accept()[0] as conn:
                        conn.settimeout(3)
                        if i >= 2:
                            self.assertIn(b"b.txt", conn.recv(4096))
                        if i == 0:
                            conn.sendall(b"N")
                            continue
                        conn.sendall(b"Y")
                        with conn.makefile('rb') as stream:
                            self.assertEqual(stream.read(5), files[i // 2].read_bytes())
                        conn.sendall(b"K")
                self.assertIn("3 of 4 sent", self.wait_for("failed")[0])

    def test_sender_waits_for_consent(self) -> None:
        """A receiver sees only one JSON line before it rejects."""
        path = self.root / "secret.txt"
        path.write_bytes(b"private")
        with socket.create_server(("127.0.0.1", 0)) as server:
            server.settimeout(3)
            with patch("app.transfer.TCP_PORT", server.getsockname()[1]):
                self.sender.send([self.peer], [path])
                conn, _ = server.accept()
                with conn:
                    header = b""
                    while not header.endswith(b"\n"):
                        chunk = conn.recv(1)
                        self.assertTrue(chunk)
                        header += chunk
                    conn.settimeout(0.1)
                    with self.assertRaises(TimeoutError):
                        conn.recv(1)
                    conn.sendall(b"N")
                    self.assertIn("declined", self.wait_for("failed")[0])
                    self.assertEqual(conn.recv(1), b"")

    def test_interrupted_file(self) -> None:
        """Discard partial output if the sender disconnects early."""
        client, server = socket.socketpair()
        self.receiver.busy.acquire()
        worker = Thread(target=self.receiver._run, args=(self.receiver._receive, server, self.peer.ip))
        worker.start()
        with client:
            client.settimeout(3)
            client.sendall(b'{"filename":"data","size":9,"sender":"Lee"}\n')
            offer, = self.wait_for("offer")
            self.assertFalse(self.inbox.exists())
            offer.answer(True)
            self.assertEqual(client.recv(1), b"Y")
            client.sendall(b"short")
        self.wait_for("failed")
        worker.join(3)
        self.assertFalse(self.receiver.busy.locked())
        self.assertEqual(list(self.inbox.iterdir()), [])

    def test_shutdown_during_stalled_receive(self) -> None:
        """Closing the app must clean up even if the sender keeps its socket open."""
        with socket.create_server(("127.0.0.1", 0)) as server, \
                patch("app.transfer.socket.create_server", return_value=server):
            listener = Thread(target=self.receiver.listen, daemon=True)
            listener.start()
            with socket.create_connection(server.getsockname(), timeout=3) as client:
                client.sendall(b'{"filename":"data","size":99,"sender":"Lee"}\n')
                offer, = self.wait_for("offer")
                offer.answer(True)
                self.assertEqual(client.recv(1), b"Y")
                client.sendall(b"partial")
                self.stop.set()
                listener.join(2)
                self.assertFalse(listener.is_alive())
                self.assertTrue(self.receiver.busy.acquire(timeout=2))
                self.assertEqual(list(self.inbox.iterdir()), [])

    def test_header_validation(self) -> None:
        """Reject paths, impossible lengths and missing framing."""
        for data in (b'{"filename":"../bad","size":1,"sender":"Lee"}\n',
                     b'{"filename":"bad","size":-1,"sender":"Lee"}\n',
                     b'{"filename":"bad","size":0,"sender":"Lee"}', b"[]\n"):
            with self.assertRaises(ValueError):
                parse_offer(data, "local")

    def test_switch_off(self) -> None:
        wired = Peer("Lab", "10.0.0.2", 0, "a" * 32)
        wifi = Peer("Lab", "192.168.1.2", 1, wired.instance)
        routes = {wired.ip: wired, wifi.ip: wifi}
        peer, = devices(routes)
        with patch("app.transfer.socket.socket") as factory:
            conn = factory.return_value.__enter__.return_value
            conn.connect.side_effect = [TimeoutError(), None]
            with self.sender.connect_peer(peer) as connected:
                self.assertIs(connected, conn)
            self.assertEqual([c.args[0][0] for c in conn.connect.call_args_list], list(routes))
        del routes[wired.ip]
        self.assertEqual(devices(routes), [wifi])

    @patch("app.discovery.broadcast_targets", return_value={"255.255.255.255", "192.168.1.255"})
    def test_discovery(self, targets) -> None:
        """Simulate announcements and expiry using a controlled socket and clock."""
        with patch("app.discovery.socket.socket") as factory, \
                patch("app.discovery.time.monotonic", side_effect=[0, 0, 3, 3, 14]):
            sock = factory.return_value.__enter__.return_value
            beacon = (b"LANDROP/1 " + b"a" * 32 + b" Lee", ("127.0.0.1", 50000))
            sock.recvfrom.side_effect = [beacon, beacon, TimeoutError()]
            changes = []

            def changed(peers: list[Peer]) -> None:
                """End the loop when the silent peer disappears."""
                changes.append(peers)
                if not peers:
                    self.stop.set()

            discover("Sam", changed, self.fail, self.stop)
            self.assertEqual(changes, [[Peer(nickname(317), "127.0.0.1", 0, "a" * 32)], []])
            self.assertEqual(sock.sendto.call_count, 6)

    def test_cancel_waiting_batch(self) -> None:
        source = self.root / "queued.txt"
        source.write_bytes(b"private")
        with socket.create_server(("127.0.0.1", 0)) as server:
            server.settimeout(2)
            with patch("app.transfer.TCP_PORT", server.getsockname()[1]):
                self.sender.send([self.peer, self.peer], [source, source])
                with server.accept()[0] as a, server.accept()[0] as b:
                    for conn in (a, b):
                        conn.settimeout(2)
                        self.assertTrue(conn.recv(4096))
                    self.sender.cancel_send()
                    self.wait_for("cancelled")
                    for conn in (a, b):
                        self.assertEqual(conn.recv(1), b"")
                server.settimeout(.2)
                with self.assertRaises(TimeoutError):
                    server.accept()
                self.assertFalse(self.sender.busy.locked())
                self.assertTrue(self.sender.send([self.peer], [source]))
                server.settimeout(2)
                with server.accept()[0] as conn:
                    conn.settimeout(2)
                    self.assertTrue(conn.recv(4096))
                    self.sender.cancel_send()
                    self.wait_for("cancelled")

    def test_cancel_during_stream(self) -> None:
        source = self.root / "large.bin"
        with source.open("wb") as f:
            f.truncate(32 * 1024 * 1024)
        with socket.create_server(("127.0.0.1", 0)) as server:
            server.settimeout(3)
            with patch("app.transfer.TCP_PORT", server.getsockname()[1]):
                self.sender.send([self.peer], [source])
                with server.accept()[0] as conn:
                    conn.settimeout(3)
                    self.assertTrue(conn.recv(4096))
                    conn.sendall(b"Y")
                    self.assertTrue(conn.recv(1024))
                    self.sender.cancel_send()
                    self.wait_for("cancelled")

    def test_withdraw_unanswered_offer(self) -> None:
        client, conn = socket.socketpair()
        with client:
            self.receiver.busy.acquire()
            worker = Thread(target=self.receiver._run, args=(self.receiver._receive, conn, self.peer.ip))
            worker.start()
            client.sendall(b'{"filename":"data","size":9,"sender":"Lee"}\n')
            self.wait_for("offer")
        worker.join(2)
        self.assertFalse(worker.is_alive())
        self.assertIn("cancelled", self.wait_for("failed")[0])
        self.assertFalse(self.inbox.exists())

    def test_nicknames(self) -> None:
        aliases = {display_name("Student", f"192.168.1.{i}") for i in range(1, 255)}
        self.assertEqual(len(aliases), 254)
        self.assertEqual(display_name("Mochi Panda", "10.0.0.1"), "Mochi Panda")
        self.assertNotIn("Student", aliases)
