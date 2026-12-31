"""Shapes shared by hosts, clients, and the Bridge in protocol v2.

Every ``from_dict`` validates strictly at the protocol boundary, so the core
only sees well-formed values.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import StrEnum
import hashlib
import json
import re
from typing import Any

MAX_IDENTITY_CHARS = 256
MAX_LABEL_CHARS = 128
MAX_STATUS_LINE_CHARS = 512
MAX_SUMMARY_CHARS = 512
MAX_TEXT_CHARS = 64 * 1024
MAX_DETAIL_CHARS = 8 * 1024
MAX_OPEN_REQUESTS = 16
# A request's questions and the answers to them (ADR 0046).
MAX_QUESTIONS = 8
MAX_OPTIONS = 16
MAX_QUESTION_CHARS = 1024
MAX_OPTION_CHARS = 512
MAX_ANSWER_CHARS = 4 * 1024
MAX_CATALOG_BYTES = 256 * 1024


class ProtocolViolation(ValueError):
    """A well-formed frame breaks a protocol rule."""


class MessageType(StrEnum):
    HELLO = "hello"
    HELLO_OK = "hello_ok"
    ERROR = "error"
    SESSION_OPEN = "session_open"
    SESSION_OPEN_RESULT = "session_open_result"
    FACT = "fact"
    EFFECT = "effect"
    EFFECT_RESULT = "effect_result"
    SESSION_CLOSE = "session_close"
    SUBSCRIBE = "subscribe"
    SUBSCRIBED = "subscribed"
    SNAPSHOT = "snapshot"
    DELTA = "delta"
    INTERACTION = "interaction"
    COMMAND = "command"
    COMMAND_RESULT = "command_result"
    QUERY = "query"
    QUERY_RESULT = "query_result"


class Role(StrEnum):
    HOST = "host"
    CLIENT = "client"


class Tier(StrEnum):
    OPERATOR = "operator"
    VOICE = "voice"
    DEVICE = "device"
    OBSERVER = "observer"


class Stream(StrEnum):
    CONSOLE = "console"
    INTERACTION = "interaction"


def text_field(value: Any, name: str, limit: int, *, allow_empty: bool = False) -> str:
    if not isinstance(value, str):
        raise ProtocolViolation(f"{name} must be a string")
    if len(value) > limit:
        raise ProtocolViolation(f"{name} is too long")
    if not allow_empty and not value.strip():
        raise ProtocolViolation(f"{name} must not be empty")
    return value


def identity_field(value: Any, name: str) -> str:
    text = text_field(value, name, MAX_IDENTITY_CHARS)
    if text != text.strip() or any(ord(character) < 32 for character in text):
        raise ProtocolViolation(f"{name} has invalid characters")
    return text


def int_field(value: Any, name: str, *, minimum: int = 0) -> int:
    if not isinstance(value, int) or isinstance(value, bool) or value < minimum:
        raise ProtocolViolation(f"{name} must be an integer of at least {minimum}")
    return value


def bool_field(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise ProtocolViolation(f"{name} must be a boolean")
    return value


def object_field(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, dict):
        raise ProtocolViolation(f"{name} must be an object")
    return value


def enum_field(enum: type[StrEnum], value: Any, name: str) -> Any:
    try:
        return enum(value)
    except ValueError as error:
        raise ProtocolViolation(f"{name} is not recognized") from error


@dataclass(frozen=True, slots=True)
class SessionKey:
    agent_id: str
    session_id: str
    project_id: str

    def to_dict(self) -> dict[str, str]:
        return {
            "agent_id": self.agent_id,
            "session_id": self.session_id,
            "project_id": self.project_id,
        }

    @classmethod
    def from_dict(cls, value: Any) -> SessionKey:
        value = object_field(value, "session")
        return cls(
            identity_field(value.get("agent_id"), "agent_id"),
            identity_field(value.get("session_id"), "session_id"),
            identity_field(value.get("project_id"), "project_id"),
        )


@dataclass(frozen=True, slots=True)
class RuntimeIdentity:
    adapter_id: str
    adapter_version: str
    runtime_name: str
    runtime_version: str

    def to_dict(self) -> dict[str, str]:
        return {
            "adapter_id": self.adapter_id,
            "adapter_version": self.adapter_version,
            "runtime_name": self.runtime_name,
            "runtime_version": self.runtime_version,
        }

    @classmethod
    def from_dict(cls, value: Any) -> RuntimeIdentity:
        value = object_field(value, "runtime")
        return cls(
            *(
                text_field(value.get(name), name, MAX_LABEL_CHARS)
                for name in ("adapter_id", "adapter_version", "runtime_name", "runtime_version")
            )
        )


class ApprovalSupport(StrEnum):
    ANSWERABLE = "answerable"
    NOTIFY_ONLY = "notify_only"
    NONE = "none"


class ApprovalOverflow(StrEnum):
    DECLINE = "decline"
    NATIVE_UI = "native_ui"


class InputSupport(StrEnum):
    ANSWERABLE = "answerable"
    NATIVE_UI = "native_ui"
    NONE = "none"


ACCESS_MODES = ("read-only", "workspace", "default", "full")
CONFIGURE_FIELDS = frozenset({"model", "effort", "access"})
CATALOG_PARTS = frozenset({"models", "mcp", "skills"})


@dataclass(frozen=True, slots=True)
class CapabilityMatrix:
    """What a driver's vendor can really do; the Bridge enforces it."""

    version: int
    # The vendor can take a prompt into the turn it is running (ADR 0059).
    steer: bool
    interrupt: bool
    approvals: ApprovalSupport
    approval_overflow: ApprovalOverflow
    user_input: InputSupport
    resume: bool
    configure: frozenset[str] = frozenset()
    catalog: frozenset[str] = frozenset()
    presence_only: bool = False
    prompt_attachment: bool = False

    def to_dict(self) -> dict[str, Any]:
        result = {
            "version": self.version,
            "steer": self.steer,
            "interrupt": self.interrupt,
            "approvals": self.approvals.value,
            "approval_overflow": self.approval_overflow.value,
            "user_input": self.user_input.value,
            "resume": self.resume,
            "configure": sorted(self.configure),
            "catalog": sorted(self.catalog),
        }
        if self.presence_only:
            result["presence_only"] = True
        if self.prompt_attachment:
            result["prompt_attachment"] = True
        return result

    @classmethod
    def from_dict(cls, value: Any) -> CapabilityMatrix:
        value = object_field(value, "capabilities")
        configure = _token_set(value.get("configure", []), CONFIGURE_FIELDS, "configure")
        catalog = _token_set(value.get("catalog", []), CATALOG_PARTS, "catalog")
        return cls(
            version=int_field(value.get("version"), "capabilities.version", minimum=1),
            steer=bool_field(value.get("steer", False), "steer"),
            interrupt=bool_field(value.get("interrupt"), "interrupt"),
            approvals=enum_field(ApprovalSupport, value.get("approvals"), "approvals"),
            approval_overflow=enum_field(ApprovalOverflow, value.get("approval_overflow"), "approval_overflow"),
            user_input=enum_field(InputSupport, value.get("user_input"), "user_input"),
            resume=bool_field(value.get("resume"), "resume"),
            configure=configure,
            catalog=catalog,
            presence_only=bool_field(value.get("presence_only", False), "capabilities.presence_only"),
            prompt_attachment=bool_field(value.get("prompt_attachment", False), "capabilities.prompt_attachment"),
        )


