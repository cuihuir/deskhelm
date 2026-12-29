"""The private local endpoint of protocol v2 on each platform (ADR 0079).

Linux uses an owner-only Unix socket. Python on Windows has none, so there the
path names a file in the user's profile with a loopback port and a key, and
both ends prove that they can read it before any frame.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import secrets
import socket
import stat
import sys
import time

WINDOWS = sys.platform == "win32"
LOOPBACK = not hasattr(socket, "AF_UNIX")
_NONCE = 32
_KEY = 32


def is_link(info: os.stat_result) -> bool:
    """A symbolic link or, on Windows, any reparse point such as a junction."""
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    )


def lock_file(path: Path, *, wait: bool = False, seconds: float = 0) -> int:
    """Hold an exclusive lock until the descriptor closes. BlockingIOError: taken, unless waiting.

    A service takes its lock with ``seconds``, since a client that asks whether
    one runs holds the lock for a moment.
    """
    deadline = time.monotonic() + seconds
    while seconds:
        try:
            return lock_file(path)
        except BlockingIOError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.02)
    descriptor = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        if WINDOWS:
            import msvcrt

            while True:
                try:
                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                    break
                except OSError as error:
                    if not wait:
                        raise BlockingIOError(error.errno, "the lock is taken") from error
                    time.sleep(0.05)
        else:
            import fcntl

            fcntl.flock(descriptor, fcntl.LOCK_EX | (0 if wait else fcntl.LOCK_NB))
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


class LocalListener:
    """Bind one endpoint. The caller holds its lock, so a file found there is stale."""

    def __init__(self, path: Path, backlog: int) -> None:
        self.path = path
        self._key = b""
        path.unlink(missing_ok=True)
        if LOOPBACK:
            self.socket = _listen_loopback()
            try:
                self.socket.listen(backlog)
                self._key = secrets.token_bytes(_KEY)
                self._publish()
            except BaseException:
                self.socket.close()
                raise
            return
        self.socket = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        previous = os.umask(0o077)
        try:
            self.socket.bind(str(path))
            self.socket.listen(backlog)
        except BaseException:
            self.socket.close()
            raise
        finally:
            os.umask(previous)

    def _publish(self) -> None:
        temporary = self.path.with_name(f"{self.path.name}.{os.getpid()}")
        body = {"port": self.socket.getsockname()[1], "key": self._key.hex()}
        try:
            temporary.write_text(json.dumps(body), encoding="ascii")
            os.replace(temporary, self.path)
        finally:
            temporary.unlink(missing_ok=True)

    def admit(self, peer: socket.socket, seconds: float) -> bool:
        """Check that a new peer can read the endpoint file. Call it off the accept loop."""
        if not LOOPBACK:
            return True
        return admit(peer, self._key, seconds)

    def close(self) -> None:
        self.socket.close()


def _listen_loopback() -> socket.socket:
    listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        # Without this, another Windows process could bind the same port.
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):
            listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 0))
    except BaseException:
        listener.close()
        raise
    return listener


def connect_local(path: Path, seconds: float) -> socket.socket:
    """Open the endpoint, or raise OSError."""
    if not LOOPBACK:
        peer = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            peer.settimeout(seconds)
            peer.connect(str(path))
        except BaseException:
            peer.close()
            raise
        return peer
    try:
        body = json.loads(path.read_text(encoding="ascii"))
        port, key = body["port"], bytes.fromhex(body["key"])
        if type(port) is not int or not 0 < port < 65536 or len(key) != _KEY:
            raise ValueError
    except (KeyError, TypeError, ValueError):
        raise ConnectionError("the endpoint file is invalid") from None
    peer = socket.create_connection(("127.0.0.1", port), seconds)
    try:
        prove(peer, key, seconds)
        peer.settimeout(seconds)
    except BaseException:
        peer.close()
        raise
    return peer


# The proof --------------------------------------------------------------
#
# client -> nonce; server -> nonce, proof; client -> proof. The key itself is
# never sent, so a process that took over a stale port learns nothing.


def _proof(key: bytes, side: bytes, client: bytes, server: bytes) -> bytes:
    return hmac.new(key, b"deskhelm-local-1\0" + side + client + server, hashlib.sha256).digest()


def _read(peer: socket.socket, count: int, deadline: float) -> bytes:
    data = b""
    while len(data) < count:
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("the local peer did not identify itself in time")
        peer.settimeout(remaining)
        chunk = peer.recv(count - len(data))
        if not chunk:
            raise ConnectionError("the local peer closed the connection")
        data += chunk
    return data


def prove(peer: socket.socket, key: bytes, seconds: float) -> None:
    deadline = time.monotonic() + seconds
    client = secrets.token_bytes(_NONCE)
    peer.sendall(client)
    answer = _read(peer, _NONCE + 32, deadline)
    server, proof = answer[:_NONCE], answer[_NONCE:]
    if not hmac.compare_digest(proof, _proof(key, b"server", client, server)):
        raise ConnectionError("the local endpoint could not identify itself")
    peer.sendall(_proof(key, b"client", client, server))


def admit(peer: socket.socket, key: bytes, seconds: float) -> bool:
    deadline = time.monotonic() + seconds
    try:
        client = _read(peer, _NONCE, deadline)
        server = secrets.token_bytes(_NONCE)
        peer.sendall(server + _proof(key, b"server", client, server))
        proof = _read(peer, 32, deadline)
        peer.settimeout(None)
    except OSError:
        return False
    return hmac.compare_digest(proof, _proof(key, b"client", client, server))
