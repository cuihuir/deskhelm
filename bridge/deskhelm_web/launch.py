"""Allow an authenticated operator to open an approved local project in a native host."""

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

from .directories import Directory, LaunchDirectories
from .http import COMMAND_ID

_VENDORS = {"codex": "Codex", "claude": "Claude Code", "grok": "Grok"}
_LEASE_SUFFIX = re.compile(r"[0-9a-f]{32}")
_MAX_PENDING = 4
_MAX_TERMINALS = 8
_MAX_RECEIPTS = 1024
_STARTUP_SECONDS = 45


@dataclass(slots=True)
class _Receipt:
    directory_id: str
    project_id: str
    agent_id: str
    launch_id: str
    deadline: float
    epoch: str
    full_access: bool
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


class NativeLaunch:
    def __init__(self, socket_path: Path, entries: Iterable[str], stop: Event, *, roots: Iterable[str] = ()) -> None:
        self._directories = LaunchDirectories(entries, roots)
        self._projects = self._directories.grants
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
        if self._projects and self._worker is None:
            self._worker = Thread(target=self._reap, name="deskhelm-launch", daemon=True)
            self._worker.start()

    def replace_roots(self, grants: Mapping[str, Directory]) -> None:
        """Swap validated local grants without disconnecting operators or existing terminals."""
        directories = LaunchDirectories((), ())
        directories.grants.update(grants)
        with self._lock:
            self._directories = directories
            self._projects = directories.grants
            self._epoch = uuid.uuid4().hex
            self.start()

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
        with self._lock:
            projects, epoch = self._projects, self._epoch
        vendors = [
            {"id": name, "label": label}
            for name, label in _VENDORS.items() if shutil.which(name, path=self._path)
        ] if projects and shutil.which("kitty", path=self._path) else []
        return {
            "enabled": bool(vendors),
            "epoch": epoch,
            "projects": [
                {"id": name, "label": name, **({"browse": True} if grant.browse else {})}
                for name, grant in projects.items()
            ],
            "vendors": vendors,
            "claude_full_access": any(vendor["id"] == "claude" for vendor in vendors),
            "codex_full_access": any(vendor["id"] == "codex" for vendor in vendors),
        }

    def browse(self, query: str) -> tuple[int, dict[str, Any]]:
        if not query:
            return 200, self.catalog()
        try:
            fields = parse_qs(query, keep_blank_values=True, max_num_fields=3, strict_parsing=True)
            if fields.keys() != {"epoch", "directory", "page"}:
                raise ValueError
            name, page = fields["directory"][0], fields["page"][0]
            if not re.fullmatch(r"[0-9]{1,3}", page):
                raise ValueError
        except ValueError:
            return 400, {"error": "invalid_launch_request"}
        with self._lock:
            directories, epoch = self._directories, self._epoch
        if fields["epoch"][0] != epoch:
            return 409, {"error": "launch_epoch_changed"}
        try:
            items, more = directories.entries(name, int(page))
        except KeyError:
            return 403, {"error": "launch_not_allowed"}
        except OverflowError:
            return 422, {"error": "launch_directory_limit"}
        except OSError:
            return 409, {"error": "launch_directory_changed"}
        catalog = self.catalog()
        if catalog["epoch"] != epoch:
            return 409, {"error": "launch_epoch_changed"}
        return 200, {**catalog, "directory": name, "page": int(page), "projects": items, "more": more}

    def submit(self, device_id: str, value: object, *, connected: bool) -> tuple[int, dict[str, Any]]:
        if (not isinstance(value, dict) or value.keys() - {"access"} != {"epoch", "command_id", "project_id", "agent_id"}
                or ("access" in value and (value["access"] != "full" or value["agent_id"] not in ("codex", "claude")))
                or any(not isinstance(item, str) for item in value.values())
                or not COMMAND_ID.fullmatch(value["command_id"])):
            return 400, {"error": "invalid_launch_request"}
        full_access = "access" in value
        command_id, directory_id, agent_id = value["command_id"], value["project_id"], value["agent_id"]
        with self._lock:
            if value["epoch"] != self._epoch:
                return 409, {"error": "launch_epoch_changed"}
            if not self._projects:
                return 403, {"error": "launch_disabled"}
            self._refresh_locked()
            key = device_id, command_id
            prior = self._receipts.get(key)
            if prior is not None:
                if (prior.epoch != self._epoch or prior.full_access != full_access
                        or (prior.directory_id, prior.agent_id) != (directory_id, agent_id)):
                    return 409, {"error": "launch_command_conflict"}
                return prior.reply(command_id)
            directory = self._directories.get(directory_id)
            if directory is None or agent_id not in _VENDORS:
                return 403, {"error": "launch_not_allowed"}
            kitty = shutil.which("kitty", path=self._path)
            if not kitty or not shutil.which(agent_id, path=self._path):
                return 403, {"error": "launch_not_allowed"}
            if not connected or self._stop.is_set():
                return 503, {"error": "bridge_unavailable"}
            terminal = agent_id, directory.path
            if (len(self._receipts) >= _MAX_RECEIPTS or len(self._terminals) >= _MAX_TERMINALS
                    or terminal in self._terminals
                    or sum(r.status == "pending" for r in self._receipts.values()) >= _MAX_PENDING):
                return 503, {"error": "launch_busy"}
            launch_id = f"mobile-{uuid.uuid4().hex}"
            project_id = directory_id if directory.parent is None else directory.path.name
            receipt = self._receipts[key] = _Receipt(
                directory_id, project_id, agent_id, launch_id, time.monotonic() + _STARTUP_SECONDS, self._epoch, full_access,
            )
            try:
                argv = [
                    kitty, "--session=none", "--hold", sys.executable, "-I", "-m", "deskhelm_host", agent_id,
                    "--socket", str(self._socket_path), "--no-start-bridge",
                    "--session-id", launch_id,
                ]
                if directory.parent is None:
                    argv.extend(("--project-id", project_id))
                if agent_id == "codex":
                    argv.extend(("--yolo",) if full_access else ("--codex-sandbox", "read-only"))
                    argv.append("--prepare-empty-thread")
                elif agent_id == "claude" and full_access:
                    argv.append("--claude-full-access")
                with directory.opened() as fd:
                    # Linux chdir takes place before Popen closes inherited fds.
                    self._terminals[terminal] = subprocess.Popen(
                        argv, cwd=f"/proc/self/fd/{fd}",
                        env={**os.environ, "PATH": self._path}, start_new_session=True,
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
            if not COMMAND_ID.fullmatch(command_id):
                raise ValueError
        except ValueError:
            return 400, {"error": "invalid_launch_request"}
        with self._lock:
            self._refresh_locked()
            receipt = self._receipts.get((device_id, command_id))
            # A root change fences new submissions, but an already accepted
            # launch can still be followed with its original receipt.
            if epoch != (receipt.epoch if receipt is not None else self._epoch):
                return 409, {"error": "launch_epoch_changed"}
            return receipt.reply(command_id) if receipt is not None else (404, {"error": "launch_not_found"})

    def observe(self, sessions: Mapping[SessionKey, dict[str, Any]]) -> None:
        with self._lock:
            if not self._receipts:
                return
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
