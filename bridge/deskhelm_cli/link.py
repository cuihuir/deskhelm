"""Expose the native operator's pinned TLS listener through a strict SSH forward."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from deskhelm_protocol.language import tr
import json
import os
import re
from pathlib import Path
import select
import signal
import socket
import stat
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time

from deskhelm_protocol.paths import default_socket_path
from deskhelm_web.directories import launch_arguments
from deskhelm_web.lan import LanSurface, normalize_public_host, normalize_public_port

from .pair import DeviceMenu, PAIR_CONTROLS, PairingView, _pairing_screen, menu

_POLL_SECONDS = 0.2
_STARTUP_SECONDS = 12
_MAX_RETRY_SECONDS = 30
_SSH_USER = "deskhelm-relay"
_CONFIG_FD = "_DESKHELM_SERVE_RELAY_FD"
RELAY_NAME = re.compile(r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,39}")
_MAX_RELAYS = 32
# Windows has no SIGHUP.
_STOP_SIGNALS = [getattr(signal, name) for name in ("SIGINT", "SIGTERM", "SIGHUP") if hasattr(signal, name)]


def relay_launcher() -> Path:
    config_home = Path(os.environ.get("XDG_CONFIG_HOME", ""))
    if not config_home.is_absolute():
        config_home = Path.home() / ".config"
    return config_home / "deskhelm" / "relay" / "connect"


def relay_launchers() -> dict[str, Path]:
    """The configured gateways by name; the default one is named ""."""
    default = relay_launcher()
    found = {"": default} if default.exists() else {}
    try:
        names = sorted(entry.name for entry in default.parent.iterdir() if RELAY_NAME.fullmatch(entry.name))
    except (FileNotFoundError, NotADirectoryError):
        names = []
    for name in names:
        launcher = default.parent / name / "connect"
        if len(found) < _MAX_RELAYS and launcher.is_file():
            found[name] = launcher
    return found


@dataclass(frozen=True)
class RelayConfig:
    relay: str
    port: int
    ssh_port: int
    identity: str
    known_hosts: str


def saved_relay(launcher: Path | None = None) -> RelayConfig | None:
    """Let the existing launcher resolve its options, without parsing shell code.

    Only the endpoint and file names cross this private socket. The caller
    controls the Bridge and directory grants, even if the launcher sets them.
    """
    launcher = launcher or relay_launcher()
    try:
        info = launcher.stat()
    except FileNotFoundError:
        return None
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o022:
        raise RuntimeError(tr("请检查网关 connect 文件的所有者和权限"))
    reader, writer = socket.socketpair(type=socket.SOCK_SEQPACKET)
    with reader, writer:
        fd = writer.fileno()
        try:
            subprocess.run([str(launcher)], env={**os.environ, _CONFIG_FD: str(fd)}, pass_fds=(fd,),
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                           timeout=5, check=True)
            reader.setblocking(False)
            return RelayConfig(*json.loads(reader.recv(16384)))
        except (OSError, subprocess.SubprocessError, TypeError, ValueError):
            raise RuntimeError(tr("网关 connect 文件未能运行本机的 deskhelm link")) from None


def _send_configuration(fd: str, args: argparse.Namespace) -> None:
    with socket.socket(fileno=int(fd)) as channel:
        if channel.family != socket.AF_UNIX or channel.type != socket.SOCK_SEQPACKET:
            raise ValueError("invalid configuration channel")
        channel.sendall(json.dumps([args.relay, args.port, args.ssh_port, str(args.identity.expanduser().resolve()),
                                    str(args.known_hosts.expanduser().resolve())]).encode())


class SshTunnel:
    """Own one SSH connection and require a positive forward reply before use."""

    reason = ""

    def __init__(
        self, relay: str, ssh_port: int, public_port: int, local_port: int,
        identity: Path, known_hosts: Path,
    ) -> None:
        relay = normalize_public_host(relay)
        ssh_port, public_port = normalize_public_port(ssh_port), normalize_public_port(public_port)
        if ssh_port == public_port:
            raise ValueError("the relay SSH port and public HTTPS port must be different")
        identity, known_hosts = identity.expanduser().resolve(), known_hosts.expanduser().resolve()
        if not identity.is_file() or not known_hosts.is_file():
            raise ValueError("the dedicated SSH identity and known_hosts must be regular files")
        # Keep the Unix socket private and short enough for OpenSSH's temporary
        # suffix. Fixed names also avoid SSH's token expansion in user paths.
        self._directory = TemporaryDirectory(prefix="deskhelm-link-", dir="/tmp")
        directory = Path(self._directory.name)
        try:
            (directory / "identity").symlink_to(identity)
            (directory / "known-hosts").symlink_to(known_hosts)
        except BaseException:
            self._directory.cleanup()
            raise
        self._control = directory / "ssh"
        self._options = [
            "ssh", "-F", "/dev/null", "-4", "-N", "-T", "-e", "none",
            "-S", str(self._control), "-p", str(ssh_port), "-i", str(directory / "identity"),
            "-o", "BatchMode=yes", "-o", "IdentitiesOnly=yes", "-o", "IdentityAgent=none",
            "-o", "PreferredAuthentications=publickey", "-o", "ForwardAgent=no", "-o", "ForwardX11=no",
            "-o", "StrictHostKeyChecking=yes", "-o", "GlobalKnownHostsFile=/dev/null",
            "-o", f"UserKnownHostsFile={directory / 'known-hosts'}", "-o", "UpdateHostKeys=no",
            "-o", "ExitOnForwardFailure=yes", "-o", "ConnectTimeout=5", "-o", "ConnectionAttempts=1",
            "-o", "ServerAliveInterval=5", "-o", "ServerAliveCountMax=2", "-o", "ControlPersist=no",
        ]
        self._destination = f"{_SSH_USER}@{relay}"
        self._forward = f"0.0.0.0:{public_port}:127.0.0.1:{local_port}"
        self._process: subprocess.Popen[bytes] | None = None
        self._forwarded = False

    @property
    def connected(self) -> bool:
        return self._forwarded and self._process is not None and self._process.poll() is None

    def connect(self, stop: Event | None = None) -> bool:
        self._disconnect()
        stop = stop if stop is not None else Event()
        if stop.is_set():
            return False
        options = {
            "stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
            "stderr": subprocess.DEVNULL, "start_new_session": True,
        }
        self._process = subprocess.Popen([*self._options, "-M", "--", self._destination], **options)
        deadline = time.monotonic() + _STARTUP_SECONDS
        while not stop.is_set() and time.monotonic() < deadline and self._process.poll() is None:
            if self._control.is_socket():
                # A mux socket proves authentication only. The control request
                # waits for sshd to acknowledge this particular remote bind.
                try:
                    forward = subprocess.run(
                        [*self._options, "-O", "forward", "-R", self._forward, "--", self._destination],
                        timeout=max(0.1, deadline - time.monotonic()), **options,
                    )
                except subprocess.TimeoutExpired:
                    break
                self._forwarded = forward.returncode == 0
                if not stop.is_set() and self.connected:
                    return True
                break
            stop.wait(_POLL_SECONDS)
        self._disconnect()
        return False

    def _disconnect(self) -> None:
        self._forwarded = False
        process, self._process = self._process, None
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=1)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        self._control.unlink(missing_ok=True)

    def close(self) -> None:
        try:
            self._disconnect()
        finally:
            self._directory.cleanup()


@contextmanager
def _stop_signals() -> Iterator[Event]:
    stop = Event()

    def request_stop(signum: int, frame: object) -> None:
        stop.set()

    previous = {sig: signal.signal(sig, request_stop) for sig in _STOP_SIGNALS}
    try:
        yield stop
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _link_screen(web: LanSurface, tunnel: SshTunnel, stop: Event) -> None:
    with _pairing_screen():
        qr: PairingView | None = PairingView(web, tr("公网"))
        devices = None
        retry_delay = 1
        retry_at = 0.0
        print("> ", end="", flush=True)
        while not stop.is_set():
            if not tunnel.connected:
                if qr is not None:
                    web.clear_pairing()
                    qr = None
                    retry_at = time.monotonic() + retry_delay
                    devices = None
                    print("\033[2J\033[H" + tr("公网已断开，正在重连…"))
                    print(menu(tr("管理设备"), first=2), end="\n> ", flush=True)
                if time.monotonic() >= retry_at:
                    if tunnel.connect(stop):
                        devices = None
                        qr = PairingView(web, tr("公网"))
                        retry_delay = 1
                        print("> ", end="", flush=True)
                    elif not stop.is_set():
                        retry_delay = min(retry_delay * 2, _MAX_RETRY_SECONDS)
                        retry_at = time.monotonic() + retry_delay
                        print(f"Relay unavailable. Retrying in {retry_delay}s.\n> ", end="", flush=True)
            if qr is not None and devices is None:
                qr.update()
            readable, _, _ = select.select([sys.stdin], [], [], _POLL_SECONDS)
            if not readable or stop.is_set():
                continue
            command = input().strip()
            if command == "q":
                return
            if devices is not None:
                if devices.finished(command):
                    devices = None
                    if tunnel.connected:
                        qr = PairingView(web, tr("公网"))
                    else:
                        print(menu(tr("管理设备"), first=2))
            elif command in ("", "3"):
                if tunnel.connected:
                    qr = PairingView(web, tr("公网"))
                else:
                    print(tr("公网重连后可扫码。"))
            elif command == "1":
                if qr is not None and tunnel.connected:
                    qr.show_link()
                else:
                    print(tr("公网重连后可配对。"))
            elif command == "2":
                web.clear_pairing()
                devices = DeviceMenu(web)
            else:
                print(PAIR_CONTROLS)
            print("> ", end="", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="deskhelm link", description="Pair Android through a public SSH relay.")
    parser.add_argument("--relay", required=True, help="relay's public IPv4 address")
    parser.add_argument("--port", required=True, type=int, help="allocated public HTTPS TCP port")
    parser.add_argument("--ssh-port", required=True, type=int, help="dedicated SSH gateway TCP port")
    parser.add_argument("--identity", required=True, type=Path, help="dedicated relay SSH identity file")
    parser.add_argument("--known-hosts", required=True, type=Path, help="verified relay SSH host keys file")
    parser.add_argument("--socket", type=Path, help="Bridge socket")
    launch_arguments(parser)
    args = parser.parse_args(argv)
    if (fd := os.environ.pop(_CONFIG_FD, None)) is not None:
        _send_configuration(fd, args)
        return 0
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error("open an interactive terminal to show the pairing QR")
    try:
        with _stop_signals() as stop:
            web = LanSurface(args.socket or default_socket_path(), host=args.relay, port=args.port, public=True,
                             launch_projects=args.launch_project, launch_roots=args.launch_root)
            web.start()
            try:
                tunnel = SshTunnel(args.relay, args.ssh_port, args.port, web.port, args.identity, args.known_hosts)
                try:
                    print(f"Connecting to the SSH relay at {args.relay}:{args.ssh_port}…", flush=True)
                    if tunnel.connect(stop):
                        _link_screen(web, tunnel, stop)
                    elif not stop.is_set():
                        raise RuntimeError("SSH could not establish the public forward. Check the gateway, "
                                           "verified host key, dedicated identity and allocated HTTPS port.")
                finally:
                    tunnel.close()
            finally:
                web.close()
    except (EOFError, KeyboardInterrupt):
        pass
    except (OSError, RuntimeError, ValueError) as error:
        print(f"deskhelm link: {error}", file=sys.stderr)
        return 1
    return 0
