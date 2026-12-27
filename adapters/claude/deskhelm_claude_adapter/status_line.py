"""Run the user's Claude Code ``statusLine`` command for the operator (ADR 0073).

The mod API does not expose the rendered line, and a stream-json session has
none, so the host runs the same command. It never submits a prompt.
"""

from __future__ import annotations

from contextlib import suppress
from datetime import datetime
import json
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
from threading import Condition, Thread
import time
from typing import Any, Callable

from deskhelm_protocol.model import MAX_STATUS_LINE_CHARS

_REFRESH_SECONDS = 120
_MIN_INTERVAL_SECONDS = 5
_TIMEOUT_SECONDS = 5
_MAX_SETTINGS_BYTES = 1024 * 1024
_MAX_LINES = 3
_MANAGED_SETTINGS = Path("/etc/claude-code/managed-settings.json")
# OSC, such as a hyperlink, then CSI and the remaining two-byte escapes.
_ESCAPES = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)|\x1b\[[0-?]*[ -/]*[@-~]|\x1b[ -/]*[0-~]")


def _settings(path: Path) -> dict[str, Any]:
    try:
        with path.open("rb") as file:
            value = json.loads(file.read(_MAX_SETTINGS_BYTES))
    except (OSError, ValueError, RecursionError):
        return {}
    return value if isinstance(value, dict) else {}


def status_command() -> str | None:
    """The managed or user command. A project's own is left to the terminal, which asks for trust."""
    managed = _settings(_MANAGED_SETTINGS)
    user = _settings(Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude") / "settings.json")
    if managed.get("disableAllHooks") is True:
        return None
    line = managed.get("statusLine")
    if line is None and managed.get("allowManagedHooksOnly") is not True and user.get("disableAllHooks") is not True:
        line = user.get("statusLine")
    command = line.get("command") if isinstance(line, dict) and line.get("type") == "command" else None
    return command if isinstance(command, str) and command.strip() else None


def display_text(output: str) -> str:
    lines = ("".join(c for c in line.replace("\t", " ") if c.isprintable()).strip()
             for line in _ESCAPES.sub("", output).splitlines())
    return "\n".join([line for line in lines if line][:_MAX_LINES])[:MAX_STATUS_LINE_CHARS].rstrip()


def usage_fields(message: dict[str, Any]) -> dict[str, Any]:
    """The mod's ``$.session.usage()`` figures under the names a status line command reads."""
    fields: dict[str, Any] = {}
    model = message.get("model")
    if isinstance(model, str) and 0 < len(model) <= 128:
        fields["model"] = {"id": model, "display_name": model}
    context = message.get("context")
    if isinstance(context, dict):
        percent = context.get("percent")
        fields["context_window"] = {
            "total_input_tokens": context.get("tokens") or 0,
            "context_window_size": context.get("window"),
            "used_percentage": percent,
            "remaining_percentage": 100 - percent if isinstance(percent, (int, float)) else None,
        }
    limits = {}
    for limit in message.get("limits") or ():
        if limit["kind"] in ("five_hour", "seven_day", "spend_limit"):
            limits[limit["kind"]] = {"used_percentage": limit["percentUsed"]}
            if limit.get("resetsAt"):
                limits[limit["kind"]]["resets_at"] = int(datetime.fromisoformat(limit["resetsAt"]).timestamp())
    if limits:
        fields["rate_limits"] = limits
    return fields


def _run(command: str, cwd: Path, fields: dict[str, Any]) -> str:
    try:
        process = subprocess.Popen(
            [shutil.which("bash") or "/bin/sh", "-c", command], cwd=cwd, start_new_session=True,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            encoding="utf-8", errors="replace",
        )
    except OSError:
        return ""
    try:
        output, _ = process.communicate(json.dumps(fields), timeout=_TIMEOUT_SECONDS)
        return display_text(output) if process.returncode == 0 else ""
    except (OSError, subprocess.TimeoutExpired):
        # The shell is not reaped yet, so its group still names this command.
        with suppress(OSError):
            os.killpg(process.pid, signal.SIGKILL)
        process.wait()
        return ""
    finally:
        process.stdout.close()


class StatusLine:
    """Refresh the line in the background; ``text`` is the last result for the current session."""

    def __init__(self, cwd: Path, version: str) -> None:
        self.text = ""
        self._cwd = cwd
        self._base = {"cwd": str(cwd), "workspace": {"current_dir": str(cwd), "project_dir": str(cwd), "added_dirs": []},
                      "version": version.partition(" ")[0]}
        self._publish: Callable[[], None] = lambda: None
        self._changed = Condition()
        self._fields: dict[str, Any] | None = None
        self._epoch = 0
        self._due = self._stopped = False
        self._thread: Thread | None = None

    def start(self, publish: Callable[[], None]) -> None:
        """``publish`` runs on the refresh thread, without this object's lock."""
        self._publish = publish
        self._thread = Thread(target=self._loop, name="deskhelm-status-line", daemon=True)
        self._thread.start()

    def select(self, native_id: str | None) -> None:
        """Forget the previous session's line. Without a session nothing runs."""
        with self._changed:
            self._epoch += 1
            self.text = ""
            self._fields = None if native_id is None else {**self._base, "session_id": native_id}
            self._due = native_id is not None
            self._changed.notify_all()

    def refresh(self, **fields: Any) -> None:
        with self._changed:
            if self._fields is not None:
                self._fields = {**self._fields, **fields}
                self._due = True
                self._changed.notify_all()

    def close(self) -> None:
        with self._changed:
            self._stopped = True
            self._changed.notify_all()

    def _loop(self) -> None:
        while True:
            with self._changed:
                self._changed.wait_for(lambda: self._due or self._stopped, _REFRESH_SECONDS)
                if self._stopped:
                    return
                self._due = False
                epoch, fields = self._epoch, self._fields
            if fields is None:
                continue
            command = status_command()
            text = _run(command, self._cwd, fields) if command else ""
            with self._changed:
                changed = epoch == self._epoch and text != self.text
                if changed:
                    self.text = text
            if changed:
                self._publish()
            # A burst of events folds into one more run; a new selection goes at once.
            deadline = time.monotonic() + _MIN_INTERVAL_SECONDS
            with self._changed:
                self._changed.wait_for(lambda: self._stopped or self._epoch != epoch, deadline - time.monotonic())
