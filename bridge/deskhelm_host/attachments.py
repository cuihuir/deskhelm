"""Private, bounded workstation storage for files explicitly sent with a prompt."""

from __future__ import annotations

import base64
from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import re
import shutil
import stat
import tempfile
import time
import unicodedata

from deskhelm_protocol.local import WINDOWS, is_link, lock_file
from deskhelm_protocol.model import SessionKey, attachment_scope
from deskhelm_protocol.paths import runtime_directory

MAX_FILE_BYTES = 8 * 1024 * 1024
MAX_STORE_BYTES = 128 * 1024 * 1024
MAX_FILES = 64
LIFETIME_SECONDS = 24 * 3600
_REF = re.compile(r"[a-f0-9]{64}")


class AttachmentError(ValueError):
    def __init__(self, status: int, code: str):
        super().__init__(code)
        self.status = status
        self.code = code


@dataclass(frozen=True, slots=True)
class Attachment:
    path: Path
    name: str
    media_type: str


def _private_directory(path: Path) -> None:
    path.mkdir(mode=0o700, exist_ok=True)
    info = path.lstat()
    if WINDOWS:
        # The profile's access list keeps other users out; a link could lead elsewhere.
        private = not is_link(info)
    else:
        private = info.st_uid == os.getuid() and not info.st_mode & 0o077
    if not stat.S_ISDIR(info.st_mode) or not private:
        raise OSError("attachment storage is not private")


def _command_folder(command_id: str) -> str:
    return hashlib.sha256(command_id.encode()).hexdigest()


def _file(directory: Path) -> Path:
    # Only a fully published directory has exactly one file under its command hash.
    (bucket,) = directory.iterdir()
    if not _REF.fullmatch(bucket.name) or is_link(bucket.lstat()):
        raise ValueError("invalid attachment")
    (file,) = bucket.iterdir()
    info = file.lstat()
    if not stat.S_ISREG(info.st_mode) or is_link(info):
        raise ValueError("invalid attachment")
    return file


def _validate(value: object) -> tuple[str, bytes]:
    if not isinstance(value, dict) or set(value) != {"name", "data"}:
        raise AttachmentError(400, "invalid_attachment")
    name, data = value["name"], value["data"]
    if (not isinstance(name, str) or not name.strip() or name in {".", ".."} or "/" in name
            or "\\" in name or any(unicodedata.category(c) in {"Cc", "Cs", "Cf"} for c in name)
            or len(name.encode()) > 255 or not isinstance(data, str)):
        raise AttachmentError(400, "invalid_attachment")
    if len(data) > 4 * ((MAX_FILE_BYTES + 2) // 3):
        raise AttachmentError(413, "attachment_too_large")
    try:
        content = base64.b64decode(data, validate=True)
    except ValueError:
        raise AttachmentError(400, "invalid_attachment") from None
    if len(content) > MAX_FILE_BYTES:
        raise AttachmentError(413, "attachment_too_large")
    return name, content


def stage_attachment(value: object, issuer: str, target: SessionKey, command_id: str) -> str:
    name, content = _validate(value)
    digest = hashlib.sha256(name.encode() + b"\x00")
    digest.update(content)
    ref = attachment_scope(issuer, target, command_id) + digest.hexdigest()[:32]
    runtime = runtime_directory()
    if not os.environ.get("XDG_RUNTIME_DIR"):
        _private_directory(runtime.parent)
    root = runtime / "uploads"
    _private_directory(runtime)
    _private_directory(root)
    destination = root / ref
    # One lock across the Web, LAN and public listeners makes the quota and
    # publication atomic. A crashed writer can only leave a staging directory.
    lock = lock_file(root / ".lock", wait=True)
    try:
        cutoff = time.time() - LIFETIME_SECONDS
        total = count = 0
        for entry in root.iterdir():
            if entry.name == ".lock":
                continue
            if is_link(entry.lstat()) or not entry.is_dir():
                raise OSError("unexpected upload entry")
            if entry.name.startswith(".part-"):
                shutil.rmtree(entry)
                continue
            if not _REF.fullmatch(entry.name):
                raise OSError("unexpected upload directory")
            if entry.stat().st_mtime < cutoff:
                shutil.rmtree(entry)
                continue
            count += 1
            total += _file(entry).stat().st_size
        if destination.is_dir():
            return ref
        if count >= MAX_FILES or total + len(content) > MAX_STORE_BYTES:
            raise AttachmentError(507, "attachment_storage_full")
        temporary = Path(tempfile.mkdtemp(prefix=".part-", dir=root))
        try:
            bucket = temporary / _command_folder(command_id)
            bucket.mkdir(mode=0o700)
            fd = os.open(bucket / name, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
            with os.fdopen(fd, "wb") as output:
                output.write(content)
            temporary.rename(destination)
        finally:
            if temporary.exists():
                shutil.rmtree(temporary)
    finally:
        os.close(lock)
    return ref


def resolve_attachment(ref: str, command_id: str) -> Attachment:
    if not isinstance(ref, str) or not _REF.fullmatch(ref):
        raise ValueError("invalid attachment")
    folder = runtime_directory() / "uploads" / ref
    try:
        if is_link(folder.lstat()) or folder.stat().st_mtime < time.time() - LIFETIME_SECONDS:
            raise ValueError("expired attachment")
        path = _file(folder)
        if path.parent.name != _command_folder(command_id):
            raise ValueError("attachment command mismatch")
        with path.open("rb") as handle:
            header = handle.read(16)
    except OSError:
        raise ValueError("attachment unavailable") from None
    media = "application/octet-stream"
    if header.startswith(b"\x89PNG\r\n\x1a\n"):
        media = "image/png"
    elif header.startswith(b"\xff\xd8\xff"):
        media = "image/jpeg"
    elif header.startswith(b"RIFF") and header[8:12] == b"WEBP":
        media = "image/webp"
    return Attachment(path, path.name, media)
