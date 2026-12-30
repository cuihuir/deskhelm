"""Bridge host for the mod inside one native foreground Claude terminal."""

from __future__ import annotations

import argparse
from concurrent.futures import Future
from contextlib import ExitStack, suppress
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
import re
import select
import shutil
import signal
import socket
import stat
from threading import Condition, Event
import time
from typing import Any, Callable
from uuid import UUID, uuid4

from deskhelm_host.agents import Agents
from deskhelm_host.attachments import MAX_FILES, Attachment, resolve_attachment
from deskhelm_host.driver import SessionState
from deskhelm_host.errors import emit_turn_error
from deskhelm_host.images import file_image, inline_image, with_images
from deskhelm_host.link import BridgeLink
from deskhelm_protocol import (
    AgentStatus,
    ApprovalOverflow, ApprovalSupport, CapabilityMatrix, EffectKind, EffectOutcome, FactKind,
    Failure, InputSupport, OpenRequest, RequestKind, RuntimeIdentity, SessionKey,
)
from deskhelm_protocol.language import tr
from deskhelm_protocol.model import MAX_DETAIL_CHARS, MAX_TEXT_CHARS, identity_field
from deskhelm_protocol.paths import runtime_directory

from .command import NativeSessionUnavailable, native_session_lease
from .discovery import WriterConflict, verified_background
from .background import Registry
from .driver import MAX_TEXT_CHARS as MAX_OUTPUT_CHARS, MAX_TITLE_CHARS, _clip, _label
from .live_transport import LiveTransport, live_marker_address, process_start_time
from .questions import QUESTION_TOOL, answer_map, questions
from .status_line import StatusLine, usage_fields

_HEARTBEAT_SECONDS = 12
_RECOVERY_SECONDS = 120
_POLL_WAIT_SECONDS = 4
_OFFER_SECONDS = 2
_ACK_SECONDS = 4
# A remote approval stays open while the terminal's dialog waits, up to this
# long. The mod's HTTP API gives one call 30 seconds, so the mod asks again
# after each exchange; a request it stops asking about has left its dialog.
_APPROVAL_SECONDS = 30 * 60
_PERMISSION_EXCHANGE_SECONDS = 20
_PERMISSION_GRACE_SECONDS = 10
_MAX_APPROVALS = 8
_MAX_PER_TURN_APPROVALS = 64
_MAX_RUNNING_TOOLS = 64
_MAX_STARTUP_FACTS = 32
_MAX_CATALOG_MODELS = 40
_NATIVE_COMMAND = re.compile(r"^[\s\ufeff]*/")
_CONTROLS = frozenset({"model", "effort", "interrupt", "steer", "questions"})
# The levels Claude Code 2.1.312 takes from /effort; `auto` returns to the model's own.
_EFFORTS = ("low", "medium", "high", "xhigh", "max")
_CLAUDE_MODEL = re.compile(r"claude-([a-z]+)-(\d+)-(\d+)")


@dataclass(slots=True)
class _Offer:
    command_id: str
    command: dict[str, Any]
    result: Future[EffectOutcome]
    deadline: float
    attachment: Attachment | None = None
    offered: bool = False
    published: bool = False

    def display(self) -> str:
        text = self.command["text"]
        if self.attachment is None:
            return text
        label = f"📎 {self.attachment.name}"
        return "\n\n".join(filter(None, (_clip(text, MAX_TEXT_CHARS - len(label) - 2), label)))

    def native(self) -> dict[str, Any]:
        command = {"id": self.command_id, **self.command}
        if self.attachment:
            note = f"Attached file: {json.dumps(str(self.attachment.path), ensure_ascii=False)}"
            command["text"] = "\n\n".join(filter(None, (self.command["text"], note)))
        return command


@dataclass(slots=True)
class _Permission:
    request: OpenRequest
    deadline: float
    decision: str | None = None
    answers: dict[str, str] | None = None
    result: Future[EffectOutcome] | None = None
    ack_deadline: float = 0
    offered: bool = False
    # Whether the mod is in an exchange about it, and when its last one ended.
    asking: bool = False
    asked: float = 0


def _capabilities(approvals: bool = False, controls: frozenset[str] = frozenset()) -> CapabilityMatrix:
    configure = controls & {"model", "effort"}
    return CapabilityMatrix(
        version=1, prompt_attachment=True, steer="steer" in controls, interrupt="interrupt" in controls,
        approvals=ApprovalSupport.ANSWERABLE if approvals else ApprovalSupport.NONE,
        approval_overflow=ApprovalOverflow.NATIVE_UI, resume=False,
        user_input=InputSupport.ANSWERABLE if "questions" in controls else InputSupport.NATIVE_UI,
        configure=configure, catalog=frozenset({"models"}) if configure else frozenset(),
    )


def _token(value: object, limit: int = 128) -> str:
    if isinstance(value, str) and 0 < len(value) <= limit and not any(
            character.isspace() or ord(character) < 32 for character in value):
        return value
    return ""


def _model_label(model: str) -> str:
    match = _CLAUDE_MODEL.search(model)
    return f"{match[1].capitalize()} {match[2]}.{match[3]}" if match else model


