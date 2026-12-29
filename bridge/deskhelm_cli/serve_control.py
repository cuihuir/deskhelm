"""One listener owner per Bridge, with one replaceable terminal.

Linux names the service by an abstract datagram socket and checks the peer's
uid. Windows has neither, so there the service publishes a local endpoint in
the runtime directory, both ends prove that they can read it, and each
message is one bounded line of JSON (ADR 0079).
"""

from __future__ import annotations

import argparse
from collections.abc import Callable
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
import time

from deskhelm_host.bridge_process import ensure_bridge
from deskhelm_protocol import local
from deskhelm_protocol.language import tr
from deskhelm_protocol.local import LocalListener, connect_local, lock_file
from deskhelm_protocol.paths import default_socket_path, runtime_directory

from . import codex_desktop, discovery
from .link import _POLL_SECONDS, _stop_signals
from .pair import _choose_host, _pairing_screen
from .serve_manage import REQUEST_LIMIT, Management

_LIMIT = 128 * 1024
_SPAWN_SECONDS = 20
_FIRST_SECONDS = 30


class _Lines:
    """A stream peer that sends and receives whole messages, as a datagram socket does.

    Requests and replies are JSON already. A notice becomes a JSON string, so
    no message holds a newline. Nothing is buffered here: a second message
    stays in the socket, where select finds it.
    """

    def __init__(self, peer: socket.socket) -> None:
        self._peer = peer

    def fileno(self) -> int:
        return self._peer.fileno()

    def settimeout(self, seconds: float | None) -> None:
        self._peer.settimeout(seconds)

    def close(self) -> None:
        self._peer.close()

    def __enter__(self) -> _Lines:
        return self

    def __exit__(self, *details: object) -> None:
        self.close()

    def send(self, data: bytes) -> int:
        line = data if data[:1] in (b"{", b"[") else json.dumps(data.decode()).encode()
        self._peer.sendall(line + b"\n")
        return len(data)

    def recv(self, limit: int) -> bytes:
        """One message of at most ``limit`` bytes; longer ones come back cut. Empty: the peer left."""
        line = b""
        while len(line) < limit:
            seen = self._peer.recv(limit - len(line), socket.MSG_PEEK)
            end = seen.find(b"\n")
            taken = self._peer.recv(len(seen) if end < 0 else end + 1) if seen else b""
            if not taken:
                return b""
            line += taken
            if line.endswith(b"\n"):
                line = line[:-1]
                return json.loads(line).encode() if line[:1] == b'"' else line
        return line


def _endpoint(path: Path) -> Path:
    digest = sha256(os.fsencode(path.resolve())).hexdigest()
    return runtime_directory() / f"serve-{digest[:32]}.sock"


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


def _attach_endpoint(path: Path) -> _Lines:
    endpoint = _endpoint(path)
    try:
        return _Lines(connect_local(endpoint, 2))
    except (OSError, ValueError) as error:
        # Only the lock says whether a service runs: a crash leaves its file behind.
        try:
            os.close(lock_file(endpoint.with_suffix(".lock")))
        except BlockingIOError:
            raise OSError(tr("连接服务正在启动或没有回应。")) from error
        except OSError:
            pass
        raise ConnectionRefusedError from None


def attach(path: Path) -> socket.socket | _Lines:
    """Connect to a running service of this user. ConnectionRefusedError means none runs."""
    if local.LOOPBACK:
        return _attach_endpoint(path)
    peer = socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET)
    try:
        peer.settimeout(2)
        peer.connect(_address(path))
        if not _local(peer):
            raise RuntimeError(tr("连接管理服务属于其他用户。"))
        return peer
    except BaseException:
        peer.close()
        raise


def _choose_lan(args: argparse.Namespace, choose: Callable[[Path], tuple[str | None, bool]] | None) -> None:
    args.remember_host = False
    args.lan_error = ""
    if not args.no_lan and args.host is None:
        try:
            args.host, args.remember_host = (choose or _choose_host)(args.socket)
            args.no_lan = args.host is None
        except (OSError, ValueError) as error:
            args.lan_error = (tr("未找到局域网地址，启动时用 --host 指定电脑的 Wi-Fi 或以太网 IPv4")
                              if isinstance(error, ValueError) else error.strerror or tr("无法读取网络配置"))
            args.no_lan = True


