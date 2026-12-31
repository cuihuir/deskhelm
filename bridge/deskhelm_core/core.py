"""The single-threaded Bridge core (ADR 0043).

The core owns session facts, focus, idempotency receipts, approval tickets,
the tier policy, and the projections that clients subscribe to. It performs
no I/O and takes no locks. The server feeds it one input at a time and
delivers the frames it returns.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from enum import StrEnum
import json
from typing import Any

from deskhelm_protocol import (
    ACCEPTED_CODES,
    PROTOCOL_VERSION,
    AgentStatus,
    ApprovalSupport,
    CapabilityMatrix,
    Command,
    CommandKind,
    EffectKind,
    EffectOutcome,
    Fact,
    FactKind,
    InputSupport,
    MessageType,
    OpenRequest,
    ProtocolViolation,
    RequestKind,
    ResultCode,
    Role,
    RuntimeIdentity,
    SessionKey,
    Stream,
    Tier,
    TurnStatus,
)
from deskhelm_protocol.model import MAX_OPEN_REQUESTS, attachment_scope, bool_field, enum_field, identity_field


@dataclass(frozen=True, slots=True)
class Send:
    connection: str
    frame: dict[str, Any]


@dataclass(frozen=True, slots=True)
class Close:
    connection: str
    code: str


Output = Send | Close


class Activity(StrEnum):
    STARTING = "starting"
    IDLE = "idle"
    WORKING = "working"
    WAITING_APPROVAL = "waiting_approval"
    WAITING_INPUT = "waiting_input"
    OBSERVED = "observed"


class Lifecycle(StrEnum):
    ACTIVE = "active"
    DISCONNECTED = "disconnected"


_BUSY = frozenset({Activity.WORKING, Activity.WAITING_APPROVAL, Activity.WAITING_INPUT})
_PROMPTS = frozenset({CommandKind.SUBMIT_PROMPT, CommandKind.STEER_PROMPT})

_TIER_COMMANDS = {
    Tier.OPERATOR: frozenset(CommandKind),
    Tier.VOICE: frozenset({CommandKind.SUBMIT_PROMPT, CommandKind.APPROVE, CommandKind.REJECT}),
    Tier.DEVICE: frozenset(
        {CommandKind.FOCUS, CommandKind.INTERRUPT, CommandKind.APPROVE, CommandKind.REJECT}
    ),
    Tier.OBSERVER: frozenset(),
}


@dataclass(frozen=True, slots=True)
class CoreLimits:
    max_sessions: int = 32
    max_hosts: int = 32
    max_clients: int = 16
    max_receipts: int = 1024
    receipt_retention_ms: int = 300_000
    effect_deadline_ms: int = 5_000
    disconnected_ttl_ms: int = 120_000
    delta_history: int = 256
    window_events: int = 200
    window_bytes: int = 256 * 1024
    max_tickets: int = 16
    max_observed_sessions: int = 12
    max_observed_hosts: int = 12
    max_queued: int = 8
    max_agents: int = 16
    agent_window_events: int = 100
    agent_window_bytes: int = 128 * 1024
    queue_retry_ms: int = 2_000
    queue_attempts: int = 6


class _Refused(Exception):
    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code


@dataclass(slots=True)
class Ticket:
    approval_id: str
    provider_ref: str
    kind: RequestKind
    summary: str
    expires_at: int
    answerable: bool
    # A request that is not blocking lets its turn go on and outlives it.
    blocking: bool = True
    # The ids an answer may name; the questions themselves are content.
    question_ids: tuple[str, ...] = ()
    reserved: bool = False
    # How the vendor resolved it while a DeskHelm decision was in flight.
    resolved_by: str = ""

    def view(self) -> dict[str, Any]:
        return {
            "approval_id": self.approval_id,
            "kind": self.kind.value,
            "summary": self.summary,
            "expires_at": self.expires_at,
            "answerable": self.answerable,
            **({"dismissible": True} if self.kind is RequestKind.INPUT and not self.blocking else {}),
        }


@dataclass(slots=True, eq=False)
class QueuedPrompt:
    """A prompt that waits for its session's turn to end (ADR 0059)."""

    command: Command
    # Its prompt_queued event, replayed to every operator while it waits.
    event: dict[str, Any]
    retry_at: int = 0
    attempts: int = 0
    effect_id: str | None = None


_DESCRIPTIONS = frozenset({FactKind.SESSION_INFO, FactKind.STATUS_LINE})
# Events kept as the latest state of what they describe, not as activity.
_UNWINDOWED = _DESCRIPTIONS | {"agent", "agent_removed"}


@dataclass(slots=True)
class AgentRecord:
    """A subagent of a session, with its own bounded window (ADR 0074)."""

    # Its latest agent event: name, status and parent.
    event: dict[str, Any]
    window: deque[dict[str, Any]] = field(default_factory=deque)
    window_bytes: int = 0

    @property
    def running(self) -> bool:
        return self.event["payload"]["status"] == AgentStatus.RUNNING


@dataclass(slots=True)
class SessionRecord:
    key: SessionKey
    owner: str | None
    runtime: RuntimeIdentity
    capabilities: CapabilityMatrix
    opened_at: int
    lifecycle: Lifecycle = Lifecycle.ACTIVE
    activity: Activity = Activity.STARTING
    ready: bool = False
    turn_id: str | None = None
    turn_correlation: str | None = None
    last_outcome: dict[str, Any] | None = None
    tickets: dict[str, Ticket] = field(default_factory=dict)
    decided: dict[str, int] = field(default_factory=dict)
    # A reconnect may reannounce the same unanswered native request.
    dismissed: dict[str, int] = field(default_factory=dict)
    attention: bool = False
    host_seq: int = 0
    disconnected_at: int | None = None
    catalog: dict[str, Any] | None = None
    # Counts the catalogs the host pushed, so clients know when to read again.
    catalog_rev: int = 0
    window: deque[dict[str, Any]] = field(default_factory=deque)
    window_bytes: int = 0
    # The latest event of each kind that describes the session, outside the window.
    described: dict[str, dict[str, Any]] = field(default_factory=dict)
    # The view the console last carried, so an unchanged session sends no delta.
    sent_view: dict[str, Any] | None = None
    queue: list[QueuedPrompt] = field(default_factory=list)
    agents: dict[str, AgentRecord] = field(default_factory=dict)

    def ticket_for(self, provider_ref: str) -> Ticket | None:
        return next(
            (ticket for ticket in self.tickets.values() if ticket.provider_ref == provider_ref),
            None,
        )

    def view(self) -> dict[str, Any]:
        return {
            **self.key.to_dict(),
            "runtime": self.runtime.to_dict(),
            "capabilities": self.capabilities.to_dict(),
            "lifecycle": self.lifecycle.value,
            "activity": self.activity.value,
            "turn_id": self.turn_id,
            "last_outcome": self.last_outcome,
            "approvals": [ticket.view() for ticket in self.tickets.values()],
            "attention": self.attention,
            "opened_at": self.opened_at,
            "catalog_rev": self.catalog_rev,
            "queued": len(self.queue),
        }


