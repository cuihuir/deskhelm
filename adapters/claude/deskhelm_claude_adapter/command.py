from __future__ import annotations

from collections.abc import Callable, Iterator
from contextlib import ExitStack, contextmanager
import errno
import json
import os
import socket
import subprocess
from uuid import UUID

from .discovery import _read_cli, active_session


def claude_argv(
    native_id: UUID | None = None, *, resume: bool = False, executable: str = "claude",
    allow_access: bool = False, full_access: bool = False,
) -> list[str]:
    """Start one long-lived Claude stream. The prompt is never an argument."""
    if full_access and (resume or not allow_access or native_id is None):
        raise ValueError("full access requires a new managed Claude session")
    if resume and native_id is None:
        raise ValueError("a native UUID is required to resume Claude")
    argv = [
        executable,
        "-p",
        "--input-format",
        "stream-json",
        "--output-format",
        "stream-json",
        "--verbose",
        "--include-partial-messages",
        # Without this a foreground subagent's text and everything a nested one
        # does are left out (Claude Code 2.1.312).
        "--forward-subagent-text",
        "--permission-mode",
        "bypassPermissions" if full_access else "default",
        "--permission-prompts",
        "host",
        # Without this, -p never sends can_use_tool and silently denies every
        # tool that needs permission (Claude Code 2.1.312).
        "--permission-prompt-tool",
        "stdio",
        "--strict-mcp-config",
    ]
    if allow_access:
        argv.append("--allow-dangerously-skip-permissions")
    if native_id is not None:
        argv.extend(("--resume" if resume else "--session-id", str(native_id)))
    if resume:
        # A scoped no-op SessionStart hook makes Claude emit its own UUID
        # and startup source before it consumes any user message.
        settings = {"hooks": {"SessionStart": [{
            "matcher": "resume",
            "hooks": [{"type": "command", "command": "true"}],
        }]}}
        argv.extend(("--include-hook-events", "--settings", json.dumps(settings, separators=(",", ":"))))
    return argv


def native_flags(executable: str) -> frozenset[bytes]:
    try:
        # Bun can exit before a long help screen drains to a pipe.
        help_output = _read_cli(executable, "--help", max_bytes=64 * 1024, terminal_output=True)
    except (OSError, subprocess.SubprocessError):
        return frozenset()
    return frozenset(bytes(token.rstrip(b",")) for line in help_output.splitlines()
                     for token in line.lstrip().split(b"  ", 1)[0].split() if token.startswith(b"--"))


class NativeSessionUnavailable(RuntimeError):
    """The host cannot safely open a native session."""


def _native_session_address(native_id: UUID) -> str:
    return f"\0deskhelm-claude-{os.geteuid()}-{native_id.hex}"


def native_session_reserved(native_id: UUID) -> bool:
    """Return whether a cooperating local DeskHelm writer holds the UUID."""
    try:
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as query:
            query.connect(_native_session_address(native_id))
    except OSError:
        return False
    return True


@contextmanager
def native_session_lease(
    native_id: UUID | None, *, resume: bool, executable: str,
) -> Iterator[Callable[[UUID], None]]:
    # The Linux abstract address reserves one writer for this user's UUID
    # across working directories and Bridge sockets. It disappears on exit.
    with ExitStack() as leases:
        def reserve(session: UUID) -> None:
            lease = leases.enter_context(socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM))
            try:
                lease.bind(_native_session_address(session))
            except OSError as error:
                if error.errno != errno.EADDRINUSE:
                    raise
                raise NativeSessionUnavailable("this Claude session is already open in DeskHelm") from error

        if native_id is not None:
            reserve(native_id)
        if resume:
            assert native_id is not None
            active = active_session(native_id, executable)
            if active is None:
                raise NativeSessionUnavailable("cannot verify active Claude sessions with this CLI")
            if active:
                raise NativeSessionUnavailable("this Claude session is still open in Claude Code; close it first")
        yield reserve


def runtime_version(executable: str = "claude") -> str:
    try:
        completed = subprocess.run(
            [executable, "--version"],
            check=False,
            capture_output=True,
            text=True,
            timeout=5,
        )
    except (OSError, subprocess.TimeoutExpired):
        return "claude-code"
    line = completed.stdout.strip().splitlines()
    if completed.returncode != 0 or not line:
        return "claude-code"
    text = line[0].strip()
    return text[:128] if text else "claude-code"
