"""Display a short-lived LAN pairing QR in the controlling terminal."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
import ctypes
import ctypes.util
import json
from pathlib import Path
import shutil
import subprocess
import sys

from deskhelm_protocol.paths import default_socket_path
from deskhelm_web.lan import LanSurface, PAIR_CODE_LIFETIME_SECONDS, normalize_lan_host


def _default_host() -> str:
    try:
        raw = subprocess.check_output(
            ["ip", "-j", "-4", "route", "show"], stderr=subprocess.DEVNULL, timeout=3,
        )
        routes = json.loads(raw)
        defaults = {r.get("dev") for r in routes if r.get("dst") == "default"}
        candidates = set()
        for route in routes:
            if route.get("dev") in defaults and route.get("prefsrc"):
                try:
                    candidates.add(normalize_lan_host(route["prefsrc"]))
                except ValueError:
                    pass
        if len(candidates) == 1:
            return candidates.pop()
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    raise ValueError("could not choose a LAN address; pass --host with the computer's Wi-Fi or Ethernet IPv4")


class _QRcode(ctypes.Structure):
    _fields_ = [("version", ctypes.c_int), ("width", ctypes.c_int),
                ("data", ctypes.POINTER(ctypes.c_ubyte))]


def _python_qr_data(uri: bytes) -> tuple[int, bytes]:
    try:
        from segno import DataOverflowError, make_qr
    except ImportError as error:
        raise RuntimeError("install the DeskHelm pairing extra or libqrencode to display pairing codes") from error
    try:
        matrix = make_qr(uri, mode="byte", error="L", boost_error=False).matrix
    except DataOverflowError as error:
        raise RuntimeError("could not encode the pairing QR") from error
    return len(matrix), b"".join(matrix)


def _qr_data(uri: bytes) -> tuple[int, bytes]:
    library = ctypes.util.find_library("qrencode")
    if not library:
        return _python_qr_data(uri)
    try:
        lib = ctypes.CDLL(library)
    except OSError:
        return _python_qr_data(uri)
    lib.QRcode_encodeString8bit.argtypes = (ctypes.c_char_p, ctypes.c_int, ctypes.c_int)
    lib.QRcode_encodeString8bit.restype = ctypes.POINTER(_QRcode)
    lib.QRcode_free.argtypes = (ctypes.POINTER(_QRcode),)
    lib.QRcode_free.restype = None
    code = lib.QRcode_encodeString8bit(uri, 0, 0)
    if not code:
        raise RuntimeError("could not encode the pairing QR")
    try:
        width = code.contents.width
        if not 21 <= width <= 177:
            raise RuntimeError("invalid QR dimensions")
        return width, bytes(code.contents.data[:width * width])
    finally:
        lib.QRcode_free(code)


def _qr_rows(uri: str) -> list[str]:
    width, data = _qr_data(uri.encode("ascii"))

    def ink(x: int, y: int) -> int:
        return data[y * width + x] & 1 if 0 <= x < width and 0 <= y < width else 0

    # A half block gives square modules in a typical terminal. Keep a four-module quiet zone.
    glyphs = " ▀▄█"
    return [
        "".join(glyphs[ink(x, y) + 2 * ink(x, y + 1)] for x in range(-4, width + 4))
        for y in range(-4, width + 4, 2)
    ]


def _display(uri: str, host: str, port: int, status: str = "") -> None:
    rows = _qr_rows(uri)
    size = shutil.get_terminal_size()
    print("\033[2J\033[H", end="")
    label = f"  ·  {status}" if status else ""
    print(f"DeskHelm  {host}:{port}  ·  scan within {PAIR_CODE_LIFETIME_SECONDS}s{label}")
    if size.columns < len(rows[0]) + 1 or size.lines < len(rows) + 3:
        print(f"Enlarge the terminal to {len(rows[0]) + 1} columns × {len(rows) + 3} rows and press Enter.")
    else:
        for row in rows:
            print(f"\033[38;2;0;0;0;48;2;255;255;255m{row}\033[0m")
    print("Enter: new QR | link: show pairing URI | list | revoke ID | q")


@contextmanager
def _pairing_screen() -> Iterator[None]:
    print("\033[?1049h", end="", flush=True)
    try:
        yield
    finally:
        print("\033[0m\033[?1049l", end="", flush=True)


def _new_qr(web: LanSurface, status: str = "") -> str:
    uri = web.issue_pairing()
    _display(uri, *web.pairing_address, status=status)
    return uri


def _pairing_command(web: LanSurface, command: str, uri: str | None) -> None:
    if command == "link":
        print(uri if uri is not None else "Pairing is unavailable.")
    elif command == "list":
        print("\n".join(web.list_devices()) or "No paired devices.")
    elif command.startswith("revoke "):
        print("Revoked." if web.revoke(command[7:].strip()) else "Unknown device ID.")
    else:
        print("Enter: new QR | link | list | revoke ID | q")


def _launch_projects_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--launch-project", action="append", default=[], metavar="ID=/ABSOLUTE/DIRECTORY",
                        help="allow paired devices to start a native host here (repeatable)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="deskhelm pair", description="Pair the Android operator over local Wi-Fi.")
    parser.add_argument("--host", help="LAN IPv4 address of this computer (defaults to the default route)")
    parser.add_argument("--port", type=int, default=8767, help="LAN HTTPS port (default 8767)")
    parser.add_argument("--socket", type=Path, help="Bridge socket")
    _launch_projects_argument(parser)
    args = parser.parse_args(argv)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error("open an interactive terminal to show the pairing QR")
    try:
        host = _default_host() if args.host is None else normalize_lan_host(args.host)
        web = LanSurface(args.socket or default_socket_path(), host=host, port=args.port,
                         launch_projects=args.launch_project)
        web.start()
        try:
            with _pairing_screen():
                uri = _new_qr(web)
                while (command := input("> ").strip()) != "q":
                    if not command:
                        uri = _new_qr(web)
                    else:
                        _pairing_command(web, command, uri)
        except (EOFError, KeyboardInterrupt):
            pass
        finally:
            web.close()
    except (OSError, RuntimeError, ValueError) as error:
        print(f"deskhelm pair: {error}", file=sys.stderr)
        return 1
    return 0
