"""会话图片的私有快照。HTTP 读取前还必须核对当前会话的可见引用。"""

from __future__ import annotations

import base64
import os
from pathlib import Path
import re
import secrets
import stat
import tempfile
import time
from typing import Any
from urllib.parse import unquote

from deskhelm_protocol.local import WINDOWS, is_link, lock_file
from deskhelm_protocol.model import MAX_TEXT_CHARS
from deskhelm_protocol.paths import runtime_directory
from .attachments import LIFETIME_SECONDS, MAX_FILE_BYTES, MAX_STORE_BYTES, _private_directory

MAX_IMAGES = 256
_REF = re.compile(r"[0-9a-f]{64}")
_MARKDOWN = re.compile(r'!\[[^\]\n]{0,512}\]\(\s*([^\s)]+)(?:\s+"[^"\n]*")?\s*\)')


def media_type(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "image/webp"
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "image/gif"
    return None


def _root() -> Path:
    runtime = runtime_directory()
    if not os.environ.get("XDG_RUNTIME_DIR"):
        _private_directory(runtime.parent)
    _private_directory(runtime)
    _private_directory(runtime / "images")
    return runtime / "images"


def store_image(data: bytes, name: str) -> dict[str, Any] | None:
    mime = media_type(data)
    if not mime or len(data) > MAX_FILE_BYTES:
        return None
    if (not name.strip() or name in {".", ".."} or len(name) > 255 or "/" in name or "\\" in name
            or any(not c.isprintable() for c in name)):
        name = "image." + mime.split("/")[1]
    ref = secrets.token_hex(32)
    try:
        root = _root()
        lock = lock_file(root / ".lock", wait=True)
        try:
            files = []
            total = len(data)
            cutoff = time.time() - LIFETIME_SECONDS
            for entry in root.iterdir():
                if entry.name.startswith(".part-"):
                    entry.unlink()
                if not _REF.fullmatch(entry.name):
                    continue
                info = entry.lstat()
                if info.st_mtime < cutoff:
                    entry.unlink()
                else:
                    files.append((info.st_mtime_ns, entry, info.st_size))
                    total += info.st_size
            files.sort(reverse=True)
            while len(files) >= MAX_IMAGES or total > MAX_STORE_BYTES:
                _, oldest, size = files.pop()
                oldest.unlink()
                total -= size
            with tempfile.NamedTemporaryFile(dir=root, prefix=".part-", delete=False) as output:
                output.write(data)
            os.replace(output.name, root / ref)
        finally:
            os.close(lock)
    except OSError:
        return None
    return {"ref": ref, "name": name, "media_type": mime, "bytes": len(data)}


def _read(root: Path, relative: Path, *, private: bool = False) -> bytes | None:
    if relative.is_absolute() or not relative.parts or ".." in relative.parts or len(relative.parts) > 64:
        return None
    with os.fdopen(_open_windows(root, relative) if WINDOWS else _open(root, relative), "rb") as handle:
        info = os.fstat(handle.fileno())
        if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= MAX_FILE_BYTES:
            return None
        # On Windows the profile's access list stands in for the owner and mode.
        if private and ((not WINDOWS and (info.st_uid != os.getuid() or info.st_mode & 0o077))
                        or info.st_mtime < time.time() - LIFETIME_SECONDS):
            return None
        if not media_type(handle.read(16)):
            return None
        handle.seek(0)
        data = handle.read(MAX_FILE_BYTES + 1)
        return data if len(data) == info.st_size else None


def _open(root: Path, relative: Path) -> int:
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    directory = os.open(root, flags | os.O_DIRECTORY)
    try:
        for component in relative.parts[:-1]:
            child = os.open(component, flags | os.O_DIRECTORY, dir_fd=directory)
            os.close(directory)
            directory = child
        return os.open(relative.name, flags, dir_fd=directory)
    finally:
        os.close(directory)


def _open_windows(root: Path, relative: Path) -> int:
    """Windows has no descriptor-relative open: refuse every link on the way, then check what opened."""
    if relative.drive or relative.root or any(":" in part for part in relative.parts):
        raise OSError("the path leaves its root")
    current = root
    info = current.lstat()
    for component in relative.parts:
        if is_link(info) or not stat.S_ISDIR(info.st_mode):
            raise OSError("the path leaves its root")
        current = current / component
        info = current.lstat()
    if is_link(info):
        raise OSError("the path leaves its root")
    fd = os.open(current, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    try:
        # A file swapped for a link in between is another file.
        if not os.path.samestat(os.fstat(fd), info):
            raise OSError("the path changed while it was opened")
    except BaseException:
        os.close(fd)
        raise
    return fd


def read_image(ref: str) -> bytes | None:
    try:
        return _read(_root(), Path(ref), private=True) if _REF.fullmatch(ref) else None
    except OSError:
        return None


def file_image(path: str | Path, root: Path | None = None) -> dict[str, Any] | None:
    """仅已知的厂商图片和上传可省略项目根；回复中的路径必须传根目录。"""
    try:
        file = Path(path)
        if root is None:
            root = Path(file.anchor) if file.is_absolute() else Path.cwd()
        relative = file.relative_to(root) if file.is_absolute() else file
        data = _read(root, relative)
        return store_image(data, file.name) if data else None
    except (OSError, ValueError):
        return None


def inline_image(encoded: object) -> dict[str, Any] | None:
    if not isinstance(encoded, str) or len(encoded) > 4 * ((MAX_FILE_BYTES + 2) // 3):
        return None
    try:
        return store_image(base64.b64decode(encoded, validate=True), "image")
    except ValueError:
        return None


def with_images(text: str, *images: dict[str, Any] | None) -> dict[str, Any]:
    valid = [image for image in images if image][:8]
    return {"text": text, **({"images": valid} if valid else {})}


def _markdown_targets(text: str):
    # 示例代码和转义的标记不是图片请求。只解析普通文本行中的目标。
    offset = 0
    fence = ""
    for line in text.splitlines(keepends=True):
        stripped = line.lstrip()
        if fence:
            if stripped.startswith(fence) and not stripped.strip().strip(fence[0]):
                fence = ""
        elif stripped.startswith(("```", "~~~")):
            fence = stripped[:len(stripped) - len(stripped.lstrip(stripped[0]))]
        elif not line.startswith(("    ", "\t")):
            previous = 0
            quoted = False
            for match in _MARKDOWN.finditer(line):
                if line.count("`", previous, match.start()) % 2:
                    quoted = not quoted
                previous = match.end()
                if not quoted and not (match.start() and line[match.start() - 1] == "\\"):
                    yield offset + match.start(1), offset + match.end(1), match[1]
        offset += len(line)


# A Windows path: one drive at most, and no stream or scheme after it.
_DRIVE_PATH = re.compile(r"(?:[A-Za-z]:[\\/])?[^:]*")


def project_images(content: dict[str, Any], root: Path) -> dict[str, Any]:
    text = content.get("text", "")
    images = list(content.get("images", []))
    replacements = []
    for index, (start, end, value) in enumerate(_markdown_targets(text)):
        if index >= 32 or len(images) >= 8:
            break
        target = unquote(value)
        if target.startswith(("//", "\\\\")) or (
            not _DRIVE_PATH.fullmatch(target) if WINDOWS else ":" in target or "\\" in target
        ):
            continue
        image = file_image(target, root)
        if image:
            image["source"] = "deskhelm-image:" + image["ref"]
            replacements.append((start, end, image["source"]))
            images.append(image)
    for start, end, source in reversed(replacements):
        text = text[:start] + source + text[end:]
    return {**content, "text": text[:MAX_TEXT_CHARS], "images": images} if replacements else content
