"""Drive the web page in Chrome against a real Bridge and scripted sessions.

From the repository root:

    uv run --locked --with playwright python tools/check-web-page.py \\
        [--chrome /usr/bin/google-chrome] [--screenshots DIR]

It starts an in-process Bridge, three session hosts whose vendor is this
script, and the real web surface, then checks what the page shows and sends:
Markdown replies, tool rows, approvals, prompt outcomes, queued prompts and send
now, streaming, interrupt, focus, session switching, and the theme. A touch-enabled browser also
exercises the shared session and reconnects. No agent, model, or external
network is needed; Playwright drives the given Chrome and downloads no browser.
"""

from __future__ import annotations

import argparse
from base64 import b64decode
from dataclasses import replace
from pathlib import Path
from queue import Empty, Queue
import re
import struct
import sys
import tempfile
import threading
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import zlib

from deskhelm_core.server import BridgeServer
from deskhelm_host import BridgeLink, SessionState
from deskhelm_host.attachments import resolve_attachment
from deskhelm_protocol import (
    ApprovalOverflow,
    ApprovalSupport,
    CapabilityMatrix,
    EffectKind,
    EffectOutcome,
    FactKind,
    InputSupport,
    OpenRequest,
    RuntimeIdentity,
    SessionKey,
)
from deskhelm_web import WebSurface
from deskhelm_web.directories import LaunchDirectories
from playwright.sync_api import Page, Route, expect, sync_playwright

TOKEN = "check-web-page-token-0123456789"
CODEX = SessionKey("codex", "local-3f2a9c", "deskhelm")
CLAUDE = SessionKey("claude", "local-77b1e0", "website")
GROK = SessionKey("grok", "local-0c9d41", "deskhelm")
NATIVE_CODEX = SessionKey("codex", "terminal-01111111-1111-7111-8111-555555555555", CODEX.project_id)
NATIVE_GROK = (
    SessionKey("grok", "native-01111111-1111-7111-8111-111111111111", GROK.project_id),
    SessionKey("grok", "native-01111111-1111-7111-8111-222222222222", GROK.project_id),
)
NATIVE_CLAUDE_ID = "01111111-1111-7111-8111-333333333333"
NATIVE_CLAUDE = (
    SessionKey("claude", "native-not-a-uuid-44444444", CLAUDE.project_id),
    SessionKey("claude", f"native-{NATIVE_CLAUDE_ID}", CLAUDE.project_id),
)
CATALOG = {
    "model": "gpt-5.5-codex",
    "reasoning_effort": "medium",
    "access": "read-only",
    "models": [
        {"id": "gpt-5.5-codex", "name": "GPT-5.5 Codex", "is_default": True, "default_effort": "medium",
         "efforts": [{"id": "low"}, {"id": "medium"}, {"id": "high"}]},
        {"id": "gpt-5.5-codex-mini", "name": "GPT-5.5 Codex Mini", "efforts": [{"id": "low"}]},
    ],
    "mcp_servers": [{"name": "github", "status": "connected"}],
    "skills": [{"name": "review", "enabled": True}],
}
REPLY = """The failing test expects a `ValueError`:

```python
def parse(text):
    if not text:
        return None
```

1. Raise for **empty** input.
2. Re-run the suite.

| Case | Result |
|---|---|
| empty | `ValueError` |
"""
WATCH_STREAM = """
  window.EventSource = class extends EventSource {
    constructor(url) {
      super(url);
      // A subagent's stream is not the page's own.
      if (!url.startsWith('/api/events')) return;
      window.checkStream = this;
      for (const type of ['snapshot', 'sessions', 'patch']) {
        this.addEventListener(type, event => {
          const payload = JSON.parse(event.data);
          this.lastRevision = payload.rev;
          if (type === 'snapshot') this.snapshot = payload;
        });
      }
    }
  };
"""


class ScriptedDriver:
    """A session host driver whose vendor is this script."""

    runtime = RuntimeIdentity("deskhelm-check", "1", "check", "1")

    def __init__(self, capabilities: CapabilityMatrix) -> None:
        self.capabilities = capabilities
        self.performed: Queue[tuple[EffectKind, dict]] = Queue()
        self.outcome = EffectOutcome.ACCEPTED
        self.silent = False
        self.open_requests: tuple[OpenRequest, ...] = ()

    def start(self, emit) -> None:
        self.emit = emit

    def perform(self, kind: EffectKind, payload: dict) -> EffectOutcome:
        self.performed.put((kind, payload))
        if self.silent:
            # The Bridge reports dispatch_failed at its deadline.
            raise RuntimeError("no receipt")
        return self.outcome

    def state(self) -> SessionState:
        return SessionState(ready=not self.capabilities.presence_only, open_requests=self.open_requests)

    def wait(self) -> int:
        return 0

    def close(self) -> None:
        return None

    def take(self, kind: EffectKind, timeout: float = 5.0) -> dict:
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            try:
                performed, payload = self.performed.get(timeout=0.2)
            except Empty:
                continue
            if performed is kind:
                return payload
        raise AssertionError(f"the page did not send {kind.value}")


class Check:
    def __init__(self) -> None:
        self.failures: list[str] = []

    def __call__(self, label: str, ok: bool) -> None:
        print(("PASS " if ok else "FAIL ") + label, flush=True)
        if not ok:
            self.failures.append(label)


def capabilities(**changes) -> CapabilityMatrix:
    base = CapabilityMatrix(
        version=1, steer=True, interrupt=True, approvals=ApprovalSupport.ANSWERABLE,
        approval_overflow=ApprovalOverflow.DECLINE, user_input=InputSupport.NATIVE_UI, resume=False,
    )
    return replace(base, **changes)


def host(path: Path, key: SessionKey, driver: ScriptedDriver) -> BridgeLink:
    link = BridgeLink(path, key, driver, project_root=path.parent, client_id=f"check-{key.agent_id}-{key.session_id[-8:]}",
                      reconnect_initial=0.05, reconnect_max=0.1)
    link.start()
    if not link.opened.wait(3):
        raise RuntimeError("the session did not open")
    driver.start(link.emit)
    return link


def forget(driver: ScriptedDriver) -> None:
    """Drop what the driver was asked to do, such as the Bridge's retries of a queued prompt."""
    while not driver.performed.empty():
        driver.performed.get_nowait()


def user_message(driver: ScriptedDriver, command_id: str, text: str) -> None:
    meta = {"message_ref": command_id, "role": "user", "phase": "complete", "command_id": command_id}
    driver.emit(FactKind.MESSAGE, meta, {"text": text})