def _alias_label(alias: str) -> str:
    if alias == "default":
        return tr("默认（推荐）")
    if _CLAUDE_MODEL.search(alias):
        return _model_label(alias)
    base, bracket, rest = alias.partition("[")
    name = base[:1].upper() + base[1:]
    return f"{name} ({rest.rstrip(']').upper()})" if bracket and rest.rstrip("]") else name


def _text(value: object, limit: int = MAX_TEXT_CHARS) -> str:
    if not isinstance(value, str):
        raise ValueError("expected text")
    return _clip(value.encode("utf-8", "replace").decode("utf-8"), limit)


def _settle(result: Future[EffectOutcome], status: str) -> None:
    if status == "unknown":
        # BridgeLink leaves an exception from an effect pending until its
        # dispatch deadline. The command must never be offered again.
        result.set_exception(RuntimeError("the native outcome is unknown"))
    else:
        result.set_result(EffectOutcome(status))


def _peer_left(connection: socket.socket) -> bool:
    # A one-request HTTP connection has no more client bytes to send.
    try:
        return bool(select.select([connection], [], [], 0)[0])
    except (OSError, ValueError):
        return True


def _cleanup_launch(path: Path, expected: os.stat_result) -> None:
    directory = path.parent
    if path.name != "m.sock" or not directory.name.startswith("cl-") or directory.parent != runtime_directory():
        return
    with suppress(OSError):
        private = directory.lstat()
        current = path.lstat()
        if (stat.S_ISDIR(private.st_mode) and private.st_uid == os.geteuid() and private.st_mode & 0o077 == 0
                and (current.st_dev, current.st_ino) == (expected.st_dev, expected.st_ino)):
            path.unlink()
            shutil.rmtree(directory / "mod", ignore_errors=True)
            directory.rmdir()