def _token_set(value: Any, allowed: frozenset[str], name: str) -> frozenset[str]:
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise ProtocolViolation(f"{name} must be a list of strings")
    tokens = frozenset(value)
    if not tokens <= allowed:
        raise ProtocolViolation(f"{name} has unknown entries")
    return tokens


class RequestKind(StrEnum):
    APPROVAL = "approval"
    INPUT = "input"


@dataclass(frozen=True, slots=True)
class OpenRequest:
    """A vendor request waiting for a person, as the host reports it.

    ``summary`` is content-free. ``detail`` says what the request would do,
    such as a command line, and ``questions`` are what an input request asks;
    both are content and reach only the operator. A request that is not
    ``blocking`` lets the vendor go on without the answer, so it outlives its
    turn.
    """

    provider_ref: str
    kind: RequestKind
    summary: str
    expires_at: int
    answerable: bool
    detail: str = ""
    blocking: bool = True
    questions: tuple[dict[str, Any], ...] = ()

    @classmethod
    def from_dict(cls, value: Any) -> OpenRequest:
        value = object_field(value, "request")
        kind = enum_field(RequestKind, value.get("kind"), "request kind")
        questions = questions_field(value.get("questions", []))
        if questions and kind is not RequestKind.INPUT:
            raise ProtocolViolation("only an input request has questions")
        return cls(
            provider_ref=identity_field(value.get("provider_ref"), "provider_ref"),
            kind=kind,
            summary=text_field(value.get("summary"), "summary", MAX_SUMMARY_CHARS),
            expires_at=int_field(value.get("expires_at"), "expires_at", minimum=1),
            answerable=bool_field(value.get("answerable"), "answerable"),
            detail=text_field(value.get("detail", ""), "detail", MAX_DETAIL_CHARS, allow_empty=True),
            blocking=bool_field(value.get("blocking", True), "blocking"),
            questions=questions,
        )


