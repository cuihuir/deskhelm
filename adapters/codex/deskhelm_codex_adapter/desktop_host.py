"""Share the threads open in the Codex desktop app (ADR 0079).

``deskhelm-codex`` stands in for the program the app starts, passes the app's
stdio through and connects here. This host starts no Codex and owns no thread:
each eligible thread the app has open becomes one session with its own lease,
written to through the app's own app-server connection.

One thread per proxy connection owns the socket and every native channel on
it. Bridge effects only queue work for that thread.
"""

from __future__ import annotations

import argparse
from concurrent.futures import Future, InvalidStateError
from dataclasses import dataclass, replace
import json
import os
from pathlib import Path
from queue import Empty, Full, Queue
import re
import select
import signal
import socket
import sys
from threading import Event, Lock, Thread
import time
from typing import Any, Callable
import uuid

from deskhelm_host import BridgeLink
from deskhelm_host.bridge_process import ensure_bridge
from deskhelm_protocol import EffectOutcome, ResolvedBy, SessionKey
from deskhelm_protocol.local import LocalListener, lock_file
from deskhelm_protocol.paths import default_socket_path, runtime_directory

from .app_server import user_thread
from .controls import ControlUndelivered
from .driver import CodexSession
from .tui_channel import NativeTuiCallbacks, NativeTuiChannel
from .tui_permissions import ACCESS_SANDBOX, access_result
from .tui_proxy import (
    _APPROVAL_METHODS,
    _SERVER_REQUEST_RESOLVED,
    _USER_INPUT_METHOD,
    ProxiedApprovalRequest,
    _PendingApproval,
    _pending_request,
    _response_result,
    _rpc_id,
    _rpc_key,
    _selected_thread,
)

ENDPOINT_NAME = "codex-desktop.sock"
_MAX_CONNECTIONS = 2
_MAX_THREADS = 8
_MAX_PENDING = 16
_MAX_DECISIONS = 64
_MAX_ENVELOPE_BYTES = 4 * 1024 * 1024
_POLL_SECONDS = 0.02
_IO_SECONDS = 5.0
# How long a suspended lease waits for the same proxy to return.
_RETURN_SECONDS = 15.0
_APPROVAL_TIMEOUT_MS = 300_000
_VERSION = re.compile(r"\d+\.\d+\.\d+[0-9A-Za-z.\-]{0,32}")


def _same_directory(left: str, right: str) -> bool:
    """Whether two spellings name one directory. The app keeps its own; Codex rewrites it."""

    def plain(path: str) -> str:
        slashed = path.replace("\\", "/")
        if slashed.startswith("//?/UNC/"):
            slashed = "//" + slashed[8:]
        elif slashed.startswith("//?/"):
            slashed = slashed[4:]
        if re.match(r"[A-Za-z]:(/|$)|//", slashed):
            # Windows ignores case and takes either slash.
            return slashed.rstrip("/").lower()
        return path.rstrip("/") or path

    return plain(left) == plain(right)


def default_endpoint() -> Path:
    return runtime_directory() / ENDPOINT_NAME


@dataclass(slots=True)
class _Request:
    """One approval or question that the app and a surface may both answer."""

    thread: _Thread | None
    pending: _PendingApproval
    state: str = "open"  # open, queued, written, accepted or gone
    result: dict[str, Any] | None = None
    receipt: Future[EffectOutcome] | None = None
    native: ResolvedBy | None = None
    resolved: bool = False