def _spawn(config: bytes) -> subprocess.Popen:
    """Start the detached service without descriptor passing. It takes its settings from stdin."""
    directory = runtime_directory()
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    process = subprocess.Popen(
        # -P keeps the working directory off the import path.
        [sys.executable, "-P", "-m", __name__], cwd=directory,
        stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        # Windows: no console window, and no Ctrl-C meant for the caller.
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0),
    )
    try:
        with process.stdin:
            process.stdin.write(config)
    except OSError:
        pass
    return process


def _open_endpoint(args: argparse.Namespace, choose: Callable[[Path], tuple[str | None, bool]] | None,
                   ) -> tuple[_Lines, subprocess.Popen | None]:
    try:
        return _attach_endpoint(args.socket), None
    except ConnectionRefusedError:
        pass
    # Concurrent starts cannot queue on a bound name here. Each spawns a
    # service, the lock lets one of them serve, and every caller attaches to it.
    _choose_lan(args, choose)
    process = _spawn(json.dumps(vars(args), default=str).encode())
    deadline = time.monotonic() + _SPAWN_SECONDS
    while True:
        stopped = process.poll() is not None
        try:
            return _attach_endpoint(args.socket), process
        except OSError:
            if stopped or time.monotonic() >= deadline:
                raise RuntimeError(tr("连接服务未能启动。")) from None
        time.sleep(0.05)


def _open(args: argparse.Namespace, choose: Callable[[Path], tuple[str | None, bool]] | None = None,
          ) -> tuple[socket.socket | _Lines, subprocess.Popen | None]:
    if local.LOOPBACK:
        return _open_endpoint(args, choose)
    address = _address(args.socket)
    with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
        try:
            listener.bind(address)
        except OSError as error:
            if error.errno != errno.EADDRINUSE:
                raise
            return attach(args.socket), None

        # Bind before selecting a network. Concurrent
        # starts queue here and can never create a second set of listeners.
        listener.listen(4)
        _choose_lan(args, choose)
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
                return 1, tr("连接服务启动超时。请重新运行 deskhelm。")
            if peer in readable:
                data = peer.recv(_LIMIT)
                kind, _, body = data.partition(b" ")
                if kind == b"done":
                    return 0, body.decode()
                if kind == b"error":
                    return 1, body.decode()
                if kind != b"screen":
                    return 1, tr("连接管理已断开。请重新运行 deskhelm。")
                sys.stdout.buffer.write(body)
                sys.stdout.flush()
                ready = True
            if sys.stdin in readable:
                # Read a canonical terminal line, without buffering the next
                # action in TextIOWrapper when several lines are pasted.
                line = os.read(sys.stdin.fileno(), 4096)
                if not line:
                    return 0, tr("服务仍在运行。输入 deskhelm 返回连接管理。")
                command = line.strip()
                _send(peer, _message(command.decode("ascii") if len(command) <= 2 and command.isascii() else "?"))


def ensure_local(path: Path) -> bool:
    """Start the Bridge and, for the user's default one, native discovery."""
    if path == default_socket_path() and discovery.SUPPORTED:
        return discovery.manage(quiet=True) == 0
    # Native terminal discovery belongs only to the user's default Bridge.
    ensure_bridge(path)
    if path == default_socket_path() and codex_desktop.supported():
        codex_desktop.ensure(path)
    return True


def connect(args: argparse.Namespace) -> int:
    # A detached connection menu can outlive either local service. Check on
    # every attachment, before taking over the menu or prompting for a network.
    if not ensure_local(args.socket):
        return 1
    options = args.options
    peer, process = _open(args)
    with peer:
        try:
            result, notice = _interact(peer, options)
        except KeyboardInterrupt:
            result, notice = 0, tr("服务仍在运行。输入 deskhelm 返回连接管理。")
    if notice:
        print(notice, file=sys.stderr if result else sys.stdout)
    if process is not None:
        process.poll()
    return result


def _receive(peer: socket.socket) -> tuple[str, tuple[os.terminal_size, bool]] | dict:
    """One terminal line, or a structured request from the desktop manager."""
    data = peer.recv(REQUEST_LIMIT + 1)
    if not data:
        raise EOFError
    if len(data) > REQUEST_LIMIT:
        raise ValueError
    message = json.loads(data)
    if isinstance(message, dict):
        return message
    command, width, height, compact = message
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


def _accept(listener: socket.socket | LocalListener) -> socket.socket | _Lines | None:
    """A new peer of this user, or None for anyone else."""
    if isinstance(listener, LocalListener):
        new, _ = listener.socket.accept()
        if listener.admit(new, 1):
            new.settimeout(1)
            return _Lines(new)
    else:
        new, _ = listener.accept()
        new.settimeout(1)
        try:
            if _local(new):
                return new
        except OSError:
            pass
    new.close()
    return None