def questions_field(value: Any) -> tuple[dict[str, Any], ...]:
    """An input request's questions, each with an id, a title, optional
    options, and whether it takes free text or is secret."""
    if not isinstance(value, list) or len(value) > MAX_QUESTIONS:
        raise ProtocolViolation(f"questions must be a list of at most {MAX_QUESTIONS}")
    questions, ids = [], set()
    for item in value:
        item = object_field(item, "question")
        question_id = identity_field(item.get("id"), "question id")
        if question_id in ids:
            raise ProtocolViolation("question ids must be unique")
        ids.add(question_id)
        raw_options = item.get("options", [])
        if not isinstance(raw_options, list) or len(raw_options) > MAX_OPTIONS:
            raise ProtocolViolation(f"options must be a list of at most {MAX_OPTIONS}")
        options = []
        for option in raw_options:
            option = object_field(option, "option")
            options.append({
                "label": text_field(option.get("label"), "option label", MAX_OPTION_CHARS),
                "description": text_field(option.get("description", ""), "option description", MAX_OPTION_CHARS,
                                          allow_empty=True),
            })
        other = bool_field(item.get("other", not options), "other")
        if not options and not other:
            raise ProtocolViolation("a question without options takes free text")
        questions.append({
            "id": question_id,
            "header": text_field(item.get("header", ""), "question header", MAX_LABEL_CHARS, allow_empty=True),
            "title": text_field(item.get("title"), "question title", MAX_QUESTION_CHARS),
            "options": options,
            "other": other,
            **({"multi": True} if bool_field(item.get("multi", False), "multi") else {}),
            "secret": bool_field(item.get("secret", False), "secret"),
        })
    return tuple(questions)


def answers_field(value: Any) -> dict[str, list[str]]:
    """Answers by question id; a question may take several answers."""
    value = object_field(value, "answers")
    if not value or len(value) > MAX_QUESTIONS:
        raise ProtocolViolation(f"answers must name between 1 and {MAX_QUESTIONS} questions")
    answers = {}
    for question_id, items in value.items():
        identity_field(question_id, "question id")
        if not isinstance(items, list) or not 1 <= len(items) <= MAX_OPTIONS:
            raise ProtocolViolation(f"each question takes between 1 and {MAX_OPTIONS} answers")
        answers[question_id] = [text_field(item, "answer", MAX_ANSWER_CHARS) for item in items]
    return answers


class FactKind(StrEnum):
    SESSION_INFO = "session_info"
    STATUS_LINE = "status_line"
    READY = "ready"
    TURN_STARTED = "turn_started"
    MESSAGE = "message"
    TOOL = "tool"
    AGENT = "agent"
    REQUEST_OPENED = "request_opened"
    REQUEST_RESOLVED = "request_resolved"
    TURN_TERMINAL = "turn_terminal"
    STATUS = "status"
    CATALOG = "catalog"
    CAPABILITIES = "capabilities"
    SESSION_ENDED = "session_ended"


class MessageRole(StrEnum):
    USER = "user"
    ASSISTANT = "assistant"
    SYSTEM = "system"


class MessagePhase(StrEnum):
    DELTA = "delta"
    COMPLETE = "complete"


class ToolPhase(StrEnum):
    START = "start"
    OUTPUT = "output"
    COMPLETE = "complete"


class ToolStatus(StrEnum):
    """How a tool ended. ``declined`` means a person or policy refused it."""

    COMPLETED = "completed"
    FAILED = "failed"
    DECLINED = "declined"


