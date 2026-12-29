"""The terminal dashboard on protocol v2 (ADR 0043).

One operator connection through deskhelm_client. Pending approvals come from
the console projection, so they survive a reconnect; a dropped Bridge shows a
notice instead of ending the dashboard. Recent activity is the session's
transcript (ADR 0044), so a streamed reply is one line, not its fragments.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import os
from pathlib import Path
import select
import sys
import termios
from threading import Event, Lock
import time
import tty
from typing import Any, Protocol

from deskhelm_client import (
    BridgeClient,
    CommandResult,
    ConsoleChange,
    ConsoleState,
    activity_text,
    agent_label,
    outcome_text,
    resolution_text,
    result_text,
    tool_status_text,
    tool_text,
)
from deskhelm_client.transcript import Transcript
from deskhelm_client.texts import QUEUE_TEXT, presence_only
from deskhelm_protocol import SessionKey
from deskhelm_protocol.language import tr

MAX_DETAIL_EVENTS = 8
MAX_DETAIL_CHARS = 160
# More than the Bridge's session limit.
MAX_TRANSCRIPTS = 64
HELP = tr("j/k 移动 · f 聚焦 · i 中断 · a 批准 · r 拒绝 · q 退出")
PRESENCE_HELP = tr("j/k 移动 · q 退出")
PRESENCE_HINT = tr("请在原生终端查看对话或继续操作。")


class _Client(Protocol):
    connected: bool

    def console(self) -> ConsoleState: ...

    def command(self, kind: str, session: SessionKey, payload: dict[str, Any] | None = None) -> CommandResult: ...


@dataclass(slots=True)
class DashboardState:
    cursor: int = 0
    notice: str = ""
    transcripts: dict[SessionKey, Transcript] = field(default_factory=dict)


def item_line(item: dict[str, Any], speaker: str) -> str:
    """One transcript item as one line of recent activity."""
    kind = item["type"]
    if kind == "message":
        who = {"user": tr("你"), "system": tr("系统")}.get(item["role"], speaker)
        return f"{who}：{' '.join(item['text'].split())}{' …' if item['streaming'] else ''}"
    if kind == "tool":
        state = tool_status_text(item)
        return " ".join(part for part in (tool_text(item["kind"]), " ".join(item["title"].split()), "·", state) if part)
    if kind == "approval":
        ended = resolution_text(item)
        detail = " ".join(item.get("detail", "").split())
        return tr("批准请求：{summary}", summary=item['summary']) + (tr("：{detail}", detail=detail) if detail else "") + (f" · {ended}" if ended else "")
    if kind == "input":
        asked = " / ".join(" ".join(question["title"].split()) for question in item.get("questions") or [])
        ended = resolution_text(item)
        answers = "；".join(" ".join(answer.split()) for items in (item.get("answers") or {}).values() for answer in items)
        return (tr("提问：{prompt}", prompt=asked or item['prompt']) + (f" · {ended}" if ended else "")
                + (f"：{answers}" if ended and answers else ""))
    if kind == "queued":
        state = QUEUE_TEXT.get(item["outcome"] if item["status"] == "failed" else "queued", "")
        return tr("你：{said} · {state}", said=' '.join(item['text'].split()), state=state)
    return outcome_text({"status": item["status"], "failure": item["code"] or None})


class Dashboard:
    def __init__(self, client: _Client) -> None:
        self.client = client
        self.state = DashboardState()
        self.dirty = Event()
        self._lock = Lock()

    # Bridge callbacks --------------------------------------------------

    def on_console(self, change: ConsoleChange) -> None:
        with self._lock:
            if change.restarted:
                self.state.transcripts.clear()
                self.state.notice = tr("Bridge 已重启，更早的活动不会补上")
            for key in [key for key in self.state.transcripts if key not in change.state.sessions]:
                del self.state.transcripts[key]
            for key, view in change.state.sessions.items():
                if view.get("lifecycle") == "disconnected" and key in self.state.transcripts:
                    self.state.transcripts[key].settle()
        self.dirty.set()

    def on_interaction(self, event: dict[str, Any], replay: bool) -> None:
        try:
            key = SessionKey.from_dict(event)
        except ValueError:
            return
        if "agent_ref" in event:
            # A subagent's activity is not the session's (ADR 0074).
            return
        view = self.client.console().sessions.get(key)
        with self._lock:
            transcript = self.state.transcripts.get(key)
            if transcript is None:
                if len(self.state.transcripts) >= MAX_TRANSCRIPTS:
                    return
                transcript = self.state.transcripts[key] = Transcript(max_items=MAX_DETAIL_EVENTS)
            changed = transcript.apply(event)
            if view is not None and view.get("lifecycle") == "disconnected":
                changed += transcript.settle()
        if changed:
            self.dirty.set()

    def on_connection(self, connected: bool) -> None:
        with self._lock:
            if not connected:
                self.state.notice = result_text("bridge_unavailable")
            elif self.state.notice == result_text("bridge_unavailable"):
                self.state.notice = ""
        self.dirty.set()

    # Keys --------------------------------------------------------------

    def rows(self) -> list[tuple[SessionKey, dict[str, Any]]]:
        sessions = self.client.console().sessions
        return sorted(sessions.items(), key=lambda item: (item[0].project_id, item[0].agent_id, item[0].session_id))

    def handle_key(self, key: bytes) -> bool:
        """Apply one key; False means quit."""
        if key in {b"q", b"Q", b"\x03"}:
            return False
        rows = self.rows()
        with self._lock:
            if rows:
                self.state.cursor = min(self.state.cursor, len(rows) - 1)
            cursor = self.state.cursor
        if key in {b"j", b"\x1b[B"} and rows:
            with self._lock:
                self.state.cursor = min(cursor + 1, len(rows) - 1)
        elif key in {b"k", b"\x1b[A"} and rows:
            with self._lock:
                self.state.cursor = max(cursor - 1, 0)
        elif key.lower() in {b"f", b"i", b"a", b"r"} and rows:
            target, view = rows[cursor]
            if presence_only(view):
                self._say(PRESENCE_HINT)
            elif key.lower() == b"f":
                self._send("focus", target)
            elif key.lower() == b"i":
                self._send("interrupt", target)
            else:
                self._decide("approve" if key.lower() == b"a" else "reject", target)
        elif key == b"?":
            self._say(PRESENCE_HELP if rows and presence_only(rows[cursor][1]) else HELP)
        self.dirty.set()
        return True

    def _decide(self, kind: str, target: SessionKey) -> None:
        tickets = self.client.console().approvals(target)
        if not tickets:
            self._say(tr("这个会话没有等待批准的请求"))
            return
        if len(tickets) > 1:
            self._say(tr("这个会话有 {n} 条请求，先处理第一条", n=len(tickets)))
        self._send(kind, target, {"approval_id": tickets[0]["approval_id"]})

    def _send(self, kind: str, target: SessionKey, payload: dict[str, Any] | None = None) -> None:
        result = self.client.command(kind, target, payload)
        self._say(result_text(result.code))

    def _say(self, notice: str) -> None:
        with self._lock:
            self.state.notice = notice

    # Rendering ---------------------------------------------------------

    def render(self, *, now_ms: int | None = None) -> list[str]:
        now = int(time.time() * 1000) if now_ms is None else now_ms
        console = self.client.console()
        rows = self.rows()
        with self._lock:
            cursor = min(self.state.cursor, len(rows) - 1) if rows else 0
            notice = self.state.notice
            transcript = self.state.transcripts.get(rows[cursor][0]) if rows else None
            items = transcript.items() if transcript else []
        observed = bool(rows) and presence_only(rows[cursor][1])
        lines = [f"DeskHelm Dashboard · {PRESENCE_HELP if observed else HELP}", ""]
        lines.append(tr("会话") + ("" if self.client.connected else tr("（未连上 Bridge）")))
        if not rows:
            lines.append(tr("  （没有会话）"))
        for index, (key, view) in enumerate(rows):
            marker = ">" if index == cursor else " "
            is_observed = presence_only(view)
            focus = "*" if not is_observed and key == console.focus else " "
            runtime = (view.get("runtime") or {}).get("runtime_name", "")
            pending = 0 if is_observed else len(console.approvals(key, now_ms=now))
            badge = tr("  待批准 {pending}", pending=pending) if pending else ""
            identity = f"  {key.session_id[-8:]}" if is_observed else ""
            lines.append(f"{marker}{focus} {key.project_id[:20]:<20} {key.agent_id[:10]:<10} {runtime[:16]:<16} {activity_text(view)}{identity}{badge}")
        lines.extend(["", tr("选中")])
        if not rows:
            lines.append(tr("  无"))
        else:
            key, view = rows[cursor]
            runtime = view.get("runtime") or {}
            lines.append(f"  {key.agent_id} / {key.session_id} / {key.project_id}")
            lines.append(f"  {runtime.get('runtime_name', '')} {runtime.get('runtime_version', '')}".rstrip())
            if observed:
                lines.append(f"  {PRESENCE_HINT}")
            else:
                outcome = outcome_text(view.get("last_outcome"))
                if outcome:
                    lines.append(tr("  上一轮：{outcome}", outcome=outcome))
                for ticket in view.get("approvals", []):
                    remaining = max(0, (int(ticket.get("expires_at", 0)) - now) // 1000)
                    how = tr("可在这里处理") if ticket.get("answerable") else tr("请在 Agent 里处理")
                    lines.append(tr("  {kind}（{remaining} 秒，{how}）：{summary}", kind=ticket.get('kind'), remaining=remaining, how=how, summary=ticket.get('summary', '')[:MAX_DETAIL_CHARS]))
                lines.append(tr("  最近活动："))
                speaker = agent_label(key.agent_id, runtime.get("runtime_name", ""))
                recent = [item_line(item, speaker)[:MAX_DETAIL_CHARS] for item in items] or [tr("（打开后还没有活动）")]
                lines.extend(f"    {entry}" for entry in recent)
        if notice:
            lines.extend(["", tr("提示：{notice}", notice=notice)])
        return lines


def run_dashboard(socket_path: Path, *, client_id: str = "deskhelm-dashboard") -> int:
    if not sys.stdin.isatty() or not sys.stdout.isatty():
        print("deskhelm dashboard: needs an interactive terminal", file=sys.stderr)
        return 2
    holder: dict[str, Dashboard] = {}
    client = BridgeClient(
        socket_path,
        client_id=client_id,
        interaction=True,
        on_console=lambda change: holder["dashboard"].on_console(change),
        on_interaction=lambda event, replay: holder["dashboard"].on_interaction(event, replay),
        on_connection=lambda connected: holder["dashboard"].on_connection(connected),
    )
    dashboard = holder["dashboard"] = Dashboard(client)
    descriptor = sys.stdin.fileno()
    original = termios.tcgetattr(descriptor)
    client.start()
    try:
        tty.setcbreak(descriptor)
        dashboard.dirty.set()
        last_render = 0.0
        while True:
            readable, _, _ = select.select([sys.stdin], [], [], 0.25)
            if readable and not dashboard.handle_key(os.read(descriptor, 8)):
                return 0
            # Approval timers tick once a second even without Bridge changes.
            if dashboard.dirty.is_set() or time.monotonic() - last_render >= 1.0:
                dashboard.dirty.clear()
                sys.stdout.write("\033[2J\033[H" + "\n".join(dashboard.render()) + "\n")
                sys.stdout.flush()
                last_render = time.monotonic()
    finally:
        termios.tcsetattr(descriptor, termios.TCSADRAIN, original)
        client.close()
        sys.stdout.write("\033[0m\033[2J\033[H")
        sys.stdout.flush()
