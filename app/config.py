"""Shared protocol settings and theme."""

import sys
from pathlib import Path

UDP_PORT = 50000
TCP_PORT = 50001
BROADCAST_INTERVAL = 3
PEER_TIMEOUT = 10
IO_TIMEOUT = 20
APPROVAL_TIMEOUT = 60
CHUNK_SIZE = 64 * 1024
HEADER_LIMIT = 4096
# A one-file build extracts resources to a temporary directory deleted on exit.
APP_DIR = (Path(sys.executable).parent if getattr(sys, "frozen", False)
           else Path(__file__).resolve().parent.parent)
RECEIVED = APP_DIR / "received"

BASE = "#FFFFFF"
BG = "#F7F9FD"
CARD = "#EAF1FF"
LINE = "#E1E6EF"
ACCENT = "#2864EC"
HOVER = "#174FCE"
TEXT = "#172238"
MUTED = "#5D6D85"
GREEN = "#11B87A"
FONT = "Segoe UI"
