"""Publish only the existence of native Linux terminal sessions."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from threading import Event
from time import monotonic
from uuid import UUID

from deskhelm_protocol import (
    ApprovalOverflow, ApprovalSupport, CapabilityMatrix, EffectOutcome, FactKind, InputSupport,
    RuntimeIdentity, SessionKey,
)

from .driver import SessionState
from .link import BridgeLink

POLL_SECONDS = 4
UNAVAILABLE_GRACE = 20
MAX_OBSERVED = 12


class Presence:
    capabilities = CapabilityMatrix(
        version=1, steer=False, interrupt=False,
        approvals=ApprovalSupport.NONE, approval_overflow=ApprovalOverflow.NATIVE_UI,
        user_input=InputSupport.NONE, resume=False, presence_only=True,
    )

    def __init__(self, vendor: str, info: dict[str, str] | None = None) -> None:
        self.info = info
        self.runtime = RuntimeIdentity("native-presence", "1", vendor, "unknown")

    def state(self, on_capture: Callable[[], None] | None = None) -> SessionState:
        if on_capture:
            on_capture()
        return SessionState(session_info=self.info)

    def perform(self, kind, payload) -> EffectOutcome:
        return EffectOutcome.UNSUPPORTED


class NativeSessions:
    def __init__(self, socket_path: Path, sources: dict[str, Callable], link_factory=BridgeLink):
        self.socket_path = socket_path
        self.sources = sources
        self.link_factory = link_factory
        self.leases: dict[SessionKey, BridgeLink] = {}
        self.last_seen: dict[str, tuple[float, set[SessionKey]]] = {}

    def refresh(self) -> None:
        desired = set()
        descriptions = {}
        for vendor, discover in self.sources.items():
            try:
                rows = discover()
            except (OSError, ValueError, RuntimeError):
                rows = None
            if rows is None:
                seen, keys = self.last_seen.get(vendor, (0, set()))
                if monotonic() - seen < UNAVAILABLE_GRACE:
                    desired.update(keys)
                continue
            keys = set()
            for native_id, project, *details in rows:
                if not isinstance(project, str) or not project or project in (".", "..") or "/" in project or not project.isprintable():
                    continue
                if not isinstance(native_id, str):
                    continue
                # A vendor UUID identifies a thread. A terminal key stays
                # with the running TUI even when its user selects another thread.
                prefix = next((p for p in ("terminal-", "background-") if native_id.startswith(p)), "")
                try:
                    session_id = str(UUID(native_id.removeprefix(prefix)))
                except ValueError:
                    continue
                key = SessionKey(vendor, (prefix or "native-") + session_id, project.strip()[:256] or vendor)
                keys.add(key)
                if details:
                    descriptions[key] = details[0]
            self.last_seen[vendor] = (monotonic(), keys)
            desired.update(keys)

        for key in self.leases.keys() & descriptions.keys():
            link = self.leases[key]
            info = descriptions[key]
            if link.driver.info != info:
                link.driver.info = info
                link.emit(FactKind.SESSION_INFO, content=info)
        for key in self.leases.keys() - desired:
            self.leases.pop(key).close()
        for key in sorted(desired - self.leases.keys(), key=lambda k: (k.agent_id, k.session_id, k.project_id)):
            if len(self.leases) >= MAX_OBSERVED:
                break
            driver = Presence(key.agent_id, descriptions.get(key))
            link = self.link_factory(self.socket_path, key, driver, capture_state=driver.state,
                                     client_id=f"discover-{key.agent_id}-{key.session_id}")
            self.leases[key] = link
            link.start()

    def run(self, stop: Event) -> None:
        try:
            while not stop.is_set():
                self.refresh()
                stop.wait(POLL_SECONDS)
        finally:
            for link in self.leases.values():
                link.close()
            self.leases.clear()


def native_sources() -> dict[str, Callable]:
    from deskhelm_acp_adapter.discovery import discover as grok
    from deskhelm_claude_adapter.discovery import discover as claude
    from deskhelm_codex_adapter.discovery import discover as codex

    return {"codex": codex, "claude": claude, "grok": grok}
