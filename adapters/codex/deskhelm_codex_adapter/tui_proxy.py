from __future__ import annotations

import base64
from copy import deepcopy
from collections.abc import Callable
from concurrent.futures import Future
from dataclasses import dataclass, field, replace
import hashlib
import json
from pathlib import Path
from queue import Empty, Full, Queue
import select
import socket
import struct
from threading import Event, RLock, Thread
import time
from typing import Any, Protocol
import uuid

from deskhelm_protocol import EffectOutcome, ResolvedBy

from .controls import ControlUndelivered

from .app_server_transport import (
    AppServerTransport,
    AppServerTransportError,
    DEFAULT_MAX_MESSAGE_BYTES,
    MAX_HTTP_HEADER_BYTES,
    UnixWebSocketTransport,
    WEBSOCKET_GUID,
    mask_payload,
)
from .tui_channel import NativeTuiCallbacks, NativeTuiChannel, NativeTuiWorkspace, NativeWorkspaceRead
from .tui_permissions import ACCESS_SANDBOX, CodexLaunchPermissions


_COMMAND_APPROVAL_METHOD = "item/commandExecution/requestApproval"
_FILE_APPROVAL_METHOD = "item/fileChange/requestApproval"
_PERMISSIONS_APPROVAL_METHOD = "item/permissions/requestApproval"
_USER_INPUT_METHOD = "item/tool/requestUserInput"
_SERVER_REQUEST_RESOLVED = "serverRequest/resolved"
_APPROVAL_METHODS = {
    _COMMAND_APPROVAL_METHOD,
    _FILE_APPROVAL_METHOD,
    _PERMISSIONS_APPROVAL_METHOD,
}
_ACCEPT_POLL_SECONDS = 0.1
_CONNECTION_POLL_SECONDS = 0.02
_QUEUE_POLL_SECONDS = 0.1
_RESOLVED_SUPPRESSION_MILLISECONDS = 30_000
_MAX_TUI_CONNECTIONS = 2
_THREAD_SELECTION_METHODS = {"thread/start", "thread/resume", "thread/fork"}
_RESUME_OR_TURN_METHODS = {"thread/resume", "thread/fork", "turn/start", "turn/steer", "turn/interrupt"}
_NATIVE_BACKGROUND_REQUEST_PREFIXES = ("picker-", "temporary-structured-", "tui-dynamic-")
_NATIVE_WORKSPACE_ERROR = (
    "DeskHelm could not verify this thread belongs to the current project. "
    "Run native codex resume from the thread's saved directory."
)
_NATIVE_PERMISSIONS_ERROR = (
    "The Codex thread's workspace or permissions do not match this --yolo launch. "
    "Open the thread in native Codex to use its saved permissions."
)
_PROVIDER_RESUME_ERROR_FIELDS = {
    "modelProviderMismatch": ("currentModelProvider",),
    "modelProviderNotConfigured": (),
    "modelProviderPolicyConflict": ("requiredModelProvider",),
}


@dataclass(frozen=True, slots=True)
class ProxiedApprovalRequest:
    token: str
    rpc_id: str | int
    method: str
    params: dict[str, Any]
    expires_at: int | None = None


class TuiApprovalProxy(Protocol):
    def start(
        self,
        on_approval_request: Callable[[ProxiedApprovalRequest], None],
        on_approval_resolved: Callable[[str, ResolvedBy], None],
        on_thread_resumed: Callable[[str | None], None],
    ) -> None: ...

    def resolve_approval(
        self, token: str, decision: str, *, receipt: Future[EffectOutcome] | None = None
    ) -> None: ...

    def resolve_input(
        self, token: str, answers: dict[str, tuple[str, ...]], *, receipt: Future[EffectOutcome] | None = None
    ) -> None: ...

    def close(self) -> None: ...


@dataclass(frozen=True, slots=True)
class _PendingApproval:
    token: str
    rpc_id: str | int
    rpc_key: tuple[str, str]
    expires_at: int
    method: str
    question_ids: tuple[str, ...] = ()
    requested_permissions: dict[str, Any] | None = None
    native_epoch: int | None = None


@dataclass(frozen=True, slots=True)
class _SuppressedApproval:
    token: str
    expires_at: int
    server_resolved: bool = False
    tui_response_seen: bool = False
    notified: bool = False
    response_sent: bool = False
    receipt: Future[EffectOutcome] | None = None


@dataclass(frozen=True, slots=True)
class _ThreadSelection:
    expected_id: str
    starts_thread: bool
    native_epoch: int | None = None


@dataclass(frozen=True, slots=True)
class _UpstreamMessage:
    value: dict[str, Any]
    track_approvals: bool
    resume_requests: dict[tuple[str, str], _ThreadSelection]
    workspace: NativeTuiWorkspace | None


@dataclass(frozen=True, slots=True)
class _QueuedResponse:
    pending: _PendingApproval
    result: dict[str, Any]
    receipt: Future[EffectOutcome] | None


