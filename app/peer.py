"""A nearby LAN Drop instance."""

from dataclasses import dataclass
from ipaddress import IPv4Address


@dataclass(frozen=True)
class Peer:
    """Track a peer by source IP and monotonic heartbeat time."""

    name: str
    ip: str
    last_seen: float
    instance: str = ''
    alternatives: tuple[str, ...] = ()


FIRST = ("Mochi Honey Sunny Cozy Peach Boba Mint Berry Cookie Cocoa Jelly Maple Misty Tiny Fluffy Happy "
         "Poppy Mango Pink Snowy Sugar Lucky Fuzzy Pebble Cherry Toffee Minty Bubble Daisy Muffin Cloudy Biscuit").split()
LAST = ("Panda Otter Bunny Kitty Duck Fox Pup Bear Cub Koala Finch Owl Mouse Seal Whale Chick "
        "Bee Frog Puff Lamb Gecko Kiwi Robin Pug Cat Sloth Dove Fawn Piggy Hammy Pony Turtle").split()


def nickname(index: int) -> str:
    return f"{FIRST[index // len(LAST) % len(FIRST)]} {LAST[index % len(LAST)]}"


def display_name(advertised: str, ip: str) -> str:
    """Older versions send a hostname. Give those peers a repeatable local alias."""
    first, _, last = advertised.partition(" ")
    if first in FIRST and last in LAST:
        return advertised
    return nickname(int(IPv4Address(ip)) * 317)