def announced(page: Page, text: str, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if page.locator("#live").text_content() == text:
            return True
        page.wait_for_timeout(50)
    return False


def send(page: Page, text: str) -> None:
    page.fill("#prompt", text)
    page.press("#prompt", "Enter")


def pending(page: Page, text: str):
    return page.locator(".tail .msg.user", has_text=text)


def select_session(page: Page, name: str) -> None:
    drawer = page.locator(".topbar button.only-narrow")
    if drawer.is_visible():
        drawer.click()
    page.locator("#session-list .session:not(.presence-section .session)", has_text=name).click()
    page.locator("#topbar h1", has_text=name).wait_for(timeout=5000)


def check_presence(desktop: Page, mobile: Page, links: list[BridgeLink], check: Check, shots: Path | None) -> None:
    hint = "在电脑上运行 deskhelm agent grok 启动 Grok。"
    claude_hint = "先在电脑上运行 deskhelm，再启动 Claude。"
    handoff = "先复制命令。等任务结束后退出 Claude Code，在原项目目录运行该命令。"
    command = f"deskhelm agent claude resume {NATIVE_CLAUDE_ID}"
    for page, mode in ((desktop, "desktop"), (mobile, "mobile")):
        select_session(page, "Codex")
        draft = f"{mode} draft before native presence"
        page.fill("#prompt", draft)
        drawer = page.locator(".topbar button.only-narrow")
        if drawer.is_visible():
            drawer.click()
        summary = page.locator(".presence-section > summary", has_text="仅发现（5）")
        summary.wait_for(timeout=5000)
        rows = page.locator(".presence-section .session")
        target = rows.filter(has_text="22222222")
        check(f"{mode} starts with native presence collapsed after the managed rows",
              not target.is_visible()
              and page.locator("#session-list > :last-child").evaluate("node => node.matches('details.presence-section')")
              and page.locator("#session-list [aria-current=true]").get_by_text("Codex").is_visible())
        if shots:
            page.screenshot(path=str(shots / f"{mode}-native-presence-collapsed.png"))
        if mode == "desktop":
            summary.press("Enter")
        else:
            summary.tap()
        target.wait_for(timeout=5000)
        check(f"{mode} labels presence without suggesting the transcript is readable",
              rows.locator(".state").all_text_contents() == ["仅发现"] * 5)
        check(f"{mode} distinguishes two native sessions in the same project",
              rows.filter(has_text="Grok").count() == 2 and rows.filter(has_text="11111111").count() == 1)
        posts = []

        def record_command(request):
            if request.method == "POST" and "/api/" in request.url:
                posts.append(request.url)

        page.on("request", record_command)
        try:
            rows.filter(has_text="55555555").click()
            check(f"{mode} shows only the Codex startup order",
                  page.locator(".presence-hint").inner_text() == "先在电脑上运行 deskhelm，再启动 Codex。")
            if mode == "desktop":
                target.press("Enter")
            else:
                target.tap()
            page.locator(".presence-hint", has_text=hint).wait_for(timeout=5000)
            check(f"{mode} explains native presence without switching away, sending commands, or losing the draft",
                  announced(page, hint) and not posts
                  and page.locator("#topbar h1").text_content() == "Codex"
                  and page.locator("#prompt").input_value() == draft
                  and target.get_attribute("aria-current") is None
                  and summary.is_visible())
            page.locator(".presence-section .session", has_text="44444444").click()
            check(f"{mode} keeps generic instructions for malformed Claude identifiers",
                  page.locator(".presence-hint").inner_text() == claude_hint
                  and page.locator(".presence-handoff").is_hidden())

            native_claude = page.locator(".presence-section .session", has_text="33333333")
            native_claude.click()
            disclosure = page.locator(".presence-handoff summary")
            check(f"{mode} keeps the optional Claude handoff collapsed behind the startup hint",
                  page.locator(".presence-hint > p").inner_text() == claude_hint
                  and announced(page, claude_hint) and disclosure.is_visible()
                  and page.locator(".presence-handoff code").is_hidden()
                  and page.locator(".presence-handoff .button").is_hidden())
            disclosure.click()
            page.context.grant_permissions(["clipboard-read", "clipboard-write"])
            copy = page.get_by_role("button", name="复制命令")
            if mode == "mobile":
                copy.tap()
            else:
                copy.press("Enter")
            check(f"{mode} copies the exact Claude resume command without sending or changing sessions",
                  page.locator(".presence-handoff p", has_text=handoff).is_visible()
                  and page.locator(".presence-handoff code").text_content() == command
                  and announced(page, "已复制命令")
                  and page.evaluate("navigator.clipboard.readText()") == command
                  and page.locator("#topbar h1").text_content() == "Codex"
                  and page.locator("#prompt").input_value() == draft
                  and native_claude.get_attribute("aria-current") is None and not posts)
            if mode == "desktop":
                page.evaluate("Object.defineProperty(navigator, 'clipboard', {value: undefined})")
                copy.press("Enter")
                check("the command can be selected when browser clipboard access is unavailable",
                      announced(page, "已选中命令，可手动复制。")
                      and page.evaluate("String(window.getSelection())") == command)
                page.evaluate("window.getSelection().removeAllRanges()")
            target.click()
            native_claude.click()
            check(f"{mode} hides the handoff again after switching rows",
                  disclosure.is_visible() and page.locator(".presence-handoff code").is_hidden()
                  and not posts and page.locator("#prompt").input_value() == draft)
        finally:
            page.remove_listener("request", record_command)
        if shots:
            page.screenshot(path=str(shots / f"{mode}-native-presence.png"))

    links.pop().close()
    for page, mode in ((desktop, "desktop"), (mobile, "mobile")):
        page.locator(".presence-section summary", has_text="仅发现（4）").wait_for(timeout=5000)
        check(f"{mode} removes the command when its Claude lease closes",
              page.locator(".presence-section .session", has_text="11111111").is_visible()
              and page.locator(".presence-hint").count() == 0)
    links.pop().close()
    links.pop().close()
    links.pop().close()
    for page, mode in ((desktop, "desktop"), (mobile, "mobile")):
        page.locator(".presence-section summary", has_text="仅发现（1）").wait_for(timeout=5000)
        check(f"{mode} keeps the disclosure expanded when an observed lease closes",
              page.locator(".presence-section .session", has_text="11111111").is_visible()
              and page.locator(".presence-hint").count() == 0)

    # Keep just a native lease. An older page may have saved it as its preferred session.
    native_key = desktop.locator(".presence-section .session").get_attribute("data-key")
    for link in links[:-1]:
        link.close()
    del links[:-1]
    desktop.evaluate("key => localStorage.setItem('deskhelm-web-selection', key)", native_key)
    desktop.reload()
    desktop.locator("#connection", has_text="已连接 · 1 个会话").wait_for(timeout=5000)
    check("a presence-only snapshot keeps the launch instructions and never restores a native selection",
          desktop.locator("#topbar h1").text_content() == "DeskHelm"
          and desktop.get_by_role("heading", name="还没有可交互的会话").is_visible()
          and desktop.locator("#composer").is_hidden()
          and desktop.locator(".presence-section summary", has_text="仅发现（1）").is_visible()
          and desktop.locator(".presence-section .session").is_hidden())


def shared_session(desktop: Page, mobile: Page, driver: ScriptedDriver, check: Check, shots: Path | None) -> None:
    select_session(desktop, "Codex")
    select_session(mobile, "Codex")
    desktop.fill("#prompt", "desktop draft")
    mobile.fill("#prompt", "mobile draft")
    select_session(mobile, "Claude")
    check("a session does not inherit another session's draft", mobile.input_value("#prompt") == "")
    mobile.fill("#prompt", "Claude draft")
    back = desktop.locator("#topbar h1").text_content()
    check("browsing elsewhere leaves the desktop session and voice focus alone",
          back == "Codex" and desktop.locator("#topbar .button.ghost.is-on").count() == 1)
    select_session(mobile, "Codex")
    check("both browsers recover their own session drafts",
          mobile.input_value("#prompt") == "mobile draft" and desktop.input_value("#prompt") == "desktop draft")
    mobile.locator("#prompt").dispatch_event("keydown", {"key": "Enter", "isComposing": True})
    check("an IME Enter keeps the mobile draft unsent",
          mobile.input_value("#prompt") == "mobile draft" and pending(mobile, "mobile draft").count() == 0)

    driver.emit(FactKind.MESSAGE, {"message_ref": "mobile-code", "role": "assistant", "phase": "complete"},
                {"text": "```text\n" + "code " * 240 + "\n```"})
    diff = "\n".join(["@@ -1 +1 @@", "-" + "a" * 1200, "+" + "b" * 1200] + [" added line"] * 40)
    driver.emit(FactKind.TOOL, {"tool_ref": "mobile-diff", "label": "file_change", "phase": "start"},
                {"text": "responsive.txt"})
    driver.emit(FactKind.TOOL, {"tool_ref": "mobile-diff", "label": "file_change", "phase": "output",
                               "stream": "stdout"}, {"text": diff})
    driver.emit(FactKind.TOOL, {"tool_ref": "mobile-diff", "label": "file_change", "phase": "complete",
                               "status": "completed"}, {})
    emit_ticket(driver, "shared-question", "Which finish?", "input")
    emit_ticket(driver, "shared-approval", "Shared approval", "approval")
    question = ".question-card.is-live"
    approval = ".approval.is-live"
    desktop.locator(question).wait_for(timeout=5000)
    mobile.locator(approval).wait_for(timeout=5000)
    desktop.fill(f"{question} .answer-input", "matte")
    mobile.fill(f"{question} .answer-input", "gloss")
    mobile.locator(".tool", has_text="responsive.txt").locator(".tool-head").tap()
    check("long code and diff scroll within their own width", mobile.evaluate("""() => {
      const blocks = [...document.querySelectorAll('.code pre, pre.diff')].slice(-2);
      return blocks.length === 2 &&
        blocks.every(block => block.scrollWidth > block.clientWidth) &&
        document.documentElement.scrollWidth === document.documentElement.clientWidth &&
        document.querySelector('#scroller').scrollWidth === document.querySelector('#scroller').clientWidth;
    }"""))
    diff_block = mobile.locator("pre.diff")
    diff_block.scroll_into_view_if_needed()
    box = diff_block.bounding_box()
    touch = mobile.context.new_cdp_session(mobile)
    for kind, fraction in (("touchStart", 0.8), ("touchMove", 0.6), ("touchMove", 0.4), ("touchMove", 0.2), ("touchEnd", 0)):
        points = [{"x": box["x"] + box["width"] * fraction, "y": box["y"] + 30}] if fraction else []
        touch.send("Input.dispatchTouchEvent", {"type": kind, "touchPoints": points})
    expect(diff_block).not_to_have_js_property("scrollLeft", 0, timeout=5000)
    touch.detach()
    check("a touch drag keeps the diff color and scroll inside its pane", mobile.evaluate("""() => {
      const diff = document.querySelector('pre.diff');
      const added = diff.querySelector('.add');
      return window.scrollX === 0 && added.offsetWidth >= diff.scrollLeft + diff.clientWidth;
    }"""))
    if shots:
        mobile.screenshot(path=str(shots / "mobile-diff.png"))
    desktop.set_viewport_size({"width": 740, "height": 600})
    mobile.set_viewport_size({"width": 780, "height": 390})
    check("desktop narrowing and phone rotation preserve the session, drafts, and open cards",
          all(page.locator("#topbar h1").text_content() == "Codex" and page.locator(approval).count() == 1
              for page in (desktop, mobile))
          and desktop.input_value("#prompt") == "desktop draft"
          and desktop.input_value(f"{question} .answer-input") == "matte"
          and mobile.input_value("#prompt") == "mobile draft"
          and mobile.input_value(f"{question} .answer-input") == "gloss")
    desktop.locator(".topbar button.only-narrow").click()
    desktop.locator("#scrim").wait_for(timeout=5000)
    desktop.set_viewport_size({"width": 980, "height": 600})
    check("widening with the drawer open keeps the desktop composer reachable",
          desktop.locator("#scrim").is_hidden())

    mobile.locator("#scroller").evaluate("(node) => { node.scrollTop = 0; }")
    select_session(mobile, "Claude")
    check("returning to a second session restores its own draft", mobile.input_value("#prompt") == "Claude draft")
    select_session(mobile, "Codex")
    check("returning to a session restores its reading position and expanded diff",
          mobile.locator("#scroller").evaluate("(node) => node.scrollTop") == 0 and mobile.locator(".tool pre.diff").count() == 1)

    # Emulate the reduced content viewport of a landscape phone with its keyboard open.
    prompt = "mobile prompt\n" * 20
    mobile.fill("#prompt", prompt)
    mobile.set_viewport_size({"width": 780, "height": 230})
    check("a long draft leaves the send button reachable in a keyboard-sized viewport", mobile.evaluate("""() => {
      const button = document.querySelector('.send').getBoundingClientRect();
      const field = document.activeElement;
      return field.id === 'prompt' && button.bottom <= window.visualViewport.height &&
        document.querySelector('.jump').getClientRects().length === 0;
    }"""))
    if shots:
        mobile.screenshot(path=str(shots / "mobile-keyboard-viewport.png"))
    mobile.locator(".send").tap(timeout=5000)
    # The open approval holds the agent, so the prompt waits for it (ADR 0059).
    for page in (mobile, desktop):
        page.locator(".tail .msg.user.is-queued", has_text="mobile prompt").wait_for(timeout=5000)
    check("a prompt tapped on the phone waits on both browsers while an approval is open",
          mobile.input_value("#prompt") == "")
    mobile.set_viewport_size({"width": 390, "height": 780})
    desktop.set_viewport_size({"width": 1280, "height": 860})
    desktop.locator(f"{question} button[type=submit]").click()
    answer = driver.take(EffectKind.ANSWER)
    for page in (mobile, desktop):
        page.locator(".question-answer", has_text="matte").wait_for(timeout=5000)
    check("the desktop answer replaces both question drafts with the shared result",
          answer["answers"] == {"0": ["matte"]} and all(page.locator(question).count() == 0 for page in (mobile, desktop)))

    posts = []
    for page in (desktop, mobile):
        page.on("request", lambda request: posts.append(request.post_data_json)
                if request.url.endswith("/api/control") else None)
    # Schedule both opposing decisions before either browser receives a result.
    at = desktop.evaluate("Date.now() + 500")
    for page, button in ((desktop, ".primary"), (mobile, ".button:not(.primary)")):
        page.evaluate("""([at, selector]) => {
          const button = document.querySelector('.approval.is-live ' + selector);
          setTimeout(() => button.click(), at - Date.now());
        }""", [at, button])
    decision = driver.take(EffectKind.RESPOND)
    result = "已批准" if decision["decision"] == "approve" else "已拒绝"
    for page in (desktop, mobile):
        page.locator(".approval", has_text="Shared approval").locator(".approval-state", has_text=result).wait_for(timeout=5000)
    # With the approval decided, the waiting prompt goes.
    sent = driver.take(EffectKind.SUBMIT)
    check("two simultaneous decisions reach one vendor request and show the same outcome",
          len(posts) == 2 and driver.performed.empty()
          and all(page.locator(approval).count() == 0 for page in (desktop, mobile)))
    user_message(driver, sent["command_id"], prompt)
    for page in (mobile, desktop):
        page.locator(".items .msg.user", has_text="mobile prompt").wait_for(timeout=5000)
        page.locator(".tail .msg.user.is-queued").wait_for(state="detached", timeout=5000)
    check("the waiting prompt goes once the approval is decided and appears once on both browsers",
          sent["text"] == prompt
          and all(page.locator(".msg.user", has_text="mobile prompt").count() == 1 for page in (mobile, desktop)))
    desktop.fill("#prompt", "")


def emit_ticket(driver: ScriptedDriver, ref: str, title: str, kind: str) -> None:
    meta = {"provider_ref": ref, "kind": kind, "summary": title,
            "expires_at": int(time.time() * 1000) + 120_000, "answerable": True}
    content: dict = {"detail": title}
    if kind == "input":
        meta["blocking"] = False
        content["questions"] = [{"id": "0", "title": title, "options": [], "other": True}]
    driver.emit(FactKind.REQUEST_OPENED, meta, content)


def reconnect_page(desktop: Page, mobile: Page, driver: ScriptedDriver, check: Check) -> None:
    posts: list[dict] = []
    mobile.on("request", lambda request: posts.append(request.post_data_json)
              if request.url.endswith("/api/control") else None)
    emit_ticket(driver, "gap-approval", "Approval across reconnect", "approval")
    emit_ticket(driver, "gap-question", "Question across reconnect", "input")
    approve = mobile.locator(".approval.is-live .primary")
    answer = mobile.locator(".question-card.is-live button[type=submit]")
    question_input = ".question-card.is-live .answer-input"
    approve.wait_for(timeout=5000)
    old_approval = approve.element_handle()
    mobile.fill(question_input, "answer draft")
    mobile.fill("#prompt", "prompt draft")

    # Hold the next real SSE request so the page stays between streams.
    held: list[Route] = []
    mobile.route("**/api/events?*", lambda route: held.append(route))
    old_stream = mobile.evaluate_handle("window.checkStream")
    old_stream.evaluate("""(stream) => stream.dispatchEvent(new MessageEvent('patch', {
      data: JSON.stringify({ rev: stream.lastRevision + 2 })
    }))""")
    mobile.locator("#banner", has_text="正在重连").wait_for(timeout=5000)
    old_stream.evaluate("""(stream) => stream.dispatchEvent(new MessageEvent('snapshot', {
      data: JSON.stringify(stream.snapshot)
    }))""")
    mobile.locator("#composer").evaluate("(form) => form.requestSubmit()")
    old_approval.evaluate("(button) => button.click()")
    check("a revision gap stops all mutations until the new snapshot",
          not posts and approve.is_disabled() and answer.is_disabled()
          and mobile.locator("#topbar .button.ghost").is_disabled() and mobile.locator(".send").is_disabled())
    desktop.locator(".approval.is-live .primary").click()
    driver.take(EffectKind.RESPOND)
    desktop.locator(".approval", has_text="Approval across reconnect").locator(".approval-state", has_text="已批准").wait_for(timeout=5000)
    held.pop().continue_()
    mobile.unroute("**/api/events?*")
    mobile.locator(".approval", has_text="Approval across reconnect").locator(".approval-state", has_text="已批准").wait_for(timeout=5000)
    old_approval.evaluate("(button) => button.click()")
    check("the snapshot restores draft controls and invalidates a stale button",
          not posts and mobile.locator(".send").is_enabled() and answer.is_enabled()
          and mobile.input_value("#prompt") == "prompt draft" and mobile.input_value(question_input) == "answer draft")

    mobile.context.set_offline(True)
    mobile.evaluate("""() => {
      window.checkStream.close();
      window.checkStream.dispatchEvent(new Event('error'));
    }""")
    mobile.locator("#banner", has_text="正在重连").wait_for(timeout=5000)
    mobile.locator("#composer").evaluate("(form) => form.requestSubmit()")
    check("going offline before submitting keeps the draft unsent",
          not posts and mobile.locator(".send").is_disabled() and mobile.input_value("#prompt") == "prompt draft")
    dot = mobile.locator("#topbar .pill .dot")
    offline_label = mobile.locator("#topbar .pill").inner_text()
    offline_dot_count = dot.count()
    mobile.context.set_offline(False)
    mobile.locator(".send:not([disabled])").wait_for(timeout=5000)
    check("cached activity keeps its label and regains its indicator only after sync",
          bool(offline_label) and offline_dot_count == 0 and dot.is_visible())

    def lose_response(route: Route) -> None:
        # The actual HTTP server and Bridge handle the POST, but the browser gets no receipt.
        route.fetch().dispose()
        route.abort()

    mobile.route("**/api/control", lose_response)
    mobile.locator(".send").tap()
    sent = driver.take(EffectKind.SUBMIT)
    pending(mobile, "prompt draft").locator(".msg-state", has_text="结果未知").wait_for(timeout=5000)
    answer.tap()
    answered = driver.take(EffectKind.ANSWER)
    mobile.locator(".composer-notice").wait_for(timeout=5000)
    mobile.locator(".question-answer", has_text="answer draft").wait_for(timeout=5000)
    mobile.locator(".composer-notice button").click()
    emit_ticket(driver, "lost-approval", "Approval without a receipt", "approval")
    mobile.locator(".approval.is-live .primary").tap()
    approved = driver.take(EffectKind.RESPOND)
    mobile.locator(".composer-notice").wait_for(timeout=5000)
    mobile.locator(".approval", has_text="Approval without a receipt").locator(".approval-state", has_text="已批准").wait_for(timeout=5000)
    mobile.unroute("**/api/control")
    mobile.evaluate("""() => window.checkStream.dispatchEvent(new MessageEvent('patch', {
      data: JSON.stringify({ rev: window.checkStream.lastRevision + 2 })
    }))""")
    mobile.locator("#prompt:not([disabled])").wait_for(timeout=5000)
    check("after lost receipts the page reconnects without resending prompts, answers, or approvals",
          [post["kind"] for post in posts] == ["submit_prompt", "answer", "approve"]
          and answered["answers"] == {"0": ["answer draft"]} and approved["provider_ref"] == "lost-approval"
          and not mobile.locator(".composer-notice").is_hidden() and pending(mobile, "prompt draft").count() == 1)
    mobile.fill("#prompt", "prompt draft")
    mobile.locator(".send").tap()
    retry = driver.take(EffectKind.SUBMIT)
    pending(mobile, "prompt draft").locator(".msg-state", has_text="已发送").wait_for(timeout=5000)
    driver.emit(FactKind.MESSAGE, {"message_ref": "same-text-in-terminal", "role": "user", "phase": "complete"},
                {"text": "prompt draft"})
    mobile.locator(".items .msg.user", has_text="prompt draft").wait_for(timeout=5000)
    check("a terminal message with the same text settles neither submission",
          pending(mobile, "prompt draft").count() == 2 and pending(mobile, "prompt draft").locator(".msg-state", has_text="结果未知").count() == 1)
    user_message(driver, retry["command_id"], "prompt draft")
    pending(mobile, "prompt draft").locator(".msg-state", has_text="已发送").wait_for(state="detached", timeout=5000)
    check("a retry's correlated message leaves the original receipt unknown",
          retry["command_id"] != sent["command_id"] and pending(mobile, "prompt draft").count() == 1
          and "结果未知" in pending(mobile, "prompt draft").locator(".msg-state").text_content())
    user_message(driver, sent["command_id"], "prompt draft")
    pending(mobile, "prompt draft").wait_for(state="detached", timeout=5000)
    check("a late correlated user message resolves the unknown prompt",
          mobile.locator(".items .msg.user", has_text="prompt draft").count() == 3)


def check_images(page: Page, codex: ScriptedDriver, check: Check, shots: Path | None) -> None:
    remote = "https://fixture-images.example"

    def chunk(name: bytes, data: bytes) -> bytes:
        return struct.pack(">I", len(data)) + name + data + struct.pack(">I", zlib.crc32(name + data))

    row = b"\0" + b"\x24\x62\x91" * 320 + b"\xa4\xcc\xdf" * 320
    png = (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 640, 280, 8, 2, 0, 0, 0))
           + chunk(b"IDAT", zlib.compress(row * 280)) + chunk(b"IEND", b""))
    jpeg = b64decode(
        "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDAAMCAgICAgMCAgIDAwMDBAYEBAQEBAgGBgUGCQgKCgkICQkKDA8MCgsOCwkJDRENDg8Q"
        "EBEQCgwSExIQEw8QEBD/2wBDAQMDAwQDBAgEBAgQCwkLEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQEBAQ"
        "EBAQEBAQEBD/wAARCAACAAMDAREAAhEBAxEB/8QAFAABAAAAAAAAAAAAAAAAAAAAB//EABQQAQAAAAAAAAAAAAAAAAAAAAD/"
        "xAAUAQEAAAAAAAAAAAAAAAAAAAAH/8QAFBEBAAAAAAAAAAAAAAAAAAAAAP/aAAwDAQACEQMRAD8ADC2In//Z"
    )
    webp = b64decode("UklGRjYAAABXRUJQVlA4ICoAAACwAQCdASoDAAIAAgA0JaACdLoABGaAAP7v3l/52thiCpf/wrW9nsDydAA=")
    svg = b'<svg xmlns="http://www.w3.org/2000/svg" width="20" height="20"/>'
    images = {
        "/board": ("image/png", png),
        "/jpeg": ("image/jpeg", jpeg),
        "/webp": ("image/webp", webp),
        "/svg": ("image/svg+xml", svg),
        "/spoof": ("image/png", svg),
        "/oversize": ("image/png", b"\0" * (4 * 1024 * 1024 + 1)),
        "/wide": ("image/png", png[:16] + struct.pack(">I", 8193) + png[20:]),
    }
    requests: list[tuple[str, dict[str, str]]] = []
    controls: list[str] = []

    def respond(route: Route) -> None:
        path = route.request.url.removeprefix(remote)
        requests.append((path, route.request.all_headers()))
        cors = {"Access-Control-Allow-Origin": "*"}
        if path == "/redirect":
            route.fulfill(status=302, headers={**cors, "Location": f"{remote}/followed"})
        elif path in images:
            kind, body = images[path]
            route.fulfill(content_type=kind, headers=cors, body=body)
        else:
            route.fulfill(status=404, headers=cors)

    page.route(f"{remote}/**", respond)
    page.on("request", lambda request: controls.append(request.url) if request.url.endswith("/api/control") else None)
    page.context.add_cookies([{"name": "fixture-cookie", "value": "must-not-send", "url": remote,
                               "secure": True, "sameSite": "None"}])
    body = f"""Image fixture

![Board diagram]({remote}/board)
![JPEG diagram]({remote}/jpeg)
![WebP diagram]({remote}/webp)
![Vector diagram]({remote}/svg)
![Spoofed diagram]({remote}/spoof)
![Large response]({remote}/oversize)
![Wide image]({remote}/wide)
![Redirected image]({remote}/redirect)
![Local](file:///tmp/fixture.png)
![Relative](./fixture.png)
![Loopback](https://127.0.0.1/fixture.png)
![IPv6](https://[::1]/fixture.png)
![Plain HTTP](http://fixture-images.example/fixture.png)
![Embed](data:image/png;base64,AA==)
![Credentials](https://user:pass@fixture-images.example/fixture.png)
<img src="{remote}/raw-html">
`![Inline code]({remote}/inline-code)`

```md
![Fenced code]({remote}/fenced-code)
```
"""
    reply = page.locator(".msg.assistant", has_text="Image fixture")
    button = reply.get_by_role("button", name="查看图片 · Board diagram · fixture-images.example")
    codex.emit(FactKind.MESSAGE, {"message_ref": "md-images", "role": "assistant", "phase": "delta"}, {"text": body})
    reply.wait_for(timeout=5000)
    check("a streaming reply offers no image requests or image actions", not requests and button.count() == 0)
    codex.emit(FactKind.MESSAGE, {"message_ref": "md-images", "role": "assistant", "phase": "complete"}, {"text": body})
    button.wait_for(timeout=5000)
    page.reload()
    button.wait_for(timeout=5000)
    check("a completed reply and its replay have no automatic image fetch", not requests and reply.locator("img").count() == 0)
    check("unsafe URLs, HTML and code produce no preview controls",
          reply.locator(".image-preview").count() == 8 and "![Local](file:///tmp/fixture.png)" in reply.text_content()
          and "<img src=" in reply.text_content() and "![Fenced code]" in reply.locator("pre").text_content())
    button.focus()
    page.keyboard.press("Enter")
    thumbnail = reply.locator("img[alt='Board diagram']")
    thumbnail.wait_for(timeout=5000)
    check("keyboard activation decodes and sizes a real remote thumbnail",
          thumbnail.evaluate("img => img.complete && img.naturalWidth === 640 && img.width <= 480"))
    check("the browser sends no credentials or referrer",
          [path for path, _ in requests] == ["/board"]
          and not {"referer", "cookie", "authorization"}.intersection(requests[0][1]) and not controls)
    if shots:
        reply.locator(".image-preview").first.screenshot(path=str(shots / "image-preview.png"))
    viewport = page.viewport_size
    page.set_viewport_size({"width": 390, "height": 780})
    check("a large thumbnail fits the narrow layout",
          thumbnail.evaluate("img => img.getBoundingClientRect().right <= window.innerWidth"))
    if shots:
        reply.locator(".image-preview").first.screenshot(path=str(shots / "image-preview-narrow.png"))
    thumbnail.click()
    external = page.locator("dialog.image-viewer img")
    external.wait_for(timeout=5000)
    check("enlarging an external image reuses its bytes and fits the narrow viewer",
          len(requests) == 1 and external.evaluate("img => img.width <= window.innerWidth"))
    page.keyboard.press("Escape")
    external.wait_for(state="detached", timeout=5000)
    page.set_viewport_size(viewport)
    for label in ("JPEG diagram", "WebP diagram"):
        card = reply.locator(".image-preview", has_text=label)
        card.get_by_role("button").click()
        card.locator("img").wait_for(timeout=5000)
        check(f"{label} decodes at its native dimensions", card.locator("img").evaluate("img => img.naturalWidth === 3"))
    for label in ("Vector diagram", "Spoofed diagram", "Large response", "Wide image", "Redirected image"):
        card = reply.locator(".image-preview", has_text=label)
        card.get_by_role("button").click()
        card.get_by_role("status").get_by_text("图片无法显示").wait_for(timeout=5000)
        check(f"{label} falls back to text", card.locator("img").count() == 0)
    check("a redirect is never followed and previews never post a control command",
          [path for path, _ in requests] == list(images) + ["/redirect"] and not controls)
    check_session_images(page, png, check, shots)
    from deskhelm_protocol.paths import runtime_directory
    (runtime_directory().parent / "board.png").write_bytes(png)
    codex.emit(FactKind.MESSAGE, {"role": "assistant", "phase": "complete", "message_ref": "real-image"},
               {"text": "![工作站预览](board.png)"})
    preview = page.get_by_role("button", name="查看原图 · 工作站预览")
    preview.scroll_into_view_if_needed(timeout=5000)
    preview.locator("img").wait_for(timeout=5000)
    preview.click()
    original = page.locator("dialog.image-viewer img")
    original.wait_for(timeout=5000)
    check("authenticated project image reaches Chrome through the Bridge and HTTP listener",
          original.evaluate("img => img.naturalWidth === 640 && img.naturalHeight === 280"))
    page.keyboard.press("Escape")
    original.wait_for(state="detached", timeout=5000)
    check("viewing a session image never submits a command", not controls)


