"""Consent-based TCP transfers with bounded memory and exclusive file creation."""

import json
import os
import select
import shutil
import socket
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager, suppress
from dataclasses import dataclass, field
from itertools import count
from pathlib import Path, PureWindowsPath
from queue import Empty, SimpleQueue
from threading import Event, Lock, Thread
from typing import BinaryIO

from .config import (APPROVAL_TIMEOUT, CHUNK_SIZE, HEADER_LIMIT, IO_TIMEOUT,
                     RECEIVED, TCP_PORT)
from .peer import Peer, display_name


@dataclass
class Offer:
    """Metadata and a one-use decision shared with the UI thread."""

    filename: str
    size: int
    sender: str
    ip: str
    decision: Event = field(default_factory=Event)
    accepted: bool = False

    def answer(self, accepted: bool) -> None:
        """Publish the user's decision before waking the receiver."""
        self.accepted = accepted
        self.decision.set()


def parse_offer(line: bytes, ip: str) -> Offer:
    """Require a bounded JSON line, a plain filename and a nonnegative byte count."""
    try:
        if len(line) > HEADER_LIMIT or not line.endswith(b"\n"):
            raise ValueError
        data = json.loads(line.decode("utf-8"))
        name, size, sender = data["filename"], data["size"], data["sender"]
        if not all(isinstance(s, str) and s.strip() and s.isprintable()
                   for s in (name, sender)):
            raise ValueError
        if (len(sender) > 64 or len(name.encode()) > 255 or name.endswith((" ", "."))
                or any(c in name for c in '<>:"/\\|?*') or PureWindowsPath(name).is_reserved()
                or type(size) is not int or not 0 <= size < 2**63):
            raise ValueError
    except (ValueError, KeyError, TypeError, RecursionError) as exc:
        raise ValueError("Invalid file offer") from exc
    return Offer(name, size, sender, ip)


def reserve(folder: Path, filename: str) -> BinaryIO:
    """Use exclusive creation so even a concurrent writer cannot be overwritten."""
    path = folder / filename
    for n in count():
        candidate = path if not n else path.with_name(f"{path.stem} ({n}){path.suffix}")
        try:
            return candidate.open("xb")
        except FileExistsError:
            continue