def _manage(listener: socket.socket | LocalListener, peer: socket.socket | _Lines, args: argparse.Namespace,
            stop: Event) -> None:
    from .serve import _Console, _failure

    console = _Console()
    source = listener.socket if isinstance(listener, LocalListener) else listener
    peer.settimeout(2)
    with ExitStack() as services:
        first = _receive(peer)
        if not isinstance(first, dict):
            console.screen = first[1]
        console.start(args, services)
        if not (console.web or console.lan or console.relays.forwards):
            reasons = "\n".join(f"{name}: {reason}" for name, reason in (*console.status.items(), ("relay", console.relays.summary())))
            _finish(peer, reasons + tr("\n如果旧版或独立入口仍在运行，请先在原终端退出，再运行 deskhelm。"),
                    error=True)
            return
        management = Management(console, args.socket, _failure)
        services.callback(management.close)
        if isinstance(first, dict):
            management.serve(peer, first)
            peer = None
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
                            if management.roots_changed:
                                console.replace_roots()
                            if management.remote_changed:
                                console.replace_remote()
                    management.roots_changed = management.remote_changed = False
                    if output.tell():
                        _send(peer, b"screen " + output.getvalue().encode())
                sources = [source, *management.clients, *([peer] if peer else [])]
                ready = select.select(sources, [], [], _POLL_SECONDS)[0]
                # Departures first, so a closed window frees its place for a new one.
                for client in [client for client in management.clients if client in ready]:
                    try:
                        request = _receive(client)
                    except (EOFError, OSError, TypeError, ValueError):
                        request = None
                    management.serve(client, request)
                if management.stopping:
                    break
                if source in ready:
                    try:
                        new = _accept(listener)
                    except OSError:
                        continue
                    if new is None:
                        continue
                    try:
                        hello = _receive(new)
                    except (EOFError, OSError, TypeError, ValueError):
                        new.close()
                        continue
                    if isinstance(hello, dict):
                        # The desktop manager works beside the terminal menu.
                        management.serve(new, hello)
                        if management.stopping:
                            break
                        continue
                    options, screen = hello
                    if options and options != args.options:
                        _finish(new, tr("服务已在运行，未改动配置。输入 deskhelm 打开管理页。如需换参数，先在管理页输入 q 停止服务。"), error=True)
                        continue
                    if peer is not None:
                        _finish(peer, tr("已在另一个终端打开连接管理。"))
                    peer, console.screen, redraw = new, screen, True
                    continue
                if peer is None or peer not in ready:
                    continue
                line = _receive(peer)
                if isinstance(line, dict):
                    raise ValueError
                command, console.screen = line
                if command == "q":
                    break
                if command == "0" and not console.in_submenu:
                    _finish(peer, tr("服务仍在运行。输入 deskhelm 返回连接管理。"))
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
        _finish(peer, tr("已停止连接服务。Agent 会话保持运行。"))


def _host(config: argparse.Namespace, stop: Event) -> None:
    """Serve one Bridge from a local endpoint until told to stop. A second service leaves at once."""
    endpoint = _endpoint(config.socket)
    endpoint.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        lock = lock_file(endpoint.with_suffix(".lock"), seconds=1)
    except BlockingIOError:
        return
    try:
        listener = LocalListener(endpoint, 4)
        try:
            first = None
            deadline = time.monotonic() + _FIRST_SECONDS
            while first is None and time.monotonic() < deadline and not stop.is_set():
                if select.select([listener.socket], [], [], _POLL_SECONDS)[0]:
                    first = _accept(listener)
            if first is None:
                return
            try:
                _manage(listener, first, config, stop)
            except (OSError, RuntimeError, ValueError) as error:
                _finish(first, str(error), error=True)
        finally:
            listener.close()
            endpoint.unlink(missing_ok=True)
    finally:
        os.close(lock)


if __name__ == "__main__" and len(sys.argv) == 1:
    config = argparse.Namespace(**json.loads(sys.stdin.buffer.read(_LIMIT)))
    config.socket = Path(config.socket)
    with _stop_signals() as stopping:
        _host(config, stopping)
elif __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[1])) as server, socket.socket(fileno=int(sys.argv[2])) as first:
        config = argparse.Namespace(**json.loads(first.recv(_LIMIT)))
        config.socket = Path(config.socket)
        with _stop_signals() as stopping:
            try:
                _manage(server, first, config, stopping)
            except (OSError, RuntimeError, ValueError) as error:
                _finish(first, str(error), error=True)
