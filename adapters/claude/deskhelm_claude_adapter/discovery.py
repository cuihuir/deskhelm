"""Read the active Claude Code inventory without attaching to a session."""

from __future__ import annotations

from contextlib import ExitStack, suppress
import errno
from functools import lru_cache
import json
import os
from pathlib import Path, PurePosixPath
import pty
import selectors
import shutil
import signal
import socket
import stat
import subprocess
import sys
import time
from uuid import UUID

from deskhelm_protocol.model import MAX_LABEL_CHARS

from .live_transport import live_marker_address, process_start_time


_LIST_TIMEOUT = 2.0
_MAX_OUTPUT_BYTES = 1024 * 1024
_MAX_HELP_BYTES = 64 * 1024
_MAX_CMDLINE_BYTES = 64 * 1024
_WRITER_LIST_TIMEOUT = 0.5
_WRITER_RETRY_SECONDS = 5.0


def _read_cli(
    executable: str, *arguments: str, max_bytes: int, terminal_output: bool = False,
    timeout: float | None = None,
) -> bytearray:
    argv = [executable, *arguments]
    timeout = _LIST_TIMEOUT if timeout is None else timeout
    deadline = time.monotonic() + timeout
    with ExitStack() as resources:
        terminal = None
        if terminal_output:
            master, slave = pty.openpty()
            resources.callback(os.close, master)
            terminal = resources.enter_context(os.fdopen(slave, "wb"))
        process = resources.enter_context(subprocess.Popen(
            argv,
            stdin=subprocess.DEVNULL,
            stdout=terminal if terminal is not None else subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        ))
        if terminal is not None:
            terminal.close()
            descriptor = master
        else:
            assert process.stdout is not None
            descriptor = process.stdout.fileno()
        output = bytearray()
        try:
            with selectors.DefaultSelector() as selector:
                selector.register(descriptor, selectors.EVENT_READ)
                while True:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0 or not selector.select(remaining):
                        raise subprocess.TimeoutExpired(argv, timeout)
                    try:
                        chunk = os.read(descriptor, min(65536, max_bytes + 1 - len(output)))
                    except OSError as error:
                        if terminal is not None and error.errno == errno.EIO:
                            break  # A terminal reports the last writer's exit as EIO.
                        raise
                    if not chunk:
                        break
                    output.extend(chunk)
                    if len(output) > max_bytes:
                        raise subprocess.SubprocessError("Claude discovery output exceeded its limit")
            if process.wait(timeout=max(0, deadline - time.monotonic())) != 0:
                raise subprocess.SubprocessError("Claude discovery command failed")
            return output
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    os.killpg(process.pid, signal.SIGKILL)


@lru_cache(maxsize=8)
def _supports_inventory(
    executable: str, _fingerprint: tuple[int, int, int, int], timeout: float | None = None,
) -> bool:
    # An older CLI may interpret an unknown subcommand as an initial prompt.
    # Require the help output for this subcommand before requesting its list.
    lines = _read_cli(executable, "agents", "--help", max_bytes=_MAX_HELP_BYTES, timeout=timeout).splitlines()
    return any(line.startswith(b"Usage: claude agents ") for line in lines) and any(
        line.split(maxsplit=1)[:1] == [b"--json"] for line in lines
    )


def _active_list(executable: str, *, timeout: float | None = None) -> object:
    return json.loads(_read_cli(executable, "agents", "--json", max_bytes=_MAX_OUTPUT_BYTES, timeout=timeout))


def _is_native_terminal(pid: int, executable: str) -> bool:
    process = Path("/proc") / str(pid)
    try:
        if process.stat().st_uid != os.geteuid():
            return False
        # Linux proc(5): the closing parenthesis of comm precedes state,
        # ppid, pgrp, session and tty_nr. The name may itself contain spaces.
        fields = (process / "stat").read_bytes().rsplit(b")", 1)[1].split()
        tty = int(fields[4]) & 0xFFFFFFFF
        if not tty or fields[0] in {b"Z", b"X", b"x"}:
            return False
        terminal_input = (process / "fd" / "0").stat()
        if not stat.S_ISCHR(terminal_input.st_mode) or terminal_input.st_rdev != tty:
            return False
        with (process / "cmdline").open("rb") as stream:
            command_line = stream.read(_MAX_CMDLINE_BYTES + 1)
        if not command_line.endswith(b"\x00") or len(command_line) > _MAX_CMDLINE_BYTES:
            return False
        command, *arguments = command_line[:-1].split(b"\x00")
        if os.path.basename(command) != b"claude" and not (process / "exe").samefile(executable):
            return False
        return b"-p" not in arguments and b"--print" not in arguments
    except (OSError, IndexError, ValueError):
        # A process can exit while its inventory row is being read.
        return False


def _inventory(executable: str | None = None, *, timeout: float | None = None) -> tuple[str, list] | None:
    if sys.platform != "linux":
        return None
    executable = shutil.which(executable or "claude")
    if not executable:
        return None
    try:
        executable = os.path.realpath(executable)
        details = os.stat(executable)
        fingerprint = (details.st_dev, details.st_ino, details.st_mtime_ns, details.st_size)
        if not _supports_inventory(executable, fingerprint, timeout):
            return None
        rows = _active_list(executable, timeout=timeout)
    except (OSError, subprocess.SubprocessError, ValueError, RecursionError):
        return None
    return (executable, rows) if isinstance(rows, list) else None