@dataclass(slots=True)
class CodexTuiProxy:
    frontend_socket_path: Path
    upstream_socket_path: Path
    approval_timeout_ms: int = 300_000
    connect_timeout_seconds: float = 2.0
    max_message_bytes: int = DEFAULT_MAX_MESSAGE_BYTES
    max_pending_approvals: int = 16
    max_queued_events: int = 64
    transport_factory: Callable[[], AppServerTransport] | None = None
    launch_permissions: CodexLaunchPermissions | None = None
    launch_thread_name: str | None = None
    native_callbacks: NativeTuiCallbacks | None = None
    native_workspace: Path | None = None
    fallback_startup_resume: Callable[[uuid.UUID], None] | None = None
    _lock: RLock = field(default_factory=RLock, init=False, repr=False)
    _stop: Event = field(default_factory=Event, init=False, repr=False)
    _listener: socket.socket | None = field(default=None, init=False, repr=False)
    _worker: Thread | None = field(default=None, init=False, repr=False)
    _frontend: _ServerWebSocketConnection | None = field(
        default=None,
        init=False,
        repr=False,
    )
    _upstream: AppServerTransport | None = field(
        default=None,
        init=False,
        repr=False,
    )
    _connection_stop: Event | None = field(
        default=None,
        init=False,
        repr=False,
    )
    _events: Queue[object] | None = field(default=None, init=False, repr=False)
    _decisions: Queue[object] | None = field(
        default=None,
        init=False,
        repr=False,
    )
    _connection_generation: int = field(default=0, init=False)
    _primary_connection_generation: int = field(default=0, init=False)
    _primary_released: Event = field(default_factory=Event, init=False, repr=False)
    _active_connection_count: int = field(default=0, init=False)
    _next_token: int = field(default=1, init=False)
    _launch_selection_seen: bool = field(default=False, init=False)
    _name_request_id: str = field(default="", init=False)
    _native_channel: NativeTuiChannel | None = field(default=None, init=False, repr=False)
    _native_handoff: bool = field(default=False, init=False, repr=False)
    _pending_by_token: dict[str, _PendingApproval] = field(
        default_factory=dict,
        init=False,
        repr=False,
    )
    _pending_by_rpc: dict[tuple[str, str], str] = field(
        default_factory=dict,
        init=False,
        repr=False,
    )
    _suppressed_by_rpc: dict[tuple[str, str], _SuppressedApproval] = field(
        default_factory=dict,
        init=False,
        repr=False,
    )
    _on_approval_request: Callable[[ProxiedApprovalRequest], None] | None = field(
        default=None,
        init=False,
        repr=False,
    )
    _on_approval_resolved: Callable[[str, ResolvedBy], None] | None = field(
        default=None,
        init=False,
        repr=False,
    )
    _on_thread_resumed: Callable[[str | None], None] | None = field(
        default=None,
        init=False,
        repr=False,
    )

    def __post_init__(self) -> None:
        for path, name in (
            (self.frontend_socket_path, "frontend socket path"),
            (self.upstream_socket_path, "upstream socket path"),
        ):
            if not isinstance(path, Path) or not path.is_absolute():
                raise ValueError(f"{name} must be absolute")
        if self.frontend_socket_path == self.upstream_socket_path:
            raise ValueError("frontend and upstream sockets must differ")
        if self.native_callbacks is not None and self.launch_thread_name is not None:
            raise ValueError("native Codex uses its original thread names")
        if self.native_workspace is not None and (
            self.native_callbacks is None or not isinstance(self.native_workspace, Path) or not self.native_workspace.is_absolute()
        ):
            raise ValueError("native workspace checks require an absolute native Codex directory")
        if self.approval_timeout_ms < 1:
            raise ValueError("approval timeout must be at least 1 ms")
        if self.connect_timeout_seconds <= 0:
            raise ValueError("connect timeout must be greater than zero")
        for value, name in (
            (self.max_message_bytes, "max_message_bytes"),
            (self.max_pending_approvals, "max_pending_approvals"),
            (self.max_queued_events, "max_queued_events"),
        ):
            if not isinstance(value, int) or isinstance(value, bool) or value < 1:
                raise ValueError(f"{name} must be at least 1")
        if self.transport_factory is None:
            self.transport_factory = lambda: UnixWebSocketTransport(
                self.upstream_socket_path,
                connect_timeout_seconds=self.connect_timeout_seconds,
                max_message_bytes=self.max_message_bytes,
            )

    def start(
        self,
        on_approval_request: Callable[[ProxiedApprovalRequest], None],
        on_approval_resolved: Callable[[str, ResolvedBy], None],
        on_thread_resumed: Callable[[str | None], None],
    ) -> None:
        if not all(
            callable(callback)
            for callback in (
                on_approval_request,
                on_approval_resolved,
                on_thread_resumed,
            )
        ):
            raise ValueError("proxy callbacks must be callable")
        with self._lock:
            if self._worker is not None:
                raise RuntimeError("Codex TUI proxy is already started")
            if self.frontend_socket_path.exists():
                raise ValueError("Codex TUI proxy socket already exists")
            listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            try:
                listener.bind(str(self.frontend_socket_path))
                self.frontend_socket_path.chmod(0o600)
                # Codex opens a short-lived second connection for /resume.
                listener.listen(_MAX_TUI_CONNECTIONS)
                listener.settimeout(_ACCEPT_POLL_SECONDS)
            except BaseException:
                listener.close()
                self.frontend_socket_path.unlink(missing_ok=True)
                raise
            self._listener = listener
            self._on_approval_request = on_approval_request
            self._on_approval_resolved = on_approval_resolved
            self._on_thread_resumed = on_thread_resumed
            self._stop.clear()
            worker = Thread(
                target=self._run,
                name="deskhelm-codex-tui-proxy",
                daemon=True,
            )
            self._worker = worker
            worker.start()

    def resolve_approval(
        self, token: str, decision: str, *, receipt: Future[EffectOutcome] | None = None
    ) -> None:
        if not isinstance(token, str) or not token.strip():
            raise ValueError("approval token must not be empty")
        if decision not in {"accept", "decline"}:
            raise ValueError("unsupported voice approval decision")
        self._queue_response(token, decision, receipt)

    def resolve_input(
        self, token: str, answers: dict[str, tuple[str, ...]], *, receipt: Future[EffectOutcome] | None = None
    ) -> None:
        if not isinstance(answers, dict):
            raise ControlUndelivered("Codex input requires answers by question id")
        self._queue_response(token, answers, receipt)

    def _queue_response(
        self, token: str, response: str | dict[str, tuple[str, ...]], receipt: Future[EffectOutcome] | None
    ) -> None:
        with self._lock:
            pending = self._pending_by_token.get(token)
            if pending is None or pending.expires_at <= int(time.time() * 1000):
                raise ControlUndelivered("Codex TUI approval is no longer pending")
            result = _response_result(pending, response)
            native_channel = self._native_channel
            if native_channel is not None and not native_channel.accepts(pending.native_epoch):
                raise ControlUndelivered("Codex TUI approval belongs to an earlier selection")
            if (
                pending.rpc_key not in self._suppressed_by_rpc
                and len(self._suppressed_by_rpc) >= self.max_pending_approvals
            ):
                raise ControlUndelivered("Codex TUI approval suppression is full")
            decisions = self._decisions
            if decisions is None:
                raise ControlUndelivered("Codex TUI proxy is not connected")
            self._pending_by_token.pop(token, None)
            self._pending_by_rpc.pop(pending.rpc_key, None)
            self._suppressed_by_rpc[pending.rpc_key] = _SuppressedApproval(
                token=token,
                expires_at=pending.expires_at,
                receipt=receipt,
            )
            try:
                decisions.put_nowait(_QueuedResponse(pending, result, receipt))
            except Full as error:
                self._suppressed_by_rpc.pop(pending.rpc_key, None)
                self._pending_by_token[token] = pending
                self._pending_by_rpc[pending.rpc_key] = token
                raise ControlUndelivered(
                    "Codex TUI proxy decision queue is full"
                ) from error

    def close(self) -> None:
        with self._lock:
            worker = self._worker
            if worker is None:
                self.frontend_socket_path.unlink(missing_ok=True)
                return
            self._stop.set()
            self._primary_released.set()
            listener = self._listener
            frontend = self._frontend
            upstream = self._upstream
        if listener is not None:
            listener.close()
        if frontend is not None:
            frontend.close()
        if upstream is not None:
            upstream.close()
        worker.join(timeout=max(2.0, self.connect_timeout_seconds + 1.0))
        with self._lock:
            self._listener = None
            self._worker = None
            self._on_approval_request = None
            self._on_approval_resolved = None
            self._on_thread_resumed = None
        self.frontend_socket_path.unlink(missing_ok=True)

    def _run(self) -> None:
        while not self._stop.is_set():
            listener = self._listener
            if listener is None:
                return
            try:
                connection, _ = listener.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            with self._lock:
                if self._active_connection_count >= _MAX_TUI_CONNECTIONS:
                    connection.close()
                    continue
                self._active_connection_count += 1
                self._connection_generation += 1
                generation = self._connection_generation
                is_primary = self._primary_connection_generation == 0
                if is_primary:
                    self._primary_connection_generation = generation
                    self._primary_released.clear()
            Thread(
                target=self._serve_accepted_connection,
                args=(connection, generation, is_primary),
                name="deskhelm-codex-tui-connection",
                daemon=True,
            ).start()

    def _serve_accepted_connection(
        self,
        connection: socket.socket,
        generation: int,
        is_primary: bool,
    ) -> None:
        try:
            self._serve_connection(connection, generation, is_primary)
        except Exception:
            pass
        finally:
            connection.close()
            self._clear_connection(generation)
            with self._lock:
                self._active_connection_count -= 1

    def _serve_connection(
        self,
        connection: socket.socket,
        generation: int,
        is_primary: bool,
    ) -> None:
        frontend = _ServerWebSocketConnection(
            connection,
            max_message_bytes=self.max_message_bytes,
            handshake_timeout_seconds=self.connect_timeout_seconds,
        )
        frontend.accept_handshake()
        if not is_primary:
            is_primary = self._claim_startup_connection(generation)
        factory = self.transport_factory
        if factory is None:
            return
        upstream = factory()
        upstream.connect()
        native_callbacks = self.native_callbacks if is_primary else None
        native_channel = NativeTuiChannel(upstream, native_callbacks) if native_callbacks is not None else None
        workspace = (
            NativeTuiWorkspace(self.native_workspace, self.connect_timeout_seconds)
            if self.native_workspace is not None else None
        )
        # 大图回显也要背压，不让普通事件队列随帧上限一起膨胀。
        frame_slots = max(1, (64 << 20) // self.max_message_bytes)
        events: Queue[object] = Queue(maxsize=min(self.max_queued_events, frame_slots))
        decisions: Queue[object] = Queue(maxsize=self.max_pending_approvals)
        connection_stop = Event()
        resume_requests: dict[tuple[str, str], _ThreadSelection] = {}
        with self._lock:
            if self._stop.is_set():
                upstream.close()
                return
            if is_primary:
                self._frontend = frontend
                self._upstream = upstream
                self._events = events
                self._decisions = decisions
                self._connection_stop = connection_stop
                self._native_channel = native_channel
        reader = Thread(
            target=self._read_upstream,
            args=(
                upstream,
                events,
                connection_stop,
                is_primary,
                resume_requests,
                workspace,
            ),
            name="deskhelm-codex-tui-upstream",
            daemon=True,
        )
        reader.start()
        try:
            while not self._stop.is_set() and not connection_stop.is_set():
                if native_channel is not None and frontend.has_input():
                    self._receive_tui(frontend, upstream, is_primary, resume_requests, workspace)
                processed = 0
                if workspace is None or workspace.pending is None:
                    processed = self._drain_events(
                        frontend,
                        upstream,
                        decisions,
                        limit=self.max_pending_approvals,
                    )
                processed += self._drain_events(
                    frontend,
                    upstream,
                    events,
                    limit=32,
                )
                if frontend.has_input():
                    self._receive_tui(frontend, upstream, is_primary, resume_requests, workspace)
                elif processed == 0:
                    if (workspace is not None and workspace.pending is not None) or not self._process_one_event(
                        frontend, upstream, decisions,
                    ):
                        self._process_one_event(
                            frontend,
                            upstream,
                            events,
                            timeout_seconds=_CONNECTION_POLL_SECONDS,
                        )
                if (
                    native_channel is not None and not connection_stop.is_set() and not frontend.has_input()
                    and (workspace is None or workspace.pending is None)
                ):
                    self._drain_events(frontend, upstream, decisions, limit=self.max_pending_approvals)
                    native_channel.flush()
                if is_primary:
                    self._expire_pending()
                if workspace is not None and (expired := workspace.expired()) is not None:
                    frontend.send_message(_selection_error(expired.original_id, _NATIVE_WORKSPACE_ERROR))
        finally:
            connection_stop.set()
            if native_channel is not None:
                native_channel.retire(disconnected=True)
            upstream.close()
            frontend.close()
            reader.join(timeout=1.0)
            if is_primary:
                self._clear_connection(generation)

    def _claim_startup_connection(self, generation: int) -> bool:
        # Codex may reconnect after the startup picker before its first
        # socket closes. In-app pickers keep the existing primary selection.
        if self.fallback_startup_resume is None or not self._primary_released.wait(self.connect_timeout_seconds):
            return False
        with self._lock:
            if self._stop.is_set() or self._primary_connection_generation or self.fallback_startup_resume is None:
                return False
            self._primary_connection_generation = generation
            self._primary_released.clear()
            return True

    def _receive_tui(
        self,
        frontend: _ServerWebSocketConnection,
        upstream: AppServerTransport,
        is_primary: bool,
        resume_requests: dict[tuple[str, str], _ThreadSelection],
        workspace: NativeTuiWorkspace | None,
    ) -> None:
        message = frontend.receive_message(0.1)
        if message is not None:
            self._handle_tui_message(
                frontend, upstream, message, track_approvals=is_primary, resume_requests=resume_requests,
                workspace=workspace,
            )

    def _read_upstream(
        self,
        upstream: AppServerTransport,
        events: Queue[object],
        connection_stop: Event,
        track_approvals: bool,
        resume_requests: dict[tuple[str, str], _ThreadSelection],
        workspace: NativeTuiWorkspace | None,
    ) -> None:
        try:
            while not self._stop.is_set() and not connection_stop.is_set():
                message = upstream.receive_message(0.1)
                if message is None:
                    continue
                event = _UpstreamMessage(
                    message,
                    track_approvals,
                    resume_requests,
                    workspace,
                )
                while not self._stop.is_set() and not connection_stop.is_set():
                    try:
                        events.put(event, timeout=_QUEUE_POLL_SECONDS)
                        break
                    except Full:
                        continue
        except Exception:
            connection_stop.set()

    def _process_one_event(
        self,
        frontend: _ServerWebSocketConnection,
        upstream: AppServerTransport,
        events: Queue[object],
        *,
        timeout_seconds: float = 0.0,
    ) -> bool:
        try:
            event = events.get(timeout=timeout_seconds)
        except Empty:
            return False
        if isinstance(event, _UpstreamMessage):
            self._handle_upstream_message(
                frontend,
                upstream,
                event.value,
                track_approvals=event.track_approvals,
                resume_requests=event.resume_requests,
                workspace=event.workspace,
            )
        elif isinstance(event, _QueuedResponse):
            self._send_decision(upstream, event)
        else:
            raise RuntimeError("Codex TUI proxy received an unknown event")
        return True

    def _send_decision(self, upstream: AppServerTransport, event: _QueuedResponse) -> None:
        pending, receipt = event.pending, event.receipt
        with self._lock:
            suppressed = self._suppressed_by_rpc.get(pending.rpc_key)
            still_pending = suppressed is not None and suppressed.token == pending.token and not suppressed.server_resolved
            native_channel = self._native_channel
            if still_pending and native_channel is not None and not native_channel.accepts(pending.native_epoch):
                self._suppressed_by_rpc.pop(pending.rpc_key)
                still_pending = False
        if not still_pending:
            if receipt is not None and receipt.set_running_or_notify_cancel():
                receipt.set_result(EffectOutcome.UNDELIVERED)
            return
        if pending.expires_at <= int(time.time() * 1000):
            with self._lock:
                suppressed = self._suppressed_by_rpc.get(pending.rpc_key)
                if suppressed is not None and suppressed.token == pending.token:
                    self._suppressed_by_rpc.pop(pending.rpc_key)
            self._notify_resolved(pending.token, ResolvedBy.EXPIRED)
            if receipt is not None and receipt.set_running_or_notify_cancel():
                receipt.set_result(EffectOutcome.UNDELIVERED)
            return
        if receipt is not None and not receipt.set_running_or_notify_cancel():
            # Cutover cancelled the write. The original TUI can still decide.
            with self._lock:
                suppressed = self._suppressed_by_rpc.get(pending.rpc_key)
                if suppressed is not None and suppressed.token == pending.token:
                    self._suppressed_by_rpc.pop(pending.rpc_key)
                    if (
                        not suppressed.server_resolved and not suppressed.tui_response_seen
                        and len(self._pending_by_token) < self.max_pending_approvals
                        and pending.expires_at > int(time.time() * 1000)
                    ):
                        self._pending_by_token[pending.token] = pending
                        self._pending_by_rpc[pending.rpc_key] = pending.token
            return
        try:
            upstream.send_message({"id": pending.rpc_id, "result": event.result})
        except Exception as error:
            if receipt is not None:
                receipt.set_exception(error)
            raise
        with self._lock:
            suppressed = self._suppressed_by_rpc.get(pending.rpc_key)
            if suppressed is not None and suppressed.token == pending.token:
                self._suppressed_by_rpc[pending.rpc_key] = replace(suppressed, response_sent=True)
        if receipt is not None:
            receipt.set_result(EffectOutcome.ACCEPTED)

    def _drain_events(
        self,
        frontend: _ServerWebSocketConnection,
        upstream: AppServerTransport,
        events: Queue[object],
        *,
        limit: int,
    ) -> int:
        processed = 0
        for _ in range(limit):
            if not self._process_one_event(frontend, upstream, events):
                break
            processed += 1
        return processed

    def _handle_upstream_message(
        self,
        frontend: _ServerWebSocketConnection,
        upstream: AppServerTransport,
        message: dict[str, Any],
        *,
        track_approvals: bool,
        resume_requests: dict[tuple[str, str], _ThreadSelection],
        workspace: NativeTuiWorkspace | None,
    ) -> None:
        native_channel = self._native_channel if track_approvals else None
        if workspace is not None:
            pending, message = workspace.native_response(message)
            if pending is not None and message is not None:
                epoch = native_channel.epoch if native_channel is not None else None
                saved_cwd = workspace.saved_cwd(pending, message) if pending.epoch == epoch else None
                if (
                    native_channel is not None
                    and pending.request.get("method") == "thread/resume"
                    and not _native_background(pending.original_id)
                    and self._handoff_startup_resume(pending, saved_cwd, workspace.workspace)
                ):
                    return
                if saved_cwd == workspace.workspace:
                    self._handle_tui_message(
                        frontend, upstream, pending.request, track_approvals=track_approvals,
                        resume_requests=resume_requests, workspace=workspace, workspace_verified=True,
                    )
                    return
                frontend.send_message(_selection_error(pending.original_id, _NATIVE_WORKSPACE_ERROR))
                return
            if message is None:
                return
        if native_channel is not None:
            message = native_channel.native_response(message)
            if message is None:
                return
        if (track_approvals and self._name_request_id and "method" not in message
                and message.get("id") == self._name_request_id):
            self._name_request_id = ""
            return
        selection = _take_resume_request(message, resume_requests)
        selected = None
        managed = self.native_callbacks is None
        permissions = self.launch_permissions if managed or track_approvals else None
        if (managed and selection is not None and selection.expected_id and permissions is not None
                and _resume_may_open_read_only(message.get("error"))):
            # Codex can switch the TUI to history after this error. Retire the
            # old target before the TUI sees it, even if loading history fails.
            self._notify_thread_resumed(None)
        if selection is not None and "error" not in message:
            result = message.get("result")
            if isinstance(result, dict):
                selected = _selected_thread(result, selection.expected_id)
            if permissions is not None and (selected is None or not permissions.matches(result)):
                error = (
                    "The Codex thread's workspace or permissions do not match this DeskHelm launch."
                    if managed else _NATIVE_PERMISSIONS_ERROR
                )
                frontend.send_message(_selection_error(message["id"], error))
                return
            if managed and permissions is not None and selected is not None and selected.get("ephemeral") is False:
                self._name_launched_thread(upstream, selection, selected)
        resumed_thread_id = selected["id"] if selected is not None and selected.get("ephemeral") is not True else ""
        if managed and resumed_thread_id and permissions is None:
            self._notify_thread_resumed(resumed_thread_id)
        frontend.send_message(message)
        if managed and resumed_thread_id and permissions is not None:
            self._notify_thread_resumed(resumed_thread_id)
        if not track_approvals:
            return
        method = message.get("method")
        if native_channel is not None:
            if selection is not None and selection.native_epoch is not None and selected is not None:
                if selected.get("ephemeral") is not True:
                    with self._lock:
                        self.fallback_startup_resume = None
                native_channel.confirm(selection.native_epoch, message["result"], selected)
            params = message.get("params")
            status = params.get("status") if isinstance(params, dict) else None
            if native_channel.matches(params) and (
                method == "thread/closed"
                or (method == "thread/status/changed" and isinstance(status, dict) and status.get("type") == "notLoaded")
            ):
                self._retire_native_selection(native_channel)
            native_channel.notify(message)
        if method == _SERVER_REQUEST_RESOLVED:
            params = message.get("params")
            if isinstance(params, dict):
                self._resolve_rpc(params.get("requestId"))
            return
        # A managed adapter has its own subscription for questions. Only
        # shell launches need the original TUI request and response channel.
        is_input = native_channel is not None and method == _USER_INPUT_METHOD
        if "id" not in message or (not is_input and method not in _APPROVAL_METHODS):
            return
        params = message.get("params")
        if not isinstance(params, dict):
            return
        if native_channel is not None and not native_channel.matches(params):
            return
        try:
            rpc_id = _rpc_id(message.get("id"))
        except ValueError:
            return
        now_ms = int(time.time() * 1000)
        pending = _pending_request(
            rpc_id, method, params, self.approval_timeout_ms, now_ms,
            native_epoch=native_channel.epoch if native_channel is not None else None,
        )
        if pending is None:
            return
        rpc_key = pending.rpc_key
        request: ProxiedApprovalRequest | None = None
        callback = None
        with self._lock:
            suppressed = self._suppressed_by_rpc.get(rpc_key)
            if suppressed is not None:
                if not suppressed.server_resolved and suppressed.expires_at > now_ms:
                    return
                self._suppressed_by_rpc.pop(rpc_key, None)
            if rpc_key in self._pending_by_rpc:
                return
            if len(self._pending_by_token) >= self.max_pending_approvals:
                return
            token = self._new_token_locked(rpc_key)
            pending = replace(pending, token=token)
            self._pending_by_token[token] = pending
            self._pending_by_rpc[rpc_key] = token
            request = ProxiedApprovalRequest(token, rpc_id, method, params, pending.expires_at)
            callback = self._on_approval_request
        if callback is None or request is None:
            return
        try:
            callback(request)
        except Exception:
            self._resolve_token(request.token, ResolvedBy.CANCELLED)

    def _handoff_startup_resume(self, pending: NativeWorkspaceRead, saved_cwd: str | None, workspace: str) -> bool:
        with self._lock:
            fallback = self.fallback_startup_resume
            self.fallback_startup_resume = None
            if fallback is None or saved_cwd is None or saved_cwd == workspace:
                return False
            try:
                thread_id = uuid.UUID(pending.thread_id)
            except ValueError:
                return False
            self._native_handoff = True
        # The host will shut down the TUI before launching native resume.
        fallback(thread_id)
        return True

    def _name_launched_thread(
        self, upstream: AppServerTransport, selection: _ThreadSelection, thread: dict[str, Any],
    ) -> None:
        with self._lock:
            if self.launch_thread_name is None or self._launch_selection_seen:
                return
            self._launch_selection_seen = True
            if not selection.starts_thread or thread.get("name") is not None or thread.get("turns") != []:
                return
            name_request_id = self._name_request_id = f"deskhelm-name-{uuid.uuid4().hex}"
        # Codex 0.172 defers a fresh thread's rollout until the first turn or
        # an explicit name. Naming creates the empty native session so the
        # adapter can confirm its own subscription using ordinary resume.
        upstream.send_message({
            "id": name_request_id,
            "method": "thread/name/set",
            "params": {"threadId": thread["id"], "name": self.launch_thread_name},
        })

    def _handle_tui_message(
        self,
        frontend: _ServerWebSocketConnection,
        upstream: AppServerTransport,
        message: dict[str, Any],
        *,
        track_approvals: bool,
        resume_requests: dict[tuple[str, str], _ThreadSelection],
        workspace: NativeTuiWorkspace | None,
        workspace_verified: bool = False,
    ) -> None:
        resume_request = _resume_request(message, track_approvals)
        permissions = self.launch_permissions
        method = message.get("method")
        native_channel = self._native_channel if track_approvals else None
        if native_channel is not None and method == "initialize":
            params = message.get("params")
            caps = params.get("capabilities") if isinstance(params, dict) else None
            native_channel.experimental = isinstance(caps, dict) and caps.get("experimentalApi") is True
        if workspace is not None and workspace.pending is not None and "method" in message:
            rpc_id = message.get("id")
            if rpc_id == workspace.pending.original_id:
                return  # The original request already owns this response ID.
            if isinstance(method, str) and method in _THREAD_SELECTION_METHODS:
                if "id" in message:
                    frontend.send_message(_selection_error(rpc_id, "DeskHelm is verifying another native thread selection."))
                return
        if workspace is not None and not workspace_verified and method in ("thread/resume", "thread/fork"):
            try:
                rpc_id = _rpc_id(message.get("id"))
            except ValueError:
                return
            epoch = native_channel.epoch if native_channel is not None else None
            # Hold effects on the old selection until this read completes. A
            # local refusal leaves the TUI's original subscription in place.
            if not workspace.read(upstream, rpc_id, message, epoch):
                frontend.send_message(_selection_error(rpc_id, _NATIVE_WORKSPACE_ERROR))
            return
        if native_channel is not None:
            resume_request = self._native_selection_request(native_channel, message, resume_request, resume_requests)
        if (
            permissions is not None and isinstance(method, str) and method in _THREAD_SELECTION_METHODS
            and (self.native_callbacks is None or (native_channel is not None and resume_request is not None))
        ):
            if resume_request is None:
                if "id" in message:
                    frontend.send_message(_selection_error(message["id"], "Invalid Codex thread selection request."))
                return
            key, _ = resume_request
            if key in resume_requests:
                raise ValueError("Codex repeated an outstanding thread selection request ID")
            if len(resume_requests) >= self.max_queued_events:
                frontend.send_message(_selection_error(message["id"], "DeskHelm is waiting for Codex thread selections."))
                return
            if method == "thread/start":
                params = message.get("params")
                if params is not None and not isinstance(params, dict):
                    frontend.send_message(_selection_error(message["id"], "Invalid Codex thread selection request."))
                    return
                if workspace is not None and (params or {}).get("cwd") not in (None, workspace.workspace):
                    frontend.send_message(_selection_error(message["id"], _NATIVE_WORKSPACE_ERROR))
                    return
                message = {**message, "params": permissions.thread_start(params or {})}
        if resume_request is not None and len(resume_requests) < self.max_queued_events:
            key, selection = resume_request
            resume_requests[key] = selection
        if (self.native_callbacks is not None and isinstance(method, str)
                and (method == "thread/start" or method in _RESUME_OR_TURN_METHODS)):
            with self._lock:
                if self._native_handoff:
                    return
                if method != "thread/start":
                    self.fallback_startup_resume = None
        if not track_approvals:
            upstream.send_message(workspace.native_request(message) if workspace is not None else message)
            return
        if "method" in message or "id" not in message:
            wire_request = native_channel.native_request(message) if native_channel is not None else message
            upstream.send_message(workspace.native_request(wire_request) if workspace is not None else wire_request)
            return
        try:
            rpc_key = _rpc_key(_rpc_id(message.get("id")))
        except ValueError:
            upstream.send_message(message)
            return
        callback_token = ""
        suppress = False
        with self._lock:
            token = self._pending_by_rpc.pop(rpc_key, "")
            if token:
                self._pending_by_token.pop(token, None)
                callback_token = token
            else:
                suppressed = self._suppressed_by_rpc.get(rpc_key)
                if suppressed is not None:
                    if (
                        not suppressed.server_resolved and not suppressed.response_sent
                        and (suppressed.receipt is None or suppressed.receipt.cancel())
                    ):
                        # A native answer can win while the remote decision is unwritten.
                        self._suppressed_by_rpc.pop(rpc_key)
                        callback_token = suppressed.token
                    else:
                        if suppressed.server_resolved:
                            self._suppressed_by_rpc.pop(rpc_key)
                        else:
                            self._suppressed_by_rpc[rpc_key] = replace(suppressed, tui_response_seen=True)
                        suppress = True
        if suppress:
            return
        try:
            upstream.send_message(message)
        except Exception:
            if callback_token:
                self._notify_resolved(callback_token, ResolvedBy.CANCELLED)
            raise
        if callback_token:
            valid_result = isinstance(message.get("result"), dict) and "error" not in message
            by = ResolvedBy.NATIVE if valid_result else ResolvedBy.CANCELLED
            self._notify_resolved(callback_token, by)

    def _native_selection_request(
        self,
        channel: NativeTuiChannel,
        message: dict[str, Any],
        selection: tuple[tuple[str, str], _ThreadSelection] | None,
        requests: dict[tuple[str, str], _ThreadSelection],
    ) -> tuple[tuple[str, str], _ThreadSelection] | None:
        request_id, method, params = message.get("id"), message.get("method"), message.get("params")
        if _native_background(request_id):
            return None
        matches = channel.matches(params)
        if method in ("thread/unsubscribe", "thread/archive") and matches:
            self._retire_native_selection(channel)
        if method in ("turn/start", "turn/steer", "turn/interrupt") and not matches:
            self._retire_native_selection(channel)
        permissions = self.launch_permissions
        if permissions is not None and channel.access in ACCESS_SANDBOX:
            permissions = CodexLaunchPermissions(permissions.cwd, ACCESS_SANDBOX[channel.access], native_defaults=True)
        if matches and method in ("turn/start", "thread/settings/update"):
            if channel.changes_workspace(params) or (permissions is not None and permissions.changes_policy(params)):
                self._retire_native_selection(channel)
        if selection is None:
            return None
        self._retire_native_selection(channel)
        # Overlapping selections have no authoritative display order.
        if requests:
            return selection
        key, request = selection
        return key, replace(request, native_epoch=channel.epoch)

    def _retire_native_selection(self, channel: NativeTuiChannel) -> None:
        channel.retire()
        with self._lock:
            pending_tokens = tuple(self._pending_by_token)
            unwritten = tuple(
                (key, suppressed) for key, suppressed in self._suppressed_by_rpc.items()
                if not suppressed.response_sent and not suppressed.server_resolved
            )
            for key, suppressed in unwritten:
                self._suppressed_by_rpc.pop(key)
                if suppressed.receipt is not None:
                    suppressed.receipt.cancel()
        for token in pending_tokens:
            self._resolve_token(token, ResolvedBy.CANCELLED)
        for _, suppressed in unwritten:
            self._notify_resolved(suppressed.token, ResolvedBy.CANCELLED)

    def _resolve_rpc(self, rpc_id_value: object) -> None:
        try:
            rpc_key = _rpc_key(_rpc_id(rpc_id_value))
        except ValueError:
            return
        token = ""
        suppressed_resolution: tuple[str, ResolvedBy] | None = None
        with self._lock:
            token = self._pending_by_rpc.pop(rpc_key, "")
            if token:
                self._pending_by_token.pop(token, None)
            suppressed = self._suppressed_by_rpc.get(rpc_key)
            if suppressed is not None:
                if suppressed.receipt is not None:
                    suppressed.receipt.cancel()
                if not suppressed.notified:
                    by = ResolvedBy.DESKHELM if suppressed.response_sent else ResolvedBy.CANCELLED
                    suppressed_resolution = (suppressed.token, by)
                if suppressed.tui_response_seen:
                    self._suppressed_by_rpc.pop(rpc_key, None)
                else:
                    self._suppressed_by_rpc[rpc_key] = replace(
                        suppressed,
                        expires_at=min(
                            suppressed.expires_at,
                            int(time.time() * 1000)
                            + _RESOLVED_SUPPRESSION_MILLISECONDS,
                        ),
                        server_resolved=True,
                        notified=True,
                    )
        if token:
            self._notify_resolved(token, ResolvedBy.CANCELLED)
        if suppressed_resolution is not None:
            self._notify_resolved(*suppressed_resolution)

    def _resolve_token(self, token: str, by: ResolvedBy) -> None:
        with self._lock:
            pending = self._pending_by_token.pop(token, None)
            if pending is None:
                return
            self._pending_by_rpc.pop(pending.rpc_key, None)
        self._notify_resolved(token, by)

    def _expire_pending(self) -> None:
        now_ms = int(time.time() * 1000)
        expired_suppression_tokens: tuple[str, ...] = ()
        with self._lock:
            expired = tuple(
                pending.token
                for pending in self._pending_by_token.values()
                if pending.expires_at <= now_ms
            )
            expired_suppressions = tuple(
                rpc_key
                for rpc_key, suppressed in self._suppressed_by_rpc.items()
                if suppressed.expires_at <= now_ms
            )
            expired_suppression_tokens = tuple(
                self._suppressed_by_rpc[rpc_key].token
                for rpc_key in expired_suppressions
                if not self._suppressed_by_rpc[rpc_key].notified
            )
            for rpc_key in expired_suppressions:
                self._suppressed_by_rpc.pop(rpc_key, None)
        for token in expired:
            self._resolve_token(token, ResolvedBy.EXPIRED)
        for token in expired_suppression_tokens:
            self._notify_resolved(token, ResolvedBy.EXPIRED)

    def _clear_connection(self, generation: int) -> None:
        with self._lock:
            if generation != self._primary_connection_generation:
                return
            unresolved = tuple(self._pending_by_token) + tuple(
                suppressed.token
                for suppressed in self._suppressed_by_rpc.values()
                if not suppressed.notified
            )
            decisions = self._decisions
            self._pending_by_token.clear()
            self._pending_by_rpc.clear()
            self._suppressed_by_rpc.clear()
            self._frontend = None
            self._upstream = None
            self._events = None
            self._decisions = None
            self._connection_stop = None
            self._native_channel = None
            self._primary_connection_generation = 0
            self._primary_released.set()
        if decisions is not None:
            while True:
                try:
                    event = decisions.get_nowait()
                except Empty:
                    break
                if isinstance(event, _QueuedResponse) and event.receipt is not None:
                    event.receipt.cancel()
        for token in unresolved:
            self._notify_resolved(token, ResolvedBy.CANCELLED)

    def _notify_resolved(self, token: str, by: ResolvedBy) -> None:
        callback = self._on_approval_resolved
        if callback is None:
            return
        try:
            callback(token, by)
        except Exception:
            pass

    def _notify_thread_resumed(self, thread_id: str | None) -> None:
        callback = self._on_thread_resumed
        if callback is None:
            return
        try:
            callback(thread_id)
        except Exception:
            pass

    def _new_token_locked(self, rpc_key: tuple[str, str]) -> str:
        sequence = self._next_token
        self._next_token += 1
        digest = hashlib.sha256(
            (
                f"{self._connection_generation}\0{sequence}\0"
                f"{rpc_key[0]}\0{rpc_key[1]}"
            ).encode("utf-8")
        ).hexdigest()
        return f"codex-tui:{digest}"


def _pending_request(
    rpc_id: str | int, method: str, params: dict[str, Any], timeout_ms: int, now_ms: int,
    *, native_epoch: int | None = None,
) -> _PendingApproval | None:
    """Check one approval or question that a surface may answer. It has no token yet."""
    question_ids: tuple[str, ...] = ()
    if method == _USER_INPUT_METHOD:
        questions = params.get("questions")
        if not isinstance(questions, list) or not 1 <= len(questions) <= 3:
            return None
        if any(not isinstance(q, dict) or q.get("isSecret", False) is not False
               or not isinstance(q.get("id"), str) or not q["id"].strip() for q in questions):
            return None
        question_ids = tuple(q["id"] for q in questions)
        if len(set(question_ids)) != len(question_ids):
            return None
        auto = params.get("autoResolutionMs")
        if type(auto) is int:
            timeout_ms = min(timeout_ms, max(1, auto))
    requested_permissions = None
    if method == _PERMISSIONS_APPROVAL_METHOD:
        permissions = params.get("permissions")
        if not isinstance(permissions, dict):
            return None
        requested_permissions = deepcopy(permissions)
    return _PendingApproval(
        token="",
        rpc_id=rpc_id,
        rpc_key=_rpc_key(rpc_id),
        expires_at=now_ms + timeout_ms,
        question_ids=question_ids,
        method=method,
        requested_permissions=requested_permissions,
        native_epoch=native_epoch,
    )


def _response_result(pending: _PendingApproval, response: str | dict[str, tuple[str, ...]]) -> dict[str, Any]:
    if pending.method == _USER_INPUT_METHOD:
        if not isinstance(response, dict) or response.keys() != set(pending.question_ids):
            raise ControlUndelivered("Codex answer does not match the pending questions")
        return {"answers": {key: {"answers": list(items)} for key, items in response.items()}}
    if not isinstance(response, str):
        raise ControlUndelivered("Codex request is not a question")
    return _approval_result(pending, response)


def _approval_result(
    pending: _PendingApproval,
    decision: str,
) -> dict[str, Any]:
    if pending.method != _PERMISSIONS_APPROVAL_METHOD:
        return {"decision": decision}
    permissions = (
        deepcopy(pending.requested_permissions)
        if decision == "accept" and pending.requested_permissions is not None
        else {}
    )
    return {"permissions": permissions, "scope": "turn"}


class _ServerWebSocketConnection:
    def __init__(
        self,
        connection: socket.socket,
        *,
        max_message_bytes: int,
        handshake_timeout_seconds: float,
    ) -> None:
        self._socket: socket.socket | None = connection
        self._buffer = bytearray()
        self.max_message_bytes = max_message_bytes
        self.handshake_timeout_seconds = handshake_timeout_seconds

    def accept_handshake(self) -> None:
        connection = self._require_socket()
        connection.settimeout(self.handshake_timeout_seconds)
        header_bytes = self._read_headers()
        try:
            lines = header_bytes.decode("ascii").split("\r\n")
        except UnicodeDecodeError as error:
            raise AppServerTransportError("TUI handshake is not ASCII") from error
        if not lines or not lines[0].startswith("GET "):
            raise AppServerTransportError("TUI handshake request is invalid")
        headers: dict[str, str] = {}
        for line in lines[1:]:
            if not line:
                continue
            if ":" not in line:
                raise AppServerTransportError("TUI handshake header is malformed")
            name, value = line.split(":", 1)
            headers[name.strip().lower()] = value.strip()
        if headers.get("upgrade", "").lower() != "websocket":
            raise AppServerTransportError("TUI did not request WebSocket upgrade")
        if "upgrade" not in headers.get("connection", "").lower():
            raise AppServerTransportError("TUI WebSocket connection header is invalid")
        if headers.get("sec-websocket-version") != "13":
            raise AppServerTransportError("TUI WebSocket version is unsupported")
        key = headers.get("sec-websocket-key", "")
        try:
            decoded_key = base64.b64decode(key, validate=True)
        except ValueError as error:
            raise AppServerTransportError("TUI WebSocket key is invalid") from error
        if len(decoded_key) != 16:
            raise AppServerTransportError("TUI WebSocket key is invalid")
        accept = base64.b64encode(
            hashlib.sha1((key + WEBSOCKET_GUID).encode("ascii")).digest()
        ).decode("ascii")
        connection.sendall(
            (
                "HTTP/1.1 101 Switching Protocols\r\n"
                "Upgrade: websocket\r\n"
                "Connection: Upgrade\r\n"
                f"Sec-WebSocket-Accept: {accept}\r\n"
                "\r\n"
            ).encode("ascii")
        )

    def send_message(self, message: dict[str, Any]) -> None:
        payload = json.dumps(
            message,
            ensure_ascii=False,
            separators=(",", ":"),
        ).encode("utf-8")
        if len(payload) > self.max_message_bytes:
            raise AppServerTransportError("TUI proxy message exceeds frame limit")
        connection = self._require_socket()
        connection.settimeout(self.handshake_timeout_seconds)
        self._send_frame(0x1, payload)

    def receive_message(self, timeout_seconds: float) -> dict[str, Any] | None:
        if timeout_seconds < 0:
            raise ValueError("receive timeout must not be negative")
        connection = self._require_socket()
        deadline = time.monotonic() + timeout_seconds
        while True:
            connection.settimeout(max(0.0, deadline - time.monotonic()))
            first, second = self._read_exact(2)
            fin = bool(first & 0x80)
            opcode = first & 0x0F
            if first & 0x70:
                raise AppServerTransportError("unsupported TUI WebSocket extension")
            if not fin:
                raise AppServerTransportError("fragmented TUI frames are unsupported")
            if not second & 0x80:
                raise AppServerTransportError("TUI WebSocket frame must be masked")
            length = second & 0x7F
            if length == 126:
                length = struct.unpack("!H", self._read_exact(2))[0]
            elif length == 127:
                length = struct.unpack("!Q", self._read_exact(8))[0]
            if length > self.max_message_bytes:
                raise AppServerTransportError("TUI WebSocket frame exceeds limit")
            mask = self._read_exact(4)
            payload = self._read_exact(length)
            decoded = mask_payload(payload, mask)
            if opcode == 0x8:
                raise ConnectionError("TUI closed the WebSocket connection")
            if opcode == 0x9:
                self._send_frame(0xA, decoded)
                if time.monotonic() >= deadline:
                    return None
                continue
            if opcode == 0xA:
                if time.monotonic() >= deadline:
                    return None
                continue
            if opcode != 0x1:
                raise AppServerTransportError("TUI frame must contain text")
            try:
                value = json.loads(decoded.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as error:
                raise AppServerTransportError("TUI emitted invalid JSON") from error
            if not isinstance(value, dict):
                raise AppServerTransportError("TUI message must be an object")
            return value

    def has_input(self) -> bool:
        if self._buffer:
            return True
        connection = self._require_socket()
        readable, _, _ = select.select((connection,), (), (), 0)
        return bool(readable)

    def close(self) -> None:
        connection = self._socket
        self._socket = None
        self._buffer.clear()
        if connection is None:
            return
        try:
            connection.shutdown(socket.SHUT_RDWR)
        except OSError:
            pass
        connection.close()

    def _read_headers(self) -> bytes:
        connection = self._require_socket()
        marker = b"\r\n\r\n"
        value = bytearray()
        while marker not in value:
            chunk = connection.recv(4096)
            if not chunk:
                raise ConnectionError("TUI closed during WebSocket handshake")
            value.extend(chunk)
            if len(value) > MAX_HTTP_HEADER_BYTES:
                raise AppServerTransportError("TUI handshake headers are oversized")
        header, remainder = value.split(marker, 1)
        self._buffer.extend(remainder)
        return bytes(header)

    def _send_frame(self, opcode: int, payload: bytes) -> None:
        connection = self._require_socket()
        length = len(payload)
        if length < 126:
            header = bytes((0x80 | opcode, length))
        elif length <= 0xFFFF:
            header = bytes((0x80 | opcode, 126)) + struct.pack("!H", length)
        else:
            header = bytes((0x80 | opcode, 127)) + struct.pack("!Q", length)
        connection.sendall(header + payload)

    def _read_exact(self, count: int) -> bytes:
        connection = self._require_socket()
        while len(self._buffer) < count:
            chunk = connection.recv(max(4096, count - len(self._buffer)))
            if not chunk:
                raise ConnectionError("TUI WebSocket connection closed")
            self._buffer.extend(chunk)
        value = bytes(self._buffer[:count])
        del self._buffer[:count]
        return value

    def _require_socket(self) -> socket.socket:
        if self._socket is None:
            raise RuntimeError("TUI WebSocket connection is closed")
        return self._socket


def _rpc_id(value: object) -> str | int:
    if isinstance(value, bool) or not isinstance(value, (str, int)):
        raise ValueError("request id must be a string or integer")
    if isinstance(value, str) and (not value or len(value) > 512):
        raise ValueError("request id is invalid")
    return value


def _rpc_key(value: str | int) -> tuple[str, str]:
    return ("string" if isinstance(value, str) else "integer", str(value))


def _native_background(request_id: object) -> bool:
    return isinstance(request_id, str) and request_id.startswith(_NATIVE_BACKGROUND_REQUEST_PREFIXES)


def _resume_request(
    message: dict[str, Any], primary: bool
) -> tuple[tuple[str, str], _ThreadSelection] | None:
    method = message.get("method")
    if method == "thread/resume":
        params = message.get("params")
        thread_id = params.get("threadId") if isinstance(params, dict) else None
        if not isinstance(thread_id, str) or not thread_id or len(thread_id) > 512:
            return None
    elif method in {"thread/start", "thread/fork"} and primary:
        thread_id = ""
    else:
        return None
    try:
        return _rpc_key(_rpc_id(message.get("id"))), _ThreadSelection(thread_id, method == "thread/start")
    except ValueError:
        return None


def _take_resume_request(
    message: dict[str, Any],
    resume_requests: dict[tuple[str, str], _ThreadSelection],
) -> _ThreadSelection | None:
    if "method" in message:
        return None
    try:
        request_key = _rpc_key(_rpc_id(message.get("id")))
    except ValueError:
        return None
    return resume_requests.pop(request_key, None)


def _selected_thread(result: dict[str, Any], expected: str) -> dict[str, Any] | None:
    thread = result.get("thread")
    if not isinstance(thread, dict):
        return None
    thread_id = thread.get("id")
    if not isinstance(thread_id, str) or not thread_id or len(thread_id) > 512:
        return None
    if expected and expected != thread_id:
        return None
    return thread


def _resume_may_open_read_only(error: object) -> bool:
    if not isinstance(error, dict):
        return False
    message = error.get("message")
    if isinstance(message, str) and "already has an active writer" in message:
        return True
    data = error.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("modelProvider"), str):
        return False
    kind = data.get("type")
    fields = _PROVIDER_RESUME_ERROR_FIELDS.get(kind) if isinstance(kind, str) else None
    return fields is not None and all(isinstance(data.get(field), str) for field in fields)


def _selection_error(rpc_id: Any, message: str) -> dict[str, Any]:
    return {"id": rpc_id, "error": {"code": -32000, "message": message}}