class _Thread:
    """One open thread: its own session and lease on the shared connection."""

    def __init__(self, host: CodexDesktopHost, thread_id: str, cwd: str, runtime_version: str) -> None:
        self.thread_id = thread_id
        self.cwd = cwd
        self.connection: _Connection | None = None
        self.selection: dict[str, Any] = {}
        self.channel: NativeTuiChannel | None = None
        self._callbacks: NativeTuiCallbacks | None = None
        self._requested: Callable[[ProxiedApprovalRequest], None] | None = None
        self._resolved: Callable[[str, ResolvedBy], None] | None = None
        project = Path(cwd)
        self.driver = CodexSession(
            SessionKey("codex", "desktop", project.name or "desktop"),
            socket_path=host.endpoint,
            runtime_version=runtime_version,
            native_tui_factory=self._adopt,
            native_cwd=project,
            bind=lambda binding: self.link.bind(binding),
            suspend=lambda: self.link.suspend(),
            session_id_prefix="codex-desktop",
        )
        self.link = BridgeLink(
            host.bridge, None, self.driver, project_root=project,
            client_id=f"deskhelm-host-codex-desktop-{uuid.uuid4().hex}",
            perform_bound=self.driver.perform_bound, capture_state=self.driver.state,
            lease_lost=self.driver.lease_lost,
        )
        self.link.start()
        self.driver.start(self.link.emit)

    def _adopt(self, callbacks: NativeTuiCallbacks) -> _Thread:
        self._callbacks = callbacks
        return self

    def destination(self, params: dict[str, Any]) -> str | None:
        """Where a request of the app takes this thread: None stays, "" is nowhere this host knows.

        Workspace roots only widen what a turn may write, so they move nothing.
        """
        environments = params.get("environments")
        named = [] if environments is None else [
            environment.get("cwd") if isinstance(environment, dict) else None for environment in environments
        ] if isinstance(environments, list) else [None]
        if params.get("cwd") is not None:
            named.append(params["cwd"])
        if any(not isinstance(cwd, str) or not cwd for cwd in named):
            return ""
        others = [cwd for cwd in named if not _same_directory(cwd, self.cwd)]
        if not others:
            return None
        return others[0] if all(_same_directory(cwd, others[0]) for cwd in named) else ""

    def moved(self, cwd: str) -> dict[str, Any]:
        """This thread's selection in another directory, with the access Codex last reported."""
        access = self.channel.access if self.channel is not None else ""
        known = access_result(access) if access in ACCESS_SANDBOX else {"approvalPolicy": None, "sandbox": None}
        return {**self.selection, **known, "cwd": cwd, "runtimeWorkspaceRoots": [cwd], "thread": {**self.selection["thread"], "cwd": cwd, "turns": []}}

    # On a connection -----------------------------------------------------

    def attach(self, connection: _Connection, result: dict[str, Any], thread: dict[str, Any]) -> None:
        # A fresh channel: answers to an earlier connection's requests are not its own.
        assert self._callbacks is not None
        self.connection = connection
        self.selection = result
        self.channel = NativeTuiChannel(self, self._callbacks)
        self.channel.experimental = connection.experimental
        self.channel.confirm(self.channel.epoch, result, thread)

    def detach(self) -> None:
        """The proxy went away. The lease is suspended and nothing is sent again."""
        self.connection = None
        if self.channel is not None:
            self.channel.retire(disconnected=True)

    def close(self) -> None:
        self.connection = None
        if self.channel is not None:
            self.channel.retire()
        # Closing joins the link's thread; the connection must keep reading.
        Thread(target=self._close, name="deskhelm-codex-desktop-close", daemon=True).start()

    def _close(self) -> None:
        self.driver.close()
        self.link.close()

    # NativeTuiSender -----------------------------------------------------

    def send_message(self, message: dict[str, Any]) -> None:
        connection = self.connection
        if connection is None or not connection.alive:
            raise ControlUndelivered("the Codex desktop app is not connected")
        connection.send({"type": "request", "message": message})

    # TuiApprovalProxy ----------------------------------------------------

    def start(
        self,
        on_approval_request: Callable[[ProxiedApprovalRequest], None],
        on_approval_resolved: Callable[[str, ResolvedBy], None],
        on_thread_resumed: Callable[[str | None], None],
    ) -> None:
        self._requested, self._resolved = on_approval_request, on_approval_resolved

    def resolve_approval(
        self, token: str, decision: str, *, receipt: Future[EffectOutcome] | None = None
    ) -> None:
        if not isinstance(token, str) or not token.strip():
            raise ValueError("approval token must not be empty")
        if decision not in {"accept", "decline"}:
            raise ValueError("unsupported approval decision")
        self._decide(token, decision, receipt)

    def resolve_input(
        self, token: str, answers: dict[str, tuple[str, ...]], *, receipt: Future[EffectOutcome] | None = None
    ) -> None:
        if not isinstance(answers, dict):
            raise ControlUndelivered("Codex input requires answers by question id")
        self._decide(token, answers, receipt)

    def _decide(
        self, token: str, response: str | dict[str, tuple[str, ...]], receipt: Future[EffectOutcome] | None
    ) -> None:
        connection = self.connection
        if connection is None:
            raise ControlUndelivered("the Codex desktop app is not connected")
        connection.decide(self, token, response, receipt)

    def requested(self, request: ProxiedApprovalRequest) -> None:
        if self._requested is not None:
            self._requested(request)

    def resolved(self, token: str, by: ResolvedBy) -> None:
        if self._resolved is not None:
            try:
                self._resolved(token, by)
            except Exception:
                pass


