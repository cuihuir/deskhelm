from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
import time
from typing import Any, Protocol, TypeVar
import uuid

from .app_server_transport import AppServerTransport
from .controls import ControlUndelivered
from .tui_permissions import ACCESS_SANDBOX, access_params, reported_access


_REQUEST_PARAMS = {
    "model/list": {"limit", "includeHidden"},
    "skills/list": {"cwds", "forceReload"},
    "mcpServerStatus/list": {"threadId", "limit", "detail"},
    "thread/settings/update": {"threadId", "permissions", "approvalPolicy", "approvalsReviewer"},
    "thread/read": {"threadId", "includeTurns"},
    "turn/start": {"threadId", "input", "model", "effort", "clientUserMessageId"},
    "turn/steer": {"threadId", "input", "expectedTurnId", "clientUserMessageId"},
    "turn/interrupt": {"threadId", "turnId"},
}
_MIRRORED_NOTIFICATIONS = {
    "item/started", "item/completed", "thread/settings/updated", "thread/status/changed", "turn/started", "turn/completed",
}
# What a subagent's thread does; the items of its parent name it first.
_SUBAGENT_NOTIFICATIONS = {"item/started", "item/completed", "turn/started", "turn/completed"}
_MAX_SUBAGENTS = 64
_CallbackArgument = TypeVar("_CallbackArgument")
_CallbackResult = TypeVar("_CallbackResult")


class NativeTuiSender(Protocol):
    def send_message(self, message: dict[str, Any]) -> None: ...


@dataclass(frozen=True, slots=True)
class NativeTuiCallbacks:
    select: Callable[[dict[str, Any] | None], bool]
    receive: Callable[[dict[str, Any]], None]
    flush: Callable[[NativeTuiSender], None]
    disconnected: Callable[[], None] | None = None
    select_without_access: Callable[[dict[str, Any]], bool] | None = None


@dataclass(frozen=True, slots=True)
class NativeWorkspaceRead:
    original_id: str | int
    thread_id: str
    request: dict[str, Any]
    rpc_id: str
    deadline: float
    epoch: int | None


class NativeTuiWorkspace:
    """Verify a selection's saved working directory on the originating channel."""

    def __init__(self, workspace: Path, timeout: float) -> None:
        self.workspace = str(workspace)
        self.timeout = timeout
        self.pending: NativeWorkspaceRead | None = None
        self._prefix = f"deskhelm-workspace-{uuid.uuid4().hex}:"
        self._counter = 0

    def native_request(self, message: dict[str, Any]) -> dict[str, Any]:
        rpc_id = message.get("id")
        if "method" in message and isinstance(rpc_id, str) and rpc_id.startswith(self._prefix):
            return {**message, "id": f"{self._prefix}native:{rpc_id[len(self._prefix):]}"}
        return message

    def native_response(self, message: dict[str, Any]) -> tuple[NativeWorkspaceRead | None, dict[str, Any] | None]:
        rpc_id = message.get("id")
        if "method" in message or not isinstance(rpc_id, str) or not rpc_id.startswith(self._prefix):
            return None, message
        suffix = rpc_id[len(self._prefix):]
        if suffix.startswith("native:"):
            return None, {**message, "id": self._prefix + suffix[len("native:"):]}
        pending = self.pending
        if pending is not None and rpc_id == pending.rpc_id:
            self.pending = None
            return pending, message
        return None, None

    def read(
        self,
        upstream: AppServerTransport,
        original_id: str | int,
        request: dict[str, Any],
        epoch: int | None,
    ) -> bool:
        params = request.get("params")
        if not isinstance(params, dict):
            return False
        thread_id = params.get("threadId")
        if (
            not isinstance(thread_id, str) or not thread_id or len(thread_id) > 512
            or params.get("path") is not None or params.get("history") is not None
            or params.get("cwd") not in (None, self.workspace)
        ):
            return False
        self._counter += 1
        rpc_id = f"{self._prefix}{self._counter}"
        self.pending = NativeWorkspaceRead(
            original_id, thread_id, request, rpc_id, time.monotonic() + self.timeout, epoch,
        )
        upstream.send_message({
            "method": "thread/read", "id": rpc_id,
            "params": {"threadId": thread_id, "includeTurns": False},
        })
        return True

    def saved_cwd(self, pending: NativeWorkspaceRead, response: dict[str, Any]) -> str | None:
        result = response.get("result")
        thread = result.get("thread") if isinstance(result, dict) else None
        if (
            time.monotonic() >= pending.deadline or "error" in response
            or not isinstance(thread, dict) or thread.get("id") != pending.thread_id
        ):
            return None
        cwd = thread.get("cwd")
        return cwd if isinstance(cwd, str) and Path(cwd).is_absolute() else None

    def expired(self) -> NativeWorkspaceRead | None:
        pending = self.pending
        if pending is None or time.monotonic() < pending.deadline:
            return None
        self.pending = None
        return pending