class Transfers:
    """Keep one incoming offer or outgoing batch per window and post events to its queue."""

    def __init__(self, name: str, post: Callable[..., None], stop: Event,
                 folder: Path = RECEIVED) -> None:
        """Connect transport events to the caller without importing the GUI."""
        self.name = name
        self.post = post
        self.stop = stop
        self.folder = folder
        self.busy = Lock()
        self.cancelled = Event()
        self.socket_lock = Lock()
        self.outgoing: set[socket.socket] = set()

    def cancel_send(self) -> None:
        """Interrupt connects, approval waits and writes without closing the listener."""
        with self.socket_lock:
            self.cancelled.set()
            for conn in self.outgoing:
                with suppress(OSError):
                    conn.shutdown(socket.SHUT_RDWR)
                conn.close()

    @contextmanager
    def connect_peer(self, peer: Peer) -> Iterator[socket.socket]:
        """Track sockets before connecting. Never retry after submitting an offer."""
        addresses = (peer.ip, *peer.alternatives)
        for ip in addresses:
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as conn:
                with self.socket_lock:
                    if self.cancelled.is_set():
                        raise ConnectionAbortedError("Send cancelled.")
                    self.outgoing.add(conn)
                try:
                    conn.settimeout(IO_TIMEOUT if ip == addresses[-1] else 3)
                    try:
                        conn.connect((ip, TCP_PORT))
                    except OSError:
                        if ip == addresses[-1] or self.cancelled.is_set():
                            raise
                        continue
                    yield conn
                    return
                finally:
                    with self.socket_lock:
                        self.outgoing.discard(conn)

    def listen(self) -> None:
        """Accept TCP connections in a dedicated listener thread."""
        # TCP supplies ordered bytes, retransmission and flow control for large files.
        try:
            with socket.create_server(("", TCP_PORT)) as server:
                server.settimeout(0.3)
                while not self.stop.is_set():
                    try:
                        conn, (ip, _) = server.accept()
                    except TimeoutError:
                        continue
                    # A batch's next connection may arrive just after the previous ACK.
                    if not self.busy.acquire(timeout=0.1):
                        conn.close()
                        continue
                    # Let the receiver finish cleanup even when the window closes.
                    Thread(target=self._run, args=(self._receive, conn, ip),
                           daemon=False).start()
        except OSError as exc:
            self.post("error", f"Cannot receive on TCP {TCP_PORT}: {exc}")

    def send(self, peers: list[Peer], paths: list[Path]) -> bool:
        """Reserve one outgoing batch and keep disk and network work off the UI."""
        if not peers or not paths:
            return False
        if not self.busy.acquire(False):
            self.post("error", "Finish the current transfer first.")
            return False
        self.cancelled.clear()
        Thread(target=self._run, args=(self._batch, peers, paths), daemon=True).start()
        return True

    def _batch(self, peers: list[Peer], paths: list[Path]) -> str:
        """Offer files in order on each PC, with independent PCs running concurrently."""
        total = len(peers) * len(paths)
        if total == 1:
            return self._send(peers[0], paths[0])
        title = paths[0].name if len(paths) == 1 else f"{len(paths)} files"
        target = peers[0].name if len(peers) == 1 else f"{len(peers)} devices"
        self.post("start", title, 0, f"Sending to {target}")
        lock = Lock()
        completed = 0
        failures = []

        def deliver(peer: Peer) -> None:
            nonlocal completed
            for path in paths:
                if self.stop.is_set() or self.cancelled.is_set():
                    return
                error = ""
                try:
                    self._send(peer, path, batch=True)
                except (OSError, ValueError, OverflowError) as exc:
                    if self.cancelled.is_set():
                        return
                    error = f"{peer.name} / {path.name}: {exc}"
                with lock:
                    completed += 1
                    if error:
                        failures.append(error)
                    self.post("batch", completed, total, len(failures))

        self.post("batch", 0, total, 0)
        pending: SimpleQueue[Peer] = SimpleQueue()
        for peer in peers:
            pending.put(peer)

        def worker_loop() -> None:
            while not self.stop.is_set() and not self.cancelled.is_set():
                try:
                    peer = pending.get_nowait()
                except Empty:
                    return
                deliver(peer)

        workers = [Thread(target=worker_loop, daemon=True) for _ in range(min(64, len(peers)))]
        for worker in workers:
            worker.start()
        for worker in workers:
            worker.join()
        if completed != total:
            raise ConnectionAbortedError("Transfer cancelled.")
        if failures:
            self.post("failures", "\n".join(failures))
            raise ValueError(f"{completed - len(failures)} of {total} sent. {failures[0]}")
        return f"Sent {title} to {target}"

    def _run(self, task: Callable[..., str], *args: object) -> None:
        """Always release the transfer slot after success, refusal or failure."""
        try:
            self.post("done", task(*args))
        except (OSError, ValueError, OverflowError) as exc:
            if task == self._batch and self.cancelled.is_set():
                self.post("cancelled", "Send cancelled.")
            else:
                self.post("failed", "Transfer timed out." if isinstance(exc, TimeoutError) else str(exc))
        finally:
            self.busy.release()

    def _stream(self, read: Callable[[int], bytes], write: Callable[[bytes], object],
                size: int, batch: bool = False) -> None:
        """Copy exactly the announced bytes and throttle progress to ten updates per second."""
        start = last = time.monotonic()
        sent = 0
        while sent < size:
            if self.stop.is_set():
                raise ConnectionAbortedError("Transfer cancelled.")
            block = read(min(CHUNK_SIZE, size - sent))
            if not block:
                raise ConnectionError("Stream ended before the file was complete.")
            write(block)
            sent += len(block)
            now = time.monotonic()
            if not batch and (now - last >= 0.1 or sent == size):
                self.post("progress", sent / size, sent / max(now - start, 0.001) / 1e6)
                last = now

    def _send(self, peer: Peer, path: Path, batch: bool = False) -> str:
        """Wait for explicit acceptance and a final disk-write acknowledgment."""
        if not path.is_file():
            raise ValueError("Choose regular files only.")
        with path.open("rb") as source:
            size = os.fstat(source.fileno()).st_size
            header = json.dumps(dict(filename=path.name, size=size, sender=self.name)).encode() + b"\n"
            parse_offer(header, peer.ip)
            if not batch:
                self.post("start", path.name, size, f"Waiting for {peer.name}")
            with self.connect_peer(peer) as conn:
                conn.settimeout(IO_TIMEOUT)
                # Metadata first lets the recipient decide without receiving any file bytes.
                conn.sendall(header)
                conn.settimeout(APPROVAL_TIMEOUT + 5)
                reply = conn.recv(1)
                if reply == b"N":
                    raise ValueError(f"{peer.name} declined or the offer expired.")
                if reply != b"Y":
                    raise ConnectionError("Peer busy or disconnected.")
                conn.settimeout(IO_TIMEOUT)
                if not batch:
                    self.post("start", path.name, size, f"Sending to {peer.name}")
                self._stream(source.read, conn.sendall, size, batch)
                if conn.recv(1) != b"K":
                    raise ConnectionError("Peer did not confirm saving the file.")
        return f"Sent to {peer.name}"

    def _receive(self, conn: socket.socket, ip: str) -> str:
        """Ask permission, then save under a unique name and remove interrupted writes."""
        with conn:
            # Short reads allow shutdown even if the sender stalls on Windows.
            conn.settimeout(0.3)

            def read(size: int) -> bytes:
                """Allow normal network pauses while checking for cancellation."""
                deadline = time.monotonic() + IO_TIMEOUT
                while not self.stop.is_set():
                    try:
                        return conn.recv(size)
                    except TimeoutError:
                        if time.monotonic() >= deadline:
                            raise
                raise ConnectionAbortedError("Transfer cancelled.")

            header = bytearray()
            deadline = time.monotonic() + IO_TIMEOUT
            while len(header) < HEADER_LIMIT and b"\n" not in header:
                block = read(HEADER_LIMIT - len(header))
                if not block or time.monotonic() > deadline:
                    raise ConnectionError("Incomplete transfer header.")
                header.extend(block)
            offer = parse_offer(bytes(header), ip)
            offer.sender = display_name(offer.sender, ip)
            self.post("offer", offer)
            deadline = time.monotonic() + APPROVAL_TIMEOUT
            while not offer.decision.wait(0.25):
                # Before approval the sender must remain connected and silent.
                if select.select([conn], [], [], 0)[0]:
                    raise ConnectionAbortedError("Sender cancelled or disconnected.")
                if self.stop.is_set() or time.monotonic() >= deadline:
                    break
            if not offer.accepted or self.stop.is_set():
                conn.sendall(b"N")
                raise ValueError("Offer declined or expired.")
            self.folder.mkdir(parents=True, exist_ok=True)
            if shutil.disk_usage(self.folder).free < offer.size:
                raise OSError("Not enough free space in received/.")
            output = reserve(self.folder, offer.filename)
            path = Path(output.name)
            try:
                with output:
                    self.post("start", path.name, offer.size, f"Receiving from {offer.sender}")
                    conn.sendall(b"Y")
                    self._stream(read, output.write, offer.size)
            except Exception:
                path.unlink(missing_ok=True)
                raise
            try:
                conn.sendall(b"K")
            except OSError:
                return f"Saved {path.name}, but sender disconnected"
            return f"Saved to received/{path.name}"