def check_session_images(page: Page, png: bytes, check: Check, shots: Path | None) -> None:
    """用独立的投影测试图片、卡片和面板，不向运行中的会话发送命令。"""
    requests = []

    def respond(route: Route) -> None:
        query = parse_qs(urlsplit(route.request.url).query, strict_parsing=True)
        ref, size = query["ref"][0], query["size"][0]
        requests.append((query["key"][0], ref, size, bool(route.request.all_headers().get("cookie"))))
        if ref == "b" * 64 and size == "thumb":
            route.fulfill(status=413)
        elif ref == "c" * 64:
            route.fulfill(status=404)
        else:
            route.fulfill(content_type="image/png", body=png)

    pattern = "**/api/image?*"
    page.route(pattern, respond)
    key = "\x1f".join((CODEX.agent_id, CODEX.session_id, CODEX.project_id))
    page.evaluate("""async key => {
      const { createStore } = await import('/assets/js/store.js');
      const { mountTranscript } = await import('/assets/js/views/transcript.js');
      const store = createStore();
      const host = document.createElement('div');
      host.id = 'fixture';
      Object.assign(host.style, { position: 'fixed', inset: '0', zIndex: '99', background: 'var(--bg)', overflow: 'auto' });
      const root = document.createElement('div');
      root.className = 'transcript';
      host.append(root);
      document.body.append(host);
      const image = id => ({ name: '板卡.png', ref: id.repeat(64), media_type: 'image/png', bytes: 123 });
      const source = 'deskhelm-image:' + image('a').ref;
      const approvals = [{ approval_id: 'a', kind: 'approval', answerable: true, expires_at: Date.now() + 90000 }];
      const session = { key, lifecycle: 'active', approvals };
      const items = [
        { type: 'message', id: 'u', role: 'user', text: '', images: [image('b')] },
        { type: 'tool', id: 't', kind: 'Read', status: 'done', images: [image('c')] },
        { type: 'message', id: 'm', role: 'assistant', text: '段落\\n\\n'.repeat(100) +
          '![原理图](' + source + ') ![伪造](deskhelm-image:' + image('d').ref + ')', images: [{...image('a'), source}] },
      ];
      store.setStream('open');
      store.applySnapshot({ connected: true, epoch: 'fixture', rev: 1, sessions: [session], transcripts: { [key]: items } });
      mountTranscript(store, { scroller: host, root, jump: document.createElement('button') }, {});
      const button = host.querySelector('.tail .primary');
      button.focus();
      store.applySessions({ rev: 2, connected: true, sessions: [{ ...session, updated_at: 1 }] });
      if (document.activeElement !== button) throw new Error('lost approval focus');
      store.setUi('details', true);
      window.fixture = store;
    }""", key)
    root = page.locator("#fixture")
    preview = root.get_by_role("button", name="查看原图 · 原理图")
    preview.locator("img").wait_for(timeout=5000)
    check("only the visible, referenced image loads a private authenticated thumbnail",
          requests == [(key, "a" * 64, "thumb", True)] and root.locator(".md .session-image").count() == 1)
    preview.focus()
    page.keyboard.press("Enter")
    viewer = page.locator("dialog.image-viewer[open]")
    original = viewer.locator("img")
    original.wait_for(timeout=5000)
    width = original.bounding_box()["width"]
    viewer.get_by_text("放大").click()
    check("the viewer loads and zooms an original only on demand",
          original.bounding_box()["width"] > width and requests[-1] == (key, "a" * 64, "original", True))
    viewer.get_by_text("适应窗口").click()
    if shots:
        page.screenshot(path=str(shots / "session-image.png"))
    page.keyboard.press("Escape")
    viewer.wait_for(state="detached", timeout=5000)
    check("Escape restores focus to the thumbnail", preview.evaluate("node => node === document.activeElement"))
    root.evaluate("node => node.scrollTop = 0")
    root.get_by_text("图片已过期，请在电脑上查看").wait_for(timeout=5000)
    root.locator(".bubble .session-image").click()
    original.wait_for(timeout=5000)
    check("user images without thumbnails can open; expired tool images remain inert",
          requests[-1] == (key, "b" * 64, "original", True) and root.locator(".tool .session-image").is_disabled())
    check("losing a selected session clears its open details and viewer", page.evaluate("""() => {
      window.fixture.applySessions({ rev: 3, connected: true, sessions: [] });
      const cleared = !window.fixture.state.ui.details && !document.querySelector('.image-viewer[open]');
      delete window.fixture;
      document.getElementById('fixture').remove();
      return cleared;
    }"""))
    page.unroute(pattern, respond)