class LiveClaude:
    def __init__(
        self, project: Path, bridge: Path, version: str, pid: int, start_time: int,
        executable: str | None = None, background: UUID | None = None,
    ) -> None:
        self.runtime = RuntimeIdentity("deskhelm-claude-live", "0.15.2", "claude-code", version[:128] or "claude-code")
        self.capabilities = _capabilities()
        self._project = project.resolve()
        self._pid = pid
        self._start_time = start_time
        self._executable = executable
        self._background = background
        self._info = None
        self._status_line = StatusLine(self._project, version)
        self._writer_conflict = WriterConflict(executable)
        self._changed = Condition()
        self._key: SessionKey | None = None
        self._native_id: UUID | None = None
        self._sequence = 0
        self._last_seen = 0.0
        self._paused = False
        self._reservation: ExitStack | None = None
        self._marker: socket.socket | None = None
        self._turn: str | None = None
        self._submit: _Offer | None = None
        self._control: _Offer | None = None
        self._steer: _Offer | None = None
        self._images: dict[str, dict[str, Any]] = {}
        self._uploads: dict[str, str] = {}
        self._upload_prefix = re.compile(
            re.escape(str(runtime_directory() / "uploads")) + r"/[a-f0-9]{64}/[a-f0-9]{64}/"
        )
        # The last catalog published for this selection and the model ids it offers.
        self._catalog: dict[str, Any] | None = None
        self._model_ids: frozenset[str] = frozenset()
        self._poll_waiter: socket.socket | None = None
        self._permissions: dict[str, _Permission] = {}
        self._seen_permissions: set[str] = set()
        # Within the current turn: its last published reply, the labels of
        # tools still running, and the tools DeskHelm refused.
        self._reply: str | None = None
        self._tools: dict[str, str] = {}
        self._declined: set[str] = set()
        # Subagents outlive the turn that started them, and so do their tools.
        self._agents = Agents()
        self._agent_tools: dict[str, str] = {}
        self._gap_messages: list[tuple[dict[str, Any], dict[str, Any]]] | None = None
        self._first_facts: list[tuple[FactKind, dict[str, Any], dict[str, Any]]] | None = None
        self.link = BridgeLink(
            bridge, None, self, client_id=f"claude-live-{uuid4().hex}",
            perform_bound=self.perform_bound, capture_state=self.state, io_timeout=1,
            lease_lost=self._lease_lost, project_root=self._project, restore_display=True,
        )

    def _select(self, message: dict[str, Any], native_id: UUID, sequence: int) -> bool:
        if sequence <= self._sequence:
            return False
        self._sequence = sequence
        self._retire()
        cwd = message.get("cwd")
        if not isinstance(cwd, str) or not Path(cwd).is_absolute() or Path(cwd).resolve() != self._project:
            return False
        if self._background:
            if native_id != self._background or not self._executable:
                return False
            self._info = verified_background(self._executable, self._pid, self._start_time, native_id, self._project)
            if not self._info:
                return False
        else:
            self._info = {"mode": "foreground", "title": "", "status": "unknown"}
        turn = identity_field(message["turn_id"], "turn id") if "turn_id" in message else None
        reservation = ExitStack()
        try:
            reserve = reservation.enter_context(native_session_lease(None, resume=False, executable=""))
            reserve(native_id)
        except (NativeSessionUnavailable, OSError):
            reservation.close()
            return False
        self._reservation = reservation
        self._native_id = native_id
        self._writer_conflict = WriterConflict(self._executable)
        project = "project"
        with suppress(ValueError):
            project = identity_field(self._project.name, "project id")
        self._key = SessionKey("claude", f"claude-live-{uuid4().hex}", project)
        self._last_seen = time.monotonic()
        controls = message.get("controls")
        self.capabilities = _capabilities(message.get("approvals") is True, frozenset(
            name for name in controls if isinstance(name, str) and name in _CONTROLS
        ) if isinstance(controls, list) else frozenset())
        if self._background:
            # 未单独验收的控制仍留给原生界面。
            self.capabilities = replace(_capabilities(), prompt_attachment=False)
        self._first_facts = []
        self.link.bind(self._key)
        self._status_line.select(str(native_id))
        if turn is not None:
            self._event({"type": "turn_start", "turn_id": turn})
        return True

    def _pause(self) -> None:
        if self._paused:
            return
        self._paused = True
        if self._gap_messages is None:
            self._gap_messages = []
        self.link.suspend()
        self._cancel_pending()

    def _lease_lost(self, key: SessionKey) -> None:
        with self._changed:
            if key == self._key:
                self._cancel_pending()

    def _cancel_pending(self) -> None:
        for pending in (self._submit, self._control):
            if pending is not None:
                _settle(pending.result, "unknown" if pending.offered else "undelivered")
        self._submit = None
        self._control = None
        for ref, permit in tuple(self._permissions.items()):
            if permit.result is not None:
                self._end_permission(ref, "cancelled", "unknown" if permit.offered else "undelivered")
        self._changed.notify_all()

    def _retire(self) -> None:
        self._paused = False
        if self._steer is not None and self._key is not None and not self._steer.published:
            self._message("system", f"DeskHelm could not hand this message to Claude: {self._steer.display()}")
        self._steer = None
        self._images.clear()
        self._uploads.clear()
        self._key = None
        self._native_id = None
        self._turn = None
        self._first_facts = self._gap_messages = None
        self._poll_waiter = None
        self.link.bind(None)
        self._status_line.select(None)
        self._cancel_pending()
        self._permissions.clear()
        self._seen_permissions.clear()
        self._catalog = None
        self._model_ids = frozenset()
        self._reply = None
        self._tools.clear()
        self._declined.clear()
        self._agents.clear()
        self._agent_tools.clear()
        self._changed.notify_all()
        self._close_marker()
        if self._reservation is not None:
            self._reservation.close()
            self._reservation = None

    def _close_marker(self) -> None:
        if self._marker is not None:
            self._marker.close()
            self._marker = None

    def _foreground(self) -> bool:
        return process_start_time(self._pid, foreground=True) == self._start_time

    def tick(self) -> None:
        with self._changed:
            if self._key is None:
                return
            now = time.monotonic()
            if not self._foreground() or now - self._last_seen >= _RECOVERY_SECONDS:
                self._retire()
                return
            if now - self._last_seen >= _HEARTBEAT_SECONDS:
                self._pause()
            if self._submit is not None and now >= self._submit.deadline:
                _settle(self._submit.result, "unknown" if self._submit.offered else "undelivered")
                self._submit = None
            if self._control is not None and now >= self._control.deadline:
                _settle(self._control.result, "unknown" if self._control.offered else "undelivered")
                self._control = None
                self._changed.notify_all()
            for provider_ref, permit in tuple(self._permissions.items()):
                if permit.offered and now >= permit.ack_deadline:
                    self._end_permission(provider_ref, "cancelled", "unknown")
                elif now >= permit.deadline:
                    self._end_permission(provider_ref, "expired")
                elif not permit.offered and not permit.asking and now - permit.asked >= _PERMISSION_GRACE_SECONDS:
                    self._end_permission(provider_ref, "cancelled")
            if self._paused or self.link.connected_session() != self._key:
                return
            self._flush_first_facts()
            self._flush_gap_messages()
            if self._marker is None and self._native_id is not None:
                marker = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
                try:
                    marker.bind(live_marker_address(self._native_id, self._pid, self._start_time))
                except OSError:
                    marker.close()
                    self._retire()
                    return
                self._marker = marker

    def start(self) -> None:
        self.link.start()
        self._status_line.start(self._publish_status_line)

    def _publish_status_line(self) -> None:
        with self._changed:
            if self._key is not None:
                self._emit(FactKind.STATUS_LINE, {}, {"text": self._status_line.text})

    def close(self) -> None:
        self._status_line.close()
        with self._changed:
            self._retire()
        self.link.close()

    def state(self, on_capture: Callable[[], None] | None = None) -> SessionState:
        with self._changed:
            if on_capture is not None:
                on_capture()
            if self._first_facts is not None:
                return SessionState(ready=self._key is not None, session_info=self._info,
                                    status_line=self._status_line.text)
            return SessionState(ready=self._key is not None, turn_ref=self._turn, open_requests=tuple(
                permit.request for permit in self._permissions.values() if not permit.offered
            ), catalog=self._catalog, session_info=self._info, status_line=self._status_line.text,
                agents=self._agents.facts())

    def _flush_gap_messages(self) -> None:
        for meta, content in self._gap_messages or ():
            self.link.emit(FactKind.MESSAGE, meta, content)
        self._gap_messages = None

    def _flush_first_facts(self) -> None:
        if self._first_facts is not None:
            for kind, meta, content in self._first_facts:
                self.link.emit(kind, meta, content)
            self._first_facts = None

    def _emit(self, kind: FactKind, meta: dict[str, Any], content: dict[str, Any] | None = None) -> None:
        if self._first_facts is not None:
            if self.link.connected_session() == self._key:
                self._flush_first_facts()
            elif len(self._first_facts) >= _MAX_STARTUP_FACTS:
                self._retire()
                return
            else:
                self._first_facts.append((kind, meta, content or {}))
                return
        # A final answer may be the first event after wake, before the
        # verification poll. Keep only bounded display messages. Turn state
        # and requests are rebuilt from state(), never replayed as commands.
        if self._gap_messages is not None and kind is FactKind.MESSAGE:
            if self.link.connected_session() != self._key:
                self._gap_messages.append((meta, content or {}))
                del self._gap_messages[:-_MAX_STARTUP_FACTS]
                return
            self._flush_gap_messages()
        self.link.emit(kind, meta, content)

    def perform_bound(
        self, session: SessionKey, kind: EffectKind, payload: dict[str, Any],
    ) -> EffectOutcome | Future[EffectOutcome]:
        with self._changed:
            if session != self._key or self._writer_conflict.detected:
                return EffectOutcome.UNDELIVERED
            if kind not in {EffectKind.SUBMIT, EffectKind.RESPOND, EffectKind.ANSWER, EffectKind.CONFIGURE, EffectKind.INTERRUPT}:
                return EffectOutcome.UNSUPPORTED
            conflict, native_id = self._writer_conflict, self._native_id
        # Inventory has a bounded subprocess lookup. Keep native events and
        # permission hooks responsive while it runs, then recheck the binding.
        if self._background:
            if not verified_background(self._executable, self._pid, self._start_time, native_id, self._project):
                return EffectOutcome.UNDELIVERED
            detected = False
        else:
            detected = conflict.check(native_id, self._pid)
        with self._changed:
            now = time.monotonic()
            if session != self._key or self._paused or not self._foreground() or now - self._last_seen >= _HEARTBEAT_SECONDS:
                return EffectOutcome.UNDELIVERED
            if detected:
                self._message("system", "Another Claude process has this session open. DeskHelm paused prompts, "
                              "answers, settings, interrupts and approval decisions. Close the duplicate and restart this "
                              "managed Claude terminal to restore DeskHelm control.")
                if self._submit is not None and not self._submit.offered:
                    _settle(self._submit.result, "undelivered")
                    self._submit = None
                if self._control is not None and not self._control.offered:
                    _settle(self._control.result, "undelivered")
                    self._control = None
                for provider_ref, permit in tuple(self._permissions.items()):
                    if not permit.offered:
                        self._end_permission(provider_ref, "cancelled")
                self._changed.notify_all()
                return EffectOutcome.UNDELIVERED
            if kind is EffectKind.SUBMIT:
                text = payload["text"]
                if (_NATIVE_COMMAND.match(text)
                        or any((ord(character) < 32 and character not in "\t\n\r") or character == "\x7f"
                               for character in text)):
                    return EffectOutcome.UNSUPPORTED
                attachment = None
                if "attachment" in payload:
                    try:
                        attachment = resolve_attachment(payload["attachment"], payload["command_id"])
                    except (OSError, ValueError):
                        return EffectOutcome.UNDELIVERED
                if payload.get("steer") and self._turn and self.capabilities.steer:
                    # The mod adds the text after the running turn's next tool
                    # batch, or sends it once the turn ends (ADR 0059).
                    if self._control is not None or self._steer is not None:
                        return EffectOutcome.UNDELIVERED
                    return self._queue_control(
                        payload["command_id"], {"kind": "steer", "text": text, "turn_id": self._turn}, now, attachment,
                    )
                if self._turn or self._submit or self._permissions or self._steer is not None:
                    return EffectOutcome.UNDELIVERED
                result: Future[EffectOutcome] = Future()
                self._submit = _Offer(payload["command_id"], {"kind": "prompt", "text": text}, result,
                                      now + _OFFER_SECONDS, attachment)
                self._changed.notify_all()
                return result
            if kind is EffectKind.CONFIGURE:
                # Claude Code defers /effort while a turn runs; a remote change
                # is applied only to an idle session.
                if self._turn or self._submit or self._control or self._permissions:
                    return EffectOutcome.UNDELIVERED
                command: dict[str, Any] = {"kind": "configure"}
                if "model" in payload:
                    if payload["model"] is not None and payload["model"] not in self._model_ids:
                        return EffectOutcome.UNDELIVERED
                    command["model"] = payload["model"]
                if "effort" in payload:
                    if payload["effort"] is not None and payload["effort"] not in _EFFORTS:
                        return EffectOutcome.UNSUPPORTED
                    command["effort"] = payload["effort"]
                return self._queue_control(payload["command_id"], command, now)
            if kind is EffectKind.INTERRUPT:
                if self._turn is None or self._control is not None:
                    return EffectOutcome.UNDELIVERED
                return self._queue_control(payload["command_id"], {"kind": "interrupt", "turn_id": self._turn}, now)
            permit = self._permissions.get(payload["provider_ref"])
            if permit is None or permit.result is not None or now >= permit.deadline:
                return EffectOutcome.UNDELIVERED
            if permit.request.kind is RequestKind.INPUT:
                if kind is not EffectKind.ANSWER:
                    return EffectOutcome.UNDELIVERED
                permit.answers = answer_map(permit.request.questions, payload["answers"])
                if permit.answers is None:
                    return EffectOutcome.UNDELIVERED
            elif kind is EffectKind.RESPOND:
                permit.decision = payload["decision"]
            else:
                return EffectOutcome.UNDELIVERED
            permit.result = Future()
            self._changed.notify_all()
            return permit.result

    def receive(
        self, path: str, message: dict[str, Any], connection: socket.socket,
    ) -> tuple[int, dict[str, Any]]:
        try:
            sequence = message["selection"]
            if type(sequence) is not int or not 0 < sequence < 2**53 or "agent_id" in message:
                return 400, {}
            native_id = UUID(message["session_id"])
            with self._changed:
                if not self._foreground():
                    self._retire()
                    return 409, {}
                if path == "/event" and message.get("type") == "select":
                    return (200 if self._select(message, native_id, sequence) else 409), {}
                if self._native_id != native_id or self._sequence != sequence or self._key is None:
                    return 409, {}
                if time.monotonic() - self._last_seen >= _HEARTBEAT_SECONDS:
                    self._pause()
                if self._paused and path == "/poll":
                    if "cwd" not in message:
                        return 200, {"verify": True}
                    cwd = Path(message["cwd"])
                    if (not cwd.is_absolute() or cwd.resolve() != self._project
                            or message.get("terminal") is not True
                            or self._writer_conflict.check(native_id, self._pid)):
                        self._retire()
                        return 409, {}
                    self._paused = False
                    self.link.bind(self._key)
                if not self._paused:
                    self._last_seen = time.monotonic()
                if path == "/event":
                    self._event(message)
                elif path == "/image":
                    if self._paused:
                        return 409, {}
                    image = inline_image(message.get("data"))
                    if not image:
                        return 400, {}
                    if len(self._images) >= 8:
                        self._images.pop(next(iter(self._images)))
                    self._images[image["ref"]] = image
                    return 200, {"ref": image["ref"]}
                elif path == "/poll":
                    return self._poll(message.get("busy") is True, message.get("wait") is True, connection)
                elif path == "/result":
                    self._command_result(message)
                elif path == "/permission":
                    return 200, self._open_permission(message, connection)
                elif path == "/permission-result":
                    self._permission_result(message)
                else:
                    return 404, {}
                return 200, {}
        except (AttributeError, KeyError, TypeError, ValueError, OSError, RuntimeError):
            return 400, {}

    def _take_images(self, message: dict[str, Any]) -> list[dict[str, Any]]:
        refs = message.get("images", [])
        if not isinstance(refs, list) or len(refs) > 8 or not all(isinstance(ref, str) for ref in refs):
            raise ValueError("invalid image references")
        return [self._images.pop(ref) for ref in refs if ref in self._images]

    def _publish_prompt(self, offer: _Offer, echo: str | None = None) -> None:
        if offer.published:
            return
        offer.published = True
        if offer.attachment is not None:
            if len(self._uploads) >= MAX_FILES:
                self._uploads.pop(next(iter(self._uploads)))
            self._uploads[str(offer.attachment.path)] = offer.attachment.name
            self._message("user", offer.display(), offer.command_id, file_image(offer.attachment.path))
        else:
            self._message("user", echo if echo is not None else offer.display(), offer.command_id)

    def _event(self, message: dict[str, Any]) -> None:
        event = message["type"]
        agent = message.get("agent")
        if agent is not None:
            agent = identity_field(agent, "agent")
            if event == "agent":
                status = AgentStatus(message["status"]) if "status" in message else None
                parent = message.get("parent")
                self._agents.update(self._emit, agent, status, parent=parent if parent in self._agents else "",
                                    name=message.get("name"), role=message.get("role"), task=message.get("task"))
                return
            if event not in ("reply", "tool_start", "tool_end"):
                raise ValueError("unknown subagent event")
            if agent not in self._agents:
                return
        if event == "end":
            self._retire()
        elif event == "user":
            command_id = message.get("command_id")
            submit = self._submit
            if command_id is None:
                self._message("user", _text(message["text"]), None, *self._take_images(message))
            elif submit is not None and submit.offered and not submit.published and submit.command_id == command_id:
                self._publish_prompt(submit, _text(message["text"]))
            elif self._steer is not None and not self._steer.published and self._steer.command_id == command_id:
                # A held prompt goes in as its own turn after the last one ended.
                self._publish_prompt(self._steer, _text(message["text"]))
        elif event == "turn_start":
            turn = identity_field(message.get("turn_id"), "turn id")
            if self._turn is None:
                self._turn = turn
                self._changed.notify_all()
                meta = {"turn_ref": turn}
                if self._submit is not None and self._submit.command_id == message.get("command_id"):
                    meta["command_id"] = self._submit.command_id
                elif self._steer is not None and self._steer.command_id == message.get("command_id"):
                    meta["command_id"] = self._steer.command_id
                    self._steer = None
                self._emit(FactKind.TURN_STARTED, meta)
        elif event == "turn_complete":
            self._turn_complete(message)
        elif event == "reply":
            text = _text(message["text"])
            if agent and text.strip():
                self._message("assistant", text, agent=agent)
            elif self._turn is not None and text.strip():
                self._reply = text
                self._message("assistant", text)
        elif event == "tool_start":
            self._tool_start(message, agent)
        elif event == "tool_end":
            self._tool_end(message, agent)
        elif event == "catalog":
            self._set_catalog(message)
        elif event == "usage":
            self._status_line.refresh(**usage_fields(message))
        elif event == "steered":
            steer = self._steer
            if steer is not None and steer.command_id == message.get("id"):
                self._steer = None
                self._changed.notify_all()
                self._publish_prompt(steer)
        elif event == "steer_dropped":
            steer = self._steer
            if steer is not None and steer.command_id == message.get("id"):
                self._steer = None
                self._changed.notify_all()
                self._message("system", f"DeskHelm could not hand this message to Claude: {steer.display()}")
        elif event == "permission_end":
            reason = message["reason"]
            if reason not in {"native", "cancelled"}:
                raise ValueError("unknown permission resolution")
            self._end_permission(identity_field(message.get("id"), "permission id"), reason)
        else:
            raise ValueError("unknown event")

    def _turn_complete(self, message: dict[str, Any]) -> None:
        if self._turn is None or self._turn != message.get("turn_id"):
            return
        reason = message["reason"]
        if reason not in {"aborted", "error", "answer", "refusal"}:
            raise ValueError("unknown turn outcome")
        meta = {"turn_ref": self._turn, "status": "completed"}
        self._turn = None
        for provider_ref in tuple(self._permissions):
            self._end_permission(provider_ref, "cancelled")
        self._seen_permissions.clear()
        self._tools.clear()
        self._declined.clear()
        reply, self._reply = self._reply, None
        if reason == "aborted":
            meta["status"] = "interrupted"
        elif reason == "error":
            emit_turn_error(self._emit, message.get("failure") or message.get("answer"))
            meta.update(status="failed", failure=Failure.PROVIDER.value)
        else:
            # The answer repeats the last reply block, unless the mod dropped
            # that block or no block arrived.
            answer = _text(message.get("answer", ""))
            if answer.strip() != (reply or "").strip():
                self._message("assistant", answer)
        self._emit(FactKind.TURN_TERMINAL, meta)

    def _message(self, role: str, text: str, command_id: str | None = None, *images: dict[str, Any] | None,
                 agent: str | None = None) -> None:
        if text or any(images):
            meta = {"role": role, "phase": "complete", "message_ref": uuid4().hex}
            if command_id is not None:
                meta["command_id"] = command_id
            if agent is not None:
                meta["agent_ref"] = agent
            self._emit(FactKind.MESSAGE, meta, with_images(self._upload_prefix.sub("📎 ", text), *images))

    def _set_catalog(self, message: dict[str, Any]) -> None:
        options = message.get("options")
        if not isinstance(options, list) or len(options) > _MAX_CATALOG_MODELS:
            raise ValueError("expected model options")
        if not self.capabilities.configure:
            return
        ids = list(dict.fromkeys(option for option in options if _token(option)))
        value = message.get("model")
        current = value if value in ids else ""
        if not current and isinstance(value, str) and value.startswith("Default") and "default" in ids:
            # The /config row names the default by its label.
            current = "default"
        elif not current and _token(value) and len(ids) < _MAX_CATALOG_MODELS:
            # A full model id from settings or --model is not one of the aliases.
            ids.insert(0, value)
            current = value
        resolved = _model_label(_token(message.get("resolved")))
        effort = message.get("effort") if message.get("effort") in _EFFORTS else ""
        efforts = [{"id": level, "description": ""} for level in _EFFORTS] if "effort" in self.capabilities.configure else []
        models = []
        for alias in ids:
            name = _alias_label(alias)
            # The choice in use also names the model it resolves to.
            if alias == current and resolved and resolved.split()[0].lower() == name.lower():
                name = resolved
            elif alias == current and resolved and resolved != name:
                name = f"{name} · {resolved}"
            models.append({"id": alias, "name": name[:128], "default_effort": "", "efforts": efforts})
        catalog = {
            "model": current, "reasoning_effort": effort, "models": models, "models_notice": "",
            # Claude Code applies a choice to the whole session and keeps it for new sessions.
            "settings_scope": "vendor_default", "truncated": False,
        }
        if catalog != self._catalog:
            self._catalog, self._model_ids = catalog, frozenset(ids)
            self._emit(FactKind.CATALOG, {}, {"catalog": catalog})

    def _queue_control(
        self, command_id: str, command: dict[str, Any], now: float, attachment: Attachment | None = None,
    ) -> Future[EffectOutcome]:
        result: Future[EffectOutcome] = Future()
        self._control = _Offer(command_id, command, result, now + _OFFER_SECONDS, attachment)
        self._changed.notify_all()
        return result

    def _offer_control(self, busy: bool, connection: socket.socket) -> tuple[int, dict[str, Any]] | None:
        control = self._control
        now = time.monotonic()
        if control is None or control.offered or now >= control.deadline or self._writer_conflict.detected:
            return None
        if control.command["kind"] in ("interrupt", "steer"):
            if self._turn != control.command["turn_id"]:
                return None
        elif busy or self._turn or self._permissions:
            return None
        if self.link.connected_session() != self._key or _peer_left(connection):
            return None
        control.offered = True
        control.deadline = now + _ACK_SECONDS
        return 200, {"command": control.native()}

    def _tool_start(self, message: dict[str, Any], agent: str | None = None) -> None:
        tool_ref = identity_field(message.get("id"), "tool id")
        label = _label(message.get("tool"))
        title = _text(message.get("title", ""), MAX_TITLE_CHARS).strip()
        tools = self._agent_tools if agent else self._tools
        if (not agent and self._turn is None) or tool_ref in tools:
            return
        if len(tools) >= _MAX_RUNNING_TOOLS:
            tools.pop(next(iter(tools)))
        tools[tool_ref] = label
        mark = {"agent_ref": agent} if agent else {}
        # The command or path is content, which only the operator sees.
        self._emit(FactKind.TOOL, {"tool_ref": tool_ref, "label": label, "phase": "start", **mark},
                   {"text": self._upload_prefix.sub("📎 ", title)} if title else None)

    def _tool_end(self, message: dict[str, Any], agent: str | None = None) -> None:
        tool_ref = identity_field(message.get("id"), "tool id")
        output = _text(message.get("output", ""), MAX_OUTPUT_CHARS)
        failed = message.get("failed") is True
        if not agent and self._turn is None:
            return
        mark = {"agent_ref": agent} if agent else {}
        images = self._take_images(message) if not failed else []
        label = (self._agent_tools if agent else self._tools).pop(tool_ref, "tool")
        if output:
            self._emit(FactKind.TOOL, {
                "tool_ref": tool_ref, "label": label, "phase": "output", "stream": "stderr" if failed else "stdout", **mark,
            }, {"text": self._upload_prefix.sub("📎 ", output)})
        # Claude reports a refused tool as an error result. Only a refusal
        # DeskHelm delivered is known to be one.
        status = "declined" if failed and tool_ref in self._declined else "failed" if failed else "completed"
        self._emit(FactKind.TOOL, {"tool_ref": tool_ref, "label": label, "phase": "complete", "status": status, **mark},
                   {"images": images} if images else None)

    def _poll(self, busy: bool, wait: bool, connection: socket.socket) -> tuple[int, dict[str, Any]]:
        # An interrupt reaches a running turn, so a busy poll may carry it.
        offer = self._offer_control(busy, connection)
        if offer is not None:
            return offer
        if (busy or self._turn or self._permissions or self._poll_waiter is not None or self._control is not None
                or self._steer is not None):
            return 200, {}
        key = self._key
        if wait and self._submit is None:
            self._poll_waiter = connection
            try:
                deadline = time.monotonic() + _POLL_WAIT_SECONDS
                while self._key == key and not self._paused and self._submit is None and self._control is None and self._turn is None:
                    remaining = deadline - time.monotonic()
                    if remaining <= 0:
                        break
                    self._changed.wait(remaining)
            finally:
                if self._poll_waiter is connection:
                    self._poll_waiter = None
        if self._key != key:
            return 409, {}
        if not self._foreground():
            self._retire()
            return 409, {}
        # A settings change chosen before a prompt applies to that prompt's turn.
        offer = self._offer_control(busy, connection)
        if offer is not None:
            return offer
        pending = self._submit
        now = time.monotonic()
        if (pending is None or pending.offered or self._control is not None or self._turn or self._permissions
                or self._writer_conflict.detected or now >= pending.deadline
                or self.link.connected_session() != key or _peer_left(connection)):
            return 200, {}
        pending.offered = True
        pending.deadline = now + _ACK_SECONDS
        return 200, {"command": pending.native()}

    def _command_result(self, message: dict[str, Any]) -> None:
        status = message["status"]
        if status not in {"accepted", "undelivered", "unknown"}:
            raise ValueError("unknown command result")
        control = self._control
        if control is not None and control.offered and control.command_id == message.get("id"):
            self._control = None
            if status == "accepted" and control.command["kind"] == "steer":
                self._steer = control
            self._changed.notify_all()
            _settle(control.result, status)
            return
        pending = self._submit
        if pending is None or pending.command_id != message.get("id") or not pending.offered:
            return
        self._submit = None
        if status == "accepted":
            self._publish_prompt(pending)
        _settle(pending.result, status)

    def _open_permission(self, message: dict[str, Any], connection: socket.socket) -> dict[str, Any]:
        provider_ref = identity_field(message.get("id"), "permission id")
        permit = self._permissions.get(provider_ref)
        if permit is None:
            permit = self._new_permission(provider_ref, message)
            if permit is None:
                return {}
        elif permit.asking or permit.offered:
            return {}
        elif permit.request.kind is RequestKind.INPUT:
            if message.get("tool") != QUESTION_TOOL or questions(message.get("questions")) != permit.request.questions:
                return {}
        elif message.get("tool") == QUESTION_TOOL:
            return {}
        permit.asking = True
        exchange_end = time.monotonic() + _PERMISSION_EXCHANGE_SECONDS
        try:
            while self._permissions.get(provider_ref) is permit:
                # EOF or unexpected additional bytes means the native hook has
                # already left this exchange. No response can answer its dialog.
                now = time.monotonic()
                disconnected = _peer_left(connection)
                if disconnected or now >= permit.deadline:
                    self._end_permission(provider_ref, "cancelled" if disconnected else "expired")
                    break
                if permit.result is not None:
                    if self._writer_conflict.detected:
                        break
                    if not self._foreground():
                        self._retire()
                        break
                    permit.offered = True
                    permit.ack_deadline = now + _ACK_SECONDS
                    if permit.answers is not None:
                        return {"answers": permit.answers}
                    return {"decision": permit.decision}
                if now >= exchange_end:
                    # The dialog still waits; the mod asks again and the card stays open.
                    return {"wait": True}
                self._changed.wait(min(0.1, permit.deadline - now, exchange_end - now))
            return {}
        finally:
            permit.asking = False
            permit.asked = time.monotonic()

    def _new_permission(self, provider_ref: str, message: dict[str, Any]) -> _Permission | None:
        tool = _label(message.get("tool"))
        if (self._turn is None or tool == "tool" or self._writer_conflict.detected
                or provider_ref in self._seen_permissions or len(self._permissions) >= _MAX_APPROVALS
                or len(self._seen_permissions) >= _MAX_PER_TURN_APPROVALS):
            return None
        expires = int((time.time() + _APPROVAL_SECONDS) * 1000)
        if tool == QUESTION_TOOL:
            items = questions(message.get("questions"))
            if not items or self.capabilities.user_input is not InputSupport.ANSWERABLE:
                return None
            request = OpenRequest(provider_ref, RequestKind.INPUT, tr("Claude 在提问"), expires, True, questions=items)
            content = {"questions": list(items)}
        else:
            detail = message.get("detail")
            if (self.capabilities.approvals is not ApprovalSupport.ANSWERABLE
                    or not isinstance(detail, str) or not detail or len(detail) > MAX_DETAIL_CHARS):
                return None
            detail = _text(detail, MAX_DETAIL_CHARS)
            if self._upload_prefix.search(detail):
                # 只用本会话已发送附件的精确路径替换 Read 详情。不可改写待审批命令。
                if tool != "Read" or detail not in self._uploads:
                    return None
                detail = tr("DeskHelm 上传的附件：{detail}", detail=self._uploads[detail])
            request = OpenRequest(provider_ref, RequestKind.APPROVAL, f"Allow {tool}?", expires, True, detail)
            content = {"detail": detail}
        permit = _Permission(request, time.monotonic() + _APPROVAL_SECONDS)
        self._seen_permissions.add(provider_ref)
        self._permissions[provider_ref] = permit
        self._emit(FactKind.REQUEST_OPENED, {
            "provider_ref": provider_ref, "kind": request.kind.value, "summary": request.summary,
            "expires_at": expires, "answerable": True,
        }, content)
        return permit

    def _permission_result(self, message: dict[str, Any]) -> None:
        provider_ref = identity_field(message.get("id"), "permission id")
        permit = self._permissions.get(provider_ref)
        if permit is None or not permit.offered:
            return
        status = message["status"]
        if status not in {"accepted", "undelivered", "unknown"}:
            raise ValueError("unknown permission result")
        reason = "deskhelm" if status == "accepted" else "native" if status == "undelivered" else "cancelled"
        if status == "accepted" and permit.decision == "reject":
            # The permission id is the tool's own id.
            self._declined.add(provider_ref)
        self._end_permission(provider_ref, reason, status)

    def _end_permission(self, provider_ref: str, by: str, status: str | None = None) -> None:
        permit = self._permissions.pop(provider_ref, None)
        if permit is None:
            return
        self._changed.notify_all()
        self._emit(FactKind.REQUEST_RESOLVED, {"provider_ref": provider_ref, "by": by})
        if permit.result is not None:
            _settle(permit.result, status or ("unknown" if permit.offered else "undelivered"))


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--listener-fd", required=True, type=int)
    parser.add_argument("--bridge", required=True, type=Path)
    parser.add_argument("--native-pid", required=True, type=int)
    parser.add_argument("--native-start-time", required=True, type=int)
    parser.add_argument("--version", required=True)
    parser.add_argument("--claude-executable")
    parser.add_argument("--background", type=UUID)
    args = parser.parse_args()
    token = os.environ.pop("DESKHELM_CLAUDE_LIVE_TOKEN", "")
    if not token.isascii() or len(token) < 32 or len(token) > 128:
        return 2
    stop = Event()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    with socket.socket(fileno=args.listener_fd) as listener:
        path = Path(os.fsdecode(listener.getsockname()))
        details = path.lstat()
        if not stat.S_ISSOCK(details.st_mode) or details.st_mode & 0o077 or details.st_uid != os.geteuid():
            return 2
        host = LiveClaude(Path.cwd(), args.bridge, args.version, args.native_pid, args.native_start_time,
                          args.claude_executable, args.background)
        registry = None if args.background else Registry(path.parent, args)
        with LiveTransport(listener, host, token, args.native_pid, args.native_start_time) as server:
            host.start()
            try:
                while not stop.is_set() and process_start_time(args.native_pid) == args.native_start_time:
                    server.handle_request()
                    host.tick()
                    if registry:
                        registry.active()
            finally:
                host.close()
                if registry:
                    # /bg 可能先关闭终端，再启动新的后台进程。
                    deadline = time.monotonic() + (15 if args.claude_executable else 0)
                    while not stop.is_set() and (time.monotonic() < deadline or registry.active(finish=True)):
                        stop.wait(0.5)
                    registry.close()
                    _cleanup_launch(path, details)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
