"""The subagents a driver has seen, as the ``agent`` facts that describe them (ADR 0074)."""

from __future__ import annotations

from typing import Any

from deskhelm_protocol import AgentStatus, FactKind
from deskhelm_protocol.model import MAX_DETAIL_CHARS, MAX_LABEL_CHARS

from .driver import FactSink

# The Bridge keeps as many.
MAX_AGENTS = 16


def _label(text: object) -> str:
    return "".join(c for c in " ".join(text.split()) if c.isprintable())[:MAX_LABEL_CHARS] if isinstance(text, str) else ""


class Agents:
    """Called with the driver's lock held."""

    def __init__(self) -> None:
        self._known: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}

    def __contains__(self, ref: object) -> bool:
        return ref in self._known

    def update(
        self, emit: FactSink, ref: str, status: AgentStatus | None, *,
        parent: str = "", name: object = "", role: object = "", task: object = "",
    ) -> None:
        """Say what is new about a subagent. Without a status it keeps its own, or runs."""
        known = self._known.get(ref)
        if known is None:
            if status not in (None, AgentStatus.RUNNING):
                return
            if len(self._known) >= MAX_AGENTS:
                ended = (key for key, (meta, _) in self._known.items() if meta["status"] != AgentStatus.RUNNING)
                del self._known[next(ended, next(iter(self._known)))]
        meta, content = known or ({"agent_ref": ref, "status": AgentStatus.RUNNING.value}, {})
        said = {"name": _label(name), "role": _label(role), "task": task[:MAX_DETAIL_CHARS] if isinstance(task, str) else ""}
        now = (
            {**meta, **({"status": status.value} if status else {}), **({"parent_ref": parent} if parent and parent != ref else {})},
            {**content, **{key: value for key, value in said.items() if value}},
        )
        if now != known:
            self._known[ref] = now
            emit(FactKind.AGENT, *now)

    def facts(self) -> tuple[tuple[dict[str, Any], dict[str, Any]], ...]:
        """What a reopened session tells its Bridge, ended ones included."""
        return tuple(self._known.values())

    def clear(self) -> None:
        self._known.clear()
