"""One Linux listener owner per Bridge, with one replaceable terminal."""

from __future__ import annotations

import argparse
from contextlib import ExitStack, redirect_stdout
import errno
from hashlib import sha256
import io
import json
import os
from pathlib import Path
import select
import shutil
import socket
import struct
import subprocess
import sys
from threading import Event

from deskhelm_host.bridge_process import ensure_bridge
from deskhelm_protocol.paths import default_socket_path

from . import discovery
from .link import _POLL_SECONDS, _stop_signals
from .pair import _choose_host, _pairing_screen

_LIMIT = 128 * 1024


def _address(path: Path) -> bytes:
    # Abstract sockets disappear on the last close, even after a crash. The
    # name is public; verify the kernel's peer uid in BOTH directions.
    digest = sha256(os.fsencode(path.resolve())).hexdigest()
    return f"\0deskhelm-serve-{os.getuid()}-{digest}".encode()


def _local(peer: socket.socket) -> bool:
    creds = peer.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, struct.calcsize("3i"))
    return struct.unpack("3i", creds)[1] == os.getuid()


def _send(peer: socket.socket, data: bytes) -> None:
    if len(data) > _LIMIT or peer.send(data) != len(data):
        raise OSError("connection console message too long")


def _open(args: argparse.Namespace) -> tuple[socket.socket, subprocess.Popen | None]:
    address = _address(args.socket)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
        try:
            listener.bind(address)
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            peer = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
            try:
                peer.settimeout(2)
                peer.connect(address)
                if not _local(peer):
                    raise RuntimeError("连接管理服务属于其他用户。")
                return peer, None
            except BaseException:
                peer.close()
                raise

        # Bind before selecting a network. Concurrent
        # starts queue here and can never create a second set of listeners.
        listener.listen(4)
        args.remember_host = False
        args.lan_error = ""
        if not args.no_lan and args.host is None:
            try:
                args.host, args.remember_host = _choose_host(args.socket)
                args.no_lan = args.host is None
            except (OSError, ValueError) as error:
                args.lan_error = ("未找到局域网地址，启动时用 --host 指定电脑的 Wi-Fi 或以太网 IPv4"
                                  if isinstance(error, ValueError) else error.strerror or "无法读取网络配置")
                args.no_lan = True
        peer, child = socket.socketpair(type=socket.SOCK_SEQPACKET)
        try:
            with child:
                _send(peer, json.dumps(vars(args), default=str).encode())
                process = subprocess.Popen(
                    [sys.executable, "-I", "-m", __name__, str(listener.fileno()), str(child.fileno())],
                    pass_fds=(listener.fileno(), child.fileno()), start_new_session=True, cwd="/",
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            return peer, process
        except BaseException:
            peer.close()
            raise


def _message(command: str) -> bytes:
    compact = os.environ.get("TERM") == "xterm-kitty" or bool(os.environ.get("KITTY_WINDOW_ID"))
    return json.dumps([command, *shutil.get_terminal_size(), compact]).encode()


def _interact(peer: socket.socket, options: str) -> tuple[int, str]:
    peer.settimeout(2)
    _send(peer, _message(options))
    ready = False
    with _pairing_screen():
        while True:
            readable, _, _ = select.select([peer, sys.stdin] if ready else [peer], [], [], None if ready else 30)
            if not readable:
                return 1, "连接服务启动超时。请重新运行 deskhelm。"
            if peer in readable:
                data = peer.recv(_LIMIT)
                kind, _, body = data.partition(b" ")
                if kind == b"done":
                    return 0, body.decode()
                if kind == b"error":
                    return 1, body.decode()
                if kind != b"screen":
                    return 1, "连接管理已断开。请重新运行 deskhelm。"
                sys.stdout.buffer.write(body)
                sys.stdout.flush()
                ready = True
            if sys.stdin in readable:
                # Read a canonical terminal line, without buffering the next
                # action in TextIOWrapper when several lines are pasted.
                line = os.read(sys.stdin.fileno(), 4096)
                if not line:
                    return 0, "服务仍在运行。输入 deskhelm 返回连接管理。"
                command = line.strip()
                _send(peer, _message(command.decode("ascii") if len(command) <= 2 and command.isascii() else "?"))


def connect(args: argparse.Namespace) -> int:
    # A detached connection menu can outlive either local service. Check on
    # every attachment, before taking over the menu or prompting for a network.
    if args.socket == default_socket_path():
        if discovery.manage(quiet=True):
            return 1
    else:
        # Native terminal discovery belongs only to the user's default Bridge.
        ensure_bridge(args.socket)
    options = args.options
    peer, process = _open(args)
    with peer:
        try:
            result, notice = _interact(peer, options)
        except KeyboardInterrupt:
            result, notice = 0, "服务仍在运行。输入 deskhelm 返回连接管理。"
    if notice:
        print(notice, file=sys.stderr if result else sys.stdout)
    if process is not None:
        process.poll()
    return result


def _receive(peer: socket.socket) -> tuple[str, tuple[os.terminal_size, bool]]:
    data = peer.recv(512)
    if not data:
        raise EOFError
    command, width, height, compact = json.loads(data)
    if (not isinstance(command, str) or type(width) is not int or type(height) is not int
            or type(compact) is not bool):
        raise ValueError
    return command, (os.terminal_size((width, height)), compact)


def _finish(peer: socket.socket, notice: str, *, error: bool = False) -> None:
    with peer:
        try:
            _send(peer, (b"error " if error else b"done ") + notice.encode())
        except OSError:
            pass


def _manage(listener: socket.socket, peer: socket.socket, args: argparse.Namespace, stop: Event) -> None:
    from .serve import _Console, _failure

    console = _Console()
    peer.settimeout(2)
    with ExitStack() as services:
        _, console.screen = _receive(peer)
        console.start(args, services)
        if not (console.web or console.lan or console.relays.forwards):
            reasons = "\n".join(f"{name}: {reason}" for name, reason in (*console.status.items(), ("relay", console.relays.summary())))
            _finish(peer, reasons + "\n如果旧版或独立入口仍在运行，请先在原终端退出，再运行 deskhelm。",
                    error=True)
            return
        redraw = True
        while not stop.is_set():
            try:
                if peer is not None:
                    with redirect_stdout(io.StringIO()) as output:
                        if redraw:
                            console._switch("web")
                            redraw = False
                        else:
                            console.tick()
                    if output.tell():
                        _send(peer, b"screen " + output.getvalue().encode())
                ready = select.select([listener, peer] if peer else [listener], [], [], _POLL_SECONDS)[0]
                if listener in ready:
                    new, _ = listener.accept()
                    new.settimeout(1)
                    try:
                        if not _local(new):
                            new.close()
                            continue
                        options, screen = _receive(new)
                    except (EOFError, OSError, TypeError, ValueError):
                        new.close()
                        continue
                    if options and options != args.options:
                        _finish(new, "服务已在运行，未改动配置。输入 deskhelm 打开管理页。"
                                "如需换参数，先在管理页输入 q 停止服务。", error=True)
                        continue
                    if peer is not None:
                        _finish(peer, "已在另一个终端打开连接管理。")
                    peer, console.screen, redraw = new, screen, True
                    continue
                if peer is None or peer not in ready:
                    continue
                command, console.screen = _receive(peer)
                if command == "q":
                    break
                if command == "0" and not console.in_submenu:
                    _finish(peer, "服务仍在运行。输入 deskhelm 返回连接管理。")
                    peer = None
                    console.detach()
                    continue
                with redirect_stdout(io.StringIO()) as output:
                    try:
                        console._command(command)
                    except (OSError, RuntimeError, ValueError) as error:
                        print(_failure(error))
                        print("> ", end="", flush=True)
                _send(peer, b"screen " + output.getvalue().encode())
            except (EOFError, OSError, TypeError, ValueError):
                if peer is not None:
                    peer.close()
                    peer = None
                    console.detach()
    listener.close()
    if peer is not None:
        _finish(peer, "已停止连接服务。Agent 会话保持运行。")


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[1])) as server, socket.socket(fileno=int(sys.argv[2])) as first:
        config = argparse.Namespace(**json.loads(first.recv(_LIMIT)))
        config.socket = Path(config.socket)
        with _stop_signals() as stopping:
            try:
                _manage(server, first, config, stopping)
            except (OSError, RuntimeError, ValueError) as error:
                _finish(first, str(error), error=True)