class _Connection:
    """One deskhelm-codex proxy, which is one app-server process of the app."""

    def __init__(self, host: CodexDesktopHost, sock: socket.socket) -> None:
        self.host = host
        self.sock = sock
        self.alive = True
        self.instance = ""
        self.experimental = False
        self.runtime_version = "codex-desktop"
        self.threads: dict[str, _Thread] = {}
        self._returning: dict[str, _Thread] = {}
        self._lock = Lock()
        self._requests: dict[tuple[str, str], _Request] = {}
        self._tokens: dict[str, _Request] = {}
        self._awaiting: dict[int, _Request] = {}
        self._decisions: Queue[_Request] = Queue(_MAX_DECISIONS)
        self._seq = 0

    def run(self) -> None:
        buffer = bytearray()
        try:
            while not self.host.stopping.is_set():
                readable, _, _ = select.select([self.sock], [], [], _POLL_SECONDS)
                if readable:
                    data = self.sock.recv(65536)
                    if not data:
                        return
                    buffer.extend(data)
                    while (index := buffer.find(b"\n")) >= 0:
                        line = bytes(buffer[:index])
                        del buffer[: index + 1]
                        self._handle(json.loads(line))
                    if len(buffer) > _MAX_ENVELOPE_BYTES:
                        return
                self._drain()
                self._expire()
                for thread in tuple(self.threads.values()):
                    if thread.channel is not None:
                        thread.channel.flush()
        except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
            # A proxy that misbehaves loses this host, never the app.
            self.host.note(f"the connection to the app failed: {type(error).__name__}")
        finally:
            self._lost()

    def send(self, envelope: dict[str, Any]) -> None:
        self.sock.sendall(json.dumps(envelope, ensure_ascii=False, separators=(",", ":")).encode("utf-8") + b"\n")

    # Envelopes -----------------------------------------------------------

    def _handle(self, envelope: dict[str, Any]) -> None:
        kind = envelope["type"]
        if kind == "hello":
            self._hello(envelope)
        elif kind == "thread":
            self._open(envelope["result"])
        elif kind == "ready":
            # What the proxy did not name again is no longer open.
            returning, self._returning = self._returning, {}
            for thread in returning.values():
                thread.close()
        elif kind == "answered":
            self._acknowledged(envelope["seq"], envelope["written"] is True)
        elif kind == "message":
            message = envelope["message"]
            if envelope["from"] == "app":
                self._from_app(message)
            elif not envelope.get("digest"):
                self._from_codex(message)

    def _hello(self, envelope: dict[str, Any]) -> None:
        instance = envelope["instance"]
        if not isinstance(instance, str) or not instance or len(instance) > 64 or envelope["version"] != 1:
            raise ValueError("unsupported proxy")
        if self.instance and instance != self.instance:
            raise ValueError("the proxy changed")
        if not self.instance:
            self.instance = instance
            self._returning = self.host.returning(instance)
        self.experimental = envelope.get("experimentalApi") is True
        agent = envelope.get("userAgent")
        version = _VERSION.search(agent) if isinstance(agent, str) else None
        if version is not None:
            self.runtime_version = f"codex-cli {version[0]}"
        for thread in self.threads.values():
            if thread.channel is not None:
                thread.channel.experimental = self.experimental

    def _open(self, result: object) -> None:
        if not self.instance or not isinstance(result, dict):
            raise ValueError("thread before hello")
        selected = _selected_thread(result, "")
        if selected is None:
            return
        thread_id, cwd = selected["id"], selected.get("cwd")
        eligible = (
            user_thread(selected) and isinstance(cwd, str) and Path(cwd).is_absolute() and str(Path(cwd)) == cwd
            and result.get("cwd", cwd) == cwd
        )
        current = self.threads.get(thread_id)
        if current is not None:
            if eligible and _same_directory(current.cwd, cwd):
                # The app resumed a thread it already had open; its session stays.
                return
            self._retire(current, "the app opened its thread elsewhere")
        returning = self._returning.pop(thread_id, None)
        if returning is not None and (not eligible or not _same_directory(returning.cwd, cwd)):
            returning.close()
            returning = None
        if not eligible or (returning is None and len(self.threads) >= _MAX_THREADS):
            self.host.note("a thread of the app is not shared: " + ("too many are open" if eligible else "not a user thread in one directory"))
            return
        thread = returning or self.host.create(thread_id, cwd, self.runtime_version)
        self.threads[thread_id] = thread
        thread.attach(self, result, selected)

    def _from_codex(self, message: dict[str, Any]) -> None:
        method, params = message.get("method"), message.get("params")
        if method is None:
            for thread in tuple(self.threads.values()):
                if thread.channel is not None and thread.channel.native_response(message) is None:
                    return
            return
        if "id" in message:
            self._server_request(message, method, params)
            return
        if method == _SERVER_REQUEST_RESOLVED:
            if isinstance(params, dict):
                self._server_resolved(params.get("requestId"))
            return
        status = params.get("status") if isinstance(params, dict) else None
        unloaded = method == "thread/closed" or (
            method == "thread/status/changed" and isinstance(status, dict) and status.get("type") == "notLoaded"
        )
        for thread in tuple(self.threads.values()):
            if thread.channel is None:
                continue
            if unloaded and thread.channel.matches(params):
                self._retire(thread, "Codex unloaded its thread")
            else:
                thread.channel.notify(message)

    def _from_app(self, message: dict[str, Any]) -> None:
        method, params = message.get("method"), message.get("params")
        if method is None:
            self._native_answer(message)
            return
        for thread in tuple(self.threads.values()):
            if thread.channel is None or not thread.channel.matches(params):
                continue
            if method in ("thread/unsubscribe", "thread/archive"):
                self._retire(thread, f"the app sent {method}")
            elif method in ("turn/start", "thread/settings/update"):
                cwd = thread.destination(params)
                if cwd is None:
                    continue
                self._retire(thread, f"{method} named another directory" if cwd else f"{method} named no single directory")
                if cwd:
                    # A project is part of a session's identity, so the thread goes on as a new one.
                    self._open(thread.moved(str(Path(cwd))))

    def _retire(self, thread: _Thread, why: str) -> None:
        self.host.note(f"a session ended: {why}")
        self.threads.pop(thread.thread_id, None)
        with self._lock:
            for request in tuple(self._requests.values()):
                if request.thread is thread:
                    if request.state == "written":
                        # Its acknowledgement still completes the receipt.
                        request.thread = None
                    else:
                        self._forget(request)
        thread.close()

    # Requests both sides may answer --------------------------------------

    def _server_request(self, message: dict[str, Any], method: object, params: object) -> None:
        if (method != _USER_INPUT_METHOD and method not in _APPROVAL_METHODS) or not isinstance(params, dict):
            return
        thread = next((t for t in self.threads.values() if t.channel is not None and t.channel.matches(params)), None)
        if thread is None or thread.channel is None:
            return
        try:
            rpc_id = _rpc_id(message.get("id"))
        except ValueError:
            return
        pending = _pending_request(
            rpc_id, method, params, _APPROVAL_TIMEOUT_MS, int(time.time() * 1000), native_epoch=thread.channel.epoch,
        )
        if pending is None:
            return
        token = f"codex-desktop:{uuid.uuid4().hex}"
        request = _Request(thread, replace(pending, token=token))
        with self._lock:
            # Past the bound a request stays answerable in the app alone.
            if pending.rpc_key in self._requests or len(self._requests) >= _MAX_PENDING:
                return
            self._requests[pending.rpc_key] = self._tokens[token] = request
        try:
            thread.requested(ProxiedApprovalRequest(token, rpc_id, method, params, pending.expires_at))
        except Exception:
            self._end(request, ResolvedBy.CANCELLED)

    def decide(
        self, thread: _Thread, token: str, response: str | dict[str, tuple[str, ...]],
        receipt: Future[EffectOutcome] | None,
    ) -> None:
        """Queue a surface's answer. Any thread may call this."""
        with self._lock:
            request = self._tokens.get(token)
            if (
                request is None or request.state != "open" or request.thread is not thread or not self.alive
                or request.pending.expires_at <= int(time.time() * 1000)
            ):
                raise ControlUndelivered("the Codex request is no longer pending")
            result = _response_result(request.pending, response)
            channel = thread.channel
            if channel is None or not channel.accepts(request.pending.native_epoch):
                raise ControlUndelivered("the Codex request belongs to an earlier selection")
            try:
                self._decisions.put_nowait(request)
            except Full as error:
                raise ControlUndelivered("too many Codex answers are waiting") from error
            request.state, request.result, request.receipt = "queued", result, receipt

    def _drain(self) -> None:
        while True:
            try:
                request = self._decisions.get_nowait()
            except Empty:
                return
            with self._lock:
                receipt = request.receipt
                if request.state != "queued":
                    # The app answered while this waited.
                    if receipt is not None and receipt.set_running_or_notify_cancel():
                        receipt.set_result(EffectOutcome.UNDELIVERED)
                    continue
                if receipt is not None and not receipt.set_running_or_notify_cancel():
                    # The lease changed before the write. The app can still decide.
                    request.state, request.result, request.receipt = "open", None, None
                    continue
                self._seq += 1
                seq = self._seq
                self._awaiting[seq] = request
                request.state = "written"
            # From here only the proxy knows whether codex received it.
            self.send({"type": "answer", "seq": seq, "id": request.pending.rpc_id, "result": request.result})

    def _acknowledged(self, seq: object, written: bool) -> None:
        with self._lock:
            request = self._awaiting.pop(seq, None)  # type: ignore[arg-type]
            if request is None:
                return
            receipt, request.receipt = request.receipt, None
            ended: ResolvedBy | None = None
            if not written:
                # The app's answer reached codex first.
                self._forget(request)
                ended = request.native or ResolvedBy.CANCELLED
            elif request.resolved:
                self._forget(request)
                ended = ResolvedBy.DESKHELM
            else:
                request.state = "accepted"
        if receipt is not None:
            receipt.set_result(EffectOutcome.ACCEPTED if written else EffectOutcome.UNDELIVERED)
        if ended is not None and request.thread is not None:
            request.thread.resolved(request.pending.token, ended)

    def _native_answer(self, message: dict[str, Any]) -> None:
        try:
            rpc_key = _rpc_key(_rpc_id(message.get("id")))
        except ValueError:
            return
        by = ResolvedBy.NATIVE if isinstance(message.get("result"), dict) and "error" not in message else ResolvedBy.CANCELLED
        with self._lock:
            request = self._requests.get(rpc_key)
            if request is None:
                return
            if request.state == "written":
                request.native = by
                return
        self._end(request, by)

    def _server_resolved(self, rpc_id: object) -> None:
        try:
            rpc_key = _rpc_key(_rpc_id(rpc_id))
        except ValueError:
            return
        with self._lock:
            request = self._requests.get(rpc_key)
            if request is None:
                return
            if request.state == "written":
                request.resolved = True
                return
            by = ResolvedBy.DESKHELM if request.state == "accepted" else ResolvedBy.CANCELLED
        self._end(request, by)

    def _expire(self) -> None:
        now = int(time.time() * 1000)
        with self._lock:
            expired = [r for r in self._requests.values() if r.state in ("open", "accepted") and r.pending.expires_at <= now]
        for request in expired:
            self._end(request, ResolvedBy.EXPIRED)

    def _forget(self, request: _Request) -> None:
        if self._requests.get(request.pending.rpc_key) is request:
            del self._requests[request.pending.rpc_key]
        self._tokens.pop(request.pending.token, None)
        if request.state != "written":
            request.state = "gone"

    def _end(self, request: _Request, by: ResolvedBy) -> None:
        with self._lock:
            self._forget(request)
        if request.thread is not None:
            request.thread.resolved(request.pending.token, by)

    # Loss ----------------------------------------------------------------

    def _lost(self) -> None:
        with self._lock:
            self.alive = False
            requests = tuple(self._requests.values()) + tuple(
                request for request in self._awaiting.values() if self._requests.get(request.pending.rpc_key) is not request
            )
            self._requests.clear()
            self._tokens.clear()
            self._awaiting.clear()
        for request in requests:
            receipt = request.receipt
            if receipt is not None:
                try:
                    if request.state == "written":
                        # It was written and never acknowledged: the outcome is unknown.
                        receipt.set_exception(ConnectionError("the Codex desktop proxy went away"))
                    else:
                        receipt.cancel()
                except InvalidStateError:
                    pass
            if request.thread is not None:
                request.thread.resolved(request.pending.token, ResolvedBy.CANCELLED)
        try:
            self.sock.close()
        except OSError:
            pass
        threads, self.threads = self.threads, {}
        for thread in self._returning.values():
            thread.close()
        self._returning = {}
        for thread in threads.values():
            thread.detach()
        self.host.left(self, threads)


