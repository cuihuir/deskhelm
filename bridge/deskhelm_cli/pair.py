"""Display a short-lived LAN pairing QR in the controlling terminal."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
import ctypes
import ctypes.util
import json
import os
from pathlib import Path
import select
import shutil
import subprocess
import sys

from deskhelm_protocol import local
from deskhelm_protocol.language import tr
from deskhelm_protocol.paths import default_socket_path
from deskhelm_web.directories import launch_arguments
from deskhelm_web.lan import LanSurface, PAIR_CODE_LIFETIME_SECONDS, normalize_lan_host
from deskhelm_web.preferences import save_preference, web_port_path


def menu(*labels: str, first: int = 1, back: str = "") -> str:
    """All connection menus use one choice per row, with exit last."""
    rows = [f" {number:2}  {label}" for number, label in enumerate(labels, first)]
    if back:
        rows.append(f"  0  {back}")
    rows.append(tr("  q  退出"))
    return "\n".join(rows)


PAIR_ACTIONS = (tr("配对链接"), tr("管理设备"), tr("刷新二维码"))
PAIR_CONTROLS = menu(*PAIR_ACTIONS)


def _lan_addresses() -> dict[str, str]:
    if local.WINDOWS:
        from .windows_net import lan_addresses

        return lan_addresses()
    try:
        raw = subprocess.check_output(
            ["ip", "-j", "-4", "route", "show"], stderr=subprocess.DEVNULL, timeout=3,
        )
        routes = json.loads(raw)
        defaults = {r.get("dev") for r in routes if r.get("dst") == "default" and r.get("dev")}
        candidates = {}
        for route in routes:
            if route.get("dev") in defaults and route.get("prefsrc"):
                try:
                    candidates[normalize_lan_host(route["prefsrc"])] = route["dev"]
                except ValueError:
                    pass
        return candidates
    except (OSError, ValueError, subprocess.SubprocessError):
        pass
    return {}


def lan_choice(socket_path: Path) -> tuple[str, dict[str, str]]:
    """The address to listen on, empty when the user must choose, and the candidates."""
    path = web_port_path(socket_path).with_name("lan-host")
    addresses = _lan_addresses()
    if not addresses:
        raise ValueError("could not find a LAN address; pass --host with the computer's Wi-Fi or Ethernet IPv4")
    try:
        with path.open(encoding="ascii") as saved:
            previous = saved.read(17).strip()
    except (OSError, UnicodeError):
        previous = ""
    if previous in addresses:
        return previous, addresses
    if len(addresses) == 1 and not previous:
        return next(iter(addresses)), addresses
    return "", addresses


def _choose_host(socket_path: Path) -> tuple[str | None, bool]:
    host, addresses = lan_choice(socket_path)
    if host:
        return host, False
    print(tr("选择与手机同一网络的地址，成功后会记住选择。"))
    options = list(addresses)[:99]
    print(menu(*(f"{address}  {addresses[address]!r}" for address in options), back=tr("跳过")))
    while True:
        choice = input(tr("选择编号 > ")).strip()
        if choice == "q":
            raise EOFError
        if choice == "0":
            return None, False
        if _number(choice, len(options)):
            return options[int(choice) - 1], True


def start_lan(socket_path: Path, host: str | None, port: int, projects: list[str],
              roots: list[str], *, remember: bool = False) -> LanSurface | None:
    preference = web_port_path(socket_path).with_name("lan-host")
    if host is None:
        host, remember = _choose_host(socket_path)
        if host is None:
            return None
    else:
        host = normalize_lan_host(host)
    web = LanSurface(socket_path, host=host, port=port, launch_projects=projects, launch_roots=roots)
    web.start()
    if remember:
        try:
            save_preference(preference, host)
        except OSError:
            print(tr("未能保存 LAN 地址，本次仍可使用。"), file=sys.stderr)
    return web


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


def _octants() -> str:
    # Unicode 16 block octants use a 2×4, row-major bitmap. The contiguous
    # range U+1CD00..U+1CDE5 skips shapes already encoded in other blocks.
    existing = {
        0x00: " ", 0x01: "\U0001cea8", 0x02: "\U0001ceab", 0x03: "\U0001fb82",
        0x05: "▘", 0x0a: "▝", 0x0f: "▀", 0x14: "\U0001fbe6", 0x28: "\U0001fbe7",
        0x3f: "\U0001fb85", 0x40: "\U0001cea3", 0x50: "▖", 0x55: "▌", 0x5a: "▞",
        0x5f: "▛", 0x80: "\U0001cea0", 0xa0: "▗", 0xa5: "▚", 0xaa: "▐", 0xaf: "▜",
        0xc0: "▂", 0xf0: "▄", 0xf5: "▙", 0xfa: "▟", 0xfc: "▆", 0xff: "█",
    }
    remaining = iter(range(0x1cd00, 0x1cde6))
    return "".join(existing[bits] if bits in existing else chr(next(remaining)) for bits in range(256))


_OCTANTS = _octants()


def _qr_rows(uri: str, *, compact: bool = True) -> list[str]:
    width, data = _qr_data(uri.encode("ascii"))

    def ink(x: int, y: int) -> int:
        return data[y * width + x] & 1 if 0 <= x < width and 0 <= y < width else 0

    # Pack the original modules losslessly, including the four-module quiet
    # zone. Unused bits in the final cell are white.
    columns, lines, glyphs = (2, 4, _OCTANTS) if compact else (1, 2, " ▀▄█")

    def cell(x: int, y: int) -> str:
        bits = sum(ink(x + dx, y + dy) << (columns * dy + dx)
                   for dy in range(lines) for dx in range(columns))
        return glyphs[bits]

    return [
        "".join(cell(x, y) for x in range(-4, width + 4, columns))
        for y in range(-4, width + 4, lines)
    ]


def _display(uri: str, host: str, port: int, status: str = "", *, controls: str = PAIR_CONTROLS,
             overlay: str = "", screen: tuple[os.terminal_size, bool] | None = None) -> None:
    # Kitty draws octants itself. Retain half blocks for terminals whose
    # fonts may lack these Unicode 16 characters.
    if screen is None:
        size = shutil.get_terminal_size()
        compact = os.environ.get("TERM") == "xterm-kitty" or bool(os.environ.get("KITTY_WINDOW_ID"))
    else:
        size, compact = screen
    rows = _qr_rows(uri, compact=compact)
    print("\033[2J\033[H", end="")
    label = f"  ·  {status}" if status else ""
    hint = tr("按回车刷新") if overlay else tr("{n} 秒内扫码", n=PAIR_CODE_LIFETIME_SECONDS)
    heading = f"DeskHelm{label}  ·  {host}:{port}  ·  {hint}"
    if size.columns < 64:
        heading = tr("{network}配对  ·  {hint}", network=status or tr("局域网"), hint=hint)
    print(heading)
    lines = len(rows) + 3 + controls.count("\n")
    if size.columns < len(rows[0]) + 1 or size.lines < lines:
        print(tr("{overlay}  请将终端放大到至少 {n} 列 × {lines} 行，再按回车。", overlay=overlay, n=len(rows[0]) + 1, lines=lines))
    else:
        middle = len(rows) // 2
        ink = "160;160;160" if overlay else "0;0;0"
        for index, row in enumerate(rows):
            if overlay and abs(index - middle) <= 1:
                # The status labels are full-width Chinese characters.
                text = overlay if index == middle else ""
                space = len(row) - 2 * len(text)
                banner = " " * (space // 2) + text + " " * (space - space // 2)
                print(f"\033[1;38;2;255;255;255;48;2;80;80;80m{banner}\033[0m")
            else:
                print(f"\033[38;2;{ink};48;2;255;255;255m{row}\033[0m")
    print(controls)


@contextmanager
def _pairing_screen() -> Iterator[None]:
    print("\033[?1049h", end="", flush=True)
    try:
        yield
    finally:
        print("\033[0m\033[?1049l", end="", flush=True)


class PairingView:
    """Redraw a spent or expired offer once, without issuing a replacement."""

    def __init__(self, web: LanSurface, label: str, controls: str = PAIR_CONTROLS,
                 *, screen: tuple[os.terminal_size, bool] | None = None) -> None:
        self.screen = screen
        self.web = web
        self.label = label
        self.controls = controls
        self.uri = web.issue_pairing()
        self.offer = web.pairing_offer
        self.overlay = ""
        self._draw()

    def _draw(self) -> None:
        try:
            _display(self.uri, *self.web.pairing_address, self.label, controls=self.controls,
                     overlay=self.overlay, screen=self.screen)
        except (OSError, RuntimeError, ValueError):
            print("\033[2J\033[H" + (self.overlay or tr("二维码不可用，请选择配对链接。")))
            print(self.controls)

    def update(self) -> None:
        if self.overlay:
            return
        state = self.web.pairing_status(self.offer)
        if state != "pending":
            self.overlay = tr("已过期") if state == "expired" else tr("已失效")
            self._draw()
            print("> ", end="", flush=True)

    def close(self) -> None:
        self.web.clear_pairing(self.offer)

    def show_link(self) -> None:
        self.update()
        print(tr("配对码{overlay}，按回车刷新。", overlay=self.overlay) if self.overlay else self.uri)


def _number(choice: str, count: int) -> bool:
    return len(choice) <= 2 and choice.isascii() and choice.isdigit() and 1 <= int(choice) <= count


class DeviceMenu:
    """Keep selections tied to the device IDs actually displayed."""

    def __init__(self, web: LanSurface) -> None:
        self.web = web
        self.devices = web.list_devices()
        self.selected: str | None = None
        print("\033[2J\033[H" + tr("已配对设备"))
        if self.devices:
            print(tr("输入要取消配对的设备编号。"))
        else:
            print(tr("暂无已配对设备。"))
        print(menu(*self.devices, back=tr("返回")))

    def finished(self, command: str) -> bool:
        if command == "0" or not command:
            return True
        if self.selected is not None:
            if command == "1":
                result = tr("已取消配对。") if self.web.revoke(self.selected) else tr("该设备已不在列表中。")
                print(f"\033[2J\033[H{result}")
                self.selected = None
                self.devices = []
                print(menu(back=tr("返回")))
                return False
            print(tr("请选择列表中的编号。"))
        elif _number(command, len(self.devices)):
            self.selected = self.devices[int(command) - 1]
            print("\033[2J\033[H" + tr("取消设备 {selected} 的配对？", selected=self.selected))
            print(menu(tr("确认取消配对"), back=tr("返回")))
        else:
            print(tr("请选择列表中的编号。"))
        return False


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="deskhelm pair", description="Pair the Android operator over local Wi-Fi.")
    parser.add_argument("--host", help="LAN IPv4 address of this computer (defaults to the default route)")
    parser.add_argument("--port", type=int, default=8767, help="LAN HTTPS port (default 8767)")
    parser.add_argument("--socket", type=Path, help="Bridge socket")
    launch_arguments(parser)
    args = parser.parse_args(argv)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error("open an interactive terminal to show the pairing QR")
    try:
        web = start_lan(args.socket or default_socket_path(), args.host, args.port,
                        args.launch_project, args.launch_root)
        if web is None:
            return 0
        try:
            with _pairing_screen():
                qr = PairingView(web, tr("局域网"))
                devices = None
                print("> ", end="", flush=True)
                while True:
                    if devices is None:
                        qr.update()
                    if not select.select([sys.stdin], [], [], 0.2)[0]:
                        continue
                    command = input().strip()
                    if command == "q":
                        break
                    if devices is not None:
                        if devices.finished(command):
                            devices = None
                            qr = PairingView(web, tr("局域网"))
                    elif command in ("", "3"):
                        qr = PairingView(web, tr("局域网"))
                    elif command == "1":
                        qr.show_link()
                    elif command == "2":
                        web.clear_pairing()
                        devices = DeviceMenu(web)
                    else:
                        print(PAIR_CONTROLS)
                    print("> ", end="", flush=True)
        except (EOFError, KeyboardInterrupt):
            pass
        finally:
            web.close()
    except (EOFError, KeyboardInterrupt):
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(f"deskhelm pair: {error}", file=sys.stderr)
        return 1
    return 0