@dataclass(slots=True)
class _Connection:
    connection_id: str
    role: Role | None = None
    client_id: str = ""
    tier: Tier | None = None
    presence_only: bool = False
    session: SessionKey | None = None
    streams: set[Stream] = field(default_factory=set)
    interaction_filter: frozenset[SessionKey] | None = None


@dataclass(slots=True)
class _Receipt:
    fingerprint: str
    retained_until: int
    result: dict[str, Any] | None = None
    waiters: list[str] = field(default_factory=list)


@dataclass(slots=True)
class _InFlight:
    effect_id: str
    command: Command
    session: SessionKey
    deadline: int
    approval_id: str | None
    # None when the Bridge sends a queued prompt on its own.
    scope: tuple[str, str] | None
    queued: QueuedPrompt | None = None


class Core:
    """Decide every Bridge outcome from one input at a time."""

    def __init__(self, instance_id: str, limits: CoreLimits | None = None) -> None:
        self.instance_id = identity_field(instance_id, "instance_id")
        self.limits = limits or CoreLimits()
        self._connections: dict[str, _Connection] = {}
        self._sessions: dict[SessionKey, SessionRecord] = {}
        self._focus: SessionKey | None = None
        self._receipts: dict[tuple[str, str], _Receipt] = {}
        self._in_flight: dict[str, _InFlight] = {}
        self._counter = 0
        self._console_seq = 0
        self._interaction_seq = 0
        self._deltas: deque[tuple[int, list[dict[str, Any]]]] = deque(
            maxlen=self.limits.delta_history
        )
        self._out: list[Output] = []
        self._dirty: set[SessionKey] = set()
        self._removed: list[SessionKey] = []
        self._focus_dirty = False

    # Inputs ------------------------------------------------------------

    def connect(self, connection: str) -> list[Output]:
        self._connections[connection] = _Connection(connection)
        return []

    def receive(self, connection: str, frame: dict[str, Any], now: int) -> list[Output]:
        state = self._connections.get(connection)
        if state is None:
            return []
        try:
            if state.role is None:
                self._hello(state, frame)
            elif state.role is Role.HOST:
                self._host_frame(state, frame, now)
            else:
                self._client_frame(state, frame, now)
        except ProtocolViolation as error:
            self._refuse(state, "protocol_violation", str(error), now)
        except _Refused as error:
            self._refuse(state, error.code, str(error), now)
        return self._finish(now)

    def disconnect(self, connection: str, now: int) -> list[Output]:
        state = self._connections.pop(connection, None)
        if state is not None:
            self._forget(state, now)
        return self._finish(now)

    def tick(self, now: int) -> list[Output]:
        for flight in [flight for flight in self._in_flight.values() if flight.deadline <= now]:
            self._settle(flight, ResultCode.DISPATCH_FAILED, delivered=True, now=now)
        for record in list(self._sessions.values()):
            expired = [
                approval_id
                for approval_id, ticket in record.tickets.items()
                if ticket.expires_at <= now and not ticket.reserved
            ]
            for approval_id in expired:
                self._resolved(record, record.tickets.pop(approval_id), "expired", now)
            record.decided = {
                approval_id: expires_at
                for approval_id, expires_at in record.decided.items()
                if expires_at > now
            }
            if record.dismissed:
                record.dismissed = {ref: expiry for ref, expiry in record.dismissed.items() if expiry > now}
            if expired:
                self._recompute(record)
            if (
                record.lifecycle is Lifecycle.DISCONNECTED
                and record.disconnected_at is not None
                and now - record.disconnected_at >= self.limits.disconnected_ttl_ms
            ):
                self._remove_session(record, now)
        for scope in [
            scope
            for scope, receipt in self._receipts.items()
            if receipt.result is not None and receipt.retained_until <= now
        ]:
            del self._receipts[scope]
        return self._finish(now)

    # Inspection --------------------------------------------------------

    def session(self, key: SessionKey) -> dict[str, Any] | None:
        record = self._sessions.get(key)
        return None if record is None else record.view()

    @property
    def focus(self) -> SessionKey | None:
        return self._focus

    @property
    def receipt_count(self) -> int:
        return len(self._receipts)

    # Handshake ---------------------------------------------------------

    def _hello(self, state: _Connection, frame: dict[str, Any]) -> None:
        if frame.get("type") != MessageType.HELLO:
            raise ProtocolViolation("the first frame must be hello")
        if frame.get("protocol_version") != PROTOCOL_VERSION:
            raise _Refused("unsupported_version", "the Bridge speaks protocol version 2")
        role = enum_field(Role, frame.get("role"), "role")
        client_id = identity_field(frame.get("client_id"), "client_id")
        presence_only = False
        if role is Role.CLIENT:
            tier = enum_field(Tier, frame.get("tier"), "tier")
            limit = self.limits.max_clients
        else:
            if "tier" in frame:
                raise ProtocolViolation("a host has no tier")
            tier = None
            presence_only = bool_field(frame.get("presence_only", False), "hello.presence_only")
            limit = self.limits.max_observed_hosts if presence_only else self.limits.max_hosts
        count = sum(
            other.role is role and other.presence_only == presence_only
            for other in self._connections.values()
        )
        if count >= limit:
            raise _Refused("capacity", f"too many {role.value} connections")
        state.role, state.client_id, state.tier = role, client_id, tier
        state.presence_only = presence_only
        self._send(
            state.connection_id,
            {
                "type": MessageType.HELLO_OK.value,
                "protocol_version": PROTOCOL_VERSION,
                "connection_id": state.connection_id,
                "instance_id": self.instance_id,
                "presence_only": True,
                **({"subscribe_ack": True} if role is Role.CLIENT else {}),
            },
        )

    # Hosts -------------------------------------------------------------

    def _host_frame(self, state: _Connection, frame: dict[str, Any], now: int) -> None:
        kind = frame.get("type")
        if kind == MessageType.SESSION_OPEN:
            self._session_open(state, frame, now)
            return
        record = self._owned(state)
        if record.capabilities.presence_only and not (
            kind == MessageType.SESSION_CLOSE or (kind == MessageType.FACT and frame.get("kind") == FactKind.SESSION_INFO)
        ):
            raise ProtocolViolation("an observed session can only describe or close its lease")
        if kind == MessageType.FACT:
            self._fact(record, Fact.from_dict(frame), now)
        elif kind == MessageType.EFFECT_RESULT:
            self._effect_result(record, frame, now)
        elif kind == MessageType.SESSION_CLOSE:
            self._remove_session(record, now)
            state.session = None
        else:
            raise ProtocolViolation(f"a host cannot send {kind}")

    def _owned(self, state: _Connection) -> SessionRecord:
        record = self._sessions.get(state.session) if state.session else None
        if record is None or record.owner != state.connection_id:
            raise ProtocolViolation("open a session first")
        return record

    def _session_open(self, state: _Connection, frame: dict[str, Any], now: int) -> None:
        if state.session is not None:
            raise ProtocolViolation("this connection already opened a session")
        key = SessionKey.from_dict(frame.get("session"))
        runtime = RuntimeIdentity.from_dict(frame.get("runtime"))
        capabilities = CapabilityMatrix.from_dict(frame.get("capabilities"))
        if capabilities.presence_only != state.presence_only:
            raise ProtocolViolation("the session's presence_only capability must match its host hello")
        raw_requests = frame.get("open_requests", [])
        if not isinstance(raw_requests, list) or len(raw_requests) > MAX_OPEN_REQUESTS:
            raise ProtocolViolation("open_requests must be a short list")
        if capabilities.presence_only and raw_requests:
            raise ProtocolViolation("an observed session cannot open requests")
        requests = [OpenRequest.from_dict(item) for item in raw_requests]
        record = self._sessions.get(key)
        if record is not None and record.lifecycle is Lifecycle.ACTIVE:
            self._send(state.connection_id, _open_result("rejected", "already_active"))
            raise _Refused("already_active", "the session is open on another connection")
        if record is None:
            limit = self.limits.max_observed_sessions if capabilities.presence_only else self.limits.max_sessions
            count = sum(
                other.capabilities.presence_only == capabilities.presence_only
                for other in self._sessions.values()
            )
            if count >= limit:
                self._send(state.connection_id, _open_result("rejected", "capacity"))
                raise _Refused("capacity", "the Bridge holds its maximum number of sessions")
            record = SessionRecord(
                key=key,
                owner=state.connection_id,
                runtime=runtime,
                capabilities=capabilities,
                opened_at=now,
            )
            self._sessions[key] = record
        else:
            # A replacement host reopens a disconnected session.
            if capabilities.presence_only:
                raise ProtocolViolation("an observed lease cannot replace a disconnected host session")
            record.owner = state.connection_id
            record.runtime, record.capabilities = runtime, capabilities
            record.lifecycle, record.disconnected_at = Lifecycle.ACTIVE, None
            record.host_seq, record.ready = 0, False
            record.tickets.clear()
            record.attention = False
            # The host names again the subagents that still run.
            for ref, agent in record.agents.items():
                if agent.running:
                    self._agent(record, {"agent_ref": ref, "status": AgentStatus.INTERRUPTED.value}, {}, now)
        state.session = key
        # A rebuilt request is announced again, with its detail, so an operator
        # who meets it after a Bridge restart sees what it asks.
        for request in requests:
            self._open_ticket(record, request, now, announce=True)
        self._recompute(record)
        self._send(state.connection_id, _open_result("opened", ""))

    def _fact(self, record: SessionRecord, fact: Fact, now: int) -> None:
        if fact.seq != record.host_seq + 1:
            raise ProtocolViolation("fact sequence has a gap")
        record.host_seq = fact.seq
        meta, content = fact.meta, fact.content
        at = min(fact.occurred_at or now, now)
        if fact.kind in _DESCRIPTIONS:
            before = record.described.get(fact.kind.value)
            # An empty status line only matters when it clears an earlier one.
            if content != (before["payload"] if before else {"text": ""}):
                record.described[fact.kind.value] = self._interaction(record, fact.kind.value, content, "", now)
            return
        if fact.kind is FactKind.AGENT:
            self._agent(record, meta, content, now)
            return
        agent_ref = meta.get("agent_ref")
        if agent_ref is not None and agent_ref not in record.agents:
            # Late activity of a subagent that was dropped, or never announced.
            return
        if fact.kind is FactKind.READY:
            record.ready = True
        elif fact.kind is FactKind.TURN_STARTED:
            record.ready = True
            record.turn_id = self._new_id("t")
            record.turn_correlation = meta.get("command_id") or record.turn_id
            for item in record.queue:
                # A running turn explains a refusal; only refusals while none runs count.
                item.attempts, item.retry_at = 0, 0
        elif fact.kind is FactKind.MESSAGE:
            payload = {"role": meta["role"], "phase": meta["phase"], "text": content.get("text", "")}
            if "images" in content:
                payload["images"] = content["images"]
            correlation = meta.get("command_id") or meta["message_ref"]
            self._interaction(record, "message", payload, correlation, at, agent_ref=agent_ref)
        elif fact.kind is FactKind.TOOL:
            payload = {
                "tool_call_id": meta["tool_ref"],
                "name": meta["label"],
                "phase": meta["phase"],
                "text": content.get("text", ""),
                "stream": meta.get("stream"),
                "exit_code": meta.get("exit_code"),
                "status": meta.get("status"),
            }
            if "images" in content:
                payload["images"] = content["images"]
            if meta.get("replace"):
                payload["replace"] = True
            self._interaction(record, "tool", payload, meta["tool_ref"], at, agent_ref=agent_ref)
        elif fact.kind is FactKind.REQUEST_OPENED:
            self._open_ticket(record, OpenRequest.from_dict({**meta, **content}), now, announce=True)
        elif fact.kind is FactKind.REQUEST_RESOLVED:
            ticket = record.ticket_for(meta["provider_ref"])
            if ticket is not None:
                if ticket.reserved:
                    ticket.resolved_by = meta["by"]
                else:
                    del record.tickets[ticket.approval_id]
                    record.decided[ticket.approval_id] = ticket.expires_at
                    self._resolved(record, ticket, meta["by"], now, answers=content.get("answers"))
        elif fact.kind is FactKind.TURN_TERMINAL:
            self._turn_terminal(record, meta, content, now)
        elif fact.kind is FactKind.STATUS:
            if record.attention != meta["attention"]:
                record.attention = meta["attention"]
                payload = {"reason": "approval", "active": record.attention}
                self._interaction(record, "attention", payload, "", now)
        elif fact.kind is FactKind.CATALOG:
            record.catalog = content["catalog"]
            record.catalog_rev += 1
        elif fact.kind is FactKind.CAPABILITIES:
            # A driver may learn what its vendor allows only after the handshake.
            capabilities = CapabilityMatrix.from_dict(meta["capabilities"])
            if capabilities.presence_only:
                raise ProtocolViolation("presence_only can only be set when opening a session")
            record.capabilities = capabilities
        elif fact.kind is FactKind.SESSION_ENDED:
            self._remove_session(record, now)
            return
        if agent_ref is None:
            self._recompute(record)

    def _agent(self, record: SessionRecord, meta: dict[str, Any], content: dict[str, Any], now: int) -> None:
        """Keep a subagent's latest state; it never changes the session's own."""
        ref, status = meta["agent_ref"], meta["status"]
        known = record.agents.get(ref)
        if known is None:
            if status != AgentStatus.RUNNING:
                return
            if len(record.agents) >= self.limits.max_agents:
                dropped = next((key for key, agent in record.agents.items() if not agent.running), next(iter(record.agents)))
                del record.agents[dropped]
                self._interaction(record, "agent_removed", {"agent_ref": dropped}, "", now)
        before = known.event["payload"] if known else {}
        payload = {
            "agent_ref": ref,
            "parent_ref": meta.get("parent_ref") or before.get("parent_ref"),
            "status": status,
            **{name: content.get(name) or before.get(name, "") for name in ("name", "role", "task")},
            "started_at": before.get("started_at", now),
            "ended_at": None if status == AgentStatus.RUNNING else before.get("ended_at") or now,
        }
        if payload == before:
            return
        event = self._interaction(record, "agent", payload, "", now)
        if known is None:
            record.agents[ref] = AgentRecord(event)
        else:
            known.event = event

    def _open_ticket(
        self, record: SessionRecord, request: OpenRequest, now: int, *, announce: bool
    ) -> None:
        if (request.kind is RequestKind.INPUT and not request.blocking
                and record.dismissed.get(request.provider_ref) == request.expires_at):
            return
        if record.ticket_for(request.provider_ref) is not None:
            return
        if len(record.tickets) >= self.limits.max_tickets or request.expires_at <= now:
            return
        ticket = Ticket(
            approval_id=self._new_id("a"),
            provider_ref=request.provider_ref,
            kind=request.kind,
            summary=request.summary,
            expires_at=request.expires_at,
            answerable=request.answerable,
            blocking=request.blocking,
            question_ids=tuple(question["id"] for question in request.questions),
        )
        record.tickets[ticket.approval_id] = ticket
        if not announce:
            return
        # The ticket stays content-free; the detail reaches only the operator.
        if request.kind is RequestKind.APPROVAL:
            payload = {
                "request_id": ticket.approval_id,
                "summary": ticket.summary,
                "expires_at": ticket.expires_at,
                "detail": request.detail,
            }
            self._interaction(record, "approval_request", payload, ticket.approval_id, now)
        else:
            payload = {
                "request_id": ticket.approval_id,
                "prompt": ticket.summary,
                "detail": request.detail,
                "questions": [dict(question) for question in request.questions],
                "expires_at": ticket.expires_at,
                "answerable": ticket.answerable,
                "blocking": ticket.blocking,
            }
            self._interaction(record, "user_input_required", payload, ticket.approval_id, now)

    def _turn_terminal(
        self, record: SessionRecord, meta: dict[str, Any], content: dict[str, Any], now: int
    ) -> None:
        status = TurnStatus(meta["status"])
        failure = meta.get("failure")
        record.last_outcome = {
            "status": status.value,
            "failure": failure,
            "reusable": meta.get("reusable", True),
            "turn_id": record.turn_id,
        }
        correlation = record.turn_correlation or ""
        record.turn_id = record.turn_correlation = None
        record.attention = False
        # A request the vendor does not wait on, such as an async question, outlives the turn.
        for approval_id in [
            approval_id for approval_id, ticket in record.tickets.items() if not ticket.reserved and ticket.blocking
        ]:
            self._resolved(record, record.tickets.pop(approval_id), "cancelled", now)
        message = content.get("message", "")
        if status is TurnStatus.COMPLETED:
            payload = {"message": message, "error_code": ""}
            self._interaction(record, "task_completed", payload, correlation, now)
        else:
            code = "interrupted" if status is TurnStatus.INTERRUPTED else failure or "agent_failed"
            payload = {"message": message, "error_code": code}
            self._interaction(record, "task_failed", payload, correlation, now)

    def _effect_result(self, record: SessionRecord, frame: dict[str, Any], now: int) -> None:
        effect_id = identity_field(frame.get("effect_id"), "effect_id")
        outcome = enum_field(EffectOutcome, frame.get("outcome"), "outcome")
        flight = self._in_flight.get(effect_id)
        if flight is None or flight.session != record.key:
            return
        if outcome is EffectOutcome.ACCEPTED:
            self._settle(flight, ResultCode.DISPATCHED, delivered=True, now=now)
        elif outcome is EffectOutcome.UNDELIVERED:
            self._settle(flight, ResultCode.UNDELIVERED, delivered=False, now=now)
        else:
            self._settle(flight, ResultCode.UNSUPPORTED, delivered=False, now=now)

    # Clients -----------------------------------------------------------

    def _client_frame(self, state: _Connection, frame: dict[str, Any], now: int) -> None:
        kind = frame.get("type")
        if kind == MessageType.SUBSCRIBE:
            self._subscribe(state, frame)
        elif kind == MessageType.COMMAND:
            self._command(state, frame.get("command"), now)
        elif kind == MessageType.QUERY:
            self._query(state, frame)
        else:
            raise ProtocolViolation(f"a client cannot send {kind}")

    def _subscribe(self, state: _Connection, frame: dict[str, Any]) -> None:
        stream = enum_field(Stream, frame.get("stream"), "stream")
        if stream in state.streams:
            raise ProtocolViolation("already subscribed to this stream")
        if stream is Stream.INTERACTION:
            self._subscribe_interaction(state, frame)
        else:
            self._subscribe_console(state, frame)
        state.streams.add(stream)
        if frame.get("confirm") is True:
            self._send(state.connection_id, {"type": MessageType.SUBSCRIBED.value, "stream": stream.value})

    def _subscribe_console(self, state: _Connection, frame: dict[str, Any]) -> None:
        after = frame.get("after")
        if isinstance(after, dict) and after.get("instance_id") == self.instance_id:
            seq = after.get("seq")
            oldest = self._deltas[0][0] if self._deltas else self._console_seq + 1
            if isinstance(seq, int) and not isinstance(seq, bool) and oldest - 1 <= seq <= self._console_seq:
                for delta_seq, changes in self._deltas:
                    if delta_seq > seq:
                        self._send(state.connection_id, self._delta_frame(delta_seq, changes))
                return
        self._send(
            state.connection_id,
            {
                "type": MessageType.SNAPSHOT.value,
                "stream": Stream.CONSOLE.value,
                "instance_id": self.instance_id,
                "seq": self._console_seq,
                "state": {
                    "focus": None if self._focus is None else self._focus.to_dict(),
                    "sessions": [record.view() for record in self._sessions.values()],
                },
            },
        )

    def _subscribe_interaction(self, state: _Connection, frame: dict[str, Any]) -> None:
        if state.tier is not Tier.OPERATOR:
            raise _Refused("not_permitted", "only the operator tier reads interaction content")
        raw = frame.get("sessions")
        if raw is not None:
            if not isinstance(raw, list) or len(raw) > self.limits.max_sessions:
                raise ProtocolViolation("sessions must be a short list")
            state.interaction_filter = frozenset(SessionKey.from_dict(item) for item in raw)
        events: dict[str, dict[str, Any]] = {}
        for record in self._sessions.values():
            if _wanted(state, record.key):
                for event in record.described.values():
                    events[event["event_id"]] = event
                for agent in record.agents.values():
                    for event in (agent.event, *agent.window):
                        events[event["event_id"]] = event
                # A waiting prompt's event is replayed even after the window lets it go.
                for event in (*record.window, *(item.event for item in record.queue)):
                    events[event["event_id"]] = event
        window = sorted(events.values(), key=lambda event: event["sequence"])
        self._send(
            state.connection_id,
            {
                "type": MessageType.SNAPSHOT.value,
                "stream": Stream.INTERACTION.value,
                "instance_id": self.instance_id,
                "seq": self._interaction_seq,
                "events": len(window),
            },
        )
        for event in window:
            self._send(
                state.connection_id,
                {
                    "type": MessageType.INTERACTION.value,
                    "seq": event["sequence"],
                    "replay": True,
                    "event": event,
                },
            )

    def _command(self, state: _Connection, raw: Any, now: int) -> None:
        try:
            command = Command.from_dict(raw)
        except ProtocolViolation:
            command_id = raw.get("command_id") if isinstance(raw, dict) else None
            self._result(state.connection_id, command_id if isinstance(command_id, str) else "", ResultCode.INVALID_COMMAND)
            return
        connection = state.connection_id
        if command.issued_by != state.client_id:
            self._result(connection, command.command_id, ResultCode.ISSUER_MISMATCH)
            return
        if now >= command.expires_at:
            self._result(connection, command.command_id, ResultCode.EXPIRED)
            return
        if state.tier is None or command.kind not in _TIER_COMMANDS[state.tier]:
            self._result(connection, command.command_id, ResultCode.NOT_PERMITTED)
            return
        if "attachment" in command.payload:
            if state.tier is not Tier.OPERATOR:
                self._result(connection, command.command_id, ResultCode.NOT_PERMITTED)
                return
            if not command.payload["attachment"].startswith(attachment_scope(command.issued_by, command.target, command.command_id)):
                self._result(connection, command.command_id, ResultCode.INVALID_COMMAND)
                return
        scope = (command.issued_by, command.idempotency_key)
        fingerprint = command.fingerprint()
        receipt = self._receipts.get(scope)
        if receipt is not None:
            if receipt.fingerprint != fingerprint:
                self._result(connection, command.command_id, ResultCode.IDEMPOTENCY_CONFLICT)
            elif receipt.result is not None:
                self._send(connection, {**receipt.result, "duplicate": True})
            else:
                receipt.waiters.append(connection)
            return
        record = self._sessions.get(command.target)
        if record is None:
            self._result(connection, command.command_id, ResultCode.TARGET_NOT_FOUND)
            return
        if record.capabilities.presence_only:
            self._result(connection, command.command_id, ResultCode.UNSUPPORTED)
            return
        if record.lifecycle is not Lifecycle.ACTIVE or record.owner is None:
            self._result(connection, command.command_id, ResultCode.TARGET_INACTIVE)
            return
        if len(self._receipts) >= self.limits.max_receipts:
            self._result(connection, command.command_id, ResultCode.IDEMPOTENCY_CAPACITY)
            return
        retained_until = max(command.expires_at, now + self.limits.receipt_retention_ms)
        if command.kind is CommandKind.FOCUS:
            self._set_focus(record.key)
            result = _result_frame(command.command_id, ResultCode.FOCUSED)
            self._receipts[scope] = _Receipt(fingerprint, retained_until, result=result)
            self._send(connection, {**result, "duplicate": False})
            return
        if command.kind is CommandKind.DISMISS_INPUT:
            self._answer_now(connection, scope, command, self._dismiss_input(record, command.payload["approval_id"], now),
                             fingerprint, retained_until, keep=ResultCode.DISMISSED)
            return
        if command.kind is CommandKind.WITHDRAW_PROMPT:
            self._answer_now(connection, scope, command, self._withdraw(record, command.payload["prompt_id"], now),
                             fingerprint, retained_until, keep=ResultCode.WITHDRAWN)
            return
        if command.kind is CommandKind.SUBMIT_PROMPT and not command.payload.get("steer") and (
            record.queue or not self._turn_free(record)
        ):
            # A prompt that would interrupt nothing waits for the turn to end (ADR 0059).
            self._answer_now(connection, scope, command, self._enqueue(record, command, now),
                             fingerprint, retained_until, keep=ResultCode.QUEUED)
            return
        queued = None
        if command.kind is CommandKind.STEER_PROMPT:
            queued = self._queued(record, command.payload["prompt_id"])
            plan = self._plan_steer(record, queued)
        else:
            plan = self._plan_effect(record, command, now)
        if isinstance(plan, ResultCode):
            self._result(connection, command.command_id, plan)
            return
        kind, payload, approval_id = plan
        self._receipts[scope] = _Receipt(fingerprint, retained_until, waiters=[connection])
        self._dispatch(record, command, kind, payload, approval_id, scope, now, queued=queued)

    def _dismiss_input(self, record: SessionRecord, approval_id: str, now: int) -> ResultCode:
        """Retire an operator reminder locally without answering the vendor."""
        ticket = record.tickets.get(approval_id)
        if ticket is None or ticket.expires_at <= now:
            return ResultCode.APPROVAL_NOT_FOUND
        if ticket.kind is not RequestKind.INPUT or ticket.blocking:
            return ResultCode.UNSUPPORTED
        if ticket.reserved:
            return ResultCode.APPROVAL_ALREADY_DECIDED
        del record.tickets[approval_id]
        record.dismissed[ticket.provider_ref] = ticket.expires_at
        while len(record.dismissed) > MAX_OPEN_REQUESTS:
            del record.dismissed[next(iter(record.dismissed))]
        self._resolved(record, ticket, "dismissed", now)
        self._recompute(record)
        return ResultCode.DISMISSED

    def _answer_now(
        self,
        connection: str,
        scope: tuple[str, str],
        command: Command,
        code: ResultCode,
        fingerprint: str,
        retained_until: int,
        *,
        keep: ResultCode,
    ) -> None:
        """Answer a command the Bridge settles itself; only its success is retained."""
        result = _result_frame(command.command_id, code)
        if code is keep:
            self._receipts[scope] = _Receipt(fingerprint, retained_until, result=result)
        self._send(connection, {**result, "duplicate": False})

    def _dispatch(
        self,
        record: SessionRecord,
        command: Command,
        kind: EffectKind,
        payload: dict[str, Any],
        approval_id: str | None,
        scope: tuple[str, str] | None,
        now: int,
        *,
        queued: QueuedPrompt | None = None,
    ) -> None:
        effect_id = self._new_id("e")
        self._in_flight[effect_id] = _InFlight(
            effect_id, command, record.key, now + self.limits.effect_deadline_ms, approval_id, scope, queued
        )
        if approval_id is not None:
            record.tickets[approval_id].reserved = True
        prompt_id = command.command_id
        if queued is not None:
            # A queued prompt keeps the id it was submitted with, whichever command sends it.
            queued.effect_id = effect_id
            prompt_id = queued.command.command_id
        self._send(
            record.owner,
            {
                "type": MessageType.EFFECT.value,
                "effect_id": effect_id,
                "kind": kind.value,
                "payload": {"command_id": prompt_id, **payload},
            },
        )

    def _plan_effect(
        self, record: SessionRecord, command: Command, now: int
    ) -> tuple[EffectKind, dict[str, Any], str | None] | ResultCode:
        capabilities = record.capabilities
        if command.kind is CommandKind.SUBMIT_PROMPT:
            if "attachment" in command.payload and not capabilities.prompt_attachment:
                return ResultCode.UNSUPPORTED
            # The payload names steer only when the prompt joins a running turn.
            if command.payload.get("steer") and not capabilities.steer:
                return ResultCode.UNSUPPORTED
            return EffectKind.SUBMIT, dict(command.payload), None
        if command.kind is CommandKind.INTERRUPT:
            if not capabilities.interrupt:
                return ResultCode.UNSUPPORTED
            return EffectKind.INTERRUPT, {}, None
        if command.kind is CommandKind.CONFIGURE_SESSION:
            if not set(command.payload) <= capabilities.configure:
                return ResultCode.UNSUPPORTED
            if "access" in command.payload and (record.queue or record.tickets or not self._turn_free(record)):
                return ResultCode.UNDELIVERED
            return EffectKind.CONFIGURE, dict(command.payload), None
        approval_id = command.payload["approval_id"]
        if approval_id in record.decided:
            return ResultCode.APPROVAL_ALREADY_DECIDED
        wanted = RequestKind.INPUT if command.kind is CommandKind.ANSWER else RequestKind.APPROVAL
        ticket = record.tickets.get(approval_id)
        if ticket is None or ticket.kind is not wanted or ticket.expires_at <= now:
            return ResultCode.APPROVAL_NOT_FOUND
        if ticket.reserved:
            return ResultCode.APPROVAL_ALREADY_DECIDED
        if command.kind is CommandKind.ANSWER:
            if not ticket.answerable or capabilities.user_input is not InputSupport.ANSWERABLE:
                return ResultCode.UNSUPPORTED
            answers = command.payload["answers"]
            if not set(answers) <= set(ticket.question_ids):
                return ResultCode.INVALID_COMMAND
            return EffectKind.ANSWER, {"provider_ref": ticket.provider_ref, "answers": answers}, ticket.approval_id
        if not ticket.answerable or capabilities.approvals is not ApprovalSupport.ANSWERABLE:
            return ResultCode.UNSUPPORTED
        decision = "approve" if command.kind is CommandKind.APPROVE else "reject"
        return (
            EffectKind.RESPOND,
            {"provider_ref": ticket.provider_ref, "decision": decision},
            ticket.approval_id,
        )

    def _plan_steer(
        self, record: SessionRecord, queued: QueuedPrompt | None
    ) -> tuple[EffectKind, dict[str, Any], None] | ResultCode:
        if queued is None or queued.effect_id is not None:
            return ResultCode.PROMPT_NOT_QUEUED
        if not record.capabilities.steer:
            return ResultCode.UNSUPPORTED
        return EffectKind.SUBMIT, {**_waiting(queued.command), "steer": True}, None

    # Queued prompts ----------------------------------------------------

    def _turn_free(self, record: SessionRecord) -> bool:
        """Whether a prompt would start a turn now rather than wait for one to end."""
        if record.lifecycle is not Lifecycle.ACTIVE or record.owner is None or not record.ready:
            return False
        if record.turn_id is not None or record.attention:
            return False
        if any(ticket.kind is RequestKind.APPROVAL or ticket.blocking for ticket in record.tickets.values()):
            return False
        return not any(
            flight.session == record.key and flight.command.kind in _PROMPTS for flight in self._in_flight.values()
        )

    def _queued(self, record: SessionRecord, prompt_id: str) -> QueuedPrompt | None:
        return next((item for item in record.queue if item.command.command_id == prompt_id), None)

    def _enqueue(self, record: SessionRecord, command: Command, now: int, *, refused: bool = False) -> ResultCode:
        if len(record.queue) >= self.limits.max_queued:
            return ResultCode.QUEUE_FULL
        if "attachment" in command.payload and not record.capabilities.prompt_attachment:
            return ResultCode.UNSUPPORTED
        payload: dict[str, Any] = {"text": command.payload["text"]}
        if "attachment" in command.payload:
            payload["attachment"] = True
        # The text is content; only the operator's interaction stream carries it.
        event = self._interaction(record, "prompt_queued", payload, command.command_id, now)
        item = QueuedPrompt(command, event)
        if refused:
            if self._turn_free(record):
                # The Bridge saw nothing that would make the vendor wait, so it backs off.
                item.attempts, item.retry_at = 1, now + self.limits.queue_retry_ms
            # It was meant to go before whatever waits, so it keeps that place.
            record.queue.insert(0, item)
        else:
            record.queue.append(item)
        self._dirty.add(record.key)
        return ResultCode.QUEUED

    def _requeue(self, record: SessionRecord, flight: _InFlight, now: int) -> bool:
        """Queue a prompt the vendor could not take, so it waits like one sent during a turn."""
        if flight.command.kind is not CommandKind.SUBMIT_PROMPT:
            return False
        return self._enqueue(record, flight.command, now, refused=True) is ResultCode.QUEUED

    def _withdraw(self, record: SessionRecord, prompt_id: str, now: int) -> ResultCode:
        item = self._queued(record, prompt_id)
        if item is None or item.effect_id is not None:
            # It is on its way to the vendor, or has left the queue.
            return ResultCode.PROMPT_NOT_QUEUED
        self._unqueue(record, item, "withdrawn", now)
        return ResultCode.WITHDRAWN

    def _unqueue(self, record: SessionRecord, item: QueuedPrompt, outcome: str, now: int) -> None:
        record.queue.remove(item)
        self._interaction(record, "prompt_unqueued", {"outcome": outcome}, item.command.command_id, now)
        self._dirty.add(record.key)

    def _drain_all(self, now: int) -> None:
        for record in self._sessions.values():
            if record.queue:
                self._drain(record, now)

    def _drain(self, record: SessionRecord, now: int) -> None:
        """Send the oldest queued prompt once its session can start a turn."""
        head = record.queue[0]
        if head.effect_id is not None or head.retry_at > now or not self._turn_free(record):
            return
        self._dispatch(record, head.command, EffectKind.SUBMIT, _waiting(head.command), None, None, now, queued=head)

    def _settle_queued(self, record: SessionRecord, flight: _InFlight, code: ResultCode, now: int) -> None:
        item = flight.queued
        assert item is not None
        item.effect_id = None
        if item not in record.queue:
            return
        steered = flight.command.kind is CommandKind.STEER_PROMPT
        if code is ResultCode.DISPATCHED:
            self._unqueue(record, item, "steered" if steered else "delivered", now)
        elif code is ResultCode.UNDELIVERED:
            if steered:
                return  # It waits in the queue as before.
            # The vendor was busy after all; nothing reached it, so the Bridge tries again.
            item.attempts += 1
            if item.attempts >= self.limits.queue_attempts:
                self._unqueue(record, item, "undelivered", now)
            else:
                item.retry_at = now + min(self.limits.queue_retry_ms * 2 ** (item.attempts - 1), 30_000)
        elif code is ResultCode.UNSUPPORTED:
            if not steered:
                self._unqueue(record, item, "unsupported", now)
        else:
            # The prompt may have reached the vendor, so it is never sent again.
            self._unqueue(record, item, "unknown", now)

    def _settle(self, flight: _InFlight, code: ResultCode, *, delivered: bool, now: int) -> None:
        """Answer a dispatched command. An undelivered one leaves no trace."""
        self._in_flight.pop(flight.effect_id, None)
        record = self._sessions.get(flight.session)
        if flight.approval_id is not None and record is not None:
            ticket = record.tickets.get(flight.approval_id)
            if ticket is not None:
                if delivered or ticket.resolved_by:
                    del record.tickets[flight.approval_id]
                    record.decided[flight.approval_id] = ticket.expires_at
                    if delivered:
                        unknown = code is not ResultCode.DISPATCHED
                        if flight.command.kind is CommandKind.ANSWER:
                            answers = flight.command.payload["answers"]
                            self._resolved(record, ticket, "deskhelm", now, answers=answers, unknown=unknown)
                        else:
                            decision = "approve" if flight.command.kind is CommandKind.APPROVE else "reject"
                            self._resolved(record, ticket, "deskhelm", now, decision=decision, unknown=unknown)
                    else:
                        self._resolved(record, ticket, ticket.resolved_by, now)
                else:
                    ticket.reserved = False
                self._recompute(record)
        if flight.queued is not None and record is not None:
            self._settle_queued(record, flight, code, now)
        elif code is ResultCode.UNDELIVERED and record is not None and self._requeue(record, flight, now):
            code, delivered = ResultCode.QUEUED, True
        if flight.scope is None:
            # The Bridge sent a queued prompt on its own; no client waits for it.
            return
        result = _result_frame(flight.command.command_id, code)
        receipt = self._receipts.get(flight.scope)
        if receipt is None:
            return
        for index, connection in enumerate(receipt.waiters):
            self._send(connection, {**result, "duplicate": index > 0})
        receipt.waiters = []
        if delivered:
            receipt.result = result
        else:
            del self._receipts[flight.scope]

    def _query(self, state: _Connection, frame: dict[str, Any]) -> None:
        query_id = identity_field(frame.get("query_id"), "query_id")
        if frame.get("query") != "catalog":
            raise ProtocolViolation("the only query is catalog")
        key = SessionKey.from_dict(frame.get("session"))
        if state.tier is not Tier.OPERATOR:
            status, catalog = "not_permitted", {}
        else:
            record = self._sessions.get(key)
            catalog = None if record is None else record.catalog
            status = "unavailable" if catalog is None else "ok"
        self._send(
            state.connection_id,
            {
                "type": MessageType.QUERY_RESULT.value,
                "query_id": query_id,
                "status": status,
                "catalog": catalog or {},
            },
        )

    # Shared helpers ----------------------------------------------------

    def _recompute(self, record: SessionRecord) -> None:
        tickets = record.tickets.values()
        inputs = [ticket for ticket in tickets if ticket.kind is RequestKind.INPUT]
        if record.capabilities.presence_only:
            activity = Activity.OBSERVED
        elif any(ticket.kind is RequestKind.APPROVAL for ticket in tickets) or record.attention:
            activity = Activity.WAITING_APPROVAL
        elif any(ticket.blocking for ticket in inputs):
            activity = Activity.WAITING_INPUT
        elif record.turn_id is not None:
            # An agent that asked without waiting is still working.
            activity = Activity.WORKING
        elif inputs:
            activity = Activity.WAITING_INPUT
        elif record.ready:
            activity = Activity.IDLE
        else:
            activity = Activity.STARTING
        record.activity = activity
        self._dirty.add(record.key)

    def _interaction(
        self,
        record: SessionRecord,
        kind: str,
        payload: dict[str, Any],
        correlation: str,
        now: int,
        *,
        agent_ref: str | None = None,
    ) -> dict[str, Any]:
        self._interaction_seq += 1
        event = {
            "event_id": f"{self.instance_id}-{self._interaction_seq}",
            "kind": kind,
            **record.key.to_dict(),
            "sequence": self._interaction_seq,
            "occurred_at": now,
            "correlation_id": correlation,
            "payload": payload,
        }
        if agent_ref is not None:
            event["agent_ref"] = agent_ref
        held: SessionRecord | AgentRecord = record if agent_ref is None else record.agents[agent_ref]
        events, size = (
            (self.limits.window_events, self.limits.window_bytes) if agent_ref is None
            else (self.limits.agent_window_events, self.limits.agent_window_bytes)
        )
        if kind == "message" and payload.get("phase") == "complete" and payload.get("text"):
            # A complete message carries its whole text, so its deltas leave the
            # window instead of crowding out earlier activity.
            self._drop_deltas(held, correlation, payload.get("role"))
        if kind not in _UNWINDOWED:
            held.window.append(event)
            held.window_bytes += len(json.dumps(event, ensure_ascii=False))
        while held.window and (len(held.window) > events or held.window_bytes > size):
            dropped = held.window.popleft()
            held.window_bytes -= len(json.dumps(dropped, ensure_ascii=False))
        frame = {"type": MessageType.INTERACTION.value, "seq": self._interaction_seq, "event": event}
        for state in self._connections.values():
            if Stream.INTERACTION in state.streams and _wanted(state, record.key):
                self._send(state.connection_id, frame)
        return event

    def _resolved(
        self,
        record: SessionRecord,
        ticket: Ticket,
        by: str,
        now: int,
        *,
        decision: str = "",
        answers: dict[str, list[str]] | None = None,
        unknown: bool = False,
    ) -> None:
        """Tell every surface how a request ended, so they all say the same."""
        payload: dict[str, Any] = {"request_id": ticket.approval_id, "by": by}
        if decision:
            payload["decision"] = decision
        if answers:
            # The answers are content; only the operator's interaction stream carries them.
            payload["answers"] = answers
        if unknown:
            payload["unknown"] = True
        kind = "approval_resolved" if ticket.kind is RequestKind.APPROVAL else "input_resolved"
        self._interaction(record, kind, payload, ticket.approval_id, now)

    def _drop_deltas(self, record: SessionRecord | AgentRecord, correlation: str, role: object) -> None:
        kept: deque[dict[str, Any]] = deque()
        for event in record.window:
            payload = event["payload"]
            if (
                event["kind"] == "message"
                and event["correlation_id"] == correlation
                and payload.get("phase") == "delta"
                and payload.get("role") == role
            ):
                record.window_bytes -= len(json.dumps(event, ensure_ascii=False))
            else:
                kept.append(event)
        record.window = kept

    def _set_focus(self, key: SessionKey | None) -> None:
        if self._focus != key:
            self._focus = key
            self._focus_dirty = True

    def _remove_session(self, record: SessionRecord, now: int) -> None:
        for flight in [flight for flight in self._in_flight.values() if flight.session == record.key]:
            self._settle(flight, ResultCode.DISPATCH_FAILED, delivered=True, now=now)
        self._sessions.pop(record.key, None)
        self._dirty.discard(record.key)
        self._removed.append(record.key)
        if self._focus == record.key:
            self._set_focus(None)
        for state in self._connections.values():
            if state.session == record.key:
                state.session = None

    def _forget(self, state: _Connection, now: int) -> None:
        for receipt in self._receipts.values():
            receipt.waiters = [waiter for waiter in receipt.waiters if waiter != state.connection_id]
        if state.role is not Role.HOST or state.session is None:
            return
        record = self._sessions.get(state.session)
        if record is None or record.owner != state.connection_id:
            return
        if record.capabilities.presence_only:
            self._remove_session(record, now)
            return
        for flight in [flight for flight in self._in_flight.values() if flight.session == record.key]:
            # The effect may already have reached the vendor.
            self._settle(flight, ResultCode.DISPATCH_FAILED, delivered=True, now=now)
        for item in list(record.queue):
            # Nothing of a waiting prompt reached the vendor, and its host has gone.
            self._unqueue(record, item, "undelivered", now)
        record.owner = None
        record.lifecycle = Lifecycle.DISCONNECTED
        record.disconnected_at = now
        record.tickets.clear()
        record.attention = False
        record.turn_id = record.turn_correlation = None
        if self._focus == record.key:
            self._set_focus(None)
        self._recompute(record)

    def _refuse(self, state: _Connection, code: str, message: str, now: int) -> None:
        self._send(state.connection_id, {"type": MessageType.ERROR.value, "code": code, "message": message})
        self._out.append(Close(state.connection_id, code))
        self._connections.pop(state.connection_id, None)
        self._forget(state, now)

    def _result(self, connection: str, command_id: str, code: ResultCode) -> None:
        self._send(connection, {**_result_frame(command_id, code), "duplicate": False})

    def _send(self, connection: str | None, frame: dict[str, Any]) -> None:
        if connection is not None:
            self._out.append(Send(connection, frame))

    def _new_id(self, prefix: str) -> str:
        self._counter += 1
        return f"{prefix}-{self.instance_id}-{self._counter}"

    def _delta_frame(self, seq: int, changes: list[dict[str, Any]]) -> dict[str, Any]:
        return {
            "type": MessageType.DELTA.value,
            "stream": Stream.CONSOLE.value,
            "instance_id": self.instance_id,
            "seq": seq,
            "changes": changes,
        }

    def _finish(self, now: int) -> list[Output]:
        # Whatever this input changed may let a queued prompt go.
        self._drain_all(now)
        changes: list[dict[str, Any]] = [
            {"op": "session_removed", **key.to_dict()} for key in self._removed
        ]
        for key in sorted(self._dirty, key=lambda item: (item.agent_id, item.session_id, item.project_id)):
            record = self._sessions.get(key)
            if record is not None:
                view = record.view()
                if view != record.sent_view:
                    record.sent_view = view
                    changes.append({"op": "session", "session": view})
        if self._focus_dirty:
            changes.append({"op": "focus", "focus": None if self._focus is None else self._focus.to_dict()})
        if changes:
            self._console_seq += 1
            self._deltas.append((self._console_seq, changes))
            frame = self._delta_frame(self._console_seq, changes)
            for state in self._connections.values():
                if Stream.CONSOLE in state.streams:
                    self._send(state.connection_id, frame)
        out = self._out
        self._out = []
        self._dirty = set()
        self._removed = []
        self._focus_dirty = False
        return out


def _wanted(state: _Connection, key: SessionKey) -> bool:
    return state.interaction_filter is None or key in state.interaction_filter


def _waiting(command: Command) -> dict[str, Any]:
    """A queued prompt's payload; it starts a turn unless an operator steers it."""
    return {name: value for name, value in command.payload.items() if name != "steer"}


def _open_result(status: str, code: str) -> dict[str, Any]:
    return {"type": MessageType.SESSION_OPEN_RESULT.value, "status": status, "code": code}


def _result_frame(command_id: str, code: ResultCode) -> dict[str, Any]:
    return {
        "type": MessageType.COMMAND_RESULT.value,
        "command_id": command_id,
        "status": "accepted" if code in ACCEPTED_CODES else "rejected",
        "code": code.value,
    }


__all__ = [
    "Activity",
    "Close",
    "Core",
    "CoreLimits",
    "Lifecycle",
    "Output",
    "Send",
]
