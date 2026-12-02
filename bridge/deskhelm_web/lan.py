"""The native LAN operator transport. Desktop browser access stays separate."""

from __future__ import annotations

import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from ipaddress import IPv4Address, IPv4Network
import os
from pathlib import Path
import socket
import ssl
from threading import BoundedSemaphore, Event, Lock
from typing import Any

from .http import normalize_web_port
from .lan_credentials import LanCredentials, PAIR_CODE_LIFETIME_SECONDS as PAIR_CODE_LIFETIME_SECONDS
from .server import WebSurface

_PRIVATE_IPV4 = tuple(IPv4Network(block) for block in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
_MAX_CONNECTIONS = 24
_HANDSHAKE_SECONDS = 3
_REQUEST_IO_SECONDS = 5


def normalize_lan_host(host: str) -> str:
    try:
        if isinstance(host, str):
            address = IPv4Address(host)
            if any(address in block for block in _PRIVATE_IPV4):
                return str(address)
    except ValueError:
        pass
    raise ValueError("LAN pairing requires an RFC 1918 IPv4 address on this host")


def _state_home() -> Path:
    directory = Path(os.environ.get("XDG_STATE_HOME") or ".")
    if not directory.is_absolute():
        directory = Path.home() / ".local" / "state"
    return directory / "deskhelm" / "lan"


def _shutdown(connection: socket.socket) -> None:
    try:
        connection.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass


class _TlsServer(ThreadingHTTPServer):
    request_queue_size = _MAX_CONNECTIONS

    def __init__(
        self,
        address: tuple[str, int],
        handler: type[BaseHTTPRequestHandler],
        context: ssl.SSLContext,
    ) -> None:
        self._context = context
        self._slots = BoundedSemaphore(_MAX_CONNECTIONS)
        self._lock = Lock()
        self._connections: set[ssl.SSLSocket] = set()
        self._closing = False
        super().__init__(address, handler)

    def process_request(self, request: socket.socket, client_address: tuple[str, int]) -> None:
        if not self._slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self._slots.release()
            raise

    def process_request_thread(self, request: socket.socket, client_address: tuple[str, int]) -> None:
        connection = request
        try:
            with self._lock:
                if self._closing:
                    return
                connection = self._context.wrap_socket(
                    request, server_side=True, do_handshake_on_connect=False,
                )
                self._connections.add(connection)
            connection.settimeout(_HANDSHAKE_SECONDS)
            connection.do_handshake()
            connection.settimeout(_REQUEST_IO_SECONDS)
            self.finish_request(connection, client_address)
        except Exception:
            self.handle_error(connection, client_address)
        finally:
            with self._lock:
                self._connections.discard(connection)
            self.shutdown_request(connection)
            self._slots.release()

    def server_close(self) -> None:
        with self._lock:
            self._closing = True
            for connection in self._connections:
                _shutdown(connection)
        super().server_close()

    def handle_error(self, request: socket.socket, client_address: tuple[str, int]) -> None:
        # Request or TLS errors must never emit credentials or private data.
        pass


class LanSurface(WebSurface):
    """Serve the operator projection over a pinned, device-authenticated LAN listener."""

    def __init__(self, socket_path: Path, *, host: str, port: int, state_dir: Path | None = None) -> None:
        host, port = normalize_lan_host(host), normalize_web_port(port)
        profile = hashlib.sha256(os.fsencode(socket_path.resolve()) + b"\0" + host.encode("ascii")).hexdigest()
        self._credentials = LanCredentials((state_dir if state_dir is not None else _state_home()) / profile)
        self._control_lock = Lock()
        self._tls_context: ssl.SSLContext | None = None
        self._pin = ""
        super().__init__(socket_path, host=host, port=port, client_id=f"deskhelm-lan-{profile[:16]}")

    def start(self) -> None:
        if self.stop_event.is_set() or self._tls_context is not None:
            raise RuntimeError("LAN pairing requires a new listener")
        self._tls_context, self._pin = self._credentials.start(self.host)
        try:
            super().start()
        except BaseException:
            self.close()
            raise

    def close(self) -> None:
        try:
            super().close()
        finally:
            self._credentials.close()

    def issue_pairing(self) -> str:
        if not self.serving:
            raise RuntimeError("LAN listener is unavailable")
        code = self._credentials.issue()
        return f"deskhelm://pair?v=1&host={self.host}&port={self.port}&pin={self._pin}&code={code}"

    def list_devices(self) -> list[str]:
        return self._credentials.list_devices()

    def revoke(self, device_id: str) -> bool:
        with self._control_lock:
            return self._credentials.revoke(device_id)

    def _browser_assets(self, access_token: str | None) -> dict[str, tuple[bytes, str]]:
        return {}

    def _make_httpd(self) -> ThreadingHTTPServer:
        if self._tls_context is None:
            raise RuntimeError("LAN TLS identity is unavailable")
        return _TlsServer((self.host, self.port), self._handler_class(), self._tls_context)

    def _admit(self, request: BaseHTTPRequestHandler) -> bool:
        request.close_connection = True
        hosts = request.headers.get_all("Host", [])
        allowed = {f"{self.host}:{self.port}"}
        if self.port == 443:
            allowed.add(self.host)
        if len(hosts) != 1 or hosts[0] not in allowed:
            self._refuse(request, 403, {"error": "host_not_allowed"})
            return False
        if "Origin" in request.headers:
            self._refuse(request, 403, {"error": "origin_not_allowed"})
            return False
        target = request.requestline.split()[1]
        if not target.startswith("/") or target != request.path or "Transfer-Encoding" in request.headers:
            self._refuse(request, 400, {"error": "invalid_request"})
            return False
        if request.command == "GET" or request.path == "/api/pair":
            return True
        if not self._credentials.authorized(self._credential(request)):
            self._send_unauthorized(request)
            return False
        return True

    def _credential(self, request: BaseHTTPRequestHandler) -> str:
        headers = request.headers.get_all("Authorization", [])
        if len(headers) != 1:
            return ""
        scheme, _, token = headers[0].partition(" ")
        return token if scheme.lower() == "bearer" else ""

    def _send_unauthorized(self, request: BaseHTTPRequestHandler) -> None:
        self._refuse(request, 401, {"error": "unauthorized"})

    def api_post(self, request: BaseHTTPRequestHandler, path: str, value: object) -> tuple[int, dict[str, Any]] | None:
        if request.path != "/api/pair":
            # Reading the body can take longer than the credential remains valid.
            # Serialize the final authorization and dispatch with revocation.
            with self._control_lock:
                if not self._credentials.authorized(self._credential(request)):
                    return 401, {"error": "unauthorized"}
                return super().api_post(request, path, value)
        code = value["code"] if isinstance(value, dict) and value.keys() == {"code"} else None
        try:
            result = self._credentials.enroll(code)
        except RuntimeError:
            return 503, {"error": "pairing_unavailable"}
        if result is None:
            return 403, {"error": "pairing_rejected"}
        token, device_id = result
        return 201, {"token": token, "device_id": device_id}

    def _get(self, request: BaseHTTPRequestHandler, cancelled: Event | None = None) -> None:
        revoked = Event()

        def cancel() -> None:
            revoked.set()
            _shutdown(request.connection)

        device = self._credentials.watch_request(self._credential(request), cancel)
        if device is None:
            self._send_unauthorized(request)
            return
        try:
            super()._get(request, revoked)
        finally:
            self._credentials.unwatch_request(device, cancel)
