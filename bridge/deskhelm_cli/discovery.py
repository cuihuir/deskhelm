"""Start and stop the workstation's private native-session collector."""

from __future__ import annotations

import os
from pathlib import Path
import signal
import socket
import stat
import subprocess
import sys
from threading import Event, Thread

from deskhelm_host.bridge_process import bridge_protocol, ensure_bridge
from deskhelm_protocol.paths import default_socket_path, runtime_directory


def _request(path: Path, command: bytes, *, timeout: float | None = None) -> bool:
    with socket.socket(socket.AF_UNIX) as client:
        client.settimeout(timeout if timeout is not None else (20 if command == b"q" else 3))
        try:
            client.connect(str(path))
        except (FileNotFoundError, ConnectionRefusedError):
            return False
        client.sendall(command)
        if client.recv(1) != b"+":
            raise RuntimeError("unexpected discovery service response")
        return True


# Native terminal discovery reads Linux process and terminal state.
SUPPORTED = sys.platform.startswith("linux")


def running() -> bool:
    """A socket left behind by a dead collector is not a running service."""
    if not SUPPORTED:
        return False
    try:
        return _request(runtime_directory() / "discovery.sock", b"?", timeout=0.5)
    except (OSError, RuntimeError):
        return False


def ready() -> bool:
    """Whether a terminal can join: start the local services unless the user stopped them."""
    if not SUPPORTED or (runtime_directory() / "discovery.off").exists():
        return False
    try:
        if (_request(runtime_directory() / "discovery.sock", b"?")
                and bridge_protocol(default_socket_path(), require_presence=True) == "v2"):
            return True
    except (OSError, RuntimeError):
        pass
    return manage(quiet=True) == 0


def manage(*, stop: bool = False, quiet: bool = False) -> int:
    import fcntl

    runtime = runtime_directory()
    path = runtime / "discovery.sock"
    try:
        runtime.mkdir(mode=0o700, parents=True, exist_ok=True)
        with (runtime / "discovery.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            off = runtime / "discovery.off"
            if stop:
                # An agent started later must not bring back what the user stopped.
                off.touch(mode=0o600)
                was_running = _request(path, b"q")
                if was_running:
                    # The service closed its listener before acknowledging.
                    # The manager lock excludes a concurrent DeskHelm start.
                    path.unlink(missing_ok=True)
                if not quiet:
                    print("Native session discovery stopped." if was_running else "Native session discovery is stopped.")
                return 0
            off.unlink(missing_ok=True)
            bridge = default_socket_path()
            ensure_bridge(bridge)
            if bridge_protocol(bridge, require_presence=True) != "v2":
                raise RuntimeError("the running Bridge predates native discovery. Restart the Bridge "
                                   "when current work permits, then run deskhelm again")
            if _request(path, b"?"):
                if not quiet:
                    print("Native session discovery is running.")
                return 0
            if path.exists():
                if not stat.S_ISSOCK(path.lstat().st_mode):
                    raise RuntimeError(f"expected a Unix socket at {path}")
                path.unlink()
            with socket.socket(socket.AF_UNIX) as listener:
                listener.bind(str(path))
                path.chmod(0o600)
                listener.listen(4)
                process = subprocess.Popen(
                    [sys.executable, "-m", __name__, str(listener.fileno())],
                    pass_fds=(listener.fileno(),), start_new_session=True, cwd="/",
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            try:
                if not _request(path, b"?"):
                    raise RuntimeError("the discovery service failed to start")
            except (OSError, RuntimeError):
                process.terminate()
                process.wait(timeout=5)
                raise
        if not quiet:
            print("Native session discovery is running. Use deskhelm sessions to list sessions; deskhelm stop to stop discovery.")
        return 0
    except (OSError, RuntimeError, subprocess.TimeoutExpired) as error:
        print(f"deskhelm: {error}", file=sys.stderr)
        return 1


def serve(listener: socket.socket) -> None:
    from deskhelm_host.discovery import NativeSessions, native_sources

    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    collector = NativeSessions(default_socket_path(), native_sources())
    poller = Thread(target=collector.run, args=(stop,), name="native-session-discovery")
    poller.start()
    listener.settimeout(0.5)
    try:
        while poller.is_alive() and not stop.is_set():
            try:
                peer, _ = listener.accept()
            except TimeoutError:
                continue
            with peer:
                peer.settimeout(1)
                try:
                    command = peer.recv(1)
                    if command == b"q":
                        stop.set()
                        poller.join()
                        listener.close()
                    if command in (b"?", b"q"):
                        peer.sendall(b"+")
                except OSError:
                    continue
    finally:
        stop.set()
        poller.join()


if __name__ == "__main__":
    with socket.socket(fileno=int(sys.argv[1])) as server:
        serve(server)
