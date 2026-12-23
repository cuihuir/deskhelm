"""Claude Code stream-json driver for a session host (ADR 0043).

The host owns ``claude -p`` directly: prompts go to its stdin and its stdout
becomes facts. A failed turn's display message goes only to operator
content. Tool names are reduced to bare labels.
"""

from __future__ import annotations

from base64 import b64encode
from collections import deque
import json
from pathlib import Path
import re
from threading import Event, Lock, Thread
import time
from typing import Any, Callable
import uuid

from deskhelm_host.attachments import resolve_attachment
from deskhelm_host.images import file_image, inline_image, with_images
from deskhelm_host.driver import FactSink, SessionState
from deskhelm_host.errors import emit_turn_error
from deskhelm_host.vendor import MAX_LINE_BYTES, VendorClosed, VendorProcess
from deskhelm_protocol.model import MAX_DETAIL_CHARS, identity_field
from deskhelm_protocol.model import MAX_TEXT_CHARS as MAX_REPLY_CHARS
from deskhelm_protocol import (
    ApprovalOverflow,
    ApprovalSupport,
    CapabilityMatrix,
    EffectKind,
    EffectOutcome,
    FactKind,
    Failure,
    InputSupport,
    OpenRequest,
    RequestKind,
    RuntimeIdentity,
)

from .command import claude_argv
from .discovery import WriterConflict
from .questions import QUESTION_TOOL, answer_map, questions

MAX_TEXT_CHARS = 8192
# Leave room for base64 expansion and the escaped prompt in one vendor line.
MAX_INLINE_IMAGE_BYTES = MAX_LINE_BYTES * 3 // 8
MAX_TITLE_CHARS = 2048
MAX_PENDING_APPROVALS = 8
MAX_DECLINED_TOOLS = 64
APPROVAL_WINDOW_MS = 10 * 60 * 1000
_LABEL = re.compile(r"[A-Za-z0-9_.:-]{1,64}")
# The input field that says what a tool works on: a command, a path, a
# pattern, an address, or a task.
_TITLE_FIELDS = ("command", "file_path", "notebook_path", "pattern", "path", "url", "query", "description")


def _label(value: object) -> str:
    return value if isinstance(value, str) and _LABEL.fullmatch(value) else "tool"


def _tool_title(tool_input: object, limit: int = MAX_TITLE_CHARS) -> str:
    if isinstance(tool_input, dict):
        for field in _TITLE_FIELDS:
            value = tool_input.get(field)
            if isinstance(value, str) and value.strip():
                return _clip(value.strip(), limit)
    return ""


def _clip(text: str, limit: int = MAX_TEXT_CHARS) -> str:
    return text if len(text) <= limit else text[: limit - 1] + "…"


def _tool_result_text(value: object) -> str:
    if isinstance(value, str):
        return _clip(value)
    if isinstance(value, list):
        parts = [
            item if isinstance(item, str) else item.get("text", "")
            for item in value
            if isinstance(item, str) or (isinstance(item, dict) and isinstance(item.get("text"), str))
        ]
        return _clip("".join(parts))
    return ""