class TurnStatus(StrEnum):
    COMPLETED = "completed"
    INTERRUPTED = "interrupted"
    FAILED = "failed"


class AgentStatus(StrEnum):
    """A subagent's state. A finished one may run again on a follow-up."""

    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    INTERRUPTED = "interrupted"


class Failure(StrEnum):
    PROVIDER = "provider"
    USAGE_LIMIT = "usage_limit"
    AUTH = "auth"
    PROTOCOL = "protocol"
    TRANSPORT_LOST = "transport_lost"
    PROCESS_EXIT = "process_exit"
    TIMEOUT = "timeout"


class ResolvedBy(StrEnum):
    NATIVE = "native"
    DESKHELM = "deskhelm"
    CANCELLED = "cancelled"
    EXPIRED = "expired"


@dataclass(frozen=True, slots=True)
class Fact:
    """One normalized runtime fact. ``meta`` is content-free; ``content`` is not."""

    seq: int
    kind: FactKind
    meta: dict[str, Any] = field(default_factory=dict)
    content: dict[str, Any] = field(default_factory=dict)
    # When a restored message or tool first happened; None is now.
    occurred_at: int | None = None

    @classmethod
    def from_dict(cls, value: dict[str, Any]) -> Fact:
        seq = int_field(value.get("seq"), "seq", minimum=1)
        kind = enum_field(FactKind, value.get("kind"), "fact kind")
        meta = object_field(value.get("meta", {}), "meta")
        content = object_field(value.get("content", {}), "content")
        _FACT_VALIDATORS[kind](meta, content)
        occurred_at = value.get("occurred_at")
        if occurred_at is not None:
            if kind not in (FactKind.MESSAGE, FactKind.TOOL):
                raise ProtocolViolation("this fact carries no time")
            occurred_at = int_field(occurred_at, "occurred_at", minimum=1)
        return cls(seq, kind, meta, content, occurred_at)


def _no_content(content: dict[str, Any]) -> None:
    if content:
        raise ProtocolViolation("this fact carries no content")


def _optional_identity(meta: dict[str, Any], name: str) -> None:
    if name in meta and meta[name] is not None:
        identity_field(meta[name], name)


def _validate_session_info(meta: dict[str, Any], content: dict[str, Any]) -> None:
    if meta or set(content) != {"mode", "title", "status"}:
        raise ProtocolViolation("invalid session info")
    title = text_field(content["title"], "session title", MAX_LABEL_CHARS, allow_empty=True)
    if (not all(c.isprintable() for c in title) or content["mode"] not in ("foreground", "background")
            or content["status"] not in ("busy", "idle", "waiting", "unknown")):
        raise ProtocolViolation("invalid session info")


def _validate_status_line(meta: dict[str, Any], content: dict[str, Any]) -> None:
    if meta or set(content) != {"text"}:
        raise ProtocolViolation("invalid status line")
    text = text_field(content["text"], "status line", MAX_STATUS_LINE_CHARS, allow_empty=True)
    if not all(c.isprintable() or c == "\n" for c in text):
        raise ProtocolViolation("invalid status line")


def _validate_ready(meta: dict[str, Any], content: dict[str, Any]) -> None:
    _no_content(content)


def _validate_turn_started(meta: dict[str, Any], content: dict[str, Any]) -> None:
    identity_field(meta.get("turn_ref"), "turn_ref")
    _optional_identity(meta, "command_id")
    _no_content(content)


def _validate_images(meta: dict[str, Any], content: dict[str, Any]) -> None:
    if "images" in meta:
        raise ProtocolViolation("images belong to operator content")
    if "images" not in content:
        return
    images = content["images"]
    if not isinstance(images, list) or not 1 <= len(images) <= 8 or meta["phase"] != "complete":
        raise ProtocolViolation("invalid images")
    for value in images:
        image = object_field(value, "image")
        ref = identity_field(image.get("ref"), "image ref")
        name = text_field(image.get("name"), "image name", 255)
        if (set(image) - {"ref", "name", "media_type", "bytes", "source"}
                or not re.fullmatch(r"[a-f0-9]{64}", ref)
                or image.get("media_type") not in ("image/png", "image/jpeg", "image/webp", "image/gif")
                or int_field(image.get("bytes"), "image bytes", minimum=1) > 8 * 1024 * 1024
                or name in (".", "..") or any(c in "/\\" or not c.isprintable() for c in name)
                or ("source" in image and image["source"] != "deskhelm-image:" + ref)):
            raise ProtocolViolation("invalid image descriptor")


