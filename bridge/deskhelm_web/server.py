"""The loopback web surface on protocol v2 (ADR 0036, ADR 0043, ADR 0044).

One operator connection through deskhelm_client feeds every browser. The
server folds each session's interaction events into a transcript
(``deskhelm_client.transcript``) and sends a browser one snapshot of the
sessions and their transcripts, then ordered events: ``sessions`` when the
console changes and ``patch`` when a transcript does. Every event carries a
revision, so a page drops what its snapshot already holds. The Bridge's
bounded interaction window arrives on connect, so a refreshed page shows
recent activity and a reconnecting page still sees pending approvals.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler
import re
from pathlib import Path
import subprocess
import sys
from threading import BoundedSemaphore, Event, Lock
import time
from typing import Any
from urllib.parse import parse_qs, urlsplit
import uuid

from deskhelm_client import BridgeClient, ConsoleChange, agent_label, result_text
from deskhelm_client.texts import (
    ACTIVITY_TEXT,
    FAILURE_TEXT,
    OUTCOME_TEXT,
    QUEUE_TEXT,
    RESOLUTION_TEXT,
    RESULT_TEXT,
    TOOL_STATUS_TEXT,
    TOOL_TEXT,
)
from deskhelm_client.transcript import Transcript
from deskhelm_host.attachments import MAX_FILE_BYTES, AttachmentError, stage_attachment
from deskhelm_host.images import media_type, read_image
from deskhelm_protocol import SessionKey
from deskhelm_protocol.language import LANGUAGES, language, tr
from deskhelm_protocol.model import ACCESS_MODES, MAX_IDENTITY_CHARS, MAX_LABEL_CHARS, MAX_TEXT_CHARS, answers_field

from .directories import Directory
from .http import COMMAND_ID, WebHttp
from .launch import NativeLaunch

# More than the Bridge's session limit, so a session that just left still fits.
MAX_TRANSCRIPTS = 64
# The shared wording travels with each snapshot, so the page keeps no copy.
_TABLES = {
    "result": RESULT_TEXT,
    "activity": ACTIVITY_TEXT,
    "outcome": OUTCOME_TEXT,
    "failure": FAILURE_TEXT,
    "resolution": RESOLUTION_TEXT,
    "tool": TOOL_TEXT,
    "queue": QUEUE_TEXT,
    "tool_status": TOOL_STATUS_TEXT,
}
WORDS = {lang: {name: {code: tr(text, lang) for code, text in table.items()} for name, table in _TABLES.items()}
         for lang in LANGUAGES}
_SEPARATOR = "\u001f"
_CLAUDE_NATIVE_ID = re.compile(r"native-([0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12})")
_CATALOG_FIELDS = (
    "agent_capabilities",
    "model",
    "reasoning_effort",
    "models",
    "models_notice",
    "mcp_servers",
    "mcp_notice",
    "skills",
    "skills_notice",
    "settings_scope",
    "access",
    "truncated",
)


@dataclass(slots=True)
class _Agent:
    """One subagent as a page sees it. Its stream has revisions of its own (ADR 0074)."""

    # None until its state arrives: a replay may bring its activity first.
    state: dict[str, Any] | None = None
    transcript: Transcript = field(default_factory=Transcript)
    rev: int = 0


class WebSurface(WebHttp):
    def __init__(
        self,
        socket_path: Path,
        *,
        host: str,
        port: int,
        client_id: str = "deskhelm-web",
        access_token: str | None = None,
        launch_projects: Iterable[str] = (),
        launch_roots: Iterable[str] = (),
    ) -> None:
        super().__init__(host=host, port=port, access_token=access_token)
        self._launch = NativeLaunch(socket_path, launch_projects, self.stop_event, roots=launch_roots)
        self.socket_path = socket_path
        self._lock = Lock()
        self._image_slots = BoundedSemaphore(2)
        self._epoch = uuid.uuid4().hex
        self._rev = 0
        self._notice = ""
        self._transcripts: dict[SessionKey, Transcript] = {}
        self._previews: dict[SessionKey, str] = {}
        self._info: dict[SessionKey, dict[str, str]] = {}
        self._status_lines: dict[SessionKey, str] = {}
        self._updated: dict[SessionKey, int] = {}
        self._agents: dict[SessionKey, dict[str, _Agent]] = {}
        self.client = BridgeClient(
            socket_path,
            client_id=client_id,
            interaction=True,
            on_console=self._on_console,
            on_interaction=self._on_interaction,
            on_connection=self._on_connection,
        )

    def start(self) -> None:
        self.client.start()
        self.start_http()
        self._launch.start()

    def replace_launch_roots(self, grants: Mapping[str, Directory]) -> None:
        self._launch.replace_roots(grants)

    def close(self) -> None:
        self.close_http()
        self.client.close()
        self._launch.close()

    # Bridge to browsers ------------------------------------------------

    def _on_console(self, change: ConsoleChange) -> None:
        self._launch.observe(change.state.sessions)
        with self._lock:
            if change.restarted:
                # A new Bridge holds none of the old activity.
                self._epoch = uuid.uuid4().hex
                self._transcripts, self._previews, self._updated = {}, {}, {}
                self._info.clear()
                self._status_lines.clear()
                for key in list(self._agents):
                    self._drop_agents_locked(key)
                self._notice = "bridge_restarted"
            for key, view in change.state.sessions.items():
                # A session's time is when it opened or last did something in its
                # transcript; a change of state, such as a reconnect, is not activity.
                self._updated[key] = max(self._updated.get(key, 0), int(view.get("opened_at") or 0))
            for key in [key for key in self._updated if key not in change.state.sessions]:
                del self._updated[key]
                self._transcripts.pop(key, None)
                self._previews.pop(key, None)
                self._info.pop(key, None)
                self._status_lines.pop(key, None)
                self._drop_agents_locked(key)
            settled = []
            for key, view in change.state.sessions.items():
                before = change.previous.sessions.get(key)
                left = view.get("lifecycle") == "disconnected" and (before is None or before.get("lifecycle") != "disconnected")
                if left and key in self._transcripts:
                    settled.extend((key, patch) for patch in self._transcripts[key].settle())
            if change.restarted:
                self._emit_locked("snapshot", self._snapshot_locked())
            else:
                self._emit_locked("sessions", self._sessions_locked())
            for key, patch in settled:
                self._emit_locked("patch", {"key": _joined(key), **patch})

    def _on_interaction(self, event: dict[str, Any], replay: bool) -> None:
        try:
            key = SessionKey.from_dict(event)
        except ValueError:
            return
        view = self.client.console().sessions.get(key)
        with self._lock:
            if event.get("kind") == "session_info":
                if view is not None and self._info.get(key) != event["payload"]:
                    self._info[key] = event["payload"]
                    self._emit_locked("sessions", self._sessions_locked())
                return
            if event.get("kind") == "status_line":
                if view is not None and self._status_lines.get(key, "") != event["payload"]["text"]:
                    self._status_lines[key] = event["payload"]["text"]
                    self._emit_locked("sessions", self._sessions_locked())
                return
            if event.get("kind") in ("agent", "agent_removed") or "agent_ref" in event:
                if view is not None:
                    self._agent_event_locked(key, event, view.get("lifecycle") == "disconnected")
                return
            transcript = self._transcripts.get(key)
            if transcript is None:
                if len(self._transcripts) >= MAX_TRANSCRIPTS:
                    if self._notice != "too_many_sessions":
                        self._notice = "too_many_sessions"
                        self._emit_locked("sessions", self._sessions_locked())
                    return
                transcript = self._transcripts[key] = Transcript()
            patches = transcript.apply(event)
            if view is not None and view.get("lifecycle") == "disconnected":
                # Replayed after its host left: nothing of it is still running.
                patches += transcript.settle()
            if not patches:
                return
            occurred = event.get("occurred_at")
            if isinstance(occurred, int) and not isinstance(occurred, bool):
                self._updated[key] = max(self._updated.get(key, 0), occurred)
            preview = transcript.preview()
            changed = preview != self._previews.get(key, "")
            self._previews[key] = preview
            for index, patch in enumerate(patches):
                payload = {"key": _joined(key), **patch}
                if index == len(patches) - 1:
                    payload["updated_at"] = self._updated.get(key, 0)
                    if changed:
                        payload["preview"] = preview
                self._emit_locked("patch", payload)

    def _agent_event_locked(self, key: SessionKey, event: dict[str, Any], disconnected: bool) -> None:
        agents = self._agents.setdefault(key, {})
        payload = event["payload"]
        kind = event.get("kind")
        if kind == "agent_removed":
            if agents.pop(payload["agent_ref"], None) is not None:
                self.end_topic((key, payload["agent_ref"]))
                self._emit_locked("sessions", self._sessions_locked())
            return
        if kind == "agent":
            ref = payload["agent_ref"]
            agent = agents.get(ref)
            if agent is None:
                agent = agents[ref] = _Agent()
            elif agent.state == payload:
                return
            agent.state = payload
            patches = [] if payload["status"] == "running" else agent.transcript.settle()
            self._emit_locked("sessions", self._sessions_locked())
        else:
            ref = event["agent_ref"]
            agent = agents.setdefault(ref, _Agent())
            patches = agent.transcript.apply(event)
            if disconnected:
                patches += agent.transcript.settle()
        for patch in patches:
            agent.rev += 1
            self.broadcast("patch", {**patch, "rev": agent.rev}, (key, ref))

    def _drop_agents_locked(self, key: SessionKey) -> None:
        for ref in self._agents.pop(key, {}):
            self.end_topic((key, ref))

    def _agent_snapshot(self, key: SessionKey, ref: str) -> dict[str, Any] | None:
        with self._lock:
            agent = self._agents.get(key, {}).get(ref)
            return None if agent is None else {"rev": agent.rev, "items": agent.transcript.items()}

    def _agent_stream(self, request: BaseHTTPRequestHandler, cancelled: Event | None) -> None:
        try:
            query = parse_qs(urlsplit(request.path).query, keep_blank_values=True, max_num_fields=2)
            parts = _single(query, "key").split(_SEPARATOR)
            if len(parts) != 3:
                raise ValueError
            key, ref = _session(*parts), _identity(_single(query, "agent"))
        except ValueError:
            self.send_json(request, 400, {"error": "invalid_agent_request"})
            return
        if self._agent_snapshot(key, ref) is None:
            self.send_json(request, 404, {"error": "not_found"})
            return
        self._stream_events(request, cancelled, topic=(key, ref), snapshot=lambda: self._agent_snapshot(key, ref))

    def _on_connection(self, connected: bool) -> None:
        with self._lock:
            if not connected:
                self._notice = "bridge_unavailable"
            elif self._notice == "bridge_unavailable":
                self._notice = ""
            self._emit_locked("sessions", self._sessions_locked())

    def _emit_locked(self, name: str, payload: dict[str, Any]) -> None:
        # One lock orders revisions, broadcasts, and snapshots.
        self._rev += 1
        payload["rev"] = self._rev
        self.broadcast(name, payload)

    # Payloads ----------------------------------------------------------

    def _sessions_locked(self) -> dict[str, Any]:
        state = self.client.console()
        now = int(time.time() * 1000)
        return {
            "rev": self._rev,
            "epoch": self._epoch,
            "connected": self.client.connected,
            "notice": self._notice,
            "focus": None if state.focus is None else _joined(state.focus),
            "sessions": [
                _session_view(key, view, self._updated.get(key, 0), self._previews.get(key, ""), now,
                              self._info.get(key), self._status_lines.get(key, ""),
                              sorted((agent.state for agent in self._agents.get(key, {}).values() if agent.state),
                                     key=lambda state: state["started_at"]))
                for key, view in state.sessions.items()
            ],
        }

    def _snapshot_locked(self) -> dict[str, Any]:
        payload = self._sessions_locked()
        payload["transcripts"] = {_joined(key): transcript.items() for key, transcript in self._transcripts.items()}
        return payload

    def sessions_payload(self, lang: str | None = None) -> dict[str, Any]:
        with self._lock:
            return self.worded(self._sessions_locked(), lang)

    def snapshot(self, lang: str | None = None) -> dict[str, Any]:
        with self._lock:
            return self.worded(self._snapshot_locked(), lang)

    def worded(self, payload: dict[str, Any], lang: str | None) -> dict[str, Any]:
        lang = lang or language()
        payload = {**payload, "sessions": [_worded_session(view, lang) for view in payload["sessions"]]}
        if "transcripts" in payload:
            payload["words"] = WORDS[lang]
        return payload

    # Browser to Bridge -------------------------------------------------

    def api_post(self, request: BaseHTTPRequestHandler, path: str, value: object) -> tuple[int, dict[str, Any]] | None:
        if path == "/api/launch":
            return self._launch.submit("web", value, connected=self.client.connected)
        if path != "/api/control":
            return None
        try:
            kind, key, payload, command_id = _control(value)
        except ValueError:
            return 400, {"error": "invalid_control_request"}
        if isinstance(value, dict) and "attachment" in value:
            if not self.client.connected:
                return 503, {"error": "bridge_unavailable"}
            session = self.client.console().sessions.get(key)
            rejection = None
            if session is None:
                rejection = "target_not_found"
            elif session.get("lifecycle") != "active":
                rejection = "target_inactive"
            elif not session.get("capabilities", {}).get("prompt_attachment"):
                rejection = "unsupported"
            if rejection:
                return 200, {"command_id": command_id, "status": "rejected", "code": rejection,
                             "duplicate": False, "message": result_text(rejection, self.language(request))}
            try:
                payload["attachment"] = stage_attachment(value["attachment"], self.client.client_id, key, command_id)
            except AttachmentError as error:
                return error.status, {"error": error.code}
            except (ValueError, OSError):
                return 503, {"error": "attachment_unavailable"}
        result = self.client.command(kind, key, payload, command_id=command_id)
        if result.code == "bridge_unavailable":
            return 503, {"error": "bridge_unavailable", "message": result_text(result.code, self.language(request))}
        return 200, {
            "command_id": result.command_id,
            "status": result.status,
            "code": result.code,
            "duplicate": result.duplicate,
            "message": result_text(result.code, self.language(request)),
        }

    def _launch_get(self, request: BaseHTTPRequestHandler, path: str, operator: str) -> tuple[int, dict[str, Any]]:
        query = urlsplit(request.path).query
        if path == "/api/launch/catalog":
            return self._launch.browse(query)
        return self._launch.read(operator, query)

    def _get(self, request: BaseHTTPRequestHandler, cancelled: Event | None = None) -> None:
        path = urlsplit(request.path).path
        if path == "/api/agent/events":
            return self._agent_stream(request, cancelled)
        if path != "/api/image":
            return super()._get(request, cancelled)
        if not self._image_slots.acquire(timeout=2):
            self.send_json(request, 503, {"error": "image_busy"})
            return
        try:
            self._image(request, cancelled)
        finally:
            self._image_slots.release()

    def _visible_image(self, key: SessionKey, ref: str) -> dict[str, Any] | None:
        with self._lock:
            transcripts = [self._transcripts.get(key), *(agent.transcript for agent in self._agents.get(key, {}).values())]
            view = self.client.console().sessions.get(key)
            if not self.client.connected or not view or view.get("lifecycle") != "active":
                return None
            return next((image for transcript in transcripts if transcript for item in transcript.items() for image in item.get("images", [])
                         if image["ref"] == ref), None)

    def _image(self, request: BaseHTTPRequestHandler, cancelled: Event | None) -> None:
        try:
            query = parse_qs(urlsplit(request.path).query, keep_blank_values=True, max_num_fields=3)
            parts = _single(query, "key").split(_SEPARATOR)
            ref, size = _single(query, "ref"), _single(query, "size")
            if len(parts) != 3 or size not in ("thumb", "original") or not re.fullmatch("[a-f0-9]{64}", ref):
                raise ValueError
            key = _session(*parts)
        except ValueError:
            self.send_json(request, 400, {"error": "invalid_image_request"})
            return
        image = self._visible_image(key, ref)
        data = read_image(ref) if image else None
        mime = media_type(data) if data else None
        if not data or not mime or not image or mime != image["media_type"] or len(data) != image["bytes"]:
            self.send_json(request, 404, {"error": "image_unavailable"})
            return
        try:
            result = subprocess.run(
                [sys.executable, "-I", str(Path(__file__).with_name("image_worker.py")), size],
                input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, timeout=5,
            )
        except (OSError, subprocess.TimeoutExpired):
            self.send_json(request, 503, {"error": "image_busy"})
            return
        if cancelled and cancelled.is_set():
            return
        if result.returncode not in (0, 2) or not self._visible_image(key, ref):
            self.send_json(request, 404, {"error": "image_unavailable"})
            return
        if size == "thumb":
            if result.returncode == 0:
                data, mime = result.stdout, "image/png"
            elif len(data) > 512 * 1024:
                self.send_json(request, 413, {"error": "thumbnail_unavailable"})
                return
        self._send_bytes(request, 200, data, mime)

    def api_get(self, request: BaseHTTPRequestHandler, path: str) -> tuple[int, dict[str, Any]] | None:
        if path in ("/api/launch", "/api/launch/catalog"):
            return self._launch_get(request, path, "web")
        if path == "/api/ping":
            # A cheap answer that tells a page whether its sign-in still holds.
            return 200, {"ok": True}
        if path != "/api/catalog":
            return None
        query = parse_qs(urlsplit(request.path).query)
        try:
            key = _session(*(_single(query, name) for name in ("agent_id", "session_id", "project_id")))
        except ValueError:
            return 400, {"error": "invalid_catalog_request"}
        status, catalog = self.client.catalog(key)
        if status == "bridge_unavailable":
            return 503, {"error": "bridge_unavailable"}
        public: dict[str, Any] = {**key.to_dict(), "available": status == "ok", "notice": ""}
        if status != "ok":
            public["notice"] = "catalog_unavailable"
            return 200, public
        for name in _CATALOG_FIELDS:
            if name in catalog:
                public[name] = catalog[name]
        return 200, public


def _joined(key: SessionKey) -> str:
    return _SEPARATOR.join((key.agent_id, key.session_id, key.project_id))


def _identity(value: object) -> str:
    if (
        not isinstance(value, str)
        or not value.strip()
        or value != value.strip()
        or len(value) > MAX_IDENTITY_CHARS
        or any(ord(character) < 32 or character == _SEPARATOR for character in value)
    ):
        raise ValueError("identity is invalid")
    return value


def _session(agent_id: object, session_id: object, project_id: object) -> SessionKey:
    return SessionKey(_identity(agent_id), _identity(session_id), _identity(project_id))


def _single(query: dict[str, list[str]], name: str) -> str:
    values = query.get(name, [])
    if len(values) != 1:
        raise ValueError(f"{name} is required once")
    return values[0]


def _setting(value: dict[str, Any], name: str) -> tuple[bool, str | None]:
    if name not in value:
        return False, None
    item = value[name]
    if item is None:
        return True, None
    if (
        not isinstance(item, str)
        or not item.strip()
        or len(item) > MAX_LABEL_CHARS
        or any(character.isspace() or ord(character) < 32 for character in item.strip())
    ):
        raise ValueError(f"{name} is invalid")
    return True, item.strip()


def _control(value: object) -> tuple[str, SessionKey, dict[str, Any], str | None]:
    if not isinstance(value, dict):
        raise ValueError("control must be an object")
    kind = value.get("kind")
    key = _session(value.get("agent_id"), value.get("session_id"), value.get("project_id"))
    command_id = value.get("command_id")
    if command_id is not None and (not isinstance(command_id, str) or not COMMAND_ID.fullmatch(command_id)):
        raise ValueError("command_id is invalid")
    attached = "attachment" in value
    if attached and (kind != "submit_prompt" or command_id is None):
        raise ValueError("attachments require a named submit")
    if kind in ("focus", "interrupt"):
        return kind, key, {}, command_id
    if kind == "submit_prompt":
        text = value.get("text")
        if not isinstance(text, str) or (not text.strip() and not attached) or len(text) > MAX_TEXT_CHARS:
            raise ValueError("prompt is invalid")
        steer = value.get("steer", False)
        if not isinstance(steer, bool):
            raise ValueError("steer must be a boolean")
        return kind, key, {"text": text, **({"steer": True} if steer else {})}, command_id
    if kind in ("withdraw_prompt", "steer_prompt"):
        prompt_id = value.get("prompt_id")
        if not isinstance(prompt_id, str) or not COMMAND_ID.fullmatch(prompt_id):
            raise ValueError("prompt_id is invalid")
        return kind, key, {"prompt_id": prompt_id}, command_id
    if kind in ("approve", "reject", "dismiss_input"):
        return kind, key, {"approval_id": _identity(value.get("approval_id"))}, command_id
    if kind == "answer":
        # Answers by question id; the protocol's own check bounds them.
        answers = answers_field(value.get("answers"))
        return kind, key, {"approval_id": _identity(value.get("approval_id")), "answers": answers}, command_id
    if kind == "configure_session" and "access" in value:
        if (value.keys() != {"agent_id", "session_id", "project_id", "kind", "command_id", "access"}
                or not command_id or value["access"] not in ACCESS_MODES):
            raise ValueError("invalid access change")
        return kind, key, {"access": value["access"]}, command_id
    if kind == "configure_session":
        payload: dict[str, Any] = {}
        for name in ("model", "effort"):
            present, setting = _setting(value, name)
            if present:
                payload[name] = setting
        if not payload:
            raise ValueError("configure_session needs model or effort")
        return kind, key, payload, command_id
    raise ValueError("unknown control")


def _actions(view: dict[str, Any], capabilities: dict[str, Any]) -> dict[str, dict[str, Any]]:
    """What the session can take now, so no surface infers it (ADR 0055).

    It advises: the Bridge and the host still check every command.
    """
    blocked = ""
    if capabilities.get("presence_only") is True:
        blocked = "presence_only"
    elif view.get("lifecycle") != "active":
        blocked = "disconnected"
    running = view.get("turn_id") is not None
    steer = capabilities.get("steer") is True
    # The Bridge queues a prompt by the same facts. A question the agent did
    # not wait on, the only dismissible ticket, holds nothing.
    queues = bool(
        running or view.get("queued") or view.get("attention") or view.get("activity") == "starting"
        or any(not ticket.get("dismissible") for ticket in view.get("approvals", []))
    )

    def action(reason: str = "", **facts: Any) -> dict[str, Any]:
        reason = blocked if blocked else reason
        return {"state": "unavailable", "reason": reason, **facts} if reason else {"state": "available", **facts}

    unsupported = {"state": "unavailable", "reason": "unsupported"}
    fields = capabilities.get("configure") or []
    configure = action(fields=fields) if fields else unsupported
    if "access" in fields:
        configure["access_enabled"] = not (blocked or queues or view.get("approvals"))
    return {
        # ``steer``: a prompt sent now can join the running turn.
        "submit_prompt": action(queues=queues, steer=steer and running),
        "steer_prompt": action() if steer else unsupported,
        "interrupt": action("" if running else "no_active_turn") if capabilities.get("interrupt") else unsupported,
        "configure_session": configure,
    }


def _session_view(key: SessionKey, view: dict[str, Any], updated_at: int, preview: str, now: int,
                  info: dict[str, str] | None = None, status_line: str = "",
                  agents: list[dict[str, Any]] | None = None) -> dict[str, Any]:
    runtime = view.get("runtime") if isinstance(view.get("runtime"), dict) else {}
    capabilities = view.get("capabilities") if isinstance(view.get("capabilities"), dict) else {}
    outcome = view.get("last_outcome") if isinstance(view.get("last_outcome"), dict) else None
    payload = {
        "key": _joined(key),
        **key.to_dict(),
        "label": agent_label(key.agent_id, runtime.get("runtime_name", "")),
        "runtime": {"name": runtime.get("runtime_name", ""), "version": runtime.get("runtime_version", "")},
        "lifecycle": view.get("lifecycle") or "",
        "activity": view.get("activity") or "",
        "attention": bool(view.get("attention")),
        "outcome": None if outcome is None else {"status": outcome.get("status"), "failure": outcome.get("failure")},
        "capabilities": capabilities,
        "actions": _actions(view, capabilities),
        # Older HTTP processes forward vendor flags but accept only prompt text.
        "max_attachment_bytes": MAX_FILE_BYTES if capabilities.get("prompt_attachment") else 0,
        "approvals": [
            {name: ticket[name] for name in ("approval_id", "kind", "summary", "expires_at", "answerable", "dismissible")
             if name in ticket}
            for ticket in view.get("approvals", [])
            if ticket.get("expires_at", 0) > now
        ],
        "opened_at": int(view.get("opened_at") or 0),
        "updated_at": max(updated_at, int(view.get("opened_at") or 0)),
        "catalog_rev": int(view.get("catalog_rev") or 0),
        "queued": int(view.get("queued") or 0),
        "preview": preview,
        "status_line": status_line,
        "agents": [{"ref": agent["agent_ref"], "parent": agent["parent_ref"],
                    **{name: agent[name] for name in ("name", "role", "task", "status", "started_at", "ended_at")}}
                   for agent in agents or []],
    }
    if info:
        payload["session_info"] = info
    if key.agent_id == "claude" and capabilities.get("presence_only") is True and view.get("lifecycle") == "active":
        native_id = _CLAUDE_NATIVE_ID.fullmatch(key.session_id)
        if native_id:
            payload["terminal_handoff"] = {
                "command": f"deskhelm agent claude resume {native_id[1]}",
            }
    return payload


def _worded_session(view: dict[str, Any], lang: str) -> dict[str, Any]:
    view = dict(view)
    if info := view.get("session_info"):
        parts = [view["label"], tr("后台" if info["mode"] == "background" else "前台", lang), info["title"]]
        if view["capabilities"].get("presence_only"):
            state = {"busy": "运行中", "idle": "空闲", "waiting": "等待输入"}.get(info["status"])
            parts.append(tr(state, lang) if state else "")
        view["label"] = " · ".join(filter(None, parts))
    if handoff := view.get("terminal_handoff"):
        view["terminal_handoff"] = {
            "message": tr("先复制命令。等任务结束后退出 Claude Code，在原项目目录运行该命令。", lang), **handoff,
        }
    return view
