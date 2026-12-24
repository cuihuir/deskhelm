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
import tempfile
from threading import Lock
import time
from typing import Callable

if os.name == "nt":
    import msvcrt
    import ntsecuritycon
    import win32api
    import win32security as security
else:
    import fcntl

PAIR_CODE_LIFETIME_SECONDS = 120
MAX_LAN_DEVICES = 16
_CODE = re.compile(r"[A-Za-z0-9_-]{32}")
_TOKEN = re.compile(r"[A-Za-z0-9_-]{43}")
_DEVICE_ID = re.compile(r"[A-Za-z0-9_-]{16}")
_SHA256 = re.compile(r"[0-9a-f]{64}")
_PEM_END = b"-----END CERTIFICATE-----"


def _check_private(mode: int, owner: int, file_type: Callable[[int], bool]) -> None:
    if not file_type(mode) or owner != os.getuid() or mode & 0o077:
        raise OSError("LAN pairing state must be private to the current user")


def _private_file(path: Path, flags: int) -> int:
    if os.name == "nt":
        if path.is_symlink() or path.is_dir():
            raise OSError("LAN pairing state cannot be a link")
        return os.open(path, flags | os.O_BINARY)
    descriptor = os.open(path, flags | os.O_NOFOLLOW | os.O_NONBLOCK, 0o600)
    try:
        info = os.fstat(descriptor)
        _check_private(info.st_mode, info.st_uid, stat.S_ISREG)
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
        with handle:
            handle.write(value)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
        if os.name != "nt":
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


def _windows_identity(identity: Path, host: str, *, initialize: bool) -> bytes:
    from datetime import datetime, timedelta, timezone
    from ipaddress import IPv4Address
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec

    now = datetime.now(timezone.utc)
    address = x509.IPAddress(IPv4Address(host))
    try:
        pem = _read_private(identity, 16 * 1024)
    except FileNotFoundError:
        if not initialize:
            raise RuntimeError("LAN TLS identity is missing for the device registry") from None
        key = ec.generate_private_key(ec.SECP256R1())
        name = x509.Name([x509.NameAttribute(x509.NameOID.COMMON_NAME, "DeskHelm")])
        cert = (
            x509.CertificateBuilder()
            .subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number())
            .not_valid_before(now - timedelta(minutes=5)).not_valid_after(now + timedelta(days=3650))
            .add_extension(x509.SubjectAlternativeName([address]), critical=False)
            .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
            .add_extension(x509.KeyUsage(True, False, False, False, False, False, False, False, False), critical=True)
            .add_extension(x509.ExtendedKeyUsage([x509.ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
            .sign(key, hashes.SHA256())
        )
        pem = cert.public_bytes(serialization.Encoding.PEM) + key.private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption(),
        )
        _write_private(identity, pem)
    else:
        cert = x509.load_pem_x509_certificate(pem)
        cert.verify_directly_issued_by(cert)
        if (not cert.not_valid_before_utc <= now <= cert.not_valid_after_utc
                or address not in cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
                or x509.ExtendedKeyUsageOID.SERVER_AUTH not in cert.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value):
            raise RuntimeError("invalid LAN TLS certificate")
    return pem


def _openssl_identity(identity: Path, host: str, *, initialize: bool) -> bytes:
    try:
        pem = _read_private(identity, 16 * 1024)
    except FileNotFoundError:
        if not initialize:
            raise RuntimeError("LAN TLS identity is missing for the device registry") from None
        with tempfile.TemporaryDirectory(dir=identity.parent) as temporary:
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
            pem = cert.read_bytes() + key.read_bytes()
        _write_private(identity, pem)

    _openssl(
        "verify", "-CAfile", str(identity), "-check_ss_sig",
        "-verify_ip", host, "-purpose", "sslserver", str(identity),
    )
    return pem


def _tls_identity(directory: Path, host: str, *, initialize: bool) -> tuple[ssl.SSLContext, str]:
    identity = directory / "identity.pem"
    load = _windows_identity if os.name == "nt" else _openssl_identity
    pem = load(identity, host, initialize=initialize)
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.minimum_version = ssl.TLSVersion.TLSv1_2
    try:
        context.load_cert_chain(identity, password=b"")
        leaf, marker, _ = pem.partition(_PEM_END)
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
        self._devices: dict[str, str] = {}
        self._requests: dict[str, set[Callable[[], None]]] = {}

    def start(self, host: str) -> tuple[ssl.SSLContext, str]:
        self._directory.mkdir(mode=0o700, parents=True, exist_ok=True)
        info = self._directory.lstat()
        if os.name == "nt":
            if not stat.S_ISDIR(info.st_mode) or info.st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT:
                raise OSError("LAN pairing state must be a private directory")
            token = security.OpenProcessToken(win32api.GetCurrentProcess(), ntsecuritycon.TOKEN_QUERY)
            user, _ = security.GetTokenInformation(token, security.TokenUser)
            acl = security.ACL()
            acl.AddAccessAllowedAceEx(
                security.ACL_REVISION, security.SUB_CONTAINERS_AND_OBJECTS_INHERIT, ntsecuritycon.FILE_ALL_ACCESS, user,
            )
            security.SetNamedSecurityInfo(
                str(self._directory), security.SE_FILE_OBJECT,
                security.DACL_SECURITY_INFORMATION | security.PROTECTED_DACL_SECURITY_INFORMATION,
                None, None, acl, None,
            )
        else:
            _check_private(info.st_mode, info.st_uid, stat.S_ISDIR)
        descriptor = _private_file(self._directory / "service.lock", os.O_CREAT | os.O_RDWR)
        try:
            try:
                if os.name == "nt":
                    msvcrt.locking(descriptor, msvcrt.LK_NBLCK, 1)
                else:
                    fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except (BlockingIOError, PermissionError):
                raise RuntimeError("pairing is already running for this Bridge and address") from None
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
            return code

    def clear_pairing(self) -> None:
        with self._lock:
            self._code = None

    def pairing_status(self) -> str:
        """Expose the current offer's validity without disclosing its code."""
        with self._lock:
            if self._code is None:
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
