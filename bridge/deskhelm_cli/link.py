"""Expose the native operator's pinned TLS listener through a strict SSH forward."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
import select
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time

from deskhelm_protocol.paths import default_socket_path
from deskhelm_web.lan import LanSurface, normalize_public_host, normalize_public_port

from .pair import _launch_projects_argument, _new_qr, _pairing_command, _pairing_screen

_POLL_SECONDS = 0.2
_STARTUP_SECONDS = 12
_MAX_RETRY_SECONDS = 30
_SSH_USER = "deskhelm-relay"


class SshTunnel:
    """Own one SSH connection and require a positive forward reply before use."""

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

    previous = {sig: signal.signal(sig, request_stop) for sig in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}
    try:
        yield stop
    finally:
        for sig, handler in previous.items():
            signal.signal(sig, handler)


def _link_screen(web: LanSurface, tunnel: SshTunnel, stop: Event) -> None:
    with _pairing_screen():
        uri: str | None = _new_qr(web, "Public link connected")
        retry_delay = 1
        retry_at = 0.0
        print("> ", end="", flush=True)
        while not stop.is_set():
            if not tunnel.connected:
                if uri is not None:
                    web.clear_pairing()
                    uri = None
                    retry_at = time.monotonic() + retry_delay
                    print("\033[2J\033[HPublic link disconnected. Reconnecting…\nList | revoke ID | q\n> ",
                          end="", flush=True)
                if time.monotonic() >= retry_at:
                    if tunnel.connect(stop):
                        uri = _new_qr(web, "Public link reconnected")
                        retry_delay = 1
                        print("> ", end="", flush=True)
                    elif not stop.is_set():
                        retry_delay = min(retry_delay * 2, _MAX_RETRY_SECONDS)
                        retry_at = time.monotonic() + retry_delay
                        print(f"Relay unavailable. Retrying in {retry_delay}s.\n> ", end="", flush=True)
            readable, _, _ = select.select([sys.stdin], [], [], _POLL_SECONDS)
            if not readable or stop.is_set():
                continue
            command = input().strip()
            if command == "q":
                return
            if not command:
                if uri is not None and tunnel.connected:
                    uri = _new_qr(web, "Public link connected")
                else:
                    print("Pairing is unavailable while the SSH relay reconnects.")
            else:
                _pairing_command(web, command, uri if tunnel.connected else None)
            print("> ", end="", flush=True)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="deskhelm link", description="Pair Android through a public SSH relay.")
    parser.add_argument("--relay", required=True, help="relay's public IPv4 address")
    parser.add_argument("--port", required=True, type=int, help="allocated public HTTPS TCP port")
    parser.add_argument("--ssh-port", required=True, type=int, help="dedicated SSH gateway TCP port")
    parser.add_argument("--identity", required=True, type=Path, help="dedicated relay SSH identity file")
    parser.add_argument("--known-hosts", required=True, type=Path, help="verified relay SSH host keys file")
    parser.add_argument("--socket", type=Path, help="Bridge socket")
    _launch_projects_argument(parser)
    args = parser.parse_args(argv)
    if not (sys.stdin.isatty() and sys.stdout.isatty()):
        parser.error("open an interactive terminal to show the pairing QR")
    try:
        with _stop_signals() as stop:
            web = LanSurface(args.socket or default_socket_path(), host=args.relay, port=args.port, public=True,
                             launch_projects=args.launch_project)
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