def check_streamed_markdown(page, codex, check) -> None:
    """A growing reply keeps its finished blocks and always reads as a full render would."""
    differs = page.evaluate("""async ([texts, trimmed]) => {
      const { markdownStream, renderMarkdown } = await import("/assets/js/markdown.js");
      const full = (text) => {
        const node = document.createElement("div");
        node.append(renderMarkdown(text));
        return node.innerHTML;
      };
      for (const text of texts) {
        for (const step of [1, 7]) {
          const body = document.createElement("div");
          const stream = markdownStream(body);
          for (let end = 0; end < text.length + step; end += step) {
            const part = text.slice(0, end);
            stream.update(part);
            if (body.innerHTML !== full(part)) return part;
          }
          // The transcript keeps only a long reply's last part.
          stream.update(text.slice(trimmed));
          if (body.innerHTML !== full(text.slice(trimmed))) return "trimmed";
        }
      }
      return null;
    }""", [STREAMED_MARKDOWN, 9])
    check("a streamed reply always matches its full render", differs is None)

    def delta(text: str) -> None:
        codex.emit(FactKind.MESSAGE, {"message_ref": "grow", "role": "assistant", "phase": "delta"}, {"text": text})

    delta("First block.\n\nSecond block.\n\nThird")
    body = page.locator(".msg.assistant.is-streaming .md")
    body.locator("p", has_text="Third").wait_for(timeout=5000)
    body.locator("p").first.evaluate("node => { node.dataset.kept = 'yes'; }")
    delta(" block grows.")
    body.locator("p", has_text="Third block grows.").wait_for(timeout=5000)
    check("a finished block keeps its node while the reply grows", body.locator("p").first.get_attribute("data-kept") == "yes")
    codex.emit(FactKind.MESSAGE, {"message_ref": "grow", "role": "assistant", "phase": "complete"},
               {"text": "First block.\n\nSecond block.\n\nThird block grows."})
    page.locator(".msg.assistant:not(.is-streaming)", has_text="Third block grows.").wait_for(timeout=5000)


STREAMED_MARKDOWN = [
    "# Title #\n\npara one\nstill one\n\n- a\n- b\n\n  deeper\n\n- c\n\n1. x\n2. y\n\nend\n",
    "a | b\n---|---\n1 | 2\n3 | 4\n\ntext | not table\nnext\n\n> quote\n> more\n\nafter",
    "before\n```py\nx = 1\n\n# not a heading\n```\nafter\n\n~~~\nopen fence\n\n- still code\n",
    "one\r\n\r\ntwo\r\n- item\r\n\r\n- item\r\n\r\n***\r\n**bold** `code` [l](https://example.com)\r\n",
    "- a\n\n\n- b\n\n10. ten\n\n    indented\n\ntail\n\n---\n\n- [x] done\n- [ ] open\nlazy\n",
]


def check_attachments(page: Page, codex: ScriptedDriver, check: Check, shots: Path | None) -> None:
    posts: list[dict] = []

    def record(request) -> None:
        if request.url.endswith("/api/control"):
            posts.append(request.post_data_json)

    def pick(file) -> None:
        with page.expect_file_chooser() as chosen:
            attach.click()
        chosen.value.set_files(file)

    attach = page.get_by_role("button", name="添加附件")
    remove = page.get_by_role("button", name="移除附件")
    codex_row = page.locator("#session-list .session", has_text="Codex")
    claude_row = page.locator("#session-list .session", has_text="Claude")
    chip = page.locator(".attachment-chip")
    fixture = {"name": "empty.txt", "mimeType": "text/plain", "buffer": b""}
    page.on("request", record)
    try:
        with page.expect_file_chooser() as stale:
            attach.click()
        claude_row.click()
        check("a session without attachment support hides the picker", attach.is_hidden())
        codex_row.click()
        stale.value.set_files(fixture)
        check("a stale picker cannot attach a file after changing sessions",
              chip.is_hidden() and not posts)

        with tempfile.TemporaryDirectory() as directory:
            oversized = Path(directory) / "large.bin"
            with oversized.open("wb") as file:
                file.truncate(8 * 1024 * 1024 + 1)
            pick(oversized)
            check("the picker rejects files over 8 MiB before any request",
                  "附件不能超过 8 MiB" in page.locator(".attachment-status").text_content()
                  and chip.is_hidden() and not posts)

        pick(fixture)
        chip.wait_for()
        if shots:
            page.locator("#composer").screenshot(path=str(shots / "prompt-attachment.png"))
        claude_row.click()
        check("a selected file stays in its original session without posting",
              chip.is_hidden() and not posts)
        codex_row.click()
        check("the selected filename can be removed", "empty.txt" in chip.text_content() and remove.is_visible())
        remove.click()
        check("removing an attachment leaves an empty composer unsendable",
              chip.is_hidden() and page.locator(".send").is_disabled() and not posts)
        pick(fixture)
        viewport = page.viewport_size
        page.set_viewport_size({"width": 390, "height": 480})
        check("the attachment row and Send fit beside the mobile keyboard",
              chip.is_visible() and page.locator(".send").evaluate(
                  "button => button.getBoundingClientRect().bottom <= window.innerHeight"))
        if shots:
            page.locator("#composer").screenshot(path=str(shots / "prompt-attachment-narrow.png"))
        page.set_viewport_size(viewport)

        # Hold this read until the user has visited a different conversation.
        page.evaluate("""() => {
          const read = FileReader.prototype.readAsDataURL;
          FileReader.prototype.readAsDataURL = function (file) {
            FileReader.prototype.readAsDataURL = read;
            window.finishAttachmentRead = () => new Promise((resolve) => {
              this.addEventListener("loadend", resolve, { once: true });
              read.call(this, file);
            });
          };
        }""")
        page.locator(".send").click()
        claude_row.click()
        codex_row.click()
        page.evaluate("() => window.finishAttachmentRead()")
        check("a file read that finishes after a session switch cannot send",
              chip.is_visible() and not posts and codex.performed.empty())

        page.fill("#prompt", "inspect this")
        # An undelivered prompt would wait in the queue; a refusal is definitive.
        codex.outcome = EffectOutcome.UNSUPPORTED
        page.locator(".send").click()
        rejected = codex.take(EffectKind.SUBMIT)
        pending(page, "inspect this").locator(".msg-state", has_text="这个 Agent 不支持这个操作").wait_for(timeout=5000)
        check("a definitive rejection preserves the attached draft",
              chip.is_visible() and page.input_value("#prompt") == "inspect this" and len(posts) == 1)

        codex.outcome = EffectOutcome.ACCEPTED
        page.fill("#prompt", "")
        page.locator(".send").click()
        submitted = codex.take(EffectKind.SUBMIT)
        staged = resolve_attachment(submitted["attachment"], submitted["command_id"])
        chip.wait_for(state="hidden")
        check("Send dispatches one attachment-only prompt with the original empty file",
              submitted["command_id"] != rejected["command_id"] and len(posts) == 2
              and posts[-1]["text"] == "" and posts[-1]["attachment"] == {"name": "empty.txt", "data": ""}
              and staged.name == "empty.txt" and staged.path.read_bytes() == b"")
        user_message(codex, submitted["command_id"], "empty.txt")
    finally:
        codex.outcome = EffectOutcome.ACCEPTED
        page.remove_listener("request", record)


