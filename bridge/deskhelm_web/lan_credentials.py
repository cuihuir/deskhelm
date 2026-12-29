"""Private TLS identity and device credentials for one LAN listener."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
from pathlib import Path
import re
import secrets
import ssl
import stat
import subprocess
import sys
import tempfile
from threading import Lock
import time
from typing import Callable

from deskhelm_protocol import local
from deskhelm_protocol.local import is_link, lock_file

PAIR_CODE_LIFETIME_SECONDS = 120
MAX_LAN_DEVICES = 16
_CODE = re.compile(r"[A-Za-z0-9_-]{32}")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
_DEVICE_ID = re.compile(r"[A-Za-z0-9_-]{16}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_PEM_END = b"-----END CERTIFICATE-----"
_IDENTITY_BYTES = 16 * 1024
_NOT_PRIVATE = "LAN pairing state must be private to the current user"


def _check_private(info: os.stat_result, file_type: Callable[[int], bool]) -> None:
    if not file_type(info.st_mode) or is_link(info):
        raise OSError(_NOT_PRIVATE)
    # Windows has no owner or mode here: the profile's access list keeps other
    # users out, and links and junctions are refused above (ADR 0079).
    if not local.WINDOWS and (info.st_uid != os.getuid() or info.st_mode & 0o077):
        raise OSError(_NOT_PRIVATE)


def _private_file(path: Path, flags: int) -> int:
    before = None
    if local.WINDOWS:
        # Without O_NOFOLLOW, inspect the entry first and then require that
        # the opened file is the inspected one. A new file is created exclusively.
        try:
            before = os.lstat(path)
        except FileNotFoundError:
            if not flags & os.O_CREAT:
                raise
            flags |= os.O_EXCL
        else:
            _check_private(before, stat.S_ISREG)
            flags &= ~os.O_CREAT
        flags |= getattr(os, "O_BINARY", 0) | getattr(os, "O_NOINHERIT", 0)
    else:
        flags |= os.O_NOFOLLOW | os.O_NONBLOCK
    descriptor = os.open(path, flags, 0o600)
    try:
        info = os.fstat(descriptor)
        _check_private(info, stat.S_ISREG)
        if before is not None and (info.st_dev, info.st_ino) != (before.st_dev, before.st_ino):
            raise OSError(_NOT_PRIVATE)
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def _lock(path: Path) -> int:
    """Hold the profile until the descriptor closes. BlockingIOError: another listener has it."""
    descriptor = _private_file(path, os.O_CREAT | os.O_RDWR)
    if local.WINDOWS:
        # The lock file holds nothing: it was only checked for a link.
        os.close(descriptor)
        return lock_file(path)
    try:
        import fcntl

        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BaseException:
        os.close(descriptor)
        raise
    return descriptor


def _read_private(path: Path, limit: int) -> bytes:
    with os.fdopen(_private_file(path, os.O_RDONLY), "rb") as handle:
        data = handle.read(limit + 1)
    if len(data) > limit:
        raise OSError("LAN pairing state is too large")
    return data


def _write_private(path: Path, value: bytes) -> None:
    # The containing directory is private. Replace the entire file and commit
    # the directory entry so a successful enrollment/revocation survives restart.
    handle = tempfile.NamedTemporaryFile(dir=path.parent, delete=False)
    temporary = Path(handle.name)
    try:
        # Windows cannot replace a file that is still open.
        with handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        if hasattr(os, "O_DIRECTORY"):
            directory = os.open(path.parent, os.O_RDONLY | os.O_DIRECTORY)
            try:
                os.fsync(directory)
            finally:
                os.close(directory)
    finally:
        temporary.unlink(missing_ok=True)


def _openssl(*arguments: str) -> None:
    try:
        subprocess.run(
            ["openssl", *arguments],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            timeout=5,
            check=True,
        )
    except FileNotFoundError:
        raise RuntimeError("LAN pairing requires the openssl command") from None
    except (subprocess.SubprocessError, OSError):
        raise RuntimeError("could not create or validate the LAN TLS certificate") from None


def certificate_tool() -> Path:
    """Windows has no openssl command: DeskHelm ships its own next to the runtime."""
    override = os.environ.get("DESKHELM_CERT")
    return Path(override) if override else Path(sys.executable).resolve().parent.parent / "deskhelm-cert.exe"


def _tool(action: str, host: str, data: bytes | None = None) -> bytes:
    # The identity travels over the tool's pipes, never on a command line.
    try:
        done = subprocess.run(
            [str(certificate_tool()), action, host],
            input=data,
            stdin=subprocess.DEVNULL if data is None else None,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            timeout=20,
            check=True,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except FileNotFoundError:
        raise RuntimeError("LAN pairing requires deskhelm-cert beside the DeskHelm runtime") from None
    except (subprocess.SubprocessError, OSError):
        raise RuntimeError("could not create or validate the LAN TLS certificate") from None
    if len(done.stdout) > _IDENTITY_BYTES:
        raise RuntimeError("could not create or validate the LAN TLS certificate")
    return done.stdout


def _create_identity(directory: Path, host: str) -> bytes:
    if local.WINDOWS:
        return _tool("create", host)
    with tempfile.TemporaryDirectory(dir=directory) as temporary:
        cert, key = Path(temporary) / "cert.pem", Path(temporary) / "key.pem"
        _openssl(
            "req", "-config", os.devnull, "-x509", "-newkey", "ec",
            "-pkeyopt", "ec_paramgen_curve:prime256v1", "-nodes", "-days", "3650",
            "-subj", "/CN=DeskHelm", "-out", str(cert), "-keyout", str(key),
            "-addext", f"subjectAltName=IP:{host}",
            "-addext", "basicConstraints=critical,CA:FALSE",
            "-addext", "keyUsage=critical,digitalSignature",
            "-addext", "extendedKeyUsage=serverAuth",
        )
        return cert.read_bytes() + key.read_bytes()


def _tls_identity(directory: Path, host: str, *, initialize: bool) -> tuple[ssl.SSLContext, str]:
    identity = directory / "identity.pem"
    try:
        pem = _read_private(identity, _IDENTITY_BYTES)
    except FileNotFoundError:
        if not initialize:
            raise RuntimeError("LAN TLS identity is missing for the device registry") from None
        pem = _create_identity(directory, host)
        _write_private(identity, pem)

    leaf, marker, _ = pem.partition(_PEM_END)
    if local.WINDOWS:
        # Only the certificate is checked; the key stays in this process.
        _tool("verify", host, leaf + marker + b"\n")
    else:
        _openssl(
            "verify", "-CAfile", str(identity), "-check_ss_sig",
            "-verify_ip", host, "-purpose", "sslserver", str(identity),
        )
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        context.load_cert_chain(identity, password=b"")
        if not marker:
            raise ValueError
        der = ssl.PEM_cert_to_DER_cert((leaf + marker).decode("ascii"))
    except (OSError, ValueError):
        raise RuntimeError("could not load the LAN TLS identity") from None
    return context, hashlib.sha256(der).hexdigest()


def _load_devices(path: Path) -> dict[str, str] | None:
    try:
        raw = _read_private(path, 4 * 1024)
    except FileNotFoundError:
        return None
    try:
        state = json.loads(raw)
        devices = state["devices"]
        if (
            state.keys() == {"version", "devices"}
            and type(state["version"]) is int
            and state["version"] == 1
            and isinstance(devices, dict)
            and len(devices) <= MAX_LAN_DEVICES
            and all(_DEVICE_ID.fullmatch(key) and _SHA256.fullmatch(value) for key, value in devices.items())
            and len(set(devices.values())) == len(devices)
        ):
            return devices
    except (KeyError, TypeError, ValueError, RecursionError):
        pass
    raise RuntimeError("LAN device registry is invalid")


class LanCredentials:
    """Serialize enrollment, authentication, and revocation for one profile."""

    def __init__(self, directory: Path) -> None:
        self._directory = directory
        self._registry = directory / "devices.json"
        self._profile_lock: int | None = None
        self._lock = Lock()
        self._enabled = False
        self._code: tuple[str, float] | None = None
        # Counts issued codes, so a view can tell its own from a later one.
        self.offer = 0
        self._devices: dict[str, str] = {}
        self._requests: dict[str, set[Callable[[], None]]] = {}

    def start(self, host: str) -> tuple[ssl.SSLContext, str]:
        self._directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        _check_private(self._directory.lstat(), stat.S_ISDIR)
        try:
            descriptor = _lock(self._directory / "service.lock")
        except BlockingIOError:
            raise RuntimeError("pairing is already running for this Bridge and address") from None
        try:
            devices = _load_devices(self._registry)
            identity = _tls_identity(self._directory, host, initialize=devices is None)
        except BaseException:
            os.close(descriptor)
            raise
        self._profile_lock = descriptor
        self._devices = devices or {}
        self._enabled = True
        return identity

    def close(self) -> None:
        with self._lock:
            self._disable()
            if self._profile_lock is not None:
                os.close(self._profile_lock)
                self._profile_lock = None

    def issue(self) -> str:
        with self._lock:
            self._require_enabled()
            code = secrets.token_urlsafe(24)
            self._code = code, time.monotonic() + PAIR_CODE_LIFETIME_SECONDS
            self.offer += 1
            return code

    def clear_pairing(self, offer: int | None = None) -> None:
        with self._lock:
            if offer is None or offer == self.offer:
                self._code = None

    def pairing_status(self, offer: int | None = None) -> str:
        """Expose an offer's validity (the current one's by default) without its code."""
        with self._lock:
            if self._code is None or offer not in (None, self.offer):
                return "inactive"
            return "expired" if time.monotonic() >= self._code[1] else "pending"

    def enroll(self, value: object) -> tuple[str, str] | None:
        if not isinstance(value, str) or not _CODE.fullmatch(value):
            return None
        with self._lock:
            self._require_enabled()
            pending = self._code
            if pending is None or time.monotonic() >= pending[1] or not hmac.compare_digest(value, pending[0]):
                return None
            if len(self._devices) >= MAX_LAN_DEVICES:
                raise RuntimeError("LAN device limit reached")
            token = secrets.token_urlsafe(32)
            device_id = secrets.token_urlsafe(12)
            if device_id in self._devices or self._lookup(token) is not None:
                raise RuntimeError("could not allocate a LAN device credential")
            self._save({**self._devices, device_id: self._digest(token)})
            self._code = None
            return token, device_id

    def authorized(self, token: str) -> bool:
        return self.device_id(token) is not None

    def device_id(self, token: str) -> str | None:
        with self._lock:
            return self._lookup(token)

    def watch_request(self, token: str, cancel: Callable[[], None]) -> str | None:
        with self._lock:
            device_id = self._lookup(token)
            if device_id is not None:
                self._requests.setdefault(device_id, set()).add(cancel)
            return device_id

    def unwatch_request(self, device_id: str, cancel: Callable[[], None]) -> None:
        with self._lock:
            requests = self._requests.get(device_id)
            if requests is not None:
                requests.discard(cancel)
                if not requests:
                    del self._requests[device_id]

    def list_devices(self) -> list[str]:
        with self._lock:
            self._require_enabled()
            return sorted(self._devices)

    def revoke(self, device_id: str) -> bool:
        with self._lock:
            self._require_enabled()
            if device_id not in self._devices:
                return False
            devices = self._devices.copy()
            del devices[device_id]
            self._save(devices)
            for cancel in self._requests.pop(device_id, ()):
                cancel()
            return True

    def _lookup(self, token: str) -> str | None:
        if not self._enabled or not _TOKEN.fullmatch(token):
            return None
        digest = self._digest(token)
        return next(
            (device for device, expected in self._devices.items() if hmac.compare_digest(digest, expected)),
            None,
        )

    @staticmethod
    def _digest(token: str) -> str:
        return hashlib.sha256(token.encode("ascii")).hexdigest()

    def _save(self, devices: dict[str, str]) -> None:
        data = json.dumps({"version": 1, "devices": devices}, sort_keys=True) + "\n"
        try:
            _write_private(self._registry, data.encode("ascii"))
        except OSError:
            self._disable()
            raise RuntimeError("could not save LAN device registry. LAN access is disabled") from None
        self._devices = devices

    def _require_enabled(self) -> None:
        if not self._enabled:
            raise RuntimeError("LAN device registry is unavailable")

    def _disable(self) -> None:
        self._enabled = False
        self._code = None
        for requests in self._requests.values():
            for cancel in requests:
                cancel()
        self._requests.clear()
