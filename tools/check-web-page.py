"""Drive the web page in Chrome against a real Bridge and scripted sessions.

From the repository root:

    uv run --locked --with playwright python tools/check-web-page.py \\
        [--chrome /usr/bin/google-chrome] [--screenshots DIR]

It starts an in-process Bridge, three session hosts whose vendor is this
script, and the real web surface, then checks what the page shows and sends:
Markdown replies, tool rows, approvals, prompt outcomes, streaming, interrupt,
focus, session switching, and the theme. A touch-enabled browser also
exercises the shared session and reconnects. No agent, model, or external
network is needed; Playwright drives the given Chrome and downloads no browser.
"""

from __future__ import annotations

import argparse
from dataclasses import replace
from pathlib import Path
from queue import Empty, Queue
import sys
import tempfile
import threading
import time

from deskhelm_core.server import BridgeServer
from deskhelm_host import BridgeLink, SessionState
from deskhelm_protocol import (
    ApprovalOverflow,
    ApprovalSupport,
    CapabilityMatrix,
    EffectKind,
    EffectOutcome,
    FactKind,
    InputSupport,
    OpenRequest,
    PromptWhileBusy,
    RuntimeIdentity,
    SessionKey,
)
from deskhelm_web import WebSurface
from playwright.sync_api import Page, Route, sync_playwright

TOKEN = "check-web-page-token-0123456789"
CODEX = SessionKey("codex", "local-3f2a9c", "deskhelm")
CLAUDE = SessionKey("claude", "local-77b1e0", "website")
GROK = SessionKey("grok", "local-0c9d41", "deskhelm")
CATALOG = {
    "model": "gpt-5.5-codex",
    "reasoning_effort": "medium",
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
        return SessionState(ready=True, open_requests=self.open_requests)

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
        version=1, prompt_while_busy=PromptWhileBusy.STEER, interrupt=True, approvals=ApprovalSupport.ANSWERABLE,
        approval_overflow=ApprovalOverflow.DECLINE, user_input=InputSupport.NATIVE_UI, resume=False,
    )
    return replace(base, **changes)


def host(path: Path, key: SessionKey, driver: ScriptedDriver) -> BridgeLink:
    link = BridgeLink(path, key, driver, client_id=f"check-{key.agent_id}", reconnect_initial=0.05, reconnect_max=0.1)
    link.start()
    if not link.opened.wait(3):
        raise RuntimeError("the session did not open")
    driver.start(link.emit)
    return link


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
    page.locator("#session-list .session", has_text=name).click()
    page.locator("#topbar h1", has_text=name).wait_for(timeout=5000)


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
    mobile.wait_for_function("document.querySelector('pre.diff').scrollLeft > 0", timeout=5000)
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
    sent = driver.take(EffectKind.SUBMIT)
    user_message(driver, sent["command_id"], prompt)
    for page in (mobile, desktop):
        page.locator(".items .msg.user", has_text="mobile prompt").wait_for(timeout=5000)
    check("a prompt tapped on the phone appears once on both browsers",
          all(page.locator(".msg.user", has_text="mobile prompt").count() == 1 for page in (mobile, desktop)))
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
    check("two simultaneous decisions reach one vendor request and show the same outcome",
          len(posts) == 2 and driver.performed.empty()
          and all(page.locator(approval).count() == 0 for page in (desktop, mobile)))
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
    mobile.route("**/api/events", lambda route: held.append(route))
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
    mobile.unroute("**/api/events")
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

    # Markdown that once broke the page.
    tricky = "### Using C#\n\n```python print('hi')``` stays inline.\n\nAfter the inline code."
    codex.emit(FactKind.MESSAGE, {"message_ref": "md1", "role": "assistant", "phase": "complete"}, {"text": tricky})
    reply = page.locator(".msg.assistant", has_text="After the inline code.")
    reply.wait_for(timeout=5000)
    check("a heading keeps a # that follows a word", reply.locator("h3").text_content() == "Using C#")
    check("inline code that starts with three backticks opens no block",
          reply.locator(".code").count() == 0 and reply.locator("p", has_text="After the inline code.").count() == 1)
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
    codex.outcome = EffectOutcome.UNDELIVERED
    send(page, "not delivered")
    pending(page, "not delivered").locator(".msg-state", has_text="Agent 当前无法接收这个操作").wait_for(timeout=5000)
    check("an undelivered prompt returns to the composer", page.input_value("#prompt") == "not delivered")
    page.fill("#prompt", "")
    codex.outcome = EffectOutcome.ACCEPTED
    page.route("**/api/control", lambda route: route.abort())
    send(page, "lost response")
    pending(page, "lost response").locator(".msg-state", has_text="结果未知").wait_for(timeout=5000)
    check("a lost response is labelled unknown", announced(page, "页面没有收到回应，结果未知"))
    page.unroute("**/api/control")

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
    claude.emit(FactKind.MESSAGE, {"message_ref": "c2", "role": "assistant", "phase": "complete"}, {"text": "Second note."})
    page.locator(".msg.assistant", has_text="Second note.").wait_for(timeout=5000)
    drivers["grok"].emit(FactKind.MESSAGE, {"message_ref": "g1", "role": "assistant", "phase": "complete"}, {"text": "Grok news."})
    page.locator("#session-list .session", has_text="Grok").locator(".unseen").wait_for(timeout=5000)
    check("new activity elsewhere is marked unseen",
          page.locator("#session-list .session", has_text="Claude").locator(".unseen:not([hidden])").count() == 0)
    page.reload()
    page.locator("#topbar h1", has_text="Claude").wait_for(timeout=5000)
    check("the selection survives a reload", page.locator(".msg.assistant", has_text="Second note.").count() == 1)

    # Theme.
    before = page.locator("html").get_attribute("data-theme")
    page.click("#theme-toggle")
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


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--chrome", default="/usr/bin/google-chrome")
    parser.add_argument("--screenshots", type=Path, default=None)
    args = parser.parse_args()
    if args.screenshots:
        args.screenshots.mkdir(parents=True, exist_ok=True)
    check = Check()
    with tempfile.TemporaryDirectory() as directory:
        path = Path(directory) / "bridge.sock"
        bridge = {"server": BridgeServer(path, tick_seconds=0.05)}
        bridge["server"].start()

        def restart_bridge() -> None:
            bridge["server"].close()
            bridge["server"] = BridgeServer(path, tick_seconds=0.05)
            bridge["server"].start()

        drivers = {
            "codex": ScriptedDriver(capabilities(configure=frozenset({"model", "effort"}),
                                                 catalog=frozenset({"models", "mcp", "skills"}),
                                                 user_input=InputSupport.ANSWERABLE)),
            "claude": ScriptedDriver(capabilities()),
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
        web = WebSurface(path, host="127.0.0.1", port=0, access_token=TOKEN)
        web.client.reconnect_initial, web.client.reconnect_max = 0.05, 0.2
        web.start()
        try:
            with sync_playwright() as playwright:
                browser = playwright.chromium.launch(executable_path=args.chrome, headless=True)
                page = browser.new_page(viewport={"width": 1280, "height": 860})
                mobile = browser.new_page(**playwright.devices["Pixel 7"])
                mobile.add_init_script(WATCH_STREAM)
                errors: list[str] = []
                for view in (page, mobile):
                    view.on("pageerror", lambda error: errors.append(str(error)))
                    view.on("console", lambda message: message.type == "error" and errors.append(message.text))
                    view.goto(f"http://127.0.0.1:{web.port}/?token={TOKEN}")
                try:
                    run(page, mobile, drivers, check, args.screenshots, restart_bridge)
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