def check_status_line(page: Page, mobile: Page, codex: ScriptedDriver, check: Check, shots: Path | None) -> None:
    line = page.locator(".status-line")
    check("a session without a status line shows none", line.is_hidden())
    text = "5H N/A | Weekly 11% (1d19h)\n<b>第二行</b>"
    codex.emit(FactKind.STATUS_LINE, {}, {"text": text})
    line.wait_for(timeout=5000)
    check("the status line shows its text as it is", line.text_content() == text and line.locator("b").count() == 0)
    select_session(mobile, "Codex")
    small = mobile.locator(".status-line")
    small.wait_for(timeout=5000)
    check("the status line fits a phone",
          small.text_content() == text and mobile.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    if shots:
        page.screenshot(path=str(shots / "status-line.png"))
        mobile.screenshot(path=str(shots / "status-line-mobile.png"))
    select_session(page, "Grok")
    check("a status line stays with its session", line.is_hidden())
    select_session(page, "Codex")
    line.wait_for(timeout=5000)
    codex.emit(FactKind.STATUS_LINE, {}, {"text": ""})
    line.wait_for(state="hidden", timeout=5000)
    check("an empty status line clears it without a prompt", codex.performed.empty())


def check_waiting_first(page: Page, grok: ScriptedDriver, check: Check, shots: Path | None) -> None:
    titles = page.locator("#session-list .group-title")
    before = titles.all_text_contents()
    row = page.locator("#session-list .session", has_text="Grok")
    row.focus()
    emit_ticket(grok, "wait-first", "Look at this", "approval")
    first = page.locator("#session-list .group").first
    first.locator(".group-title", has_text="需要处理").wait_for(timeout=5000)
    check("a session that waits for the user comes first and names its project",
          first.locator(".session").count() == 1 and first.locator(".session-name").text_content() == "Grok · deskhelm")
    check("the moved row keeps the keyboard focus", row.evaluate("(node) => node === document.activeElement"))
    if shots:
        page.screenshot(path=str(shots / "waiting-first.png"))
    grok.emit(FactKind.REQUEST_RESOLVED, {"provider_ref": "wait-first", "by": "native"})
    page.locator("#session-list .group-title", has_text="需要处理").wait_for(state="detached", timeout=5000)
    check("a settled session goes back to its project", titles.all_text_contents() == before)
    forget(grok)


def check_subagents(page: Page, mobile: Page, codex: ScriptedDriver, check: Check, shots: Path | None) -> None:
    chip = page.locator(".agents-chip")
    check("a session without subagents shows no count", chip.is_hidden())

    def agent(ref: str, status: str, **content) -> None:
        codex.emit(FactKind.AGENT, {"agent_ref": ref, "status": status}, content)

    def say(ref: str, text: str, phase: str = "complete", message: str = "") -> None:
        meta = {"message_ref": message or text, "role": "assistant", "phase": phase, "agent_ref": ref}
        codex.emit(FactKind.MESSAGE, meta, {"text": text})

    agent("s1", "running", name="<b>检查测试</b>", role="Explore", task="找出失败的测试")
    agent("s2", "running", name="整理文档")
    say("s1", "Sub **first** reply")
    codex.emit(FactKind.TOOL, {"tool_ref": "sub-tool", "label": "command", "phase": "start", "agent_ref": "s1"}, {"text": "ls tests"})
    page.locator(".agents-chip", has_text="2 个子代理运行中").wait_for(timeout=5000)
    check("a subagent's activity stays out of the conversation", page.locator("#transcript", has_text="Sub first reply").count() == 0)
    chip.click()
    panel = page.locator("#agents")
    panel.locator(".msg.assistant", has_text="Sub first reply").wait_for(timeout=5000)
    tabs = panel.locator("[role=tab]")
    check("the panel shows each subagent as a tab, its name as text",
          tabs.count() == 2 and tabs.first.locator("b").count() == 0 and "<b>检查测试</b>" in tabs.first.text_content())
    check("a subagent's tool and reply render as in a conversation",
          panel.locator(".md strong", has_text="first").count() == 1 and panel.locator(".tool-title").text_content() == "ls tests")
    say("s1", "Live ", "delta", "live")
    say("s1", "text", "delta", "live")
    panel.locator(".msg.assistant.is-streaming", has_text="Live text").wait_for(timeout=5000)
    check("a running subagent streams into the open panel", True)
    if shots:
        page.screenshot(path=str(shots / "subagents.png"))
    main, side = (page.locator(name).bounding_box()["width"] for name in (".main", "#agents"))
    check("the panel takes half of the conversation", abs(main - side) < 4)
    grip = panel.locator(".agents-grip")
    grip.focus()
    page.keyboard.press("ArrowLeft")
    wider = panel.bounding_box()["width"]
    box = grip.bounding_box()
    page.mouse.move(box["x"] + 4, 300)
    page.mouse.down()
    page.mouse.move(box["x"] + 900, 300)
    page.mouse.up()
    narrow = panel.bounding_box()["width"]
    grip.dblclick(position={"x": 4, "y": 300})
    check("the divider moves by keyboard and pointer, within its bounds, and resets",
          (wider > side, narrow, abs(panel.bounding_box()["width"] - side) < 4) == (True, 360, True))
    tabs.first.focus()
    page.keyboard.press("ArrowRight")
    panel.locator('[aria-selected="true"]', has_text="整理文档").wait_for(timeout=5000)
    check("arrow keys change the tab and its transcript", panel.locator(".msg", has_text="Sub first reply").count() == 0)
    agent("s1", "completed")
    agent("s2", "failed")
    page.locator(".agents-chip", has_text="子代理 2").wait_for(timeout=5000)
    check("a finished subagent keeps its tab", tabs.count() == 2)
    page.click('[aria-label="会话详情"]')
    check("the panel and the details take turns", panel.is_hidden() and page.locator("#details").is_visible())
    page.click('[aria-label="关闭详情"]')
    chip.click()
    panel.wait_for(timeout=5000)
    page.keyboard.press("Escape")
    check("Escape closes the panel and returns the focus",
          panel.is_hidden() and page.evaluate("document.activeElement.className").startswith("agents-chip"))
    select_session(mobile, "Codex")
    mobile.locator(".agents-chip").click()
    mobile.locator("#agents .msg.assistant", has_text="Sub first reply").wait_for(timeout=5000)
    check("the panel fits a phone", mobile.evaluate("document.documentElement.scrollWidth <= innerWidth"))
    if shots:
        mobile.screenshot(path=str(shots / "subagents-mobile.png"))
    mobile.click('[aria-label="关闭子代理"]')
    check("looking at subagents asks the agent for nothing", codex.performed.empty())


def run(page: Page, mobile: Page, drivers: dict[str, ScriptedDriver], check: Check, shots: Path | None, restart_bridge) -> None:
    codex, claude = drivers["codex"], drivers["claude"]
    page.locator("#session-list .session", has_text="Codex").click()
    page.locator("#prompt:not([disabled])").wait_for(timeout=10_000)
    check("the selected session names the agent", page.locator("#topbar h1").text_content() == "Codex")
    page.locator(".chip .chip-label", has_text="GPT-5.5 Codex · 中").wait_for(timeout=5000)
    codex.emit(FactKind.CATALOG, content={"catalog": {**CATALOG, "reasoning_effort": "high"}})
    page.locator(".chip .chip-label", has_text="GPT-5.5 Codex · 高").wait_for(timeout=5000)
    check("the model chip follows each catalog the host pushes", True)
    page.click(".chip")
    page.locator(".menu .reset-choice").click()
    reset = codex.take(EffectKind.CONFIGURE)
    check("the model menu can return to the agent's own setting", (reset["model"], reset["effort"]) == (None, None))
    page.keyboard.press("Escape")

    access = page.locator("#session-access")
    page.once("dialog", lambda dialog: dialog.dismiss())
    access.select_option("full")
    check("取消完全访问不派发", access.input_value() == "read-only" and codex.performed.empty())
    page.once("dialog", lambda dialog: dialog.accept())
    access.select_option("full")
    change = codex.take(EffectKind.CONFIGURE)
    check("权限单独派发，不预报成功", change.get("access") == "full" and "model" not in change
          and access.input_value() == "read-only")
    for mode in ("pending", "full"):
        codex.emit(FactKind.CATALOG, content={"catalog": {**CATALOG, "access": mode}})
        page.locator(f'#session-access:has(option[value="{mode}"]:checked)').wait_for(timeout=5000)
        check("权限状态 " + mode, access.is_disabled() == (mode == "pending"))
    access.select_option("read-only")
    check("权限可切回只读", codex.take(EffectKind.CONFIGURE).get("access") == "read-only")
    codex.emit(FactKind.CATALOG, content={"catalog": CATALOG})
    check_waiting_first(page, drivers["grok"], check, shots)
    check_status_line(page, mobile, codex, check, shots)
    check_subagents(page, mobile, codex, check, shots)

    # Markdown and tools from the replay window.
    check("a reply renders Markdown code, lists, and tables",
          page.locator(".msg.assistant .md .code pre").count() == 1
          and page.locator(".msg.assistant .md ol li").count() == 2
          and page.locator(".msg.assistant .md table td").count() == 2)
    check("a tool row shows its command line", page.locator(".tool .tool-title").first.text_content() == "uv run pytest")
    page.locator(".tool.is-failed .tool-head").click()
    check("a failed tool opens to its output", "1 failed" in page.locator(".tool.is-failed pre").text_content())
    codex.emit(FactKind.TOOL, {"tool_ref": "t1", "label": "command", "phase": "complete", "exit_code": 1, "status": "failed"}, {"text": ""})
    page.wait_for_timeout(300)
    check("an open tool stays open across an update", page.locator(".tool.is-failed.is-open").count() == 1)
    check("a failed tool shows its exit code", page.locator(".tool.is-failed .tool-status").text_content() == "退出码 1")
    codex.emit(FactKind.TOOL, {"tool_ref": "t2", "label": "command", "phase": "start"}, {"text": "rm -rf build"})
    codex.emit(FactKind.TOOL, {"tool_ref": "t2", "label": "command", "phase": "complete", "status": "declined"}, {"text": ""})
    page.locator(".tool.is-declined").wait_for(timeout=5000)
    check("a declined tool says it was declined", page.locator(".tool.is-declined .tool-status").text_content() == "已拒绝")

    # Streaming.
    codex.emit(FactKind.TURN_STARTED, {"turn_ref": "x2"})
    codex.emit(FactKind.TOOL, {"tool_ref": "t9", "label": "command", "phase": "start"}, {"text": "sleep 60"})
    page.locator(".composer .stop").wait_for(timeout=5000)
    for piece in ("Look", "ing at ", "it"):
        codex.emit(FactKind.MESSAGE, {"message_ref": "a2", "role": "assistant", "phase": "delta"}, {"text": piece})
    page.locator(".msg.assistant.is-streaming", has_text="Looking at it").wait_for(timeout=5000)
    check("a streaming reply grows in place", page.locator(".msg.assistant.is-streaming").count() == 1)
    codex.emit(FactKind.MESSAGE, {"message_ref": "a2", "role": "assistant", "phase": "complete"}, {"text": "Looking at it now."})
    page.locator(".msg.assistant:not(.is-streaming)", has_text="Looking at it now.").wait_for(timeout=5000)
    check("the finished reply replaces the stream", page.locator(".msg.assistant.is-streaming").count() == 0)
    check_streamed_markdown(page, codex, check)

    # Markdown that once broke the page.
    tricky = "### Using C#\n\n```python print('hi')``` stays inline.\n\nAfter the inline code."
    codex.emit(FactKind.MESSAGE, {"message_ref": "md1", "role": "assistant", "phase": "complete"}, {"text": tricky})
    reply = page.locator(".msg.assistant", has_text="After the inline code.")
    reply.wait_for(timeout=5000)
    check("a heading keeps a # that follows a word", reply.locator("h3").text_content() == "Using C#")
    check("inline code that starts with three backticks opens no block",
          reply.locator(".code").count() == 0 and reply.locator("p", has_text="After the inline code.").count() == 1)
    check_images(page, codex, check, shots)
    codex.emit(FactKind.MESSAGE, {"message_ref": "md2", "role": "assistant", "phase": "complete"},
               {"text": "- " * 3000 + "x\n  y\n\nNESTED-END"})
    page.locator(".msg.assistant", has_text="NESTED-END").wait_for(timeout=5000)
    check("nesting deeper than anyone writes still renders", True)
    started = time.monotonic()
    codex.emit(FactKind.MESSAGE, {"message_ref": "md3", "role": "assistant", "phase": "complete"},
               {"text": "# a" + " " * 6000 + "b\n\nHEADING-END"})
    codex.emit(FactKind.MESSAGE, {"message_ref": "md4", "role": "assistant", "phase": "complete"},
               {"text": ("see `src/f.py`, " * 4000)[:60_000] + " LONG-END"})
    page.locator(".msg.assistant", has_text="LONG-END").wait_for(timeout=15_000)
    page.locator(".msg.assistant", has_text="HEADING-END").wait_for(timeout=1000)
    check("lines that once took seconds render quickly", time.monotonic() - started < 3)

    # Interrupt while working.
    page.click(".composer .stop")
    codex.take(EffectKind.INTERRUPT)
    check("stop sends an interrupt", True)
    codex.emit(FactKind.TURN_TERMINAL, {"status": "interrupted", "reusable": True, "turn_ref": "x2"}, {})
    page.locator(".turn", has_text="这一轮已中断").wait_for(timeout=5000)
    check("the interrupted turn is marked", page.locator(".composer .stop").is_hidden())
    check("a tool still running when its turn ends shows as stopped",
          page.locator(".tool", has_text="sleep 60").locator(".tool-status").text_content() == "已停止")

    check_attachments(page, codex, check, shots)

    # Prompt outcomes.
    send(page, "first prompt")
    command_id = codex.take(EffectKind.SUBMIT)["command_id"]
    pending(page, "first prompt").wait_for(timeout=5000)
    user_message(codex, command_id, "first prompt")
    pending(page, "first prompt").wait_for(state="detached", timeout=5000)
    check("a sent prompt settles into one user message by command id",
          page.locator(".items .msg.user", has_text="first prompt").count() == 1)
    codex.silent = True
    send(page, "maybe arrived")
    pending(page, "maybe arrived").locator(".msg-state", has_text="结果未知").wait_for(timeout=12_000)
    check("dispatch_failed is labelled unknown", pending(page, "maybe arrived").get_attribute("class").count("is-unknown") == 1)
    codex.silent = False
    # A prompt the agent could not take waits in the Bridge's queue (ADR 0059).
    codex.outcome = EffectOutcome.UNDELIVERED
    send(page, "not delivered")
    refused = page.locator(".tail .msg.user.is-queued", has_text="not delivered")
    refused.wait_for(timeout=5000)
    check("a prompt the agent could not take waits in the queue", page.input_value("#prompt") == "")
    refused.locator("button", has_text="撤回").click()
    refused.wait_for(state="detached", timeout=5000)
    # The queue empties before the withdrawal's own response restores the text.
    expect(page.locator("#prompt")).to_have_value("not delivered", timeout=5000)
    check("a withdrawn prompt returns to the composer", True)
    page.fill("#prompt", "")
    codex.outcome = EffectOutcome.ACCEPTED
    forget(codex)
    page.route("**/api/control", lambda route: route.abort())
    send(page, "lost response")
    pending(page, "lost response").locator(".msg-state", has_text="结果未知").wait_for(timeout=5000)
    check("a lost response is labelled unknown", announced(page, "页面没有收到回应，结果未知"))
    page.unroute("**/api/control")

    # While a turn runs, a prompt waits for it to end or joins it with send now.
    codex.emit(FactKind.TURN_STARTED, {"turn_ref": "x3"})
    page.locator(".composer .send-now").wait_for(timeout=5000)
    check("a running turn offers send now and says prompts queue",
          "排队" in (page.get_attribute("#prompt", "placeholder") or ""))
    send(page, "after this turn")
    waiting = page.locator(".tail .msg.user.is-queued", has_text="after this turn")
    waiting.wait_for(timeout=5000)
    check("a prompt sent during a turn waits by the composer",
          codex.performed.empty() and page.locator(".items .msg.user", has_text="after this turn").count() == 0)
    if shots:
        page.screenshot(path=str(shots / "queued.png"))
    waiting.locator("button", has_text="立即发送").click()
    steered = codex.take(EffectKind.SUBMIT)
    check("send now hands a waiting prompt to the running turn",
          (steered["text"], steered.get("steer")) == ("after this turn", True))
    waiting.wait_for(state="detached", timeout=5000)
    user_message(codex, steered["command_id"], "after this turn")
    page.fill("#prompt", "straight in")
    page.click(".composer .send-now")
    now = codex.take(EffectKind.SUBMIT)
    check("send now in the composer joins the running turn", (now["text"], now.get("steer")) == ("straight in", True))
    user_message(codex, now["command_id"], "straight in")
    send(page, "next turn")
    page.locator(".tail .msg.user.is-queued", has_text="next turn").wait_for(timeout=5000)
    codex.emit(FactKind.TURN_TERMINAL, {"status": "completed", "reusable": True, "turn_ref": "x3"}, {})
    later = codex.take(EffectKind.SUBMIT)
    check("a waiting prompt starts the next turn once this one ends", (later["text"], "steer" in later) == ("next turn", False))
    user_message(codex, later["command_id"], "next turn")
    page.locator(".tail .msg.user.is-queued").wait_for(state="detached", timeout=5000)
    check("each delivered prompt shows once, as its user message",
          all(page.locator(".items .msg.user", has_text=text).count() == 1
              for text in ("after this turn", "straight in", "next turn")))
    check("send now leaves with the turn", page.locator(".composer .send-now").is_hidden())

    # Attention without a request the page can answer.
    codex.emit(FactKind.STATUS, {"attention": True})
    page.locator(".tail .notice-card.is-warn").wait_for(timeout=5000)
    check("a wait for approval with no request says where to answer it", True)
    codex.emit(FactKind.STATUS, {"attention": False})
    page.locator(".tail .notice-card.is-warn").wait_for(state="detached", timeout=5000)

    # Approval.
    codex.emit(FactKind.REQUEST_OPENED, {"provider_ref": "r1", "kind": "approval", "summary": "Run git push",
                                         "expires_at": int(time.time() * 1000) + 120_000, "answerable": True},
               {"detail": "git push origin main <b>"})
    approve = page.locator(".approval.is-live .button.primary")
    approve.wait_for(timeout=5000)
    check("a pending approval shows a countdown", "有效" in page.locator(".approval-time").text_content())
    check("an approval shows what it would allow, as text",
          page.locator(".approval.is-live .approval-detail").text_content() == "git push origin main <b>"
          and page.locator(".approval.is-live .approval-detail b").count() == 0)
    check("the session list counts the approval", page.locator(".session .badge").first.text_content() == "1")
    check("the tab title counts the approval", page.title() == "(1) DeskHelm")
    if shots:
        page.screenshot(path=str(shots / "approval.png"))
    approve.focus()
    codex.emit(FactKind.STATUS, {"attention": True})
    codex.emit(FactKind.STATUS, {"attention": False})
    codex.emit(FactKind.MESSAGE, {"message_ref": "focus-check", "role": "assistant", "phase": "complete"},
               {"text": "Approval focus check"})
    page.locator(".msg.assistant", has_text="Approval focus check").wait_for(timeout=5000)
    check("an unrelated session update preserves keyboard focus on the approval",
          approve.evaluate("node => document.activeElement === node"))
    approve.click()
    decision = codex.take(EffectKind.RESPOND)
    check("approve sends the vendor reference", (decision["provider_ref"], decision["decision"]) == ("r1", "approve"))
    codex.emit(FactKind.REQUEST_RESOLVED, {"provider_ref": "r1", "by": "deskhelm"})
    page.locator(".approval-state", has_text="已批准").wait_for(timeout=5000)
    check("a decided approval says how it ended", page.locator(".approval.is-live").count() == 0)
    codex.emit(FactKind.REQUEST_OPENED, {"provider_ref": "r5", "kind": "approval", "summary": "Answered in the TUI",
                                         "expires_at": int(time.time() * 1000) + 120_000, "answerable": True})
    page.locator(".approval.is-live", has_text="Answered in the TUI").wait_for(timeout=5000)
    codex.emit(FactKind.REQUEST_RESOLVED, {"provider_ref": "r5", "by": "native"})
    answered = page.locator(".approval", has_text="Answered in the TUI")
    answered.locator(".approval-state", has_text="已在 Agent 里处理").wait_for(timeout=5000)
    check("an approval answered in the agent's own interface says so", True)

    # Questions: answered on the page, a half-typed answer kept while the agent
    # works, and an answer given in the agent's own interface.
    def question(ref: str, title: str, options: list[str]) -> None:
        meta = {"provider_ref": ref, "kind": "input", "summary": "Codex requested user input",
                "expires_at": int(time.time() * 1000) + 3_600_000, "answerable": True, "blocking": False}
        asked = {"id": "0", "title": title, "options": [{"label": label} for label in options], "other": True}
        codex.emit(FactKind.REQUEST_OPENED, meta, {"detail": title, "questions": [asked]})

    question("q1", "Which board?", ["Board A", "Board B"])
    card = page.locator(".question-card.is-live", has_text="Which board?")
    card.wait_for(timeout=5000)
    radios = card.locator(".answer-option input[type=radio]")
    check("a question offers its options and another answer, the first chosen",
          radios.count() == 3 and radios.first.is_checked())
    check("a question nobody waits on neither queues prompts nor offers stop",
          "排队" not in (page.get_attribute("#prompt", "placeholder") or "")
          and page.locator(".composer .stop").is_hidden() and page.locator(".composer .send-now").is_hidden())
    if shots:
        page.screenshot(path=str(shots / "question.png"))
    card.locator(".answer-option", has_text="Board B").click()
    card.locator(".question-actions .button.primary").click()
    answer = codex.take(EffectKind.ANSWER)
    check("an answer names its question", (answer["provider_ref"], answer["answers"]) == ("q1", {"0": ["Board B"]}))
    answered = page.locator(".question-card", has_text="Which board?")
    answered.locator(".approval-state", has_text="已回答").wait_for(timeout=5000)
    check("an answered question shows its answer", "Board B" in answered.locator(".question-answer").text_content())

    question("q2", "Anything else?", [])
    field = page.locator(".question-card.is-live", has_text="Anything else?").locator(".answer-input")
    field.wait_for(timeout=5000)
    field.click()
    page.keyboard.type("keep the ")
    # The session view changes while the user types.
    codex.emit(FactKind.CATALOG, content={"catalog": CATALOG})
    page.wait_for_timeout(500)
    page.keyboard.type("old one")
    check("a half-typed answer survives the agent's other activity", field.input_value() == "keep the old one")
    page.keyboard.press("Enter")
    answer = codex.take(EffectKind.ANSWER)
    check("Enter sends a free-text answer", answer["answers"] == {"0": ["keep the old one"]})

    question("q3", "Which port?", ["8080", "9090"])
    page.locator(".question-card.is-live", has_text="Which port?").wait_for(timeout=5000)
    codex.emit(FactKind.REQUEST_RESOLVED, {"provider_ref": "q3", "by": "native"}, {"answers": {"0": ["9090"]}})
    native = page.locator(".question-card", has_text="Which port?")
    native.locator(".approval-state", has_text="已在 Agent 里回答").wait_for(timeout=5000)
    check("a question answered in the agent's own interface shows that answer",
          "9090" in native.locator(".question-answer").text_content())

    question("q4", "Already handled?", ["A", "B"])
    handled = page.locator(".question-card", has_text="Already handled?")
    handled.get_by_role("button", name="清除提问提醒").click(timeout=5000)
    handled.locator(".approval-state", has_text="已手动处理").wait_for(timeout=5000)
    check("dismissing a question retains the card without dispatching an answer",
          not handled.locator("form").count() and codex.performed.empty())

    # Focus, details, and switching.
    page.click("#topbar .button.ghost")
    page.locator("#topbar .button.ghost.is-on").wait_for(timeout=5000)
    page.locator("#session-list .session", has_text="Codex").locator(".focus-mark").wait_for(timeout=5000)
    check("focus marks the session for voice", page.locator(".session .focus-mark:not([hidden])").count() == 1)
    page.click("#topbar [aria-label='会话详情']")
    page.locator(".details .catalog .name", has_text="github").wait_for(timeout=5000)
    check("details list the MCP servers", True)
    page.keyboard.press("Escape")

    # A session row stays clickable while another session streams.
    streaming = threading.Event()

    def stream() -> None:
        count = 0
        while not streaming.is_set():
            claude.emit(FactKind.MESSAGE, {"message_ref": "c-stream", "role": "assistant", "phase": "delta"},
                        {"text": f"word{count} "})
            count += 1
            time.sleep(0.03)

    streamer = threading.Thread(target=stream, daemon=True)
    streamer.start()
    try:
        page.locator("#session-list .session", has_text="Grok").click()
        page.locator("#topbar h1", has_text="Grok").wait_for(timeout=3000)
        check("a session row stays clickable while another session streams", True)
    finally:
        streaming.set()
        streamer.join()
    grok = drivers["grok"]
    grok.emit(FactKind.TURN_STARTED, {"turn_ref": "g1"})
    grok.emit(FactKind.TURN_TERMINAL, {"status": "failed", "failure": "usage_limit", "reusable": True, "turn_ref": "g1"}, {})
    page.locator("#topbar .pill", has_text="失败：用量已到上限").wait_for(timeout=5000)
    # The session list redraws on the next animation frame.
    row_state = page.locator("#session-list .session", has_text="Grok").locator(".state")
    row_state.filter(has_text="失败").wait_for(timeout=5000)
    check("a session whose last turn failed says so and why", row_state.text_content() == "失败")
    claude.emit(FactKind.MESSAGE, {"message_ref": "c-stream", "role": "assistant", "phase": "complete"}, {"text": "streamed"})
    page.locator("#session-list .session", has_text="Claude").click()
    page.locator(".msg.user", has_text="Summarize the pricing page").wait_for(timeout=5000)
    check("switching sessions switches the transcript", page.locator("#topbar h1").text_content() == "Claude")
    catalog = {"model": "", "models": [], "access": "default"}
    claude.emit(FactKind.CATALOG, content={"catalog": catalog})
    expect(access).to_have_value("default")
    check("Claude 只提供默认审批与完全访问", not page.locator(".chip").is_visible()
          and access.locator("option:not([hidden])").all_text_contents() == ["完全访问", "默认审批"])
    page.once("dialog", lambda dialog: dialog.accept())
    access.select_option("full")
    check("Claude 可开启完全访问", claude.take(EffectKind.CONFIGURE).get("access") == "full")
    claude.emit(FactKind.CATALOG, content={"catalog": {**catalog, "access": "full"}})
    expect(access).to_have_value("full")
    access.select_option("default")
    check("Claude 可恢复默认审批", claude.take(EffectKind.CONFIGURE).get("access") == "default")
    claude.emit(FactKind.CATALOG, content={"catalog": catalog})
    expect(access).to_have_value("default")
    claude.emit(FactKind.MESSAGE, {"message_ref": "c2", "role": "assistant", "phase": "complete"}, {"text": "Second note."})
    page.locator(".msg.assistant", has_text="Second note.").wait_for(timeout=5000)
    drivers["grok"].emit(FactKind.MESSAGE, {"message_ref": "g1", "role": "assistant", "phase": "complete"}, {"text": "Grok news."})
    page.locator("#session-list .session", has_text="Grok").locator(".unseen").wait_for(timeout=5000)
    check("new activity elsewhere is marked unseen",
          page.locator("#session-list .session", has_text="Claude").locator(".unseen:not([hidden])").count() == 0)
    page.reload()
    page.locator("#topbar h1", has_text="Claude").wait_for(timeout=5000)
    check("the selection survives a reload", page.locator(".msg.assistant", has_text="Second note.").count() == 1)

    claude.emit(FactKind.REQUEST_OPENED, {
        "provider_ref": "ask", "kind": "input", "summary": "Claude 在提问",
        "expires_at": int(time.time() * 1000) + 60_000, "answerable": True,
    }, {"questions": [
        {"id": "0", "title": "Which theme?", "options": [{"label": "Blue"}, {"label": "Green"}], "other": True},
        {"id": "1", "title": "Which formats?", "header": "Formats", "multi": True, "other": True,
         "options": [{"label": "PNG", "description": "Raster"}, {"label": "SVG"}, {"label": "PDF"}]},
    ]})
    group = page.locator(".question-card.is-live", has_text="Which formats?")
    group.wait_for(timeout=5000)
    submit = group.locator(".question-actions .button.primary")
    checks = group.locator("input[type=checkbox]")
    check("a Claude group requires a selection on each multiple-choice question",
          submit.is_disabled() and checks.count() == 4 and "可多选" in group.text_content())
    for label in ("Green", "PDF", "PNG"):
        group.locator(".answer-option", has_text=label).click()
    checks.last.check()
    check("selecting another answer requires text", submit.is_disabled())
    group.locator(".answer-input").last.fill("WebP")
    checks.nth(1).check()
    checks.nth(1).uncheck()
    check("typing another answer preserves the checked formats",
          submit.is_enabled() and checks.first.is_checked() and checks.nth(2).is_checked())
    submit.click()
    answer = claude.take(EffectKind.ANSWER)
    check("the group sends one answer with options in question order and the custom answer",
          (answer["provider_ref"], answer["answers"]) == ("ask", {"0": ["Green"], "1": ["PNG", "PDF", "WebP"]}))
    group.wait_for(state="detached", timeout=5000)

    # Theme.
    before = page.locator("html").get_attribute("data-theme")
    page.click("#prefs summary")
    page.select_option("#theme", "light" if before == "dark" else "dark")
    page.click("#topbar")
    check("the settings close when another part is used", not page.locator("#theme").is_visible())
    page.click("#collapse-sidebar")
    rail = page.locator("#sidebar").bounding_box()["width"]
    row = page.locator("#session-list .session", has_text="Codex").first
    check("the collapsed sidebar keeps each agent's mark", rail < 70 and row.locator(".agent-logo svg").is_visible())
    if shots:
        page.screenshot(path=str(shots / "sidebar-collapsed.png"))
    row.click()
    page.locator("#topbar h1", has_text="Codex").wait_for(timeout=5000)
    page.locator("#session-list .session", has_text="Claude").first.click()
    page.reload()
    page.locator("#topbar h1", has_text="Claude").wait_for(timeout=5000)
    check("the sidebar stays collapsed", page.locator("#sidebar").bounding_box()["width"] == rail)
    page.click("#collapse-sidebar")
    page.reload()
    page.locator("#topbar h1", has_text="Claude").wait_for(timeout=5000)
    check("the theme choice persists", page.locator("html").get_attribute("data-theme") != before)

    shared_session(page, mobile, codex, check, shots)
    reconnect_page(page, mobile, codex, check)

    # A Bridge restart rebuilds an open approval, which the Bridge announces again.
    page.locator("#session-list .session", has_text="Codex").click()
    request = {"provider_ref": "r2", "kind": "approval", "summary": "Edit config",
               "expires_at": int(time.time() * 1000) + 120_000, "answerable": True}
    codex.emit(FactKind.REQUEST_OPENED, request, {"detail": "config.toml"})
    page.locator(".items .approval.is-live", has_text="Edit config").wait_for(timeout=5000)
    prior_approval = page.locator(".items .approval.is-live .button.primary").element_handle()
    restart_posts = []
    page.on("request", lambda request: restart_posts.append(request.post_data_json)
            if request.url.endswith("/api/control") else None)
    mobile.fill("#prompt", "draft across Bridge restart")
    codex.open_requests = (OpenRequest.from_dict({**request, "detail": "config.toml"}),)
    restart_bridge()
    # The old card stays until the page learns of the new Bridge; then the
    # rebuilt approval arrives as a new card, answerable once the web process
    # is connected again.
    page.locator("#banner", has_text="Bridge 已重启").wait_for(timeout=15_000)
    rebuilt = page.locator(".items .approval.is-live", has_text="Edit config")
    answer = rebuilt.locator(".button.primary:not([disabled])")
    answer.wait_for(timeout=15_000)
    check("an approval rebuilt after a Bridge restart keeps its detail",
          rebuilt.locator(".approval-detail").text_content() == "config.toml")
    check("the chosen session is shown again after the restart", page.locator("#topbar h1").text_content() == "Codex")
    check("a restart marks no session as having new activity", page.locator("#session-list .unseen:not([hidden])").count() == 0)
    check("an approval rebuilt after a Bridge restart can still be answered", rebuilt.count() == 1)
    prior_approval.evaluate("(button) => button.click()")
    mobile.locator("#banner", has_text="Bridge 已重启").wait_for(timeout=5000)
    mobile.locator("#prompt:not([disabled])").wait_for(timeout=5000)
    check("the old ticket cannot submit and the same mobile session keeps its unsent draft",
          not restart_posts and mobile.input_value("#prompt") == "draft across Bridge restart")
    answer.click()
    decision = codex.take(EffectKind.RESPOND)
    check("the rebuilt approval reaches the vendor request", (decision["provider_ref"], decision["decision"]) == ("r2", "approve"))


def check_launch(desktop: Page, mobile: Page, path: Path, links: list[BridgeLink], check: Check,
                 shots: Path | None, web: WebSurface) -> None:
    def open_picker(page):
        if not page.locator("#new-session").is_visible():
            page.locator(".topbar button.only-narrow").click()
        page.locator("#new-session").click()
        picker = page.get_by_role("dialog", name="新建会话")
        picker.get_by_role("button", name="workspace").click()
        picker.get_by_role("button", name="应用开发").click()
        picker.get_by_role("button", name="上一级").click()
        picker.get_by_role("button", name="应用开发").click()
        picker.get_by_role("button", name="demo project").wait_for()
        return picker

    web.replace_launch_roots({})
    desktop.locator("#new-session").click()
    picker = desktop.get_by_role("dialog", name="新建会话")
    picker.get_by_text("请在电脑运行 deskhelm，输入 7", exact=False).wait_for()
    check("an empty catalog points to the connection menu and working directory number",
          "输入 7" in picker.inner_text() and not picker.get_by_role("button", name="创建会话").is_visible())
    web.replace_launch_roots(LaunchDirectories([], [f"workspace={path.parent}"]).grants)
    picker.get_by_role("button", name="重新读取").click()
    picker.get_by_role("button", name="workspace").wait_for()
    check("a newly confirmed root appears without reconnecting or starting an agent",
          not (path.parent / "started").exists())
    picker.get_by_role("button", name="关闭").click()

    picker = open_picker(mobile)
    check("the phone layout browses only directories and fits the screen",
          picker.locator(".launch-path").text_content() == "workspace / 应用开发"
          and picker.locator(".launch-folder").count() == 1
          and picker.evaluate("node => node.scrollWidth <= node.clientWidth"))
    picker.get_by_role("radio", name="Claude Code").check()
    picker.get_by_role("radio", name="完全访问").check()
    check("窄屏显示完全访问警告且无需横向滚动",
          picker.locator(".launch-notice.warning").is_visible()
          and picker.evaluate("node => node.scrollWidth <= node.clientWidth"))
    if shots:
        mobile.screenshot(path=str(shots / "mobile-launch.png"))
    picker.get_by_role("button", name="关闭").click()
    check("closing the picker does not start a host", not (path.parent / "started").exists())

    picker = open_picker(desktop)
    picker.get_by_role("button", name="demo project").click()
    picker.get_by_text("没有子目录", exact=False).wait_for()
    create = picker.get_by_role("button", name="创建会话")
    check("launch requires an explicit agent", create.is_disabled())
    picker.get_by_role("radio", name="Codex").check()
    access = picker.get_by_role("radio", name="默认审批")
    check("Codex defaults to sandboxed launches", access.is_checked())
    picker.get_by_role("radio", name="完全访问").check()
    desktop.once("dialog", lambda dialog: dialog.dismiss())
    create.click()
    check("cancelling full access starts no process", not (path.parent / "started").exists() and create.is_enabled())
    def confirm_launch(route: Route):
        submissions.append(route.request.post_data_json)
        route.fulfill(status=403, json={"error": "launch_not_allowed"})

    submissions = []
    desktop.route("**/api/launch", confirm_launch)
    desktop.once("dialog", lambda dialog: dialog.accept())
    create.click()
    picker.get_by_text("工作目录或 Agent 已不可用", exact=False).wait_for()
    check("confirmation sends full access once then resets the selection",
          len(submissions) == 1 and submissions[0]["access"] == "full" and access.is_checked())
    desktop.unroute("**/api/launch", confirm_launch)
    picker.get_by_role("button", name="关闭").click()
    picker = open_picker(desktop)
    picker.get_by_role("button", name="demo project").click()
    picker.get_by_text("没有子目录", exact=False).wait_for()
    picker.get_by_role("radio", name="Codex").check()
    picker.get_by_role("radio", name="完全访问").check()
    picker.get_by_role("radio", name="Claude Code").check()
    check("changing agent forgets full access", access.is_visible() and access.is_checked()
          and "按 Claude 规则询问" in picker.inner_text())
    picker.get_by_role("radio", name="完全访问").check()
    desktop.once("dialog", lambda dialog: dialog.dismiss())
    picker.get_by_role("button", name="创建会话").click()
    check("取消 Claude 完全访问不启动进程", not (path.parent / "started").exists())
    desktop.route("**/api/launch", confirm_launch)
    desktop.once("dialog", lambda dialog: dialog.accept())
    create.click()
    picker.get_by_text("工作目录或 Agent 已不可用", exact=False).wait_for()
    check("确认 Claude 完全访问仅提交一次并重置选择",
          len(submissions) == 2 and submissions[-1]["agent_id"] == "claude"
          and submissions[-1]["access"] == "full" and access.is_checked())
    desktop.unroute("**/api/launch", confirm_launch)
    picker.get_by_role("button", name="关闭").click()
    picker = open_picker(desktop)
    picker.get_by_role("button", name="demo project").click()
    picker.get_by_text("没有子目录", exact=False).wait_for()
    picker.get_by_role("radio", name="Claude Code").check()
    if shots:
        desktop.screenshot(path=str(shots / "desktop-launch.png"))
    writes = []

    def lose_reply(route: Route):
        writes.append(route.request.post_data_json)
        route.fetch()
        route.abort()

    desktop.route("**/api/launch", lose_reply)
    create.click()
    picker.get_by_text("正在创建…").wait_for()
    record = path.parent / "started"
    deadline = time.monotonic() + 4
    while not record.exists() and time.monotonic() < deadline:
        desktop.wait_for_timeout(30)
    argv = record.read_text().splitlines()
    check("the host starts in the chosen nested project, without a prompt",
          Path(argv[0]) == path.parent / "应用开发" / "demo project" and argv[argv.index("deskhelm_host") + 1] == "claude"
          and argv[-2] == "--session-id" and picker.locator(".primary").is_disabled())
    driver = ScriptedDriver(capabilities())
    key = SessionKey("claude", argv[-1] + "-" + "a" * 32, Path(argv[0]).name)
    links.append(host(path, key, driver))
    picker.wait_for(state="hidden", timeout=5000)
    desktop.locator("#topbar .subtitle", has_text=key.project_id).wait_for(timeout=5000)
    check("a lost launch reply is recovered by receipt, with one POST and no prompt",
          len(writes) == 1 and writes[0]["project_id"].startswith("d-") and driver.performed.empty())
    desktop.unroute("**/api/launch", lose_reply)


def check_language(browser, web, codex, check, shots) -> None:
    """The page follows the browser, and a change keeps the session and the draft."""
    chinese = re.compile(r"[\u4e00-\u9fff]")
    english = browser.new_page(viewport={"width": 1280, "height": 860}, locale="en-US")
    english.goto(f"http://127.0.0.1:{web.port}/?token={TOKEN}")
    select_session(english, "Codex")
    english.get_by_role("button", name="New session").wait_for(timeout=5000)
    check("another browser language shows English", english.locator("html").get_attribute("lang") == "en")
    emit_ticket(codex, "lang", "git push origin main", "approval")
    english.get_by_text("Approval needed").wait_for(timeout=5000)
    # Agent content and names keep their own language; the page's words must not mix.
    words = english.evaluate("""() => [...document.querySelectorAll(
      'button, label, h2, h3, .hint, .connection, .status, .topbar .label, .approval strong, textarea, [aria-label]')]
      .filter((n) => n.offsetParent && !n.closest('option, select'))
      .flatMap((n) => [n.getAttribute('aria-label'), n.getAttribute('title'), n.getAttribute('placeholder'),
        ...[...n.childNodes].filter((c) => c.nodeType === 3).map((c) => c.data)]).filter(Boolean)""")
    mixed = [word for word in words if chinese.search(word) and "应用开发" not in word]
    shown = english.locator(".msg.user .msg-time").last
    check("a message shows when it was sent", bool(re.fullmatch(r"\d{2}:\d{2}", shown.text_content()))
          and abs(time.time() * 1000 - int(shown.get_attribute("data-at"))) < 600_000)
    check(f"the English page has no Chinese words of its own {mixed[:4]}", not mixed)
    if shots:
        english.screenshot(path=str(shots / "english.png"))
    # The controls beside the prompt must not cover each other when the subagent panel narrows it.
    codex.emit(FactKind.CATALOG, content={"catalog": CATALOG})
    codex.emit(FactKind.AGENT, {"agent_ref": "lang", "status": "running"}, {"name": "Tests", "role": "", "task": ""})
    english.locator(".agents-chip:not([hidden])").click()
    english.locator("#agents:not([hidden])").wait_for(timeout=5000)
    english.locator("#session-access:not([hidden])").wait_for(timeout=5000)
    overlap = english.evaluate("""() => {
      document.querySelector('.send-now').hidden = false;
      const row = [...document.querySelectorAll('.composer-left > *, .composer-right > *')]
        .map((n) => n.getBoundingClientRect()).filter((r) => r.width);
      return row.some((r, i) => i && r.left < row[i - 1].right - 1);
    }""")
    check("the English composer controls do not overlap beside the subagent panel", not overlap)
    if shots:
        english.screenshot(path=str(shots / "english-agents.png"))
    codex.emit(FactKind.AGENT, {"agent_ref": "lang", "status": "completed"}, {"name": "Tests", "role": "", "task": ""})
    english.locator("#prompt").fill("keep this draft")
    english.click("#prefs summary")
    english.select_option("#language", "zh")
    english.get_by_role("button", name="新建会话").wait_for(timeout=5000)
    english.locator("#prompt:not([disabled])").wait_for(timeout=5000)
    check("changing the language keeps the session and the draft",
          english.locator("#prompt").input_value() == "keep this draft"
          and "Codex" in english.locator("#topbar").text_content())
    english.click("#prefs summary")
    english.select_option("#language", "en")
    english.get_by_role("button", name="New session").wait_for(timeout=5000)
    english.locator("#prompt:not([disabled])").wait_for(timeout=5000)
    english.locator("#prompt").fill("")
    check("a chosen language is kept", english.locator("#language").input_value() == "en")
    codex.emit(FactKind.REQUEST_RESOLVED, {"provider_ref": "lang", "by": "native"})
    english.close()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chrome", default="/usr/bin/google-chrome")
    parser.add_argument("--screenshots", type=Path, default=None)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    check = Check()
    with tempfile.TemporaryDirectory() as directory, patch.dict("os.environ", {"XDG_RUNTIME_DIR": directory}):
        path = Path(directory) / "bridge.sock"
        bridge = {"server": BridgeServer(path, tick_seconds=0.05)}
        bridge["server"].start()

        def restart_bridge() -> None:
            bridge["server"].close()
            bridge["server"] = BridgeServer(path, tick_seconds=0.05)
            bridge["server"].start()

        drivers = {
            "codex": ScriptedDriver(capabilities(configure=frozenset({"model", "effort", "access"}),
                                                 catalog=frozenset({"models", "mcp", "skills"}),
                                                 user_input=InputSupport.ANSWERABLE,
                                                 prompt_attachment=True)),
            "claude": ScriptedDriver(capabilities(user_input=InputSupport.ANSWERABLE, configure=frozenset({"access"}),
                                                  catalog=frozenset({"models"}))),
            "grok": ScriptedDriver(capabilities()),
        }
        links = [host(path, key, drivers[key.agent_id]) for key in (CODEX, CLAUDE, GROK)]
        codex, claude = drivers["codex"], drivers["claude"]
        codex.emit(FactKind.CATALOG, content={"catalog": CATALOG})
        codex.emit(FactKind.TURN_STARTED, {"turn_ref": "x1"})
        codex.emit(FactKind.TOOL, {"tool_ref": "t1", "label": "command", "phase": "start"}, {"text": "uv run pytest"})
        codex.emit(FactKind.TOOL, {"tool_ref": "t1", "label": "command", "phase": "output", "stream": "stdout"},
                   {"text": "..F\n1 failed\n"})
        codex.emit(FactKind.TOOL, {"tool_ref": "t1", "label": "command", "phase": "complete", "exit_code": 1, "status": "failed"}, {"text": ""})
        codex.emit(FactKind.MESSAGE, {"message_ref": "a1", "role": "assistant", "phase": "complete"}, {"text": REPLY})
        codex.emit(FactKind.TURN_TERMINAL, {"status": "completed", "reusable": True, "turn_ref": "x1"}, {})
        claude.emit(FactKind.MESSAGE, {"message_ref": "c1", "role": "user", "phase": "complete"},
                    {"text": "Summarize the pricing page"})
        # Only this test listener sees the stand-in terminal and vendor.
        project = path.parent / "应用开发" / "demo project"
        project.mkdir(parents=True)
        (project.parent / "not a directory").touch()
        executable = path.parent / "kitty"
        executable.write_text('#!/bin/sh\nprintf "%s\\n" "$(pwd)" "$@" > "${0%/*}/started"\n')
        executable.chmod(0o700)
        (path.parent / "claude").symlink_to(executable)
        (path.parent / "codex").symlink_to(executable)
        with patch.dict("os.environ", {"PATH": directory}):
            web = WebSurface(path, host="127.0.0.1", port=0, access_token=TOKEN,
                             launch_roots=[f"workspace={directory}"])
        web.client.reconnect_initial, web.client.reconnect_max = 0.05, 0.2
        web.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=args.chrome, headless=True)
                page = browser.new_page(viewport={"width": 1280, "height": 860}, locale="zh-CN")
                mobile = browser.new_page(**playwright.devices["Pixel 7"], locale="zh-CN")
                mobile.add_init_script(WATCH_STREAM)
                errors: list[str] = []
                for view in (page, mobile):
                    view.on("pageerror", lambda error: errors.append(str(error)))
                    view.on("console", lambda message: message.type == "error" and errors.append(message.text))
                    view.goto(f"http://127.0.0.1:{web.port}/?token={TOKEN}")
                try:
                    run(page, mobile, drivers, check, args.screenshots, restart_bridge)
                    user_message(codex, "gap", "Before the transport gap")
                    retained = page.locator(".items", has_text="Before the transport gap")
                    retained.wait_for(timeout=5000)
                    links[0].suspend()
                    page.locator("#session-list .session", has_text="正在重连").wait_for(timeout=5000)
                    check("reconnecting keeps the transcript and disables sending",
                          retained.is_visible() and page.locator("#prompt").is_disabled())
                    links[0].bind(CODEX)
                    page.locator("#prompt:not([disabled])").wait_for(timeout=5000)
                    check("same-session reconnect restores control without a prompt",
                          retained.is_visible() and codex.performed.empty())
                    check_language(browser, web, codex, check, args.screenshots)
                    for key in (*NATIVE_GROK, NATIVE_CODEX, *NATIVE_CLAUDE):
                        native_driver = ScriptedDriver(capabilities(
                            interrupt=False, approvals=ApprovalSupport.NONE, presence_only=True
                        ))
                        links.append(host(path, key, native_driver))
                    check_presence(page, mobile, links, check, args.screenshots)
                    check_launch(page, mobile, path, links, check, args.screenshots, web)
                finally:
                    if args.screenshots:
                        page.screenshot(path=str(args.screenshots / "last.png"))
                # A lost response is reported by the browser as one failed request.
                errors = [error for error in errors if "Failed to load resource" not in error]
                check("the page logged no errors", not errors)
                for error in errors:
                    print("  ", error)
                browser.close()
        finally:
            web.close()
            for link in links:
                link.close()
            bridge["server"].close()
    print("RESULT", "ok" if not check.failures else f"{len(check.failures)} failed")
    return 1 if check.failures else 0


if __name__ == "__main__":
    sys.exit(main())