def active_session(native_id: UUID, executable: str) -> bool | None:
    """Check the vendor's active writers, including background sessions."""
    inventory = _inventory(executable)
    if inventory is None:
        return None
    _, rows = inventory
    for row in rows:
        if not isinstance(row, dict):
            return None
        session = row.get("sessionId")
        if not isinstance(session, str):
            return None
        try:
            listed_id = UUID(session)
        except ValueError:
            return None
        if listed_id != native_id:
            continue
        pid = row.get("pid")
        if type(pid) is not int or pid <= 0:
            return None
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            continue
        except OSError:
            return None
        return True
    return False


def _competing_writer(native_id: UUID, executable: str, own_pid: int) -> bool | None:
    inventory = _inventory(executable, timeout=_WRITER_LIST_TIMEOUT)
    if inventory is None:
        return None
    executable, rows = inventory
    complete = True
    for row in rows:
        session = row.get("sessionId") if isinstance(row, dict) else None
        try:
            listed_id = UUID(session) if isinstance(session, str) else None
        except ValueError:
            listed_id = None
        if listed_id is None:
            complete = False
        if listed_id != native_id:
            continue
        pid = row.get("pid")
        if type(pid) is not int or pid <= 0:
            complete = False
            continue
        if pid == own_pid:
            continue
        process = Path("/proc") / str(pid)
        try:
            started = process_start_time(pid)
            if (started is not None and process.stat().st_uid == os.geteuid()
                    and (process / "exe").samefile(executable) and process_start_time(pid) == started):
                return True
        except OSError:
            # The process may have exited or its PID may have been reused.
            continue
    return False if complete else None


class WriterConflict:
    """Latch verified contention for one DeskHelm session binding."""

    def __init__(self, executable: str | None) -> None:
        self.executable = executable
        self.detected = False
        self._retry_after = 0.0

    def check(self, native_id: UUID | None, own_pid: int | None) -> bool:
        if (self.detected or native_id is None or own_pid is None or not self.executable
                or time.monotonic() < self._retry_after):
            return self.detected
        competing = _competing_writer(native_id, self.executable, own_pid)
        if competing is None:
            self._retry_after = time.monotonic() + _WRITER_RETRY_SECONDS
        self.detected = competing is True
        return self.detected


def _has_live_lease(native_id: UUID, pid: int) -> bool:
    started = process_start_time(pid)
    if started is None:
        return False
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as query:
            query.connect(live_marker_address(native_id, pid, started))
    except OSError:
        return False
    return True


def session_info(row: dict) -> dict[str, str]:
    title = row.get("name")
    if not isinstance(title, str) or not title.isprintable() or "/" in title or "\\" in title:
        title = ""
    status = row.get("status")
    return {"mode": "background" if row.get("kind") == "background" else "foreground",
            "title": title[:MAX_LABEL_CHARS].strip(),
            "status": status if status in ("busy", "idle", "waiting") else "unknown"}

def verified_background(executable: str, pid: int, started: int, native_id: UUID, project: Path) -> dict | None:
    inventory = _inventory(executable, timeout=1.5)
    if inventory is None:
        return None
    binary, rows = inventory
    matches = []
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("sessionId"), str):
            return None
        try:
            parsed = UUID(row["sessionId"])
        except ValueError:
            return None
        if row.get("pid") == pid or parsed == native_id:
            matches.append(row)
    if len(matches) != 1:
        return None
    row = matches[0]
    cwd = row.get("cwd")
    if (row.get("state") in ("stopped", "failed") or row.get("kind") != "background" or row.get("sessionId") != str(native_id)
            or type(row.get("pid")) is not int or row["pid"] != pid or not isinstance(cwd, str)
            or not cwd.startswith("/") or row.get("status") not in ("busy", "idle", "waiting")):
        return None
    try:
        proc = Path("/proc") / str(pid)
        if (Path(cwd).resolve() == project and (proc / "cwd").samefile(project)
                and (proc / "exe").samefile(binary) and _is_native_terminal(pid, binary)
                and process_start_time(pid, foreground=True) == started):
            return session_info(row)
    except (ValueError, OSError, RuntimeError):
        pass
    return None

def discover() -> list[tuple[str, str, dict[str, str]]] | None:
    """Return confirmed native UUIDs and project labels, or None if unavailable."""
    inventory = _inventory()
    if inventory is None:
        return None
    executable, rows = inventory

    sessions = {}
    for row in rows:
        if not isinstance(row, dict) or row.get("kind") not in ("interactive", "background"):
            continue
        if row.get("kind") == "background" and row.get("state") in ("stopped", "failed"):
            continue
        session, pid, cwd = row.get("sessionId"), row.get("pid"), row.get("cwd")
        if not isinstance(session, str) or type(pid) is not int or pid <= 0:
            continue
        if not isinstance(cwd, str) or not cwd.startswith("/") or "\x00" in cwd:
            continue
        try:
            native_id = str(UUID(session))
        except ValueError:
            continue
        if native_id != session.lower() or native_id in sessions:
            continue
        if _is_native_terminal(pid, executable) and not _has_live_lease(UUID(native_id), pid):
            name = PurePosixPath(cwd).name
            label = "".join(character for character in name if character.isprintable()).strip()
            project = label[:MAX_LABEL_CHARS].rstrip() or "Claude"
            if row["kind"] == "background":
                sessions[native_id] = ("background-" + native_id, project, session_info(row))
            else:
                sessions[native_id] = (native_id, project, session_info(row))
    return list(sessions.values())
