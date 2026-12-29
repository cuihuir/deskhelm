"""The Windows computer's Wi-Fi and Ethernet addresses for LAN pairing (ADR 0079).

Linux asks ``ip`` for the default routes. Windows has no such command, so
this reads the adapter table and keeps what a phone on the same network can
reach: a connected Wi-Fi or Ethernet adapter with a gateway and a private
IPv4 address. Hyper-V, WSL, VPN and other virtual adapters are left out.
"""

from __future__ import annotations

import ctypes
from dataclasses import dataclass
import socket

from deskhelm_web.lan import normalize_lan_host

_ETHERNET, _WIFI = 6, 71
_UP = 1
_INCLUDE_GATEWAYS = 0x80
_SKIP = 0x02 | 0x04 | 0x08  # anycast, multicast and DNS server lists
_OVERFLOW = 111
_MAX_BYTES = 1024 * 1024
_MAX_ADAPTERS = 256
_VIRTUAL = (
    "virtual", "hyper-v", "vethernet", "wsl", "vmware", "virtualbox", "vpn", "tap-", "tunnel", "wintun",
    "wireguard", "tailscale", "zerotier", "loopback", "bluetooth", "docker", "openvpn", "fortinet", "anyconnect",
)


@dataclass(frozen=True)
class Adapter:
    name: str
    description: str
    kind: int
    up: bool
    gateway: bool
    addresses: tuple[str, ...]


def choose(adapters: list[Adapter]) -> dict[str, str]:
    """The pairing candidates by address, each with its adapter's name."""
    found: dict[str, str] = {}
    for adapter in adapters:
        label = f"{adapter.name} {adapter.description}".lower()
        if (adapter.kind not in (_ETHERNET, _WIFI) or not adapter.up or not adapter.gateway
                or any(word in label for word in _VIRTUAL)):
            continue
        for address in adapter.addresses:
            try:
                found.setdefault(normalize_lan_host(address), adapter.name[:40] or "network")
            except ValueError:
                pass
    return found


class _SocketAddress(ctypes.Structure):
    _fields_ = [("address", ctypes.c_void_p), ("length", ctypes.c_int)]


class _Entry(ctypes.Structure):
    """The common head of a unicast or gateway address entry."""


_Entry._fields_ = [
    ("length", ctypes.c_ulong), ("flags", ctypes.c_ulong), ("next", ctypes.POINTER(_Entry)),
    ("address", _SocketAddress),
]


class _Adapter(ctypes.Structure):
    """IP_ADAPTER_ADDRESSES up to its first gateway."""


_Adapter._fields_ = [
    ("length", ctypes.c_ulong), ("index", ctypes.c_ulong), ("next", ctypes.POINTER(_Adapter)),
    ("adapter_name", ctypes.c_char_p), ("unicast", ctypes.POINTER(_Entry)),
    ("anycast", ctypes.c_void_p), ("multicast", ctypes.c_void_p), ("dns_server", ctypes.c_void_p),
    ("dns_suffix", ctypes.c_wchar_p), ("description", ctypes.c_wchar_p), ("friendly_name", ctypes.c_wchar_p),
    ("physical_address", ctypes.c_ubyte * 8), ("physical_address_length", ctypes.c_ulong),
    ("flags", ctypes.c_ulong), ("mtu", ctypes.c_ulong), ("kind", ctypes.c_ulong), ("status", ctypes.c_int),
    ("ipv6_index", ctypes.c_ulong), ("zone_indices", ctypes.c_ulong * 16), ("prefix", ctypes.c_void_p),
    ("transmit_speed", ctypes.c_uint64), ("receive_speed", ctypes.c_uint64),
    ("wins_server", ctypes.c_void_p), ("gateway", ctypes.POINTER(_Entry)),
]


def _ipv4(entry: ctypes.POINTER(_Entry)) -> list[str]:
    found = []
    while entry and len(found) < 64:
        location, length = entry.contents.address.address, entry.contents.address.length
        # sockaddr_in: family, port, then the four address bytes.
        if location and length >= 8:
            raw = ctypes.string_at(location, 8)
            if int.from_bytes(raw[:2], "little") == socket.AF_INET:
                found.append(socket.inet_ntoa(raw[4:8]))
        entry = entry.contents.next
    return found


def _adapters() -> list[Adapter]:
    table = ctypes.WinDLL("iphlpapi").GetAdaptersAddresses
    size = ctypes.c_ulong(16 * 1024)
    while True:
        buffer = ctypes.create_string_buffer(size.value)
        result = table(socket.AF_INET, _INCLUDE_GATEWAYS | _SKIP, None, buffer, ctypes.byref(size))
        if result != _OVERFLOW or size.value > _MAX_BYTES:
            break
    if result:
        raise OSError(result, "could not read the network adapters")
    found = []
    entry = ctypes.cast(buffer, ctypes.POINTER(_Adapter))
    while entry and len(found) < _MAX_ADAPTERS:
        adapter = entry.contents
        found.append(Adapter(
            adapter.friendly_name or "", adapter.description or "", adapter.kind, adapter.status == _UP,
            bool(_ipv4(adapter.gateway)), tuple(_ipv4(adapter.unicast)),
        ))
        entry = adapter.next
    return found


def lan_addresses() -> dict[str, str]:
    try:
        return choose(_adapters())
    except OSError:
        return {}