class ClaudeSession:
    capabilities = CapabilityMatrix(
        version=1,
        steer=False,
        prompt_attachment=True,
        interrupt=True,
        approvals=ApprovalSupport.ANSWERABLE,
        approval_overflow=ApprovalOverflow.DECLINE,
        user_input=InputSupport.ANSWERABLE,
        resume=False,
        catalog=frozenset({"models", "mcp", "skills"}),
    )

    def __init__(
        self,
        cwd: Path,
        *,
        runtime_version: str = "claude-code",
        adapter_version: str = "0.11.0",
        native_id: uuid.UUID | None = None,
        resume: bool = False,
        executable: str = "claude",
        on_native_confirmed: Callable[[uuid.UUID], None] | None = None,
        vendor: VendorProcess | None = None,
        clock: Callable[[], int] = lambda: int(time.time() * 1000),
    ) -> None:
        self.runtime = RuntimeIdentity("deskhelm-claude", adapter_version, "claude-code", runtime_version)
        self._vendor = vendor or VendorProcess(claude_argv(native_id, resume=resume, executable=executable), cwd)
        self._native_id = native_id
        self._writer_conflict = WriterConflict(executable)
        self._resume = resume
        self._on_native_confirmed = on_native_confirmed
        self._native_confirmed = False
        self._initialized = False
        self._startup_done = Event()
        self._startup_rejected = False
        self._clock = clock
        self._lock = Lock()
        self._emit: FactSink = lambda kind, meta=None, content=None: None
        self._ready = False
        self._turn_ref: str | None = None
        self._interrupting = False
        self._echoes: deque[str] = deque(maxlen=8)
        self._pending: dict[str, OpenRequest] = {}
        self._pending_input: dict[str, dict[str, Any]] = {}
        # The tool each permission request is about, and the tools refused,
        # so a refused tool's error result reads as declined, not failed.
        self._pending_tools: dict[str, str] = {}
        self._declined: dict[str, None] = {}
        self._tools: dict[str, str] = {}
        self._assistant_ref = ""
        self._assistant_seen = False
        self._api_error = ""
        self._delta = ""
        # What streamed of the current reply, for a reply that is cut off.
        self._streamed = ""
        self._catalog: dict[str, Any] | None = None
        self._initialize_ref = uuid.uuid4().hex
        self._reader: Thread | None = None

    # DriverSession -----------------------------------------------------

    def start(self, emit: FactSink) -> None:
        self._emit = emit
        self._vendor.start()
        self._reader = Thread(target=self._read, name="deskhelm-claude-read", daemon=True)
        self._reader.start()
        # Claude Code 2.1.312 can answer SDK initialize before it sends
        # system/init with the first prompt. Fresh sessions accept that
        # prompt even if a vendor does not support SDK initialize.
        try:
            self._vendor.write_line(
                {"type": "control_request", "request_id": self._initialize_ref, "request": {"subtype": "initialize"}}
            )
        except VendorClosed:
            pass

    def wait_ready(self, timeout: float) -> bool:
        if not self._startup_done.wait(timeout):
            return False
        with self._lock:
            return self._ready and self._vendor.alive()

    def perform(self, kind: EffectKind, payload: dict[str, Any]) -> EffectOutcome:
        if self._resume and not self._ready:
            return EffectOutcome.UNDELIVERED
        if kind in {EffectKind.SUBMIT, EffectKind.RESPOND, EffectKind.ANSWER}:
            previously_detected = self._writer_conflict.detected
            if self._writer_conflict.check(self._native_id, getattr(self._vendor, "pid", None)):
                if not previously_detected:
                    self._emit(
                        FactKind.MESSAGE,
                        {"message_ref": uuid.uuid4().hex, "role": "system", "phase": "complete"},
                        {"text": "Another Claude process has this session open. DeskHelm paused prompts, answers "
                                 "and approval decisions. Stop this DeskHelm host to continue in Claude Code."},
                    )
                return EffectOutcome.UNDELIVERED
        try:
            if kind is EffectKind.SUBMIT:
                return self._submit(payload["command_id"], payload["text"], payload.get("attachment"))
            if kind is EffectKind.INTERRUPT:
                self._vendor.write_line(
                    {"type": "control_request", "request_id": uuid.uuid4().hex, "request": {"subtype": "interrupt"}}
                )
                with self._lock:
                    self._interrupting = self._turn_ref is not None
                return EffectOutcome.ACCEPTED
            if kind is EffectKind.RESPOND:
                return self._respond(payload["provider_ref"], payload["decision"] == "approve")
            if kind is EffectKind.ANSWER:
                return self._respond(payload["provider_ref"], True, answers=payload["answers"])
            return EffectOutcome.UNSUPPORTED
        except VendorClosed:
            return EffectOutcome.UNDELIVERED

    def state(self, on_capture: Callable[[], None] | None = None) -> SessionState:
        with self._lock:
            if on_capture is not None:
                on_capture()
            return SessionState(
                ready=self._ready,
                turn_ref=self._turn_ref,
                open_requests=tuple(self._pending.values()),
                catalog=self._catalog,
            )

    def wait(self) -> int:
        code = self._vendor.wait()
        if self._reader is not None:
            self._reader.join(timeout=5)
        return code

    def close(self) -> None:
        self._vendor.terminate()

    # Effects -----------------------------------------------------------

    def _submit(self, command_id: str, text: str, ref: str | None) -> EffectOutcome:
        vendor_text = text
        display = _clip(text)
        image = None
        if ref is not None:
            try:
                attachment = resolve_attachment(ref, command_id)
                if attachment.media_type.startswith("image/"):
                    with attachment.path.open("rb") as file:
                        data = file.read(MAX_INLINE_IMAGE_BYTES + 1)
                    if len(data) <= MAX_INLINE_IMAGE_BYTES:
                        image = {"type": "image", "source": {
                            "type": "base64", "media_type": attachment.media_type,
                            "data": b64encode(data).decode("ascii"),
                        }}
            except (OSError, ValueError):
                return EffectOutcome.UNDELIVERED
            label = f"📎 {attachment.name}"
            display = "\n\n".join(filter(None, (_clip(text, MAX_TEXT_CHARS - len(label) - 2), label)))
            if image is None:
                note = f"Attached file: {json.dumps(str(attachment.path), ensure_ascii=False)}"
                vendor_text = "\n\n".join(filter(None, (text, note)))
        content = [{"type": "text", "text": vendor_text}] if vendor_text else []
        if image is not None:
            content.append(image)

        # Record the turn before writing, so a fast reply finds it. The write
        # happens without the lock because a stalled vendor would block it.
        with self._lock:
            if not self._vendor.alive():
                return EffectOutcome.UNDELIVERED
            if self._turn_ref is not None:
                # The Bridge keeps the prompt queued until this turn ends (ADR 0059).
                return EffectOutcome.UNDELIVERED
            self._echoes.append(vendor_text)
            self._turn_ref = command_id
            self._assistant_ref, self._assistant_seen, self._delta, self._streamed = "", False, "", ""
            self._emit(
                FactKind.MESSAGE,
                {"message_ref": command_id, "role": "user", "phase": "complete", "command_id": command_id},
                with_images(display, file_image(attachment.path) if ref is not None else None),
            )
            self._emit(FactKind.TURN_STARTED, {"turn_ref": command_id, "command_id": command_id})
        try:
            self._vendor.write_line(
                {"type": "user", "message": {"role": "user", "content": content}}
            )
        except VendorClosed:
            with self._lock:
                if self._turn_ref == command_id:
                    self._finish_turn({"status": "failed", "failure": Failure.TRANSPORT_LOST.value, "reusable": False})
            raise
        return EffectOutcome.ACCEPTED

    def _respond(self, provider_ref: str, allow: bool, *, answers: dict[str, list[str]] | None = None) -> EffectOutcome:
        with self._lock:
            request = self._pending.get(provider_ref)
            if request is None or request.expires_at <= self._clock():
                return EffectOutcome.UNDELIVERED
            tool_input = self._pending_input[provider_ref]
            if request.kind is RequestKind.INPUT:
                mapped = answer_map(request.questions, answers)
                if mapped is None:
                    return EffectOutcome.UNDELIVERED
                tool_input = {**tool_input, "answers": mapped}
            elif answers is not None:
                return EffectOutcome.UNDELIVERED
            if not allow:
                self._decline_tool(self._pending_tools.get(provider_ref, ""))
            # Claim once before writing. A concurrent expiry or reconnect must
            # never issue a second response to this same vendor request.
            self._pending.pop(provider_ref)
            self._pending_input.pop(provider_ref)
            self._pending_tools.pop(provider_ref)
        self._write_decision(provider_ref, allow, tool_input, "denied")
        return EffectOutcome.ACCEPTED

    def _write_decision(self, provider_ref: str, allow: bool, tool_input: dict[str, Any], reason: str) -> None:
        response: dict[str, Any] = {"behavior": "allow" if allow else "deny"}
        if allow:
            response["updatedInput"] = tool_input
        else:
            response["message"] = reason
        self._vendor.write_line(
            {
                "type": "control_response",
                "response": {"subtype": "success", "request_id": provider_ref, "response": response},
            }
        )

    # Vendor output -----------------------------------------------------

    def _read(self) -> None:
        try:
            for batch in self._vendor.read_batches():
                with self._lock:
                    for value in batch:
                        self._feed(value)
                    self._flush_delta()
                    self._expire()
        finally:
            with self._lock:
                self._ended()

    def _feed(self, value: dict[str, Any]) -> None:
        kind = value.get("type")
        if value.get("parent_tool_use_id") is not None and kind in ("stream_event", "assistant", "user", "result"):
            return
        if kind == "control_response":
            # The SDK initialize response carries the account and settings.
            # Use only its correlation and outcome.
            response = value.get("response")
            if isinstance(response, dict) and response.get("request_id") == self._initialize_ref:
                if response.get("subtype") == "success":
                    self._initialized = True
                    self._complete_startup()
                elif self._resume:
                    self._reject_startup()
        elif kind == "system" and value.get("subtype") == "hook_response":
            self._check_session_start(value)
        elif kind == "system" and value.get("subtype") == "init":
            if self._check_session_id(value) and (not self._resume or self._ready):
                self._init(value)
        elif self._resume and not self._ready:
            if kind == "result" and value.get("is_error") is True:
                self._reject_startup()
        elif kind == "stream_event":
            event = value.get("event")
            delta = event.get("delta") if isinstance(event, dict) else None
            if isinstance(delta, dict) and delta.get("type") == "text_delta" and isinstance(delta.get("text"), str):
                self._delta += delta["text"]
                self._streamed = (self._streamed + delta["text"])[:MAX_REPLY_CHARS]
                self._assistant_seen = True
                self._assistant_ref = self._assistant_ref or uuid.uuid4().hex
        elif kind == "assistant":
            self._assistant(value)
        elif kind == "user":
            self._user(value)
        elif kind == "result":
            self._result(value)
        elif kind == "control_request":
            self._control_request(value)
        elif kind == "control_cancel_request":
            ref = value.get("request_id")
            if isinstance(ref, str) and ref in self._pending:
                self._settle(ref, "cancelled")

    def _check_session_start(self, value: dict[str, Any]) -> None:
        if (not self._resume or self._native_id is None or value.get("hook_event") != "SessionStart"
                or value.get("outcome") != "success" or not self._check_session_id(value)):
            return
        hook_name = value.get("hook_name")
        if hook_name == "SessionStart:resume" and value.get("session_id") == str(self._native_id):
            self._native_confirmed = True
            self._complete_startup()
        elif not self._ready and hook_name == "SessionStart:startup":
            self._reject_startup()

    def _check_session_id(self, value: dict[str, Any]) -> bool:
        if self._startup_rejected or value.get("parent_tool_use_id") is not None:
            return False
        session = value.get("session_id")
        if isinstance(session, str) and self._native_id is not None and session != str(self._native_id):
            self._reject_startup()
            self._vendor.terminate()
            return False
        return True

    def _complete_startup(self) -> None:
        if self._initialized and (not self._resume or self._native_confirmed):
            self._become_ready()

    def _reject_startup(self) -> None:
        self._startup_rejected = True
        self._ready = False
        self._startup_done.set()

    def _become_ready(self) -> None:
        if self._startup_rejected:
            return
        if self._native_confirmed and self._native_id is not None and self._on_native_confirmed is not None:
            self._on_native_confirmed(self._native_id)
            self._on_native_confirmed = None
        if not self._ready:
            self._ready = True
            self._emit(FactKind.READY)
            self._startup_done.set()

    def _init(self, value: dict[str, Any]) -> None:
        model = value.get("model") if isinstance(value.get("model"), str) else ""
        raw_skills = value.get("skills") if isinstance(value.get("skills"), list) else []
        raw_servers = value.get("mcp_servers") if isinstance(value.get("mcp_servers"), list) else []
        names = (
            _label(item if isinstance(item, str) else item.get("name"))
            for item in raw_skills
            if isinstance(item, (str, dict))
        )
        skills = [
            {"name": name, "description": "", "scope": "unknown", "enabled": True}
            for name in names
            if name != "tool"
        ]
        servers = [
            {"name": _label(item.get("name")), "status": str(item.get("status") or "unknown")[:32], "auth": "", "tools": []}
            for item in raw_servers
            if isinstance(item, dict) and _label(item.get("name")) != "tool"
        ]
        self._catalog = {
            "model": model[:128],
            "models": [{"id": model[:128], "name": model[:128], "is_default": True}] if model else [],
            "mcp_servers": servers[:32],
            "skills": skills[:64],
        }
        self._emit(FactKind.CATALOG, content={"catalog": self._catalog})
        session = value.get("session_id")
        if not self._resume and isinstance(session, str) and self._on_native_confirmed is not None:
            try:
                self._native_id = uuid.UUID(session)
            except ValueError:
                pass
            else:
                self._native_confirmed = True
        self._become_ready()

    def _assistant(self, value: dict[str, Any]) -> None:
        message = value.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, list):
            return
        if value.get("error") or value.get("isApiErrorMessage") is True:
            # The SDK repeats this stand-in in result. Only a failed main
            # turn should display it, never as an assistant reply.
            if self._turn_ref and not value.get("parent_tool_use_id"):
                self._api_error = next((b["text"][:4096] for b in content if isinstance(b, dict)
                                        and b.get("type") == "text" and isinstance(b.get("text"), str)), "")
            return
        for block in content:
            if not isinstance(block, dict):
                continue
            if block.get("type") == "text" and isinstance(block.get("text"), str) and block["text"]:
                self._complete_assistant(block["text"])
            elif block.get("type") == "tool_use":
                self._flush_delta()
                tool_ref = block.get("id") if isinstance(block.get("id"), str) and block["id"] else uuid.uuid4().hex
                label = _label(block.get("name"))
                self._tools[tool_ref] = label
                # The command or path is content, which only the operator sees.
                title = _tool_title(block.get("input"))
                self._emit(
                    FactKind.TOOL, {"tool_ref": tool_ref, "label": label, "phase": "start"}, {"text": title} if title else None
                )

    def _user(self, value: dict[str, Any]) -> None:
        message = value.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, str) and content:
            if content in self._echoes:
                self._echoes.remove(content)
                return
            ref = uuid.uuid4().hex
            self._emit(FactKind.MESSAGE, {"message_ref": ref, "role": "user", "phase": "complete"}, {"text": _clip(content)})
            return
        if not isinstance(content, list):
            return
        for block in content:
            if not isinstance(block, dict) or block.get("type") != "tool_result":
                continue
            tool_ref = block.get("tool_use_id") if isinstance(block.get("tool_use_id"), str) and block["tool_use_id"] else "tool"
            label = self._tools.get(tool_ref, "tool")
            text = _tool_result_text(block.get("content"))
            # Claude reports a failed or refused tool as an error result and
            # never an exit code.
            failed = bool(block.get("is_error"))
            if text:
                self._emit(
                    FactKind.TOOL,
                    {"tool_ref": tool_ref, "label": label, "phase": "output", "stream": "stderr" if failed else "stdout"},
                    {"text": text},
                )
            refused = tool_ref in self._declined
            self._declined.pop(tool_ref, None)
            status = "completed" if not failed else "declined" if refused else "failed"
            blocks = block.get("content")
            images = []
            if isinstance(blocks, list):
                for entry in blocks:
                    if not isinstance(entry, dict) or entry.get("type") != "image":
                        continue
                    source = entry.get("source")
                    if isinstance(source, dict) and source.get("type") == "base64":
                        images.append(inline_image(source.get("data")))
                        if len(images) == 8:
                            break
            self._emit(FactKind.TOOL, {"tool_ref": tool_ref, "label": label, "phase": "complete", "status": status},
                       with_images("", *images) if any(images) else None)

    def _result(self, value: dict[str, Any]) -> None:
        self._flush_delta()
        failed = value.get("is_error") is True or value.get("subtype") not in {None, "success"}
        result = value.get("result") if isinstance(value.get("result"), str) else ""
        if self._assistant_ref:
            # Cut off before Claude sent the whole reply: complete with what streamed.
            self._emit_assistant("complete", self._streamed)
        if not failed and result and not self._assistant_seen:
            self._complete_assistant(result)
        if self._interrupting:
            meta: dict[str, Any] = {"status": "interrupted"}
        elif failed:
            # A stream-json result with subtype success can still be an API
            # failure. Other subtypes can carry private execution diagnostics.
            if self._turn_ref and not value.get("parent_tool_use_id"):
                display = result if value.get("subtype") in {None, "success"} or result.startswith("API Error:") else ""
                emit_turn_error(self._emit, self._api_error or display)
            failure = Failure.USAGE_LIMIT if "usage limit" in result.lower() else Failure.PROVIDER
            meta = {"status": "failed", "failure": failure.value}
        else:
            meta = {"status": "completed"}
        self._finish_turn(meta)

    def _control_request(self, value: dict[str, Any]) -> None:
        request = value.get("request")
        provider_ref = value.get("request_id")
        if not isinstance(provider_ref, str) or not provider_ref or not isinstance(request, dict):
            return
        if provider_ref in self._pending:
            return
        try:
            identity_field(provider_ref, "request id")
        except ValueError:
            self._vendor_write_decision(provider_ref, {}, "invalid request id")
            return
        if request.get("subtype") != "can_use_tool":
            # An unanswered request would stall Claude.
            self._vendor_write(
                {"type": "control_response", "response": {"subtype": "error", "request_id": provider_ref, "error": "unsupported request"}}
            )
            return
        tool_input = request.get("input") if isinstance(request.get("input"), dict) else {}
        tool_use_id = request.get("tool_use_id") if isinstance(request.get("tool_use_id"), str) else ""
        asking = request.get("tool_name") == QUESTION_TOOL
        items = questions(tool_input.get("questions")) if asking else ()
        if asking and (not items or self._turn_ref is None or value.get("parent_tool_use_id")
                       or request.get("parent_tool_use_id") or request.get("agent_id") or tool_input.get("answers")):
            self._decline_tool(tool_use_id)
            self._vendor_write_decision(provider_ref, {}, "Unsupported question. Continue without asking.")
            return
        if len(self._pending) >= MAX_PENDING_APPROVALS:
            self._decline_tool(tool_use_id)
            self._vendor_write_decision(provider_ref, tool_input, "too many pending approvals")
            return
        detail = ""
        if not asking:
            description = request.get("description") if isinstance(request.get("description"), str) else ""
            detail = _tool_title(tool_input, MAX_DETAIL_CHARS) or _clip(description.strip(), MAX_DETAIL_CHARS)
        open_request = OpenRequest(
            provider_ref=provider_ref,
            kind=RequestKind.INPUT if asking else RequestKind.APPROVAL,
            summary="Claude 在提问" if asking else f"请求使用工具 {_label(request.get('tool_name'))}",
            questions=items,
            expires_at=self._clock() + APPROVAL_WINDOW_MS,
            answerable=True,
            detail=detail,
        )
        self._pending[provider_ref] = open_request
        self._pending_input[provider_ref] = tool_input
        self._pending_tools[provider_ref] = tool_use_id
        self._emit(
            FactKind.REQUEST_OPENED,
            {
                "provider_ref": provider_ref,
                "kind": open_request.kind.value,
                "summary": open_request.summary,
                "expires_at": open_request.expires_at,
                "answerable": True,
            },
            {"questions": list(items)} if asking else ({"detail": detail} if detail else None),
        )

    # Helpers (called with the lock held) -------------------------------

    def _complete_assistant(self, text: str) -> None:
        self._assistant_seen = True
        self._assistant_ref = self._assistant_ref or uuid.uuid4().hex
        self._delta = ""
        self._emit_assistant("complete", text)

    def _flush_delta(self) -> None:
        if self._delta:
            text, self._delta = self._delta, ""
            self._emit_assistant("delta", text)

    def _emit_assistant(self, phase: str, text: str) -> None:
        # A complete reply replaces what streamed, so it keeps up to the
        # protocol's limit; deltas stay small.
        self._emit(
            FactKind.MESSAGE,
            {"message_ref": self._assistant_ref, "role": "assistant", "phase": phase},
            {"text": text[:MAX_REPLY_CHARS] if phase == "complete" else _clip(text)},
        )
        if phase == "complete":
            self._assistant_ref, self._streamed = "", ""

    def _finish_turn(self, meta: dict[str, Any]) -> None:
        for provider_ref in list(self._pending):
            self._settle(provider_ref, "cancelled")
        if self._turn_ref is not None:
            meta = {**meta, "turn_ref": self._turn_ref}
        self._emit(FactKind.TURN_TERMINAL, meta)
        self._turn_ref, self._interrupting = None, False
        self._api_error = ""
        self._assistant_ref, self._assistant_seen = "", False

    def _expire(self) -> None:
        now = self._clock()
        for provider_ref, request in list(self._pending.items()):
            if request.expires_at <= now:
                self._decline_tool(self._pending_tools.get(provider_ref, ""))
                reason = "question expired" if request.kind is RequestKind.INPUT else "approval expired"
                self._vendor_write_decision(provider_ref, {}, reason)
                self._settle(provider_ref, "expired")

    def _settle(self, provider_ref: str, by: str) -> None:
        self._pending.pop(provider_ref, None)
        self._pending_input.pop(provider_ref, None)
        self._pending_tools.pop(provider_ref, None)
        self._emit(FactKind.REQUEST_RESOLVED, {"provider_ref": provider_ref, "by": by})

    def _decline_tool(self, tool_use_id: str) -> None:
        if tool_use_id:
            self._declined[tool_use_id] = None
            while len(self._declined) > MAX_DECLINED_TOOLS:
                self._declined.pop(next(iter(self._declined)))

    def _ended(self) -> None:
        self._ready = False
        self._startup_done.set()
        self._flush_delta()
        if self._turn_ref is not None:
            self._finish_turn({"status": "failed", "failure": Failure.PROCESS_EXIT.value, "reusable": False})
        self._emit(FactKind.SESSION_ENDED, {"reason": "vendor exited"})

    def _vendor_write(self, value: dict[str, Any]) -> None:
        try:
            self._vendor.write_line(value)
        except VendorClosed:
            pass

    def _vendor_write_decision(self, provider_ref: str, tool_input: dict[str, Any], reason: str) -> None:
        try:
            self._write_decision(provider_ref, False, tool_input, reason)
        except VendorClosed:
            pass