def _validate_agent(meta: dict[str, Any], content: dict[str, Any]) -> None:
    if set(meta) - {"agent_ref", "parent_ref", "status"} or set(content) - {"name", "role", "task"}:
        raise ProtocolViolation("invalid agent fact")
    ref = identity_field(meta.get("agent_ref"), "agent_ref")
    _optional_identity(meta, "parent_ref")
    if meta.get("parent_ref") == ref:
        raise ProtocolViolation("an agent cannot be its own parent")
    enum_field(AgentStatus, meta.get("status"), "agent status")
    for name in ("name", "role"):
        if not text_field(content.get(name, ""), name, MAX_LABEL_CHARS, allow_empty=True).isprintable():
            raise ProtocolViolation(f"agent {name} must be printable")
    text_field(content.get("task", ""), "task", MAX_DETAIL_CHARS, allow_empty=True)


def _validate_message(meta: dict[str, Any], content: dict[str, Any]) -> None:
    identity_field(meta.get("message_ref"), "message_ref")
    enum_field(MessageRole, meta.get("role"), "role")
    enum_field(MessagePhase, meta.get("phase"), "phase")
    _optional_identity(meta, "command_id")
    _optional_identity(meta, "agent_ref")
    text_field(content.get("text", ""), "text", MAX_TEXT_CHARS, allow_empty=True)
    _validate_images(meta, content)


def _validate_tool(meta: dict[str, Any], content: dict[str, Any]) -> None:
    identity_field(meta.get("tool_ref"), "tool_ref")
    text_field(meta.get("label"), "label", MAX_LABEL_CHARS)
    phase = enum_field(ToolPhase, meta.get("phase"), "tool phase")
    # Every completion says how the tool ended; nothing else may.
    if phase is ToolPhase.COMPLETE:
        enum_field(ToolStatus, meta.get("status"), "tool status")
    elif "status" in meta:
        raise ProtocolViolation("only a complete tool fact has a status")
    if meta.get("exit_code") is not None:
        if not isinstance(meta["exit_code"], int) or isinstance(meta["exit_code"], bool):
            raise ProtocolViolation("exit_code must be an integer")
    if "replace" in meta and not isinstance(meta["replace"], bool):
        raise ProtocolViolation("replace must be a boolean")
    _optional_identity(meta, "agent_ref")
    text_field(content.get("text", ""), "text", MAX_TEXT_CHARS, allow_empty=True)
    _validate_images(meta, content)


_REQUEST_CONTENT = frozenset({"detail", "questions"})


def _validate_request_opened(meta: dict[str, Any], content: dict[str, Any]) -> None:
    if _REQUEST_CONTENT & set(meta):
        raise ProtocolViolation("a request's detail and questions are content")
    if set(content) - _REQUEST_CONTENT:
        raise ProtocolViolation("a request carries only its detail and questions as content")
    OpenRequest.from_dict({**meta, **content})


def _validate_request_resolved(meta: dict[str, Any], content: dict[str, Any]) -> None:
    identity_field(meta.get("provider_ref"), "provider_ref")
    enum_field(ResolvedBy, meta.get("by"), "resolved by")
    # How a question was answered is content, for the operator only.
    if set(content) - {"answers"}:
        raise ProtocolViolation("a resolution carries only its answers as content")
    if "answers" in content:
        answers_field(content["answers"])


def _validate_turn_terminal(meta: dict[str, Any], content: dict[str, Any]) -> None:
    enum_field(TurnStatus, meta.get("status"), "turn status")
    if meta.get("failure") is not None:
        enum_field(Failure, meta["failure"], "failure")
    bool_field(meta.get("reusable", True), "reusable")
    _optional_identity(meta, "turn_ref")
    text_field(content.get("message", ""), "message", MAX_SUMMARY_CHARS, allow_empty=True)


def _validate_status(meta: dict[str, Any], content: dict[str, Any]) -> None:
    bool_field(meta.get("attention"), "attention")
    _no_content(content)