class CodexDesktopHost:
    def __init__(
        self, bridge: Path, endpoint: Path, *, start_bridge: bool = True, return_seconds: float = _RETURN_SECONDS,
    ) -> None:
        self.bridge = bridge
        self.endpoint = endpoint
        self.stopping = Event()
        self._start_bridge = start_bridge
        self._return_seconds = return_seconds
        self._lock = Lock()
        self._connections: set[_Connection] = set()
        self._suspended: dict[str, tuple[float, dict[str, _Thread]]] = {}
        self._listener: LocalListener | None = None
        self._lock_fd: int | None = None
        self._threads: list[Thread] = []
        # Why sessions come and go, without content, paths or ids.
        self.note: Callable[[str], None] = lambda text: None

    def start(self) -> None:
        self.endpoint.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        try:
            self._lock_fd = lock_file(self.endpoint.with_name(self.endpoint.name + ".lock"), seconds=1)
        except BlockingIOError as error:
            raise RuntimeError("another Codex desktop host already runs") from error
        listener = LocalListener(self.endpoint, _MAX_CONNECTIONS)
        listener.socket.settimeout(0.1)
        self._listener = listener
        worker = Thread(target=self._accept, name="deskhelm-codex-desktop", daemon=True)
        self._threads.append(worker)
        worker.start()

    def close(self) -> None:
        if self.stopping.is_set():
            return
        self.stopping.set()
        if self._listener is not None:
            self._listener.close()
        for thread in self._threads:
            thread.join(timeout=2)
        with self._lock:
            suspended, self._suspended = self._suspended, {}
        for _, threads in suspended.values():
            for thread in threads.values():
                thread._close()
        self.endpoint.unlink(missing_ok=True)
        if self._lock_fd is not None:
            os.close(self._lock_fd)
            self._lock_fd = None

    # For connections -----------------------------------------------------

    def create(self, thread_id: str, cwd: str, runtime_version: str) -> _Thread:
        # Only the first session may start a Bridge; one that stops later stays stopped.
        if self._start_bridge:
            self._start_bridge = False
            try:
                ensure_bridge(self.bridge)
            except (OSError, RuntimeError) as error:
                print(f"deskhelm codex desktop: {error}", file=sys.stderr, flush=True)
        return _Thread(self, thread_id, cwd, runtime_version)

    def returning(self, instance: str) -> dict[str, _Thread]:
        with self._lock:
            return self._suspended.pop(instance, (0.0, {}))[1]

    def left(self, connection: _Connection, threads: dict[str, _Thread]) -> None:
        with self._lock:
            self._connections.discard(connection)
            if threads and connection.instance and not self.stopping.is_set():
                self._suspended[connection.instance] = (time.monotonic() + self._return_seconds, threads)
                return
        for thread in threads.values():
            thread._close()

    def _accept(self) -> None:
        listener = self._listener
        assert listener is not None
        while not self.stopping.is_set():
            self._give_up()
            try:
                peer, _ = listener.socket.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            worker = Thread(target=self._serve, args=(peer,), name="deskhelm-codex-desktop-proxy", daemon=True)
            self._threads = [thread for thread in self._threads if thread.is_alive()] + [worker]
            worker.start()

    def _serve(self, peer: socket.socket) -> None:
        connection = _Connection(self, peer)
        with self._lock:
            admitted = len(self._connections) < _MAX_CONNECTIONS
            if admitted:
                self._connections.add(connection)
        assert self._listener is not None
        if not admitted or not self._listener.admit(peer, _IO_SECONDS):
            peer.close()
            with self._lock:
                self._connections.discard(connection)
            return
        peer.settimeout(_IO_SECONDS)
        connection.run()

    def _give_up(self) -> None:
        """End the sessions whose proxy did not return in time."""
        now = time.monotonic()
        with self._lock:
            late = [instance for instance, (deadline, _) in self._suspended.items() if deadline <= now]
            gone = [self._suspended.pop(instance)[1] for instance in late]
        for threads in gone:
            for thread in threads.values():
                thread.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m deskhelm_codex_adapter.desktop_host",
        description="Share the threads open in the Codex desktop app with DeskHelm.",
    )
    parser.add_argument("--socket", type=Path, default=None, help="the Bridge to join")
    parser.add_argument("--endpoint", type=Path, default=None, help=argparse.SUPPRESS)
    parser.add_argument("--no-bridge", action="store_true", help="never start a Bridge")
    args = parser.parse_args(argv)
    for path in (args.socket, args.endpoint):
        if path is not None and not path.is_absolute():
            parser.error("paths must be absolute")
    host = CodexDesktopHost(
        args.socket or default_socket_path(), args.endpoint or default_endpoint(), start_bridge=not args.no_bridge,
    )
    try:
        host.start()
    except (OSError, RuntimeError) as error:
        print(f"deskhelm codex desktop: {error}", file=sys.stderr)
        return 1
    host.note = lambda text: print(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {text}", file=sys.stderr, flush=True)
    signal.signal(signal.SIGTERM, lambda *_: host.stopping.set())
    print("deskhelm codex desktop: waiting for the Codex app", file=sys.stderr, flush=True)
    try:
        while not host.stopping.wait(0.5):
            pass
    except KeyboardInterrupt:
        pass
    host.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
