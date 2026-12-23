"""Private per-terminal transport for the Claude Code mod on Linux."""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler
import hmac
import json
import os
from pathlib import Path
import socket
from socketserver import ThreadingMixIn, UnixStreamServer
import struct
from threading import BoundedSemaphore
from typing import TYPE_CHECKING, Any
from uuid import UUID

if TYPE_CHECKING:
    from .live_host import LiveClaude

_MAX_BODY = 512 * 1024
_MAX_CONNECTIONS = 12
_PEER_CRED = struct.Struct("3i")


def process_start_time(pid: int, *, foreground: bool = False) -> int | None:
    try:
        fields = Path(f"/proc/{pid}/stat").read_bytes().rpartition(b")")[2].split()
        if len(fields) > 19 and fields[0] not in {b"Z", b"X", b"x"}:
            # After comm, the fields include state, ppid, pgrp, session,
            # tty_nr and tpgid. A stopped job cannot service the terminal.
            if foreground and (fields[0] in {b"T", b"t"} or fields[4] == b"0" or fields[2] != fields[5]):
                return None
            return int(fields[19])
    except (OSError, ValueError):
        pass
    return None


def live_marker_address(native_id: UUID, pid: int, start_time: int) -> str:
    """Shared with discovery, which checks the exact native process."""
    return f"\0deskhelm-claude-live-{os.geteuid()}-{native_id.hex}-{pid}-{start_time}"


class LiveTransport(ThreadingMixIn, UnixStreamServer):
    daemon_threads = True
    block_on_close = False
    timeout = 0.2

    def __init__(
        self, listener: socket.socket, driver: LiveClaude, token: str, pid: int, start_time: int,
    ) -> None:
        super().__init__(listener.getsockname(), _RequestHandler, bind_and_activate=False)
        self.socket.close()
        self.socket = listener
        self.driver = driver
        self.token = token.encode("ascii")
        self.pid = pid
        self.start_time = start_time
        self._capacity = BoundedSemaphore(_MAX_CONNECTIONS)
        self.images = BoundedSemaphore(2)

    def verify_request(self, request: socket.socket, address: Any) -> bool:
        try:
            pid, uid, _gid = _PEER_CRED.unpack(
                request.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, _PEER_CRED.size)
            )
            return (pid == self.pid and uid == os.geteuid()
                    and process_start_time(pid, foreground=True) == self.start_time)
        except (OSError, AttributeError):
            return False

    def process_request(self, request: socket.socket, client_address: Any) -> None:
        if not self._capacity.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._capacity.release()
            raise

    def process_request_thread(self, request: socket.socket, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self._capacity.release()

    def handle_error(self, request: socket.socket, client_address: Any) -> None:
        # The HTTP exchange can carry private prompts and tool details.
        pass


class _RequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: LiveTransport

    def setup(self) -> None:
        self.request.settimeout(2.0)
        super().setup()

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def do_POST(self) -> None:
        self.close_connection = True
        headers = self.headers
        tokens = headers.get_all("X-DeskHelm-Launch") or []
        if len(tokens) != 1 or not hmac.compare_digest(tokens[0].encode("latin-1"), self.server.token):
            self._reply(403, {})
            return
        lengths = headers.get_all("Content-Length") or []
        if (len(lengths) != 1 or not lengths[0].isascii() or not lengths[0].isdecimal()
                or len(lengths[0]) > 8 or headers.get("Transfer-Encoding") is not None
                or headers.get_content_type() != "application/json"):
            self._reply(400, {})
            return
        length = int(lengths[0])
        if self.path != "/image":
            if length > _MAX_BODY:
                self._reply(413, {})
                return
            self._receive(length)
            return
        if length > 12 * 1024 * 1024:
            self._reply(413, {})
            return
        if not self.server.images.acquire(blocking=False):
            self._reply(429, {})
            return
        try:
            self._receive(length)
        finally:
            self.server.images.release()

    def _receive(self, length: int) -> None:
        try:
            body = self.rfile.read(length)
            if len(body) != length:
                return
            message = json.loads(body.decode("utf-8"))
            if not isinstance(message, dict):
                raise ValueError("expected an object")
        except (UnicodeError, ValueError, RecursionError):
            self._reply(400, {})
            return
        status, result = self.server.driver.receive(self.path, message, self.connection)
        self._reply(status, result)

    def _reply(self, status: int, value: dict[str, Any]) -> None:
        body = json.dumps(value, separators=(",", ":")).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(body)