def _validate_catalog(meta: dict[str, Any], content: dict[str, Any]) -> None:
    catalog = object_field(content.get("catalog"), "catalog")
    if len(json.dumps(catalog)) > MAX_CATALOG_BYTES:
        raise ProtocolViolation("catalog is too large")


def _validate_capabilities(meta: dict[str, Any], content: dict[str, Any]) -> None:
    CapabilityMatrix.from_dict(meta.get("capabilities"))
    _no_content(content)


def _validate_session_ended(meta: dict[str, Any], content: dict[str, Any]) -> None:
    text_field(meta.get("reason", "ended"), "reason", MAX_LABEL_CHARS)
    _no_content(content)


_FACT_VALIDATORS = {
    FactKind.SESSION_INFO: _validate_session_info,
    FactKind.STATUS_LINE: _validate_status_line,
    FactKind.READY: _validate_ready,
    FactKind.TURN_STARTED: _validate_turn_started,
    FactKind.MESSAGE: _validate_message,
    FactKind.TOOL: _validate_tool,
    FactKind.AGENT: _validate_agent,
    FactKind.REQUEST_OPENED: _validate_request_opened,
    FactKind.REQUEST_RESOLVED: _validate_request_resolved,
    FactKind.TURN_TERMINAL: _validate_turn_terminal,
    FactKind.STATUS: _validate_status,
    FactKind.CATALOG: _validate_catalog,
    FactKind.CAPABILITIES: _validate_capabilities,
    FactKind.SESSION_ENDED: _validate_session_ended,
}


class CommandKind(StrEnum):
    FOCUS = "focus"
    SUBMIT_PROMPT = "submit_prompt"
    INTERRUPT = "interrupt"
    APPROVE = "approve"
    REJECT = "reject"
    ANSWER = "answer"
    DISMISS_INPUT = "dismiss_input"
    CONFIGURE_SESSION = "configure_session"
    WITHDRAW_PROMPT = "withdraw_prompt"
    STEER_PROMPT = "steer_prompt"


@dataclass(frozen=True, slots=True)
class Command:
    """A client's control envelope. Approvals name the Bridge approval id."""

    command_id: str
    kind: CommandKind
    target: SessionKey
    issued_by: str
    issued_at: int
    expires_at: int
    idempotency_key: str
    payload: dict[str, Any]

    def fingerprint(self) -> str:
        canonical = json.dumps(self.to_dict(), sort_keys=True, separators=(",", ":"))
        return hashlib.sha256(canonical.encode("utf-8")).hexdigest()

    def to_dict(self) -> dict[str, Any]:
        return {
            "command_id": self.command_id,
            "kind": self.kind.value,
            **self.target.to_dict(),
            "issued_by": self.issued_by,
            "issued_at": self.issued_at,
            "expires_at": self.expires_at,
            "idempotency_key": self.idempotency_key,
            "payload": self.payload,
        }

    @classmethod
    def from_dict(cls, value: Any) -> Command:
        value = object_field(value, "command")
        kind = enum_field(CommandKind, value.get("kind"), "command kind")
        issued_at = int_field(value.get("issued_at"), "issued_at", minimum=1)
        expires_at = int_field(value.get("expires_at"), "expires_at", minimum=1)
        if expires_at <= issued_at:
            raise ProtocolViolation("expires_at must follow issued_at")
        payload = _COMMAND_PAYLOADS[kind](object_field(value.get("payload", {}), "payload"))
        return cls(
            command_id=identity_field(value.get("command_id"), "command_id"),
            kind=kind,
            target=SessionKey.from_dict(value),
            issued_by=identity_field(value.get("issued_by"), "issued_by"),
            issued_at=issued_at,
            expires_at=expires_at,
            idempotency_key=identity_field(value.get("idempotency_key"), "idempotency_key"),
            payload=payload,
        )


def _empty_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if payload:
        raise ProtocolViolation("this command takes no payload")
    return {}


def _prompt_payload(payload: dict[str, Any]) -> dict[str, Any]:
    # A steering prompt goes into the running turn; any other waits for the turn to end.
    steer = payload.get("steer", False)
    if not isinstance(steer, bool):
        raise ProtocolViolation("steer must be a boolean")
    fields = set(payload) - {"steer"}
    if fields == {"text", "attachment"}:
        ref = payload["attachment"]
        if not isinstance(ref, str) or not re.fullmatch(r"[0-9a-f]{64}", ref):
            raise ProtocolViolation("invalid attachment reference")
        result = {"text": text_field(payload["text"], "text", MAX_TEXT_CHARS, allow_empty=True), "attachment": ref}
    elif fields == {"text"}:
        result = {"text": text_field(payload["text"], "text", MAX_TEXT_CHARS)}
    else:
        raise ProtocolViolation("submit_prompt takes exactly a text")
    if steer:
        result["steer"] = True
    return result


