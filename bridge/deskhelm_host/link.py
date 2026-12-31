"""The host's connection to the Bridge; the connection is the session lease."""

from __future__ import annotations

from collections import deque
from concurrent.futures import CancelledError, Future
import json
from pathlib import Path
import random
import select
import socket
import sys
from threading import Event, Lock, Thread
import time
from typing import Any, Callable

from deskhelm_protocol import (
    PROTOCOL_VERSION,
    EffectKind,
    EffectOutcome,
    FactKind,
    FrameDecoder,
    MessageType,
    SessionKey,
    WireError,
    encode_frame,
)
from deskhelm_protocol.local import connect_local

from .driver import DriverSession, SessionState

_POLL_SECONDS = 0.5
_MAX_OPENING_FACTS = 32


class LinkRefused(RuntimeError):
    def __init__(self, code: str) -> None:
        super().__init__(f"the Bridge refused this host ({code})")
        self.code = code


class BridgeLink:
    """Open one session on the Bridge and keep it open across Bridge restarts."""

    def __init__(
        self,
        socket_path: Path,
        session: SessionKey | None,
        driver: DriverSession,
        *,
        client_id: str,
        project_root: Path | None = None,
        restore_display: bool = False,
        ensure_bridge: Callable[[Path], object] | None = None,
        perform_bound: Callable[
            [SessionKey, EffectKind, dict[str, Any]], EffectOutcome | Future[EffectOutcome]
        ] | None = None,
        lease_lost: Callable[[SessionKey], None] | None = None,
        capture_state: Callable[[Callable[[], None]], SessionState] | None = None,
        reconnect_initial: float = 0.2,
        reconnect_max: float = 5.0,
        io_timeout: float = 5.0,
    ) -> None:
        self.socket_path = socket_path
        self.session = session
        self.driver = driver
        self.client_id = client_id
        self._project_root = project_root
        self._restore_display = restore_display
        self._display: deque[tuple[int, FactKind, dict, dict, int]] = deque()
        self._display_bytes = 0
        self._display_instance: str | None = None
        self.ensure_bridge = ensure_bridge
        self._perform_bound = perform_bound
        self._lease_lost = lease_lost
        self._capture_state = capture_state
        self.reconnect_initial = reconnect_initial
        self.reconnect_max = reconnect_max
        self.io_timeout = io_timeout
        self.opened = Event()
        self._stop = Event()
        self._changed = Event()
        self._paused = False
        self._lock = Lock()
        self._sock: socket.socket | None = None
        self._socket_session: SessionKey | None = None
        self._opening_facts: list[tuple[FactKind, dict[str, Any], dict[str, Any]]] | None = None
        self._opening_overflow = False
        self._seq = 0
        self._thread: Thread | None = None

    def start(self) -> None:
        self._thread = Thread(target=self._run, name="deskhelm-host-link", daemon=True)
        self._thread.start()

    def suspend(self) -> None:
        """Drop just the transport lease until the driver verifies its selection."""
        with self._lock:
            self._paused = True
            self.opened.clear()
            self._opening_facts = None
            self._changed.set()
            if self._sock is not None:
                _shutdown(self._sock)

    def bind(self, session: SessionKey | None) -> None:
        """Select the next lease. Its predecessor's receipts stay on its socket."""
        with self._lock:
            if session == self.session and not self._paused:
                return
            self._paused = False
            if session != self.session:
                self._display.clear()
                self._display_bytes = 0
                self._display_instance = None
            self.session = session
            self._opening_facts = None
            self.opened.clear()
            self._changed.set()

    def connected_session(self) -> SessionKey | None:
        with self._lock:
            if self.opened.is_set():
                return self._socket_session
            return None

    def close(self) -> None:
        self._stop.set()
        self._changed.set()
        with self._lock:
            sock = self._sock
            if sock is not None:
                try:
                    sock.sendall(encode_frame({"type": MessageType.SESSION_CLOSE.value}))
                except OSError:
                    pass
        self._drop()
        if self._thread is not None:
            self._thread.join(timeout=2)

    def emit(
        self,
        kind: FactKind,
        meta: dict[str, Any] | None = None,
        content: dict[str, Any] | None = None,
    ) -> None:
        """Send a fact. While the Bridge is unreachable facts are dropped; the
        session state is rebuilt from the driver when the session reopens."""
        if (self._project_root and kind is FactKind.MESSAGE and meta and meta.get("role") == "assistant"
                and meta.get("phase") == "complete" and content and "![" in content.get("text", "")):
            from .images import project_images
            content = project_images(content, self._project_root)
        with self._lock:
            if self._opening_facts is not None:
                if len(self._opening_facts) >= _MAX_OPENING_FACTS:
                    self._opening_overflow = True
                    self._opening_facts = None
                else:
                    self._opening_facts.append((kind, meta or {}, content or {}))
                return
            if self._sock is None or not self.opened.is_set():
                return
            self._send_fact_locked(kind, meta or {}, content or {})

    # Connection loop ---------------------------------------------------

    def _run(self) -> None:
        delay = self.reconnect_initial
        checked_bridge = False
        while not self._stop.is_set():
            sock: socket.socket | None = None
            with self._lock:
                session = None if self._paused else self.session
                self._changed.clear()
            try:
                # Only the first open may start a Bridge. A Bridge that later
                # disappears was stopped on purpose or by a crash; restarting
                # it is not a reconnecting host's decision.
                if self.ensure_bridge is not None and not checked_bridge:
                    self.ensure_bridge(self.socket_path)
                    checked_bridge = True
                if session is None:
                    self._changed.wait(_POLL_SECONDS)
                    continue
                sock = connect_local(self.socket_path, self.io_timeout)
                decoder = FrameDecoder()
                frames: deque[dict[str, Any]] = deque()
                self._open(sock, decoder, session, frames)
                delay = self.reconnect_initial
                self._serve(sock, decoder, session, frames)
            except LinkRefused as error:
                print(f"deskhelm host: {error}", file=sys.stderr)
            except (OSError, WireError, ValueError, RuntimeError):
                pass
            finally:
                self._drop()
                # A connect or handshake that failed never stored the socket.
                if sock is not None:
                    sock.close()
            # Jitter keeps many hosts from reconnecting in the same instant.
            self._changed.wait(delay * random.uniform(0.5, 1.0))
            if self._stop.is_set():
                return
            delay = min(self.reconnect_max, delay * 2)

    def _open(
        self, sock: socket.socket, decoder: FrameDecoder, session: SessionKey,
        frames: deque[dict[str, Any]],
    ) -> None:
        sock.sendall(
            encode_frame(
                {
                    "type": MessageType.HELLO.value,
                    "protocol_version": PROTOCOL_VERSION,
                    "role": "host",
                    "client_id": self.client_id,
                    **({"presence_only": True} if self.driver.capabilities.presence_only else {}),
                }
            )
        )
        hello = _expect(sock, decoder, frames, MessageType.HELLO_OK)
        if self.driver.capabilities.presence_only and hello.get("presence_only") is not True:
            raise RuntimeError("the Bridge does not support native session presence")
        if self._capture_state is None:
            state = self.driver.state()
        else:
            state = self._capture_state(lambda: self._buffer_opening_facts(session))
        opening = {
            "type": MessageType.SESSION_OPEN.value,
            "session": session.to_dict(),
            "runtime": self.driver.runtime.to_dict(),
            "capabilities": self.driver.capabilities.to_dict(),
            "open_requests": [
                {
                    "provider_ref": request.provider_ref,
                    "kind": request.kind.value,
                    "summary": request.summary,
                    "expires_at": request.expires_at,
                    "answerable": request.answerable,
                    **({"detail": request.detail} if request.detail else {}),
                    **({} if request.blocking else {"blocking": False}),
                    **({"questions": list(request.questions)} if request.questions else {}),
                }
                for request in state.open_requests
            ],
        }
        with self._lock:
            if session != self.session or self._changed.is_set() or self._stop.is_set():
                raise OSError("the binding changed before the session opened")
            sock.sendall(encode_frame(opening))
        result = _expect(sock, decoder, frames, MessageType.SESSION_OPEN_RESULT)
        if result.get("status") != "opened":
            raise LinkRefused(str(result.get("code") or "rejected"))
        with self._lock:
            self._sock, self._seq = sock, 0
            self._socket_session = session
            if session != self.session or self._changed.is_set() or self._stop.is_set():
                return
            if self._opening_overflow:
                # Snapshot again rather than replay an incomplete fact stream.
                raise OSError("too many facts arrived while the session opened")
            if state.session_info is not None:
                self._send_fact_locked(FactKind.SESSION_INFO, {}, state.session_info)
            if state.status_line is not None:
                self._send_fact_locked(FactKind.STATUS_LINE, {}, {"text": state.status_line})
            for meta, content in state.agents:
                self._send_fact_locked(FactKind.AGENT, meta, content)
            instance = hello.get("instance_id")
            if self._restore_display and instance and instance != self._display_instance:
                self._display_instance = instance
                for _, kind, meta, content, at in self._display:
                    self._send_fact_locked(kind, meta, content, restored_at=at)
            if state.catalog is not None:
                self._send_fact_locked(FactKind.CATALOG, {}, {"catalog": state.catalog})
            if state.ready:
                self._send_fact_locked(FactKind.READY, {}, {})
            if state.turn_ref:
                self._send_fact_locked(FactKind.TURN_STARTED, {"turn_ref": state.turn_ref}, {})
            if state.attention:
                self._send_fact_locked(FactKind.STATUS, {"attention": True}, {})
            for kind, meta, content in self._opening_facts or ():
                self._send_fact_locked(kind, meta, content)
            self._opening_facts = None
            self.opened.set()

    def _buffer_opening_facts(self, session: SessionKey) -> None:
        with self._lock:
            if session != self.session or self._changed.is_set() or self._stop.is_set():
                raise OSError("the binding changed before the session opened")
            self._opening_facts = []
            self._opening_overflow = False

    def _serve(
        self, sock: socket.socket, decoder: FrameDecoder, session: SessionKey,
        frames: deque[dict[str, Any]],
    ) -> None:
        while not self._stop.is_set() and not self._changed.is_set():
            if not frames:
                readable, _, _ = select.select([sock], [], [], _POLL_SECONDS)
                if not readable:
                    continue
                data = sock.recv(65536)
                if not data:
                    return
                frames.extend(decoder.feed(data))
            while frames:
                frame = frames.popleft()
                kind = frame.get("type")
                if kind == MessageType.EFFECT:
                    self._perform(sock, session, frame)
                elif kind == MessageType.ERROR:
                    raise LinkRefused(str(frame.get("code") or "error"))

    def _perform(self, sock: socket.socket, session: SessionKey, frame: dict[str, Any]) -> None:
        with self._lock:
            if self._changed.is_set() or self._sock is not sock:
                return
        effect_id = frame.get("effect_id")
        try:
            kind = EffectKind(frame.get("kind"))
            payload = frame.get("payload")
            if not isinstance(payload, dict):
                raise ValueError("effect payload must be an object")
            if self._perform_bound is not None:
                outcome = self._perform_bound(session, kind, payload)
            else:
                outcome = self.driver.perform(kind, payload)
        except ValueError:
            outcome = EffectOutcome.UNSUPPORTED
        except Exception:
            # The outcome is unknown; the Bridge reports dispatch_failed at
            # its deadline instead of guessing.
            return
        if isinstance(outcome, Future):
            outcome.add_done_callback(lambda future: self._on_effect_done(sock, effect_id, future))
        else:
            self._send_effect_result(sock, effect_id, outcome)

    def _on_effect_done(self, sock: socket.socket, effect_id: Any, future: Future[EffectOutcome]) -> None:
        try:
            outcome = future.result()
        except CancelledError:
            outcome = EffectOutcome.UNDELIVERED
        except Exception:
            return
        self._send_effect_result(sock, effect_id, outcome)

    def _send_effect_result(self, sock: socket.socket, effect_id: Any, outcome: EffectOutcome) -> None:
        result = {
            "type": MessageType.EFFECT_RESULT.value,
            "effect_id": effect_id,
            "outcome": outcome.value,
        }
        with self._lock:
            if self._sock is not sock:
                return
            try:
                sock.sendall(encode_frame(result))
            except (OSError, WireError):
                _shutdown(sock)

    def _send_fact_locked(
        self, kind: FactKind, meta: dict[str, Any], content: dict[str, Any], *, restored_at: int | None = None,
    ) -> None:
        # 只保留已完成的展示内容。原 Bridge 自己负责同实例重连的回放。
        if (self._restore_display and restored_at is None and kind in (FactKind.MESSAGE, FactKind.TOOL)
                and "agent_ref" not in meta
                and meta.get("phase") == "complete"):
            size = len(json.dumps([meta, content], ensure_ascii=False).encode())
            self._display.append((size, kind, meta, content, int(time.time() * 1000)))
            self._display_bytes += size
            while len(self._display) > 100 or self._display_bytes > 192 * 1024:
                self._display_bytes -= self._display.popleft()[0]
        sock = self._sock
        if sock is None:
            return
        self._seq += 1
        frame = {
            "type": MessageType.FACT.value,
            "seq": self._seq,
            "kind": kind.value,
            "meta": meta,
            "content": content,
            **({} if restored_at is None else {"occurred_at": restored_at}),
        }
        try:
            sock.sendall(encode_frame(frame))
        except (OSError, WireError):
            _shutdown(sock)

    def _drop(self) -> None:
        with self._lock:
            sock, self._sock = self._sock, None
            previous, self._socket_session = self._socket_session, None
            retired = previous != self.session and not self._stop.is_set()
            self._opening_facts = None
            self._opening_overflow = False
            self.opened.clear()
        if sock is not None:
            if retired:
                try:
                    sock.sendall(encode_frame({"type": MessageType.SESSION_CLOSE.value}))
                except OSError:
                    pass
            _shutdown(sock)
            sock.close()
        # Drivers may take their own locks and complete futures that call back
        # into this link. Fence unsent work before opening the next socket.
        if previous is not None and self._lease_lost is not None and not retired and not self._stop.is_set():
            self._lease_lost(previous)


def _expect(
    sock: socket.socket, decoder: FrameDecoder, frames: deque[dict[str, Any]], kind: MessageType
) -> dict[str, Any]:
    while True:
        if not frames:
            data = sock.recv(65536)
            if not data:
                raise OSError("the Bridge closed the connection")
            frames.extend(decoder.feed(data))
        while frames:
            frame = frames.popleft()
            if frame.get("type") == MessageType.ERROR:
                raise LinkRefused(str(frame.get("code") or "error"))
            if frame.get("type") == kind:
                return frame


def _shutdown(sock: socket.socket) -> None:
    try:
        sock.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
