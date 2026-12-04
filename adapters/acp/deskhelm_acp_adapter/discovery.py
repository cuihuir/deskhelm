"""Read Grok Build's open TUI registry without connecting to an agent."""

from __future__ import annotations

from datetime import datetime
import json
import os
from pathlib import Path, PurePosixPath
import stat
import sys
import time
from uuid import UUID

from deskhelm_protocol.model import MAX_LABEL_CHARS


_MAX_REGISTRY_BYTES = 1024 * 1024
_MAX_REGISTRY_ROWS = 4096


def _read_registry(path: Path) -> object:
    descriptor = os.open(path, os.O_RDONLY | os.O_NONBLOCK | os.O_NOFOLLOW)
    with os.fdopen(descriptor, "rb") as stream:
        info = os.fstat(stream.fileno())
        if not stat.S_ISREG(info.st_mode) or info.st_uid != os.geteuid() or info.st_mode & 0o022:
            return None
        data = stream.read(_MAX_REGISTRY_BYTES + 1)
    return json.loads(data) if len(data) <= _MAX_REGISTRY_BYTES else None


def _is_live_tui(pid: int, start: int) -> bool:
    process = Path("/proc") / str(pid)
    try:
        if process.stat().st_uid != os.geteuid():
            return False
        # Linux proc_pid_stat(5): after comm, state is field 3, tty_nr
        # is field 7, and starttime (the Grok token) is field 22.
        fields = (process / "stat").read_bytes().rsplit(b")", 1)[1].split()
        tty = int(fields[4]) & 0xFFFFFFFF
        if not tty or fields[0] in {b"Z", b"X", b"x"} or int(fields[19]) != start:
            return False
        for fd in ("0", "1"):
            terminal = (process / "fd" / fd).stat()
            if not stat.S_ISCHR(terminal.st_mode) or terminal.st_rdev != tty:
                return False
        return True
    except (OSError, IndexError, ValueError):
        return False


def discover() -> list[tuple[str, str]] | None:
    """Return confirmed native UUIDs and project labels, or None if unavailable."""
    if sys.platform != "linux":
        return None
    try:
        grok_home = os.environ.get("GROK_HOME")
        directory = Path(grok_home) if grok_home else Path.home() / ".grok"
        if not directory.is_absolute():
            return None
        rows = _read_registry(directory / "active_sessions.json")
        boot_time = time.time() - time.clock_gettime(time.CLOCK_BOOTTIME)
    except (OSError, RuntimeError, ValueError, RecursionError):
        return None
    if not isinstance(rows, list) or len(rows) > _MAX_REGISTRY_ROWS:
        return None

    sessions: dict[str, str] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        session, opened = row.get("session_id"), row.get("opened_at")
        pid, start, cwd = row.get("pid"), row.get("pid_start"), row.get("cwd")
        if not isinstance(session, str) or len(session) != 36 or not isinstance(opened, str):
            continue
        if type(pid) is not int or not 0 < pid < 2**31 or type(start) is not int or start <= 0:
            continue
        if not isinstance(cwd, str) or not cwd.startswith("/") or "\x00" in cwd:
            continue
        try:
            native_id = str(UUID(session))
            opened_at = datetime.fromisoformat(opened)
        except ValueError:
            continue
        if native_id != session.lower() or native_id in sessions:
            continue
        if opened_at.tzinfo is None or opened_at.timestamp() < boot_time:
            continue
        if _is_live_tui(pid, start):
            name = PurePosixPath(cwd).name
            label = "".join(character for character in name if character.isprintable()).strip()
            sessions[native_id] = label[:MAX_LABEL_CHARS].rstrip() or "Grok"
    return list(sessions.items())
