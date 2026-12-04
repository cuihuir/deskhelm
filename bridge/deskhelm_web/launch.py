"""Allow a paired device to open an approved local project in a native host."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
from threading import Event, Lock, Thread
import time
from typing import Any
from urllib.parse import parse_qs
import uuid

from deskhelm_protocol import SessionKey

from .server import _COMMAND_ID

_VENDORS = {"codex": "Codex", "claude": "Claude Code", "grok": "Grok"}
_PROJECT_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
_LEASE_SUFFIX = re.compile(r"[0-9a-f]{32}")
_MAX_PROJECTS = 32
_MAX_PENDING = 4
_MAX_TERMINALS = 8
_MAX_RECEIPTS = 1024
_STARTUP_SECONDS = 45


@dataclass(slots=True)
class _Receipt:
    project_id: str
    agent_id: str
    launch_id: str
    deadline: float
    status: str = "pending"
    code: str = "waiting_for_session"
    session: SessionKey | None = None
    first_binding: SessionKey | None = None

    def reply(self, command_id: str) -> tuple[int, dict[str, Any]]:
        return (202 if self.status == "pending" else 200), {
            "command_id": command_id,
            "status": self.status,
            "code": self.code,
            "session": self.session.to_dict() if self.session is not None else None,
        }

    def matches(self, key: SessionKey) -> bool:
        if key.agent_id != self.agent_id or key.project_id != self.project_id:
            return False
        if self.agent_id not in ("codex", "claude"):
            return key.session_id == self.launch_id
        prefix = self.launch_id + "-"
        return key.session_id.startswith(prefix) and bool(_LEASE_SUFFIX.fullmatch(key.session_id[len(prefix):]))


def _projects(entries: Iterable[str]) -> dict[str, Path]:
    projects: dict[str, Path] = {}
    for entry in entries:
        name, _, directory = entry.partition("=")
        if not _PROJECT_ID.fullmatch(name) or name in projects or len(projects) >= _MAX_PROJECTS:
            raise ValueError(f"use up to {_MAX_PROJECTS} unique --launch-project IDs (letters, numbers, _ or -)")
        path = Path(directory)
        if not path.is_absolute() or not path.is_dir():
            raise ValueError(f"--launch-project {name} needs an existing absolute directory")
        projects[name] = path.resolve(strict=True)
    return projects


class NativeLaunch:
    def __init__(self, socket_path: Path, entries: Iterable[str], stop: Event) -> None:
        self._projects = _projects(entries)
        if self._projects and not socket_path.is_absolute():
            raise ValueError("native launch requires an absolute Bridge socket")
        self._socket_path = socket_path
        self._stop = stop
        self._lock = Lock()
        self._epoch = uuid.uuid4().hex
        self._receipts: dict[tuple[str, str], _Receipt] = {}
        self._terminals: dict[tuple[str, Path], subprocess.Popen[bytes]] = {}
        self._worker: Thread | None = None
        # Relative search entries would change meaning in a selected project.
        self._path = os.pathsep.join(
            item for item in os.get_exec_path() if Path(item).is_absolute()
        )

    def start(self) -> None:
        if self._projects:
            self._worker = Thread(target=self._reap, name="deskhelm-launch", daemon=True)
            self._worker.start()

    def close(self) -> None:
        if self._worker is not None:
            self._worker.join(timeout=1)

    def _reap(self) -> None:
        while not self._stop.wait(0.5):
            with self._lock:
                self._refresh_locked()

    def _refresh_locked(self) -> None:
        now = time.monotonic()
        for receipt in self._receipts.values():
            if receipt.status == "pending" and now >= receipt.deadline:
                receipt.status, receipt.code = "unknown", "launch_unconfirmed"
        for key, process in list(self._terminals.items()):
            if process.poll() is not None:
                del self._terminals[key]

    def catalog(self) -> dict[str, Any]:
        vendors = [
            {"id": name, "label": label}
            for name, label in _VENDORS.items() if shutil.which(name, path=self._path)
        ] if self._projects and shutil.which("kitty", path=self._path) else []
        return {
            "enabled": bool(vendors),
            "epoch": self._epoch,
            "projects": [{"id": name, "label": name} for name in self._projects],
            "vendors": vendors,
        }

    def submit(self, device_id: str, value: object, *, connected: bool) -> tuple[int, dict[str, Any]]:
        if (not isinstance(value, dict) or value.keys() != {"epoch", "command_id", "project_id", "agent_id"}
                or any(not isinstance(item, str) for item in value.values())
                or not _COMMAND_ID.fullmatch(value["command_id"])):
            return 400, {"error": "invalid_launch_request"}
        command_id, project_id, agent_id = value["command_id"], value["project_id"], value["agent_id"]
        if value["epoch"] != self._epoch:
            return 409, {"error": "launch_epoch_changed"}
        if not self._projects:
            return 403, {"error": "launch_disabled"}
        with self._lock:
            self._refresh_locked()
            key = device_id, command_id
            prior = self._receipts.get(key)
            if prior is not None:
                if (prior.project_id, prior.agent_id) != (project_id, agent_id):
                    return 409, {"error": "launch_command_conflict"}
                return prior.reply(command_id)
            cwd = self._projects.get(project_id)
            if cwd is None or agent_id not in _VENDORS:
                return 403, {"error": "launch_not_allowed"}
            kitty = shutil.which("kitty", path=self._path)
            if not kitty or not shutil.which(agent_id, path=self._path):
                return 403, {"error": "launch_not_allowed"}
            if not connected or self._stop.is_set():
                return 503, {"error": "bridge_unavailable"}
            terminal = agent_id, cwd
            if (len(self._receipts) >= _MAX_RECEIPTS or len(self._terminals) >= _MAX_TERMINALS
                    or terminal in self._terminals
                    or sum(r.status == "pending" for r in self._receipts.values()) >= _MAX_PENDING):
                return 503, {"error": "launch_busy"}
            launch_id = f"mobile-{uuid.uuid4().hex}"
            receipt = self._receipts[key] = _Receipt(
                project_id, agent_id, launch_id, time.monotonic() + _STARTUP_SECONDS,
            )
            try:
                if not cwd.is_dir() or cwd.resolve(strict=True) != cwd:
                    raise OSError("the approved directory is no longer available")
                argv = [
                    kitty, "--session=none", "--hold", sys.executable, "-I", "-m", "deskhelm_host", agent_id,
                    "--socket", str(self._socket_path), "--no-start-bridge", "--project-id", project_id,
                    "--session-id", launch_id,
                ]
                if agent_id == "codex":
                    argv.extend(("--codex-sandbox", "read-only", "--prepare-empty-thread"))
                self._terminals[terminal] = subprocess.Popen(
                    argv,
                    cwd=cwd, env={**os.environ, "PATH": self._path}, start_new_session=True,
                    stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                )
            except OSError:
                receipt.status, receipt.code = "failed", "launch_failed"
            return receipt.reply(command_id)

    def read(self, device_id: str, query: str) -> tuple[int, dict[str, Any]]:
        try:
            fields = parse_qs(query, keep_blank_values=True, max_num_fields=2, strict_parsing=True)
            if fields.keys() != {"epoch", "command_id"} or any(len(v) != 1 for v in fields.values()):
                raise ValueError
            epoch, command_id = fields["epoch"][0], fields["command_id"][0]
            if not _COMMAND_ID.fullmatch(command_id):
                raise ValueError
        except ValueError:
            return 400, {"error": "invalid_launch_request"}
        if epoch != self._epoch:
            return 409, {"error": "launch_epoch_changed"}
        with self._lock:
            self._refresh_locked()
            receipt = self._receipts.get((device_id, command_id))
            return receipt.reply(command_id) if receipt is not None else (404, {"error": "launch_not_found"})

    def observe(self, sessions: Mapping[SessionKey, dict[str, Any]]) -> None:
        if not self._projects:
            return
        with self._lock:
            self._refresh_locked()
            for receipt in self._receipts.values():
                if receipt.status != "pending":
                    continue
                if receipt.first_binding is None:
                    # After replay, retain the first matching key even if the
                    # native user already selected another thread. If the order
                    # cannot be reconstructed, let the receipt stay unknown.
                    matches = sorted((view["opened_at"], key.session_id, key) for key, view in sessions.items()
                                     if receipt.matches(key))
                    if not matches or (len(matches) > 1 and matches[0][0] == matches[1][0]):
                        continue
                    receipt.first_binding = matches[0][2]
                view = sessions.get(receipt.first_binding)
                if view is not None and view["lifecycle"] == "active" and view["activity"] != "starting":
                    receipt.status, receipt.code = "opened", "session_opened"
                    receipt.session = receipt.first_binding
