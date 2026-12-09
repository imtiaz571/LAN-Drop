"""Discover peers with small, periodic IPv4 broadcasts."""

import socket
import time
import uuid
from collections.abc import Callable
from dataclasses import replace
from threading import Event

from PySide6.QtNetwork import QNetworkInterface

from .config import BROADCAST_INTERVAL, PEER_TIMEOUT, UDP_PORT
from .peer import Peer, display_name


def broadcast_targets() -> set[str]:
    """Refresh directed broadcasts as Ethernet and Wi-Fi come and go."""
    targets = {"255.255.255.255"}
    flags = QNetworkInterface.InterfaceFlag
    required = flags.IsUp | flags.IsRunning | flags.CanBroadcast
    for interface in QNetworkInterface.allInterfaces():
        if interface.flags() & required != required or interface.flags() & flags.IsLoopBack:
            continue
        for entry in interface.addressEntries():
            if not entry.broadcast().isNull() and 0 < entry.prefixLength() < 31:
                targets.add(entry.broadcast().toString())
    return targets


def devices(routes: dict[str, Peer]) -> list[Peer]:
    """Keep the first live address primary and group other routes by app instance."""
    result: dict[str, Peer] = {}
    for route in routes.values():
        primary = result.get(route.instance)
        if primary is None:
            result[route.instance] = route
        else:
            result[route.instance] = replace(primary, alternatives=primary.alternatives + (route.ip,))
    return list(result.values())


def discover(name: str, changed: Callable[[list[Peer]], None],
             error: Callable[[str], None], stop: Event) -> None:
    """Announce presence and publish snapshots only when membership or names change."""
    # UDP reaches unknown neighbors without a connection. Repetition covers packet loss.
    identity = uuid.uuid4().hex
    beacon = f"LANDROP/1 {identity} {name}".encode()
    peers: dict[str, Peer] = {}
    next_send = 0.0
    failed = False
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
            sock.bind(("", UDP_PORT))
            sock.settimeout(0.25)
            while not stop.is_set():
                now = time.monotonic()
                if now >= next_send:
                    next_send = now + BROADCAST_INTERVAL
                    sent = False
                    message = 'No available network.'
                    for target in broadcast_targets():
                        try:
                            sock.sendto(beacon, (target, UDP_PORT))
                            sent = True
                        except OSError as exc:
                            message = str(exc)
                    if not sent and not failed:
                        error(f"Cannot broadcast: {message}")
                    failed = not sent

                expired = [ip for ip, p in peers.items() if now - p.last_seen >= PEER_TIMEOUT]
                for ip in expired:
                    del peers[ip]
                if expired:
                    changed(devices(peers))

                try:
                    data, (ip, _) = sock.recvfrom(1024)
                    tag, uid, user = data.decode().split(" ", 2)
                except (TimeoutError, ValueError, ConnectionResetError):
                    continue
                if (tag != "LANDROP/1" or uid == identity or len(uid) != 32
                        or not user.strip() or len(user) > 64 or not user.isprintable()):
                    continue
                user = display_name(user, ip)
                previous = peers.get(ip)
                peers[ip] = Peer(user, ip, time.monotonic(), uid)
                if previous is None or previous.name != user or previous.instance != uid:
                    changed(devices(peers))
    except OSError as exc:
        error(f"Discovery unavailable on UDP {UDP_PORT}: {exc}")