def attachment_scope(issuer: str, target: SessionKey, command_id: str) -> str:
    scope = json.dumps([issuer, target.to_dict(), command_id], sort_keys=True).encode()
    return hashlib.sha256(scope).hexdigest()[:32]


def _decision_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if set(payload) != {"approval_id"}:
        raise ProtocolViolation("a decision takes exactly an approval_id")
    return {"approval_id": identity_field(payload["approval_id"], "approval_id")}


def _queued_prompt_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if set(payload) != {"prompt_id"}:
        raise ProtocolViolation("a queued prompt is named by exactly a prompt_id")
    return {"prompt_id": identity_field(payload["prompt_id"], "prompt_id")}


def _answer_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if set(payload) != {"approval_id", "answers"}:
        raise ProtocolViolation("an answer takes exactly an approval_id and answers")
    return {"approval_id": identity_field(payload["approval_id"], "approval_id"),
            "answers": answers_field(payload["answers"])}


def _configure_payload(payload: dict[str, Any]) -> dict[str, Any]:
    if "access" in payload:
        if set(payload) != {"access"} or payload["access"] not in ACCESS_MODES:
            raise ProtocolViolation("access requires a single supported mode")
        return dict(payload)
    if not payload or not set(payload) <= CONFIGURE_FIELDS:
        raise ProtocolViolation("configure_session takes model and/or effort")
    for name, item in payload.items():
        if item is not None:
            text_field(item, name, MAX_LABEL_CHARS)
    return dict(payload)


_COMMAND_PAYLOADS = {
    CommandKind.FOCUS: _empty_payload,
    CommandKind.SUBMIT_PROMPT: _prompt_payload,
    CommandKind.INTERRUPT: _empty_payload,
    CommandKind.APPROVE: _decision_payload,
    CommandKind.REJECT: _decision_payload,
    CommandKind.ANSWER: _answer_payload,
    CommandKind.DISMISS_INPUT: _decision_payload,
    CommandKind.CONFIGURE_SESSION: _configure_payload,
    CommandKind.WITHDRAW_PROMPT: _queued_prompt_payload,
    CommandKind.STEER_PROMPT: _queued_prompt_payload,
}


class EffectKind(StrEnum):
    SUBMIT = "submit"
    INTERRUPT = "interrupt"
    RESPOND = "respond"
    ANSWER = "answer"
    CONFIGURE = "configure"


class EffectOutcome(StrEnum):
    ACCEPTED = "accepted"
    UNDELIVERED = "undelivered"
    UNSUPPORTED = "unsupported"


class ResultCode(StrEnum):
    FOCUSED = "focused"
    DISPATCHED = "dispatched"
    EXPIRED = "expired"
    ISSUER_MISMATCH = "issuer_mismatch"
    IDEMPOTENCY_CONFLICT = "idempotency_conflict"
    IDEMPOTENCY_CAPACITY = "idempotency_capacity"
    TARGET_NOT_FOUND = "target_not_found"
    TARGET_INACTIVE = "target_inactive"
    NOT_PERMITTED = "not_permitted"
    UNSUPPORTED = "unsupported"
    APPROVAL_NOT_FOUND = "approval_not_found"
    APPROVAL_ALREADY_DECIDED = "approval_already_decided"
    UNDELIVERED = "undelivered"
    DISPATCH_FAILED = "dispatch_failed"
    INVALID_COMMAND = "invalid_command"
    QUEUED = "queued"
    WITHDRAWN = "withdrawn"
    DISMISSED = "dismissed"
    QUEUE_FULL = "queue_full"
    PROMPT_NOT_QUEUED = "prompt_not_queued"


ACCEPTED_CODES = frozenset({ResultCode.FOCUSED, ResultCode.DISPATCHED, ResultCode.QUEUED, ResultCode.WITHDRAWN, ResultCode.DISMISSED})