class NativeTuiChannel:
    """Route the adapter through the primary TUI's existing subscription."""

    def __init__(self, upstream: AppServerTransport, callbacks: NativeTuiCallbacks) -> None:
        self._upstream = upstream
        self._callbacks = callbacks
        self._prefix = f"deskhelm-{uuid.uuid4().hex}:"
        self._epoch = 0
        self._thread_id = ""
        self._cwd = ""
        self._workspace_roots: list[Any] | None = None
        self._disabled = False
        self._subagents: dict[str, None] = {}
        self.experimental = False
        self.access = ""

    @property
    def epoch(self) -> int:
        return self._epoch

    def matches(self, params: object) -> bool:
        return (
            bool(self._thread_id)
            and isinstance(params, dict)
            and params.get("threadId") == self._thread_id
        )

    def accepts(self, epoch: int | None) -> bool:
        return bool(self._thread_id) and epoch == self._epoch

    def changes_workspace(self, params: dict[str, Any]) -> bool:
        cwd, roots = params.get("cwd"), params.get("runtimeWorkspaceRoots")
        return (
            (cwd is not None and cwd != self._cwd)
            or (roots is not None and roots != self._workspace_roots)
            or params.get("environments") is not None
        )

    def retire(self, *, disconnected: bool = False) -> None:
        was_selected = bool(self._thread_id)
        self._epoch += 1
        self._thread_id = ""
        self._cwd = ""
        self._workspace_roots = None
        self._subagents.clear()
        if was_selected and disconnected and self._callbacks.disconnected is not None:
            disconnected_callback = self._callbacks.disconnected
            self._call(lambda _: disconnected_callback(), None)
        elif was_selected:
            self._call(self._callbacks.select, None)

    def confirm(self, epoch: int, result: dict[str, Any], thread: dict[str, Any]) -> None:
        select = self._callbacks.select if self.experimental else self._callbacks.select_without_access or self._callbacks.select
        if epoch != self._epoch or not self._call(select, result):
            return
        self.access = reported_access(result, initial=True)
        self._thread_id = thread["id"]
        cwd = result.get("cwd", thread.get("cwd"))
        self._cwd = cwd if isinstance(cwd, str) else ""
        roots = result.get("runtimeWorkspaceRoots")
        self._workspace_roots = roots if isinstance(roots, list) else None

    def native_request(self, message: dict[str, Any]) -> dict[str, Any]:
        rpc_id = message.get("id")
        if "method" in message and isinstance(rpc_id, str) and rpc_id.startswith(self._prefix):
            return {**message, "id": f"{self._prefix}native:{rpc_id[len(self._prefix):]}"}
        return message

    def native_response(self, message: dict[str, Any]) -> dict[str, Any] | None:
        rpc_id = message.get("id")
        if "method" in message or not isinstance(rpc_id, str) or not rpc_id.startswith(self._prefix):
            return message
        suffix = rpc_id[len(self._prefix):]
        if suffix.startswith("native:"):
            return {**message, "id": self._prefix + suffix[len("native:"):]}
        epoch, _, request_id = suffix.partition(":")
        if (
            self._thread_id and epoch == str(self._epoch)
            and request_id.isascii() and request_id.isdecimal() and len(request_id) <= 19
        ):
            self._call(self._callbacks.receive, {**message, "id": int(request_id)})
        return None

    def notify(self, message: dict[str, Any]) -> None:
        method, params = message.get("method"), message.get("params")
        if "id" in message or not isinstance(method, str) or not isinstance(params, dict) or not self._thread_id:
            return
        mine = self.matches(params)
        if mine or params.get("threadId") in self._subagents:
            self._note_subagents(params.get("item"))
        if not mine and params.get("threadId") in self._subagents and method in _SUBAGENT_NOTIFICATIONS:
            self._call(self._callbacks.receive, message)
        elif mine and method in _MIRRORED_NOTIFICATIONS:
            if method == "thread/settings/updated":
                settings = message["params"].get("threadSettings")
                if self.access:
                    self.access = (reported_access(settings) if isinstance(settings, dict) else "") or "unknown"
            self._call(self._callbacks.receive, message)

    def _note_subagents(self, item: object) -> None:
        if not isinstance(item, dict):
            return
        named: object = ()
        if item.get("type") == "subAgentActivity":
            named = (item.get("agentThreadId"),)
        elif item.get("type") == "collabAgentToolCall" and item.get("tool") == "spawnAgent":
            named = item.get("receiverThreadIds")
        for thread_id in named if isinstance(named, (list, tuple)) else ():
            if isinstance(thread_id, str) and thread_id and thread_id != self._thread_id:
                self._subagents[thread_id] = None
                if len(self._subagents) > _MAX_SUBAGENTS:
                    del self._subagents[next(iter(self._subagents))]

    def flush(self) -> None:
        if self._thread_id:
            self._call(self._callbacks.flush, self)

    def send_message(self, message: dict[str, Any]) -> None:
        method, params, rpc_id = message.get("method"), message.get("params"), message.get("id")
        allowed = _REQUEST_PARAMS.get(method) if isinstance(method, str) else None
        if (
            not self._thread_id or message.keys() != {"method", "params", "id"}
            or allowed is None or not isinstance(params, dict)
            or not params.keys() <= allowed or type(rpc_id) is not int or not 0 <= rpc_id < 1 << 63
            or ("threadId" in allowed and not self.matches(params))
            or (method == "thread/settings/update" and (not self.experimental or not self.access
                or not any(params == access_params(self._thread_id, mode) for mode in ACCESS_SANDBOX)))
            or (method == "thread/read" and params.get("includeTurns") is not False)
            or (
                method == "skills/list"
                and (not self._cwd or params.get("cwds") != [self._cwd] or params.get("forceReload") is not False)
            )
        ):
            raise ControlUndelivered("request is unavailable on the native Codex selection")
        self._upstream.send_message({**message, "id": f"{self._prefix}{self._epoch}:{rpc_id}"})

    def _call(
        self, callback: Callable[[_CallbackArgument], _CallbackResult], argument: _CallbackArgument,
    ) -> _CallbackResult | None:
        if self._disabled:
            return None
        try:
            return callback(argument)
        except Exception:
            # Observation or adapter errors must leave the native TUI usable.
            self._disabled = True
            self._thread_id = ""
            self._cwd = ""
            try:
                self._callbacks.select(None)
            except Exception:
                pass
            return None
