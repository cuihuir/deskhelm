from __future__ import annotations

import json
from pathlib import Path
import sys
import tempfile
import time
import unittest
from unittest.mock import patch
from uuid import UUID

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from helpers.replay import _FakeVendor, _QueueTransport  # noqa: E402

from deskhelm_acp_adapter import AcpSession, GrokFlavor  # noqa: E402
from deskhelm_claude_adapter.command import claude_argv  # noqa: E402
from deskhelm_claude_adapter.driver import MAX_INLINE_IMAGE_BYTES, MAX_PENDING_APPROVALS, ClaudeSession  # noqa: E402
from deskhelm_codex_adapter.driver import CodexSession  # noqa: E402
from deskhelm_host.attachments import Attachment  # noqa: E402
from deskhelm_host.errors import error_summary  # noqa: E402
from deskhelm_host.vendor import MAX_OUTPUT_LINE_BYTES, VendorProcess  # noqa: E402
from deskhelm_protocol import EffectKind, EffectOutcome, FactKind, SessionKey  # noqa: E402


FIXTURES = TESTS / "fixtures" / "adapters"


def _lines(name: str, file: str) -> list[dict]:
    return [json.loads(line) for line in (FIXTURES / name / file).read_text(encoding="utf-8").splitlines() if line]


class _Recorder:
    def __init__(self) -> None:
        self.facts: list[tuple[FactKind, dict, dict]] = []

    def __call__(self, kind, meta=None, content=None) -> None:
        self.facts.append((kind, meta or {}, content or {}))

    def kinds(self) -> list[str]:
        return [kind.value for kind, _, _ in self.facts]

    def of(self, kind: FactKind) -> list[tuple[dict, dict]]:
        return [(meta, content) for fact_kind, meta, content in self.facts if fact_kind is kind]

    def wait_for(self, kind: FactKind, count: int = 1) -> None:
        deadline = time.monotonic() + 2
        while len(self.of(kind)) < count:
            if time.monotonic() >= deadline:
                raise AssertionError(f"no {kind.value} fact; saw {self.kinds()}")
            time.sleep(0.01)


def _written(vendor: _FakeVendor) -> list[dict]:
    lines = []
    while not vendor.written.empty():
        lines.append(vendor.written.get_nowait())
    return lines


class _DriverCase(unittest.TestCase):
    def start(self, factory):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)
        self.vendor = _FakeVendor()
        self.clock = [1_000_000]
        self.driver = factory(self.cwd, self.vendor, lambda: self.clock[0])
        self.facts = _Recorder()
        self.driver.start(self.facts)
        self.addCleanup(self.driver.close)

    def feed(self, *frames: dict) -> None:
        self.vendor.batches.put(list(frames))


class ErrorSummaryTests(unittest.TestCase):
    def test_only_a_bounded_plain_first_line_is_displayed(self):
        self.assertEqual(error_summary("  服务繁忙\nprivate payload"), "服务繁忙")
        self.assertEqual(error_summary({"message": "raw response"}), "")
        self.assertEqual(error_summary("\n\t"), "")
        self.assertEqual(error_summary("x" * 4096), "x" * 511 + "…")
        for data in ("Authorization: Bearer private", "token=private", "sk-ant-private",
                     "https://private.invalid/path?key=secret", "/home/private/project",
                     '{"input":"private"}', "<html>private</html>"):
            with self.subTest(data=data):
                summary = error_summary("API Error: 503 " + data)
                self.assertIn("503", summary)
                self.assertNotIn("private", summary)


class ClaudeReadinessTests(_DriverCase):
    def setUp(self) -> None:
        self.start(lambda cwd, vendor, clock: ClaudeSession(cwd, vendor=vendor, clock=clock))
        self.request = self.vendor.written.get(timeout=2)

    def answer(self, request_id: str) -> dict:
        response = {"account": {"email": "someone@example.com"}, "commands": [{"name": "review"}]}
        return {"type": "control_response", "response": {"subtype": "success", "request_id": request_id, "response": response}}

    def test_the_answer_to_initialize_makes_a_new_session_ready(self) -> None:
        # Claude Code 2.1.312 sends system/init only with the first prompt.
        self.assertEqual(self.request["request"], {"subtype": "initialize"})
        self.feed(self.answer("another-request"), {"type": "control_request", "request_id": "req-x", "request": {"subtype": "hook_callback"}})
        self.vendor.written.get(timeout=2)
        self.assertFalse(self.driver.state().ready)

        self.feed(self.answer(self.request["request_id"]))
        self.facts.wait_for(FactKind.READY)

        self.assertTrue(self.driver.state().ready)
        self.assertNotIn("someone@example.com", repr(self.facts.facts))

    def test_init_with_the_first_prompt_adds_the_catalog_without_a_second_ready(self) -> None:
        self.feed(self.answer(self.request["request_id"]))
        self.facts.wait_for(FactKind.READY)
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "hello"})
        self.feed({"type": "system", "subtype": "init", "model": "example-model"})
        self.facts.wait_for(FactKind.CATALOG)

        self.assertEqual(len(self.facts.of(FactKind.READY)), 1)
        self.assertEqual(self.driver.state().catalog["model"], "example-model")


class ClaudeSubagentTests(_DriverCase):
    """Shapes seen from Claude Code 2.1.312 with a scripted model; the text is synthetic."""

    def setUp(self) -> None:
        self.start(lambda cwd, vendor, clock: ClaudeSession(cwd, vendor=vendor, clock=clock))
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "hello"})

    def task(self, subtype: str, ref: str = "a1", **fields) -> dict:
        return {"type": "system", "subtype": subtype, "task_id": ref, **fields}

    def started(self, ref: str = "a1", **fields) -> dict:
        return self.task("task_started", ref, task_type="local_agent", description="Probe\nthe task",
                         subagent_type="Explore", prompt="look around", **fields)

    def row(self, kind: str, *content: dict, ref: str = "a1") -> dict:
        return {"type": kind, "parent_tool_use_id": "tool-1", "agent_id": ref, "message": {"content": list(content)}}

    def test_a_background_subagent_goes_on_after_the_main_turn(self) -> None:
        self.feed(
            self.started(), self.started("a2", parent_task_id="a1"),
            {"type": "result", "subtype": "success", "result": "started"},
            self.row("user", {"type": "text", "text": "look around"}),
            self.row("assistant", {"type": "text", "text": "Looking"}, {"type": "tool_use", "id": "t1", "name": "Bash", "input": {"command": "ls"}}),
            self.row("user", {"type": "tool_result", "tool_use_id": "t1", "content": "files"}),
            self.task("task_updated", patch={"status": "completed"}),
            self.task("task_notification", status="completed", summary="Done"),
            self.task("task_notification", "a2", status="stopped"),
        )
        self.facts.wait_for(FactKind.AGENT, 4)
        agents = self.facts.of(FactKind.AGENT)
        self.assertEqual([(meta["agent_ref"], meta["status"]) for meta, _ in agents],
                         [("a1", "running"), ("a2", "running"), ("a1", "completed"), ("a2", "interrupted")])
        self.assertEqual(agents[0][1], {"name": "Probe the task", "role": "Explore", "task": "look around"})
        self.assertEqual(agents[1][0]["parent_ref"], "a1")
        marked = [(kind.value, meta.get("phase"), content.get("text", "")) for kind, meta, content in self.facts.facts if meta.get("agent_ref") == "a1"
                  and kind is not FactKind.AGENT]
        self.assertEqual(marked, [("message", "complete", "Looking"), ("tool", "start", "ls"),
                                  ("tool", "output", "files"), ("tool", "complete", "")])
        self.assertEqual(len(self.facts.of(FactKind.TURN_TERMINAL)), 1)
        self.assertEqual([meta["status"] for meta, _ in self.driver.state().agents], ["completed", "interrupted"])

    def test_other_tasks_and_unknown_subagents_stay_out(self) -> None:
        self.feed(self.task("task_started", task_type="local_bash", description="sleep"),
                  self.row("assistant", {"type": "text", "text": "stray"}),
                  self.task("task_updated", patch={"status": "completed"}),
                  {"type": "result", "subtype": "success", "result": "done"})
        self.facts.wait_for(FactKind.TURN_TERMINAL)
        self.assertFalse(self.facts.of(FactKind.AGENT))
        self.assertNotIn("stray", repr(self.facts.facts))

    def test_a_background_subagents_approval_outlives_the_main_turn(self) -> None:
        def ask(ref: str, **fields) -> dict:
            return {"type": "control_request", "request_id": ref, "request": {
                "subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "ls"}, **fields}}

        self.feed(self.started(), ask("main"), ask("sub", agent_id="a1"), {"type": "result", "subtype": "success", "result": "x"})
        self.facts.wait_for(FactKind.TURN_TERMINAL)
        self.assertEqual([meta["provider_ref"] for meta, _ in self.facts.of(FactKind.REQUEST_RESOLVED)], ["main"])
        self.assertEqual([(r.provider_ref, r.blocking) for r in self.driver.state().open_requests], [("sub", False)])
        self.assertIs(self.driver.perform(EffectKind.RESPOND, {"provider_ref": "sub", "decision": "approve"}), EffectOutcome.ACCEPTED)


class ClaudeAccessTests(_DriverCase):
    def setUp(self):
        self.start(lambda cwd, vendor, clock: ClaudeSession(
            cwd, vendor=vendor, clock=clock, native_id=UUID(int=1), allow_access=True))
        ref = self.vendor.written.get(timeout=2)["request_id"]
        self.feed({"type": "control_response", "response": {"subtype": "success", "request_id": ref,
                   "response": {"current_permission_mode": "default", "account": "private"}}})
        self.facts.wait_for(FactKind.CATALOG)
        self.assertEqual(self.driver.state().catalog["access"], "default")

    def change(self, mode):
        return self.driver.perform(EffectKind.CONFIGURE, {"access": mode, "command_id": "c"})

    def test_permission_change_requires_exact_acknowledgement(self):
        for invalid in ("read-only", "workspace", "bypassPermissions", "dontAsk"):
            self.assertIs(self.change(invalid), EffectOutcome.UNSUPPORTED)
        self.assertIs(self.change("full"), EffectOutcome.ACCEPTED)
        ref = self.vendor.written.get(timeout=2)["request_id"]
        self.assertIs(self.change("full"), EffectOutcome.UNDELIVERED)
        self.assertIs(self.driver.perform(EffectKind.SUBMIT, {"command_id": "x", "text": "test"}), EffectOutcome.UNDELIVERED)
        self.feed({"type": "control_response", "response": {"request_id": "other", "subtype": "success",
                   "response": {"mode": "bypassPermissions"}}},
                  {"type": "control_response", "response": {"request_id": ref, "subtype": "error", "error": "private"}})
        self.facts.wait_for(FactKind.MESSAGE)
        self.assertEqual(self.driver.state().catalog["access"], "default")
        self.assertNotIn("private", repr(self.facts.facts))
        self.assertFalse(self.facts.of(FactKind.TURN_STARTED))
        self.assertTrue(self.vendor.written.empty())

    def test_permission_timeout_does_not_retry_or_assume_success(self):
        self.assertIs(self.change("full"), EffectOutcome.ACCEPTED)
        self.clock[0] += 6000
        self.feed()
        self.facts.wait_for(FactKind.MESSAGE)
        self.assertEqual(self.driver.state().catalog["access"], "unknown")
        self.assertIs(self.change("default"), EffectOutcome.UNDELIVERED)
        self.assertEqual(len(_written(self.vendor)), 1)

    def test_late_success_in_first_batch_after_deadline_is_not_confirmation(self):
        self.assertIs(self.change("full"), EffectOutcome.ACCEPTED)
        ref = self.vendor.written.get(timeout=2)["request_id"]
        self.clock[0] += 6000
        self.feed({"type": "control_response", "response": {"request_id": ref, "subtype": "success",
                   "response": {"mode": "bypassPermissions"}}})
        self.facts.wait_for(FactKind.MESSAGE)
        self.assertEqual(self.driver.state().catalog["access"], "unknown")
        self.assertIs(self.driver.perform(EffectKind.SUBMIT, {"command_id": "x", "text": "test"}), EffectOutcome.UNDELIVERED)
        self.assertTrue(self.vendor.written.empty())

    def test_permission_change_is_refused_while_working(self):
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "x", "text": "test"})
        self.assertIs(self.change("full"), EffectOutcome.UNDELIVERED)
        self.assertEqual([item["type"] for item in _written(self.vendor)], ["user"])

class ClaudeDriverTests(_DriverCase):
    def setUp(self) -> None:
        self.start(lambda cwd, vendor, clock: ClaudeSession(cwd, vendor=vendor, clock=clock))
        self.assertEqual(self.vendor.written.get(timeout=2)["request"], {"subtype": "initialize"})
        self.feed({"type": "system", "subtype": "init", "model": "example-model", "skills": ["review"]})
        self.facts.wait_for(FactKind.READY)

    def control_request(self, request_id: str, tool: str = "Bash") -> dict:
        return {
            "type": "control_request",
            "request_id": request_id,
            "request": {"subtype": "can_use_tool", "tool_name": tool, "input": {"command": "secret-argument"}},
        }

    def delta(self, text: str) -> dict:
        return {"type": "stream_event", "event": {"type": "content_block_delta", "delta": {"type": "text_delta", "text": text}}}

    def replies(self) -> list[str]:
        return [content["text"] for meta, content in self.facts.of(FactKind.MESSAGE)
                if meta["role"] == "assistant" and meta["phase"] == "complete"]

    def test_child_rows_cannot_complete_or_pollute_the_main_turn(self):
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "write"})
        child = {"parent_tool_use_id": "agent"}
        self.feed({**child, **self.delta("hidden")},
                  {**child, "type": "assistant", "message": {"content": [{"type": "text", "text": "hidden"}]}},
                  {**child, "type": "user", "message": {"content": [{"type": "tool_result", "content": "hidden"}]}},
                  {**child, "type": "result", "subtype": "success", "result": "hidden"},
                  self.delta("main"), {"type": "result", "subtype": "success", "result": ""})
        self.facts.wait_for(FactKind.TURN_TERMINAL)
        self.assertEqual(self.replies(), ["main"])
        self.assertNotIn("hidden", str(self.facts.facts))
        self.assertFalse(self.facts.of(FactKind.TOOL))

    def test_a_reply_cut_off_mid_stream_completes_with_what_streamed(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "write"})
        self.feed(self.delta("Hello "), self.delta("there"), {"type": "result", "subtype": "success", "result": ""})
        self.facts.wait_for(FactKind.TURN_TERMINAL)

        self.assertEqual(self.replies(), ["Hello there"])

    def test_a_long_reply_completes_whole(self) -> None:
        text = "x" * 20_000
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "write"})
        self.feed({"type": "assistant", "message": {"content": [{"type": "text", "text": text}]}},
                  {"type": "result", "subtype": "success", "result": text})
        self.facts.wait_for(FactKind.TURN_TERMINAL)

        self.assertEqual(self.replies(), [text])

    def test_approval_overflow_is_declined_instead_of_dropped(self) -> None:
        self.feed(*(self.control_request(f"req-{index}") for index in range(MAX_PENDING_APPROVALS + 1)))
        self.facts.wait_for(FactKind.REQUEST_OPENED, MAX_PENDING_APPROVALS)
        deadline = time.monotonic() + 2
        while self.vendor.written.empty() and time.monotonic() < deadline:
            time.sleep(0.01)

        declined = _written(self.vendor)
        self.assertEqual(len(self.facts.of(FactKind.REQUEST_OPENED)), MAX_PENDING_APPROVALS)
        self.assertEqual(declined[0]["response"]["request_id"], f"req-{MAX_PENDING_APPROVALS}")
        self.assertEqual(declined[0]["response"]["response"]["behavior"], "deny")

    def test_unknown_control_request_is_answered(self) -> None:
        self.feed({"type": "control_request", "request_id": "req-x", "request": {"subtype": "hook_callback"}})
        frame = self.vendor.written.get(timeout=2)

        self.assertEqual(frame["response"], {"subtype": "error", "request_id": "req-x", "error": "unsupported request"})

    def test_expired_approval_is_declined_and_resolved(self) -> None:
        self.feed(self.control_request("req-1"))
        self.facts.wait_for(FactKind.REQUEST_OPENED)
        self.clock[0] += 10 * 60 * 1000
        self.facts.wait_for(FactKind.REQUEST_RESOLVED)

        self.assertEqual(self.facts.of(FactKind.REQUEST_RESOLVED)[0][0], {"provider_ref": "req-1", "by": "expired"})
        self.assertEqual(self.vendor.written.get(timeout=2)["response"]["response"]["behavior"], "deny")

    def test_sdk_error_stand_in_and_result_produce_one_notice_not_a_reply(self) -> None:
        detail = "API Error: Connection dropped (ECONNRESET)."
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "work"})
        self.feed({"type": "assistant", "error": "server_error",
                   "message": {"content": [{"type": "text", "text": detail}]}},
                  {"type": "result", "subtype": "success", "is_error": True, "result": detail})
        self.facts.wait_for(FactKind.TURN_TERMINAL)
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c2", "text": "again"})
        self.feed({"type": "result", "is_error": True, "result": "API Error: 503 Service unavailable"})
        self.facts.wait_for(FactKind.TURN_TERMINAL, 2)
        self.assertEqual([(m["role"], c["text"]) for m, c in self.facts.of(FactKind.MESSAGE)],
                         [("user", "work"), ("system", detail), ("user", "again"),
                          ("system", "API Error: 503 Service unavailable")])
        self.assertNotIn("ECONNRESET", str([m for _, m, _ in self.facts.facts]))

    def test_interrupted_turn_and_usage_limit_are_classified(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "work"})
        self.driver.perform(EffectKind.INTERRUPT, {"command_id": "c2"})
        self.feed({"type": "result", "subtype": "error_during_execution", "is_error": True, "result": ""})
        self.facts.wait_for(FactKind.TURN_TERMINAL)
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c3", "text": "more"})
        self.feed({"type": "result", "subtype": "success", "is_error": True, "result": "Claude AI usage limit reached"})
        self.facts.wait_for(FactKind.TURN_TERMINAL, 2)

        first, second = (meta for meta, _ in self.facts.of(FactKind.TURN_TERMINAL))
        self.assertEqual((first["status"], first["turn_ref"]), ("interrupted", "c1"))
        self.assertEqual((second["status"], second["failure"]), ("failed", "usage_limit"))

    def test_vendor_exit_settles_the_turn_and_ends_the_session(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "work"})
        self.feed(self.control_request("req-1"))
        self.facts.wait_for(FactKind.REQUEST_OPENED)
        self.vendor.terminate()
        self.facts.wait_for(FactKind.SESSION_ENDED)

        terminal = self.facts.of(FactKind.TURN_TERMINAL)[0][0]
        self.assertEqual((terminal["status"], terminal["failure"]), ("failed", "process_exit"))
        self.assertEqual(self.facts.of(FactKind.REQUEST_RESOLVED)[0][0]["by"], "cancelled")

    def test_echo_is_skipped_and_tool_names_are_bare_labels(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "hello"})
        self.feed(
            {"type": "user", "message": {"role": "user", "content": "hello"}},
            {"type": "assistant", "message": {"content": [{"type": "tool_use", "id": "t1", "name": "Bash; rm -rf /", "input": {}}]}},
        )
        self.facts.wait_for(FactKind.TOOL)

        users = [meta for meta, _ in self.facts.of(FactKind.MESSAGE) if meta["role"] == "user"]
        self.assertEqual(len(users), 1)
        self.assertEqual(self.facts.of(FactKind.TOOL)[0][0]["label"], "tool")
        self.assertNotIn("secret-argument", json.dumps(self.facts.facts))

    def test_image_prompt_uses_one_native_message_and_keeps_its_echo_private(self) -> None:
        staged = self.cwd / "staged-file"
        staged.write_bytes(b"image")
        attachment = Attachment(path=staged, name="diagram.png", media_type="image/png")
        with patch("deskhelm_claude_adapter.driver.resolve_attachment", return_value=attachment) as resolve:
            outcome = self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "", "attachment": "e" * 64})
        frame = self.vendor.written.get(timeout=2)
        self.feed(frame, {"type": "result", "subtype": "success", "result": ""})
        self.facts.wait_for(FactKind.TURN_TERMINAL)

        self.assertTrue(self.driver.capabilities.prompt_attachment)
        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        resolve.assert_called_once_with("e" * 64, "c1")
        self.assertEqual(frame["message"]["content"], [{"type": "image", "source": {
            "type": "base64", "media_type": "image/png", "data": "aW1hZ2U=",
        }}])
        self.assertEqual([content["text"] for _, content in self.facts.of(FactKind.MESSAGE)], ["📎 diagram.png"])

    def test_large_image_uses_local_path_and_suppresses_a_text_echo(self) -> None:
        staged = self.cwd / "staged-large"
        staged.write_bytes(b"x" * (MAX_INLINE_IMAGE_BYTES + 1))
        attachment = Attachment(path=staged, name="large.webp", media_type="image/webp")
        with patch("deskhelm_claude_adapter.driver.resolve_attachment", return_value=attachment):
            outcome = self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "review", "attachment": "e" * 64})
        blocks = self.vendor.written.get(timeout=2)["message"]["content"]
        self.assertEqual(blocks, [{"type": "text", "text": f'review\n\nAttached file: "{staged}"'}])
        self.feed(
            {"type": "user", "message": {"role": "user", "content": blocks[0]["text"]}},
            {"type": "result", "subtype": "success", "result": ""},
        )
        self.facts.wait_for(FactKind.TURN_TERMINAL)

        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        self.assertEqual([content["text"] for _, content in self.facts.of(FactKind.MESSAGE)], ["review\n\n📎 large.webp"])

    def test_the_synthetic_stream_keeps_thoughts_and_errors_private_and_arguments_in_content(self) -> None:
        lines = _lines("claude-stream", "synthetic-turn.jsonl")
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "Reply pong"})
        self.feed(*lines[:5])
        self.facts.wait_for(FactKind.TURN_TERMINAL)
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c2", "text": "again"})
        self.feed(lines[6])
        self.facts.wait_for(FactKind.TURN_TERMINAL, 2)

        catalog = self.facts.of(FactKind.CATALOG)[-1][1]["catalog"]
        tools = self.facts.of(FactKind.TOOL)
        first, second = (meta for meta, _ in self.facts.of(FactKind.TURN_TERMINAL))
        self.assertEqual((catalog["model"], catalog["skills"][0]["name"], catalog["mcp_servers"][0]["name"]),
                         ("example-model", "review", "docs"))
        self.assertEqual([(meta["label"], meta["phase"]) for meta, _ in tools],
                         [("Read", "start"), ("Read", "output"), ("Read", "complete")])
        self.assertEqual(tools[0][1], {"text": "secret-argument"})
        self.assertEqual(tools[2][0]["status"], "completed")
        self.assertNotIn("exit_code", tools[2][0])
        self.assertEqual((first["status"], second["status"], second["failure"]), ("completed", "failed", "provider"))
        self.assertNotIn("secret-argument", json.dumps([meta for _, meta, _ in self.facts.facts]))
        blob = json.dumps(self.facts.facts)
        for private in ("hidden thought", "private vendor boom"):
            self.assertNotIn(private, blob)

    def test_a_tool_it_refused_is_declined_and_another_error_result_failed(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "delete it"})
        bash = {"command": "rm hello.py", "description": "Delete hello.py"}
        tools = [{"type": "tool_use", "id": "t1", "name": "Bash", "input": bash},
                 {"type": "tool_use", "id": "t2", "name": "Read", "input": {"file_path": "missing.txt"}}]
        request = {"subtype": "can_use_tool", "tool_name": "Bash", "input": bash, "tool_use_id": "t1"}
        self.feed({"type": "assistant", "message": {"content": tools}},
                  {"type": "control_request", "request_id": "req-1", "request": request})
        self.facts.wait_for(FactKind.REQUEST_OPENED)
        self.driver.perform(EffectKind.RESPOND, {"command_id": "a", "provider_ref": "req-1", "decision": "reject"})
        self.feed({"type": "user", "message": {"content": [
            {"type": "tool_result", "tool_use_id": "t1", "is_error": True, "content": "The user refused"},
            {"type": "tool_result", "tool_use_id": "t2", "is_error": True, "content": "File does not exist."}]}})
        self.facts.wait_for(FactKind.TOOL, 6)

        facts = self.facts.of(FactKind.TOOL)
        completes = [meta for meta, _ in facts if meta["phase"] == "complete"]
        self.assertEqual(facts[0], ({"tool_ref": "t1", "label": "Bash", "phase": "start"}, {"text": "rm hello.py"}))
        self.assertEqual([(meta["tool_ref"], meta["status"]) for meta in completes], [("t1", "declined"), ("t2", "failed")])
        self.assertEqual({meta["stream"] for meta, _ in facts if meta["phase"] == "output"}, {"stderr"})
        self.assertFalse(any("exit_code" in meta for meta in completes))

    def test_closed_vendor_makes_submit_undelivered(self) -> None:
        self.vendor.terminate()

        outcome = self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "hello"})
        self.assertIs(outcome, EffectOutcome.UNDELIVERED)

    def test_a_permission_request_names_its_tool_and_details_its_input_as_content(self) -> None:
        # The field set Claude Code 2.1.312 sends; every value is synthetic.
        tool_input = {"file_path": "/workspace/private/notes.txt", "content": "draft"}
        self.feed(
            {
                "type": "control_request",
                "request_id": "req-9",
                "request": {
                    "subtype": "can_use_tool",
                    "tool_name": "Write",
                    "display_name": "Write",
                    "input": tool_input,
                    "description": "/workspace/private/notes.txt",
                    "permission_suggestions": [
                        {"type": "setMode", "mode": "acceptEdits", "destination": "session"},
                        {"type": "addDirectories", "directories": ["/workspace/private"], "destination": "session"},
                    ],
                    "decision_reason": "Path is outside allowed working directories",
                    "decision_reason_type": "workingDir",
                    "tool_use_id": "toolu_example",
                },
            }
        )
        self.facts.wait_for(FactKind.REQUEST_OPENED)
        outcome = self.driver.perform(EffectKind.RESPOND, {"command_id": "a", "provider_ref": "req-9", "decision": "approve"})

        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        meta, content = self.facts.of(FactKind.REQUEST_OPENED)[0]
        self.assertEqual(meta["summary"], "请求使用工具 Write")
        self.assertEqual(content, {"detail": "/workspace/private/notes.txt"})
        self.assertNotIn("/workspace", json.dumps([meta for _, meta, _ in self.facts.facts]))
        for private in ("acceptEdits", "outside allowed", "draft"):
            self.assertNotIn(private, json.dumps(self.facts.facts))
        self.assertEqual(
            self.vendor.written.get(timeout=2)["response"],
            {"subtype": "success", "request_id": "req-9", "response": {"behavior": "allow", "updatedInput": tool_input}},
        )

    def question_request(self, *questions: dict) -> dict:
        frame = self.control_request("req-q", tool="AskUserQuestion")
        frame["request"]["input"] = {"questions": list(questions), "metadata": {"source": "private-marker"}}
        return frame

    def test_questions_survive_reconnect_and_answer_the_original_control_once(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "turn", "text": "choose"})
        _written(self.vendor)
        request = self.question_request(
            {"question": " 主题？ ", "header": "主题", "options": [{"label": "亮"}, {"label": "暗"}]},
            {"question": "Formats?", "multiSelect": True, "options": [{"label": "PNG"}, {"label": "SVG"}]},
        )
        self.feed(request, request)
        self.facts.wait_for(FactKind.REQUEST_OPENED)
        (pending,) = self.driver.state().open_requests
        (opened,) = self.facts.of(FactKind.REQUEST_OPENED)
        self.assertEqual(opened[0]["kind"], "input")
        self.assertNotIn("主题", repr(opened[0]))
        self.assertNotIn("private-marker", repr(opened))
        self.assertEqual(opened[1]["questions"], list(pending.questions))
        self.assertTrue(pending.blocking and pending.questions[1]["multi"])
        target = {"provider_ref": "req-q"}
        self.assertIs(self.driver.perform(EffectKind.RESPOND, {**target, "decision": "approve"}),
                      EffectOutcome.UNDELIVERED)
        for invalid in ({"0": ["亮"], "1": ["PNG", "PNG"]}, {"0": ["亮"], "1": ["X", "Y"]},
                        {"0": ["亮", "暗"], "1": ["SVG"]}, {"1": ["SVG"]}):
            self.assertIs(self.driver.perform(EffectKind.ANSWER, {**target, "answers": invalid}),
                          EffectOutcome.UNDELIVERED)
        self.assertEqual(_written(self.vendor), [])
        payload = {**target, "answers": {"1": ["PNG", "SVG"], "0": ["自定义"]}}
        self.assertIs(self.driver.perform(EffectKind.ANSWER, payload), EffectOutcome.ACCEPTED)
        self.assertIs(self.driver.perform(EffectKind.ANSWER, payload), EffectOutcome.UNDELIVERED)
        updated = {**request["request"]["input"], "answers": {" 主题？ ": "自定义", "Formats?": "PNG, SVG"}}
        self.assertEqual(_written(self.vendor), [{"type": "control_response", "response": {
            "subtype": "success", "request_id": "req-q", "response": {"behavior": "allow", "updatedInput": updated},
        }}])
        self.assertEqual(self.driver.state().open_requests, ())

    def test_cancelled_question_cannot_be_answered_or_reopened_on_reconnect(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "turn", "text": "choose"})
        _written(self.vendor)
        self.feed(self.question_request({"question": "Color?", "options": [{"label": "A"}, {"label": "B"}]}),
                  {"type": "control_cancel_request", "request_id": "req-q"})
        self.facts.wait_for(FactKind.REQUEST_RESOLVED)
        self.assertEqual(self.facts.of(FactKind.REQUEST_RESOLVED)[0][0]["by"], "cancelled")
        self.assertEqual(self.driver.state().open_requests, ())
        payload = {"provider_ref": "req-q", "answers": {"0": ["A"]}}
        self.assertIs(self.driver.perform(EffectKind.ANSWER, payload), EffectOutcome.UNDELIVERED)
        self.assertEqual(_written(self.vendor), [])

    def test_malformed_secret_ambiguous_and_nested_questions_never_open_an_approval(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "turn", "text": "choose"})
        _written(self.vendor)
        q = {"question": "Color?", "options": [{"label": "A"}, {"label": "B"}]}
        nested = self.question_request(q)
        nested["request"]["agent_id"] = "nested"
        for request in (
            self.question_request(), self.question_request(q, q), self.question_request({**q, "secret": True}),
            self.question_request({**q, "multiSelect": "true"}), self.question_request({**q, "options": [None]}),
            self.question_request({**q, "options": [{"label": "A"}] * 2}), nested,
        ):
            self.feed(request)
            frame = self.vendor.written.get(timeout=2)
            self.assertEqual(frame["response"]["response"]["behavior"], "deny")
        self.assertEqual(self.facts.of(FactKind.REQUEST_OPENED), [])
        self.assertEqual(self.driver.state().open_requests, ())


class AcpDriverTests(_DriverCase):
    def setUp(self) -> None:
        self.start(
            lambda cwd, vendor, clock: AcpSession(
                GrokFlavor(cwd / "leader.sock"), cwd, runtime_version="test", vendor=vendor, clock=clock
            )
        )
        _written(self.vendor)
        self.feed(
            {"jsonrpc": "2.0", "id": 1, "result": {"protocolVersion": 1, "agentCapabilities": {
                "loadSession": True, "promptCapabilities": {"image": True},
            }}},
            {"jsonrpc": "2.0", "id": 2, "result": {"sessionId": "vendor-session"}},
        )
        self.facts.wait_for(FactKind.READY)

    def permission(self, rpc_id: int, options: list[dict]) -> dict:
        return {
            "jsonrpc": "2.0",
            "id": rpc_id,
            "method": "session/request_permission",
            "params": {"toolCall": {"title": "Execute `rm -rf ~/x`", "kind": "execute"}, "options": options},
        }

    def test_prompt_failure_shows_only_the_rpc_message(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "work"})
        request = self.vendor.written.get(timeout=2)
        self.feed({"id": request["id"], "error": {"message": "Quota limit reached", "data": "private"}})
        self.facts.wait_for(FactKind.TURN_TERMINAL)
        meta, content = self.facts.of(FactKind.MESSAGE)[-1]
        self.assertEqual((meta["role"], content["text"]), ("system", "Quota limit reached"))
        self.assertEqual(self.facts.of(FactKind.TURN_TERMINAL)[0][0]["failure"], "usage_limit")
        self.assertNotIn("private", str(self.facts.facts))

    def test_file_prompt_uses_local_path_and_suppresses_split_echo(self) -> None:
        path = self.cwd / "staged-file"
        attachment = Attachment(path=path, name="example.txt", media_type="application/octet-stream")
        with patch("deskhelm_acp_adapter.driver.resolve_attachment", return_value=attachment):
            outcome = self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "review", "attachment": "e" * 64})
        request = self.vendor.written.get(timeout=2)
        self.assertEqual(request["method"], "session/prompt")
        self.assertEqual(request["params"]["prompt"], [{"type": "text", "text": f'review\n\nAttached file: "{path}"'}])
        self.feed(
            {"method": "session/update", "params": {"update": {
                "sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": "review\n\nAttached file: "}}}},
            {"method": "session/update", "params": {"update": {
                "sessionUpdate": "user_message_chunk", "content": {"type": "text", "text": f'"{path}"'}}}},
            {"id": request["id"], "result": {"stopReason": "end_turn"}},
        )
        self.facts.wait_for(FactKind.TURN_TERMINAL)

        self.assertTrue(self.driver.capabilities.prompt_attachment)
        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        self.assertEqual([content["text"] for _, content in self.facts.of(FactKind.MESSAGE)], ["review\n\n📎 example.txt"])

    def test_agent_image_capability_enables_native_acp_content(self) -> None:
        path = self.cwd / "staged-file"
        path.write_bytes(b"image")
        attachment = Attachment(path=path, name="example.png", media_type="image/png")
        with patch("deskhelm_acp_adapter.driver.resolve_attachment", return_value=attachment):
            outcome = self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "", "attachment": "e" * 64})
        request = self.vendor.written.get(timeout=2)

        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        self.assertEqual(request["params"]["prompt"], [{"type": "image", "mimeType": "image/png", "data": "aW1hZ2U="}])

    def test_yolo_session_reports_unanswerable_approvals(self) -> None:
        self.feed(
            {"jsonrpc": "2.0", "method": "_x.ai/sessions/changed", "params": {"upserted": [
                {"sessionId": "vendor-session", "yolo": True, "cwd": "/home/someone/project"}]}}
        )
        self.facts.wait_for(FactKind.CAPABILITIES)

        meta = self.facts.of(FactKind.CAPABILITIES)[0][0]
        self.assertEqual(meta["capabilities"]["approvals"], "none")
        self.assertEqual(self.driver.capabilities.approvals.value, "none")
        self.assertNotIn("/home/someone", json.dumps(self.facts.facts))

    def test_the_synthetic_turn_keeps_thoughts_private_and_arguments_in_content(self) -> None:
        lines = _lines("grok-stdio", "synthetic-turn.jsonl")
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "Reply pong"})
        self.feed(*lines[:7])
        self.facts.wait_for(FactKind.TURN_TERMINAL)

        catalog = self.facts.of(FactKind.CATALOG)[-1][1]["catalog"]
        tools = self.facts.of(FactKind.TOOL)
        self.assertIn("promptCapabilities.embeddedContext", catalog["agent_capabilities"])
        self.assertIn("sessionCapabilities.list", catalog["agent_capabilities"])
        self.assertFalse(any(name == "auth" or name.startswith("_") for name in catalog["agent_capabilities"]))
        self.assertEqual(catalog["model"], "example-model")
        self.assertEqual([meta["label"] for meta, _ in tools], ["Read", "Read", "Read"])
        self.assertEqual(tools[0][1], {"text": "secret-argument"})
        self.assertEqual(tools[-1][0]["status"], "completed")
        self.assertNotIn("exit_code", tools[-1][0])
        self.assertEqual(self.facts.of(FactKind.TURN_TERMINAL)[0][0]["status"], "completed")
        self.assertNotIn("secret-argument", json.dumps([meta for _, meta, _ in self.facts.facts]))
        blob = json.dumps(self.facts.facts)
        for private in ("hidden thought", "vendor-session"):
            self.assertNotIn(private, blob)

    def test_labels_stay_bare_and_titles_go_to_content(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "work"})
        self.feed(*_lines("grok-stdio", "synthetic-permissions.jsonl"))
        self.facts.wait_for(FactKind.REQUEST_OPENED, 2)
        self.facts.wait_for(FactKind.TOOL, 2)

        summaries = [meta["summary"] for meta, _ in self.facts.of(FactKind.REQUEST_OPENED)]
        tools = self.facts.of(FactKind.TOOL)
        self.assertEqual(summaries, ["请求使用工具 execute", "请求使用工具 edit"])
        self.assertEqual([meta["label"] for meta, _ in tools], ["read", "run_terminal_command"])
        # A descriptive vendor title is content; a bare name is only the label.
        self.assertEqual([content for _, content in tools], [{"text": "Read package.json"}, {}])
        self.assertEqual([content for _, content in self.facts.of(FactKind.REQUEST_OPENED)],
                         [{"detail": "Execute `rm -rf ~/example-probe`"}, {"detail": "Write `<workspace>/notes.txt`"}])
        metas = json.dumps([meta for _, meta, _ in self.facts.facts])
        for private in ("rm -rf", "example-probe", "package.json", "<workspace>", "notes.txt"):
            self.assertNotIn(private, metas)

    def test_a_tool_takes_its_command_from_raw_input_and_a_refused_one_is_declined(self) -> None:
        # The tool_call shape Grok 1.0.60 sent in a local check; every value is synthetic.
        def update(**fields) -> dict:
            return {"jsonrpc": "2.0", "method": "session/update", "params": {"sessionId": "vendor-session", "update": fields}}

        options = [{"optionId": "allow-once", "name": "Yes", "kind": "allow_once"},
                   {"optionId": "reject-once", "name": "No", "kind": "reject_once"}]
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "work"})
        self.feed(
            update(sessionUpdate="tool_call", toolCallId="tool-x", title="run_terminal_command",
                   rawInput={"command": "false", "description": "Fail on purpose"}),
            update(sessionUpdate="tool_call", toolCallId="tool-y", title="run_terminal_command", rawInput={"command": "rm -rf build"}),
            {"jsonrpc": "2.0", "id": 31, "method": "session/request_permission",
             "params": {"toolCall": {"toolCallId": "tool-y", "title": "run_terminal_command"}, "options": options}},
        )
        self.facts.wait_for(FactKind.REQUEST_OPENED)
        self.driver.perform(EffectKind.RESPOND, {"command_id": "a", "provider_ref": "rpc-31", "decision": "reject"})
        self.feed(update(sessionUpdate="tool_call_update", toolCallId="tool-x", status="failed"),
                  update(sessionUpdate="tool_call_update", toolCallId="tool-y", status="failed"))
        self.facts.wait_for(FactKind.TOOL, 4)

        facts = self.facts.of(FactKind.TOOL)
        completes = [meta for meta, _ in facts if meta["phase"] == "complete"]
        self.assertEqual(facts[0], ({"tool_ref": "tool-x", "label": "run_terminal_command", "phase": "start"}, {"text": "false"}))
        self.assertEqual([(meta["tool_ref"], meta["status"]) for meta in completes], [("tool-x", "failed"), ("tool-y", "declined")])
        self.assertFalse(any(meta["phase"] == "output" for meta, _ in facts))
        self.assertFalse(any("exit_code" in meta for meta in completes))

    def test_unknown_agent_request_gets_an_error(self) -> None:
        self.feed({"jsonrpc": "2.0", "id": 41, "method": "fs/read_text_file", "params": {"path": "/etc/hosts"}})

        frame = self.vendor.written.get(timeout=2)
        self.assertEqual((frame["id"], frame["error"]["code"]), (41, -32601))

    def test_second_prompt_during_a_turn_is_undelivered_for_the_bridge_queue(self) -> None:
        first = self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "one"})
        second = self.driver.perform(EffectKind.SUBMIT, {"command_id": "c2", "text": "two"})

        self.assertEqual((first, second), (EffectOutcome.ACCEPTED, EffectOutcome.UNDELIVERED))

    def test_decision_without_a_one_time_option_is_not_sent(self) -> None:
        self.feed(self.permission(31, [{"optionId": "always", "kind": "allow_always"}]))
        self.facts.wait_for(FactKind.REQUEST_OPENED)
        meta = self.facts.of(FactKind.REQUEST_OPENED)[0][0]

        outcome = self.driver.perform(EffectKind.RESPOND, {"command_id": "a", "provider_ref": meta["provider_ref"], "decision": "approve"})
        self.assertIs(outcome, EffectOutcome.UNSUPPORTED)
        self.assertFalse(meta["answerable"])
        self.assertEqual(meta["summary"], "请求使用工具 execute")
        self.assertEqual(self.driver.state().open_requests[0].provider_ref, meta["provider_ref"])

    def test_repeated_tool_output_is_published_once_and_diffs_never(self) -> None:
        lines = [json.loads(line) for line in (FIXTURES / "grok-stdio" / "synthetic-tool-content.jsonl").read_text().splitlines()]
        repeat = json.loads(json.dumps(lines[1]))
        repeat["params"]["update"]["status"] = "completed"
        self.feed(lines[0], lines[1], repeat, lines[2])
        deadline = time.monotonic() + 2
        while len(self.facts.of(FactKind.TOOL)) < 4 and time.monotonic() < deadline:
            time.sleep(0.01)

        phases = [meta["phase"] for meta, _ in self.facts.of(FactKind.TOOL)]
        self.assertEqual(phases, ["start", "output", "complete", "complete"])
        self.assertNotIn("<workspace>", json.dumps(self.facts.facts))

    def update(self, **fields) -> dict:
        return {"jsonrpc": "2.0", "method": "session/update", "params": {"update": fields}}

    def content(self, text: str) -> list[dict]:
        return [{"type": "content", "content": {"type": "text", "text": text}}]

    def test_whole_tool_content_is_sent_as_new_text_or_a_replacement(self) -> None:
        # Grok sends a description first, then the whole output so far on each update.
        self.feed(
            self.update(sessionUpdate="tool_call", toolCallId="t1", title="Bash", kind="execute"),
            self.update(sessionUpdate="tool_call_update", toolCallId="t1", content=self.content("Run three tock echoes")),
            self.update(sessionUpdate="tool_call_update", toolCallId="t1", content=self.content("tock 1\n")),
            self.update(sessionUpdate="tool_call_update", toolCallId="t1", content=self.content("tock 1\ntock 2\n")),
            self.update(sessionUpdate="tool_call_update", toolCallId="t1", status="completed",
                        content=self.content("tock 1\ntock 2\n")),
        )
        self.facts.wait_for(FactKind.TOOL, 5)

        outputs = [(content["text"], meta.get("replace", False)) for meta, content in self.facts.of(FactKind.TOOL)
                   if meta["phase"] == "output"]
        self.assertEqual(outputs, [("Run three tock echoes", False), ("tock 1\n", True), ("tock 2\n", False)])

    def test_a_reply_after_a_tool_call_is_a_new_message_with_its_whole_text(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "run the tests"})
        prompt = next(frame for frame in iter(lambda: self.vendor.written.get(timeout=2), None)
                      if frame.get("method") == "session/prompt")
        self.feed(
            self.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "I'll run the tests."}),
            self.update(sessionUpdate="tool_call", toolCallId="t1", title="Bash", kind="execute"),
            self.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "All 12 "}),
            self.update(sessionUpdate="agent_message_chunk", content={"type": "text", "text": "passed."}),
            {"jsonrpc": "2.0", "id": prompt["id"], "result": {"stopReason": "end_turn"}},
        )
        self.facts.wait_for(FactKind.TURN_TERMINAL)

        replies = [(meta["message_ref"], content["text"]) for meta, content in self.facts.of(FactKind.MESSAGE)
                   if meta["role"] == "assistant" and meta["phase"] == "complete"]
        self.assertEqual([text for _, text in replies], ["I'll run the tests.", "All 12 passed."])
        self.assertNotEqual(replies[0][0], replies[1][0])

    def test_a_tool_keeps_its_first_label(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "read it"})
        self.feed(
            {"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
                "sessionUpdate": "tool_call", "toolCallId": "t1", "title": "Read", "kind": "read"}}},
            {"jsonrpc": "2.0", "method": "session/update", "params": {"update": {
                "sessionUpdate": "tool_call_update", "toolCallId": "t1", "title": "Read /home/someone/notes.txt",
                "kind": "read", "status": "completed"}}},
        )
        self.facts.wait_for(FactKind.TOOL, 2)

        self.assertEqual([meta["label"] for meta, _ in self.facts.of(FactKind.TOOL)], ["Read", "Read"])
        self.assertNotIn("/home/someone", json.dumps(self.facts.facts))

    def test_permission_overflow_declines_once(self) -> None:
        options = [{"optionId": "always-allow", "kind": "allow_always"},
                   {"optionId": "allow-once", "kind": "allow_once"},
                   {"optionId": "reject-once", "kind": "reject_once"}]
        self.feed(*(self.permission(100 + index, options) for index in range(9)))
        self.facts.wait_for(FactKind.REQUEST_OPENED, 8)
        frame = self.vendor.written.get(timeout=2)

        self.assertEqual(frame, {"jsonrpc": "2.0", "id": 108, "result": {"outcome": {"outcome": "selected", "optionId": "reject-once"}}})

    def test_vendor_exit_settles_the_turn_and_ends_the_session(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "work"})
        self.vendor.terminate()
        self.facts.wait_for(FactKind.SESSION_ENDED)

        terminal = self.facts.of(FactKind.TURN_TERMINAL)[0][0]
        self.assertEqual((terminal["status"], terminal["failure"]), ("failed", "process_exit"))


class VendorOutputTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)

    def vendor(self, script: str) -> VendorProcess:
        vendor = VendorProcess([sys.executable, "-I", "-c", script], self.cwd)
        self.addCleanup(self.reap, vendor)
        return vendor

    def reap(self, vendor: VendorProcess) -> None:
        vendor.terminate()
        vendor.wait()
        vendor._process.stdin.close()
        vendor._process.stdout.close()

    def test_an_overlong_line_is_skipped_once_and_the_vendor_runs_on(self) -> None:
        for size in (MAX_OUTPUT_LINE_BYTES + 1, MAX_OUTPUT_LINE_BYTES * 2):
            with self.subTest(size=size):
                vendor = self.vendor(
                    "import sys\n"
                    "print('{\"n\": 1}')\n"
                    f"print('x' * {size})\n"
                    "print('{\"n\": 2}', flush=True)\n"
                    "sys.stdin.readline()\n"
                    "print('{\"n\": 3}')\n"
                )
                vendor.start()
                skipped, values = [], []
                for batch in vendor.read_batches(lambda: skipped.append(len(values))):
                    values.extend(batch)
                    if {"n": 2} in values and {"n": 3} not in values and batch:
                        vendor.write_line({})
                self.assertEqual(values, [{"n": 1}, {"n": 2}, {"n": 3}])
                self.assertEqual(len(skipped), 1)
                self.assertEqual(vendor.wait(), 0)

    def test_claude_reads_a_large_image_and_finishes_its_turn(self) -> None:
        # Synthetic: Claude Code repeats the image in message and tool_use_result.
        script = """
import json, sys
for line in sys.stdin:
    if json.loads(line)["type"] == "user":
        break
data = "A" * (900 * 1024)
def out(value):
    print(json.dumps(value), flush=True)
out({"type": "assistant", "message": {"id": "m1", "content": [
    {"type": "tool_use", "id": "t1", "name": "Read", "input": {"file_path": "sheet.png"}}]}})
out({"type": "user", "message": {"role": "user", "content": [{"type": "tool_result", "tool_use_id": "t1", "content": [
    {"type": "image", "source": {"type": "base64", "media_type": "image/png", "data": data}}]}]},
    "tool_use_result": {"type": "image", "file": {"base64": data}}})
SKIP
out({"type": "result", "subtype": "success", "is_error": False, "result": "done"})
sys.stdin.readline()
"""
        for skip in (False, True):
            with self.subTest(skip=skip):
                extra = f"print('x' * {MAX_OUTPUT_LINE_BYTES + 1}, flush=True)" if skip else ""
                driver = ClaudeSession(self.cwd, vendor=self.vendor(script.replace("SKIP", extra)))
                self.addCleanup(driver.close)
                facts = _Recorder()
                driver.start(facts)
                driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "look"})
                facts.wait_for(FactKind.TURN_TERMINAL)

                self.assertEqual(facts.of(FactKind.TURN_TERMINAL)[0][0]["status"], "completed")
                self.assertEqual(facts.of(FactKind.TOOL)[-1][0]["phase"], "complete")
                self.assertEqual(facts.of(FactKind.SESSION_ENDED), [])
                notices = [meta for meta, _ in facts.of(FactKind.MESSAGE) if meta["role"] == "system"]
                self.assertEqual(len(notices), int(skip))


class VendorCommandTests(unittest.TestCase):
    def test_vendor_commands_carry_no_prompt(self) -> None:
        claude = claude_argv()
        grok = GrokFlavor(Path("/tmp/deskhelm-grok-leader.sock")).argv()

        self.assertEqual(claude[claude.index("--input-format") + 1], "stream-json")
        self.assertEqual(claude[claude.index("--permission-prompt-tool") + 1], "stdio")
        self.assertEqual(claude[claude.index("--permission-mode") + 1], "default")
        self.assertEqual((grok[-1], "--no-leader" in grok), ("stdio", True))
        self.assertIn("/tmp/deskhelm-grok-leader.sock", grok)
        for argv in (claude, grok):
            self.assertNotIn("Reply pong", " ".join(argv))


def _codex(transport: _QueueTransport) -> CodexSession:
    return CodexSession(
        SessionKey("codex", "local-1", "demo"),
        socket_path=Path("/tmp/deskhelm-codex-test.sock"),
        runtime_version="test",
        refresh_catalog=False,
        transport_factory=lambda: transport,
        discovery_interval_seconds=3600,
        reconnect_initial_seconds=0.01,
        reconnect_max_seconds=0.02,
    )


class CodexDriverTests(unittest.TestCase):
    def setUp(self) -> None:
        self.transport = _QueueTransport()
        self.injected = 0
        self.facts = _Recorder()
        self.driver = _codex(self.transport)
        self.driver.start(self.facts)
        self.addCleanup(self.driver.close)
        self.answer("initialize", {})
        self.answer("thread/loaded/list", {"data": ["thread-1"], "nextCursor": None})
        self.facts.wait_for(FactKind.READY)

    def outgoing(self, wanted) -> dict:
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            if not self.transport.outgoing.empty():
                message = self.transport.outgoing.get_nowait()
                if wanted(message):
                    return message
            time.sleep(0.01)
        raise AssertionError("the adapter did not send the expected frame")

    def inject(self, *frames: dict) -> None:
        for frame in frames:
            self.injected += 1
            self.transport.incoming.put(frame)
        self.assertTrue(self.transport.wait_until_handled(self.injected, 2))

    def answer(self, method: str, result: dict) -> None:
        request = self.outgoing(lambda message: message.get("method") == method)
        self.inject({"id": request["id"], "result": result})

    def turn_started(self, turn_id: str = "turn-1") -> dict:
        return {"method": "turn/started", "params": {"threadId": "thread-1", "turn": {"id": turn_id, "items": [], "status": "inProgress"}}}

    def async_question(self, call_id: str = "call_q1") -> dict:
        # The agentMessage Codex 0.166.0 sent for request_user_input_async; values are synthetic.
        return {"method": "item/completed", "params": {"threadId": "thread-1", "item": {
            "type": "agentMessage", "id": call_id, "text": "Which board?\n- A\n- B", "phase": "final_answer",
            "questions": [{"title": "Which board?", "options": ["A", "B"]}]}}}

    def question_reply(self, call_id: str, answer: str, item_id: str = "reply-1") -> dict:
        # The user message the Codex 0.166.0 TUI sent to answer one.
        reply = [{"answer": answer, "question": "Which board?",
                  "questionItemId": json.dumps(["request_user_input_async", call_id, 0], separators=(",", ":"))}]
        text = ("<send_user_message_question_reply>\n" + json.dumps(reply, ensure_ascii=False, separators=(",", ":"))
                + "\n</send_user_message_question_reply>")
        return {"method": "item/completed", "params": {"threadId": "thread-1", "item": {
            "type": "userMessage", "id": item_id, "content": [{"type": "text", "text": text}]}}}

    def test_failed_turn_shows_only_the_codex_error_message(self) -> None:
        self.inject(self.turn_started(), {"method": "turn/completed", "params": {
            "threadId": "thread-1", "turn": {"id": "turn-1", "items": [], "status": "failed",
            "error": {"message": "Stream disconnected", "additionalDetails": "private"}}}})
        self.facts.wait_for(FactKind.TURN_TERMINAL)
        [(meta, content)] = self.facts.of(FactKind.MESSAGE)
        self.assertEqual((meta["role"], content["text"]), ("system", "Stream disconnected"))
        [(terminal, body)] = self.facts.of(FactKind.TURN_TERMINAL)
        self.assertEqual((terminal["failure"], body), ("provider", {}))
        self.assertNotIn("private", str(self.facts.facts))

    def test_an_async_question_is_answerable_and_outlives_its_turn(self) -> None:
        self.inject(self.turn_started(), self.async_question())
        self.facts.wait_for(FactKind.REQUEST_OPENED)
        meta, content = self.facts.of(FactKind.REQUEST_OPENED)[0]
        self.inject({"method": "turn/completed", "params": {"threadId": "thread-1", "turn": {
            "id": "turn-1", "items": [], "status": "completed"}}})
        self.facts.wait_for(FactKind.TURN_TERMINAL)
        still_open = [request.provider_ref for request in self.driver.state().open_requests]

        outcome = self.driver.perform(EffectKind.ANSWER, {"command_id": "q1", "provider_ref": meta["provider_ref"],
                                                          "answers": {"0": ["B"]}})
        start = self.outgoing(lambda message: message.get("method") == "turn/start")
        self.inject(self.question_reply("call_q1", "B"))

        self.assertEqual((meta["kind"], meta["answerable"], meta["blocking"]), ("input", True, False))
        self.assertEqual(content, {"detail": "Which board?", "questions": [{
            "id": "0", "header": "", "title": "Which board?", "other": True, "secret": False,
            "options": [{"label": "A", "description": ""}, {"label": "B", "description": ""}]}]})
        self.assertEqual(still_open, [meta["provider_ref"]])
        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        self.assertEqual(start["params"]["input"][0]["text"], (
            '<send_user_message_question_reply>\n[{"answer":"B","question":"Which board?",'
            '"questionItemId":"[\\"request_user_input_async\\",\\"call_q1\\",0]"}]\n</send_user_message_question_reply>'))
        # The card replaces the question's message, and the answer's echo is not a message either.
        self.assertEqual(self.facts.of(FactKind.MESSAGE), [])
        self.assertEqual(self.facts.of(FactKind.REQUEST_RESOLVED), [])

    def test_an_answer_in_the_tui_resolves_the_question_with_what_was_chosen(self) -> None:
        self.inject(self.turn_started(), self.async_question())
        self.facts.wait_for(FactKind.REQUEST_OPENED)
        ref = self.facts.of(FactKind.REQUEST_OPENED)[0][0]["provider_ref"]
        self.inject(self.question_reply("call_q1", "A"),
                    self.question_reply("call_unseen", "Use the red board", item_id="reply-2"))
        self.facts.wait_for(FactKind.REQUEST_RESOLVED)
        self.facts.wait_for(FactKind.MESSAGE)

        self.assertEqual(self.facts.of(FactKind.REQUEST_RESOLVED)[0], ({"provider_ref": ref, "by": "native"},
                                                                      {"answers": {"0": ["A"]}}))
        # An answer to a question DeskHelm never saw reads as what the user said.
        self.assertEqual([(meta["role"], content["text"]) for meta, content in self.facts.of(FactKind.MESSAGE)],
                         [("user", "Use the red board")])
        self.assertNotIn("send_user_message_question_reply", json.dumps(self.facts.facts))

    def test_a_codex_question_request_is_answered_by_question_id(self) -> None:
        questions = [
            {"id": "env", "header": "Target", "question": "Which environment?", "isSecret": False, "isOther": True,
             "options": [{"label": "staging", "description": "the test one"}, {"label": "prod", "description": ""}]},
            {"id": "notes", "header": "Notes", "question": "Anything else?", "isSecret": False, "options": None},
        ]
        self.inject(self.turn_started(), {"method": "item/tool/requestUserInput", "id": 78, "params": {
            "threadId": "thread-1", "turnId": "turn-1", "itemId": "input-2", "questions": questions}})
        self.inject({"method": "item/tool/requestUserInput", "id": 79, "params": {
            "threadId": "thread-1", "turnId": "turn-1", "itemId": "input-3",
            "questions": [{"id": "token", "header": "Token", "question": "Paste the token", "isSecret": True}]}})
        self.facts.wait_for(FactKind.REQUEST_OPENED, 2)
        (meta, content), (secret, _) = self.facts.of(FactKind.REQUEST_OPENED)

        outcome = self.driver.perform(EffectKind.ANSWER, {"command_id": "q2", "provider_ref": meta["provider_ref"],
                                                          "answers": {"env": ["staging"], "notes": ["none"]}})
        reply = self.outgoing(lambda message: message.get("id") == 78)

        self.assertEqual(content["questions"][0], {"id": "env", "header": "Target", "title": "Which environment?",
                                                   "other": True, "secret": False, "options": [
                                                       {"label": "staging", "description": "the test one"},
                                                       {"label": "prod", "description": ""}]})
        self.assertEqual((meta["answerable"], "blocking" in meta, secret["answerable"]), (True, False, False))
        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        self.assertEqual(reply["result"], {"answers": {"env": {"answers": ["staging"]}, "notes": {"answers": ["none"]}}})

    def test_a_tui_turn_keeps_tool_labels_fixed_and_commands_in_content(self) -> None:
        command = {"type": "commandExecution", "id": "item-1", "command": "rm -rf build", "status": "inProgress"}
        self.inject(
            self.turn_started("turn-k"),
            {"method": "item/started", "params": {"threadId": "thread-1", "item": command}},
            {"method": "item/completed", "params": {"threadId": "thread-1", "item": {
                **command, "aggregatedOutput": "removed", "exitCode": 0, "status": "completed"}}},
            {"method": "turn/completed", "params": {"threadId": "thread-1", "turn": {"id": "turn-k", "items": [], "status": "completed"}}},
        )
        self.facts.wait_for(FactKind.TURN_TERMINAL)

        tools = self.facts.of(FactKind.TOOL)
        self.assertNotIn("command_id", self.facts.of(FactKind.TURN_STARTED)[0][0])
        self.assertEqual([meta["label"] for meta, _ in tools], ["command", "command", "command"])
        self.assertEqual((tools[0][1]["text"], tools[1][1]["text"]), ("rm -rf build", "removed"))
        self.assertNotIn("rm -rf", json.dumps([meta for meta, _ in tools]))
        self.assertEqual(self.facts.of(FactKind.TURN_TERMINAL)[0][0]["status"], "completed")

    def test_a_prompt_opens_the_turn_under_its_command(self) -> None:
        outcome = self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "Reply pong"})
        self.outgoing(lambda message: message.get("method") == "turn/start")

        message = self.facts.of(FactKind.MESSAGE)[0][0]
        started = self.facts.of(FactKind.TURN_STARTED)[0][0]
        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        self.assertEqual((message["role"], message["command_id"]), ("user", "c1"))
        self.assertEqual((started["turn_ref"], started["command_id"]), ("c1", "c1"))

    def test_attached_image_stays_native_across_idle_steer_fallback(self) -> None:
        self.inject(self.turn_started())
        attachment = Attachment(path=Path("/private-stage/input"), name="photo.png", media_type="image/png")
        with patch("deskhelm_codex_adapter.app_server.resolve_attachment", return_value=attachment) as resolve:
            outcome = self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "review", "attachment": "e" * 64,
                                                               "steer": True})
            steer = self.outgoing(lambda message: message.get("method") == "turn/steer")
            self.inject({"id": steer["id"], "error": {"code": -32600, "message": "no active turn to steer"}})
            start = self.outgoing(lambda message: message.get("method") == "turn/start")
        self.inject({"method": "item/completed", "params": {"threadId": "thread-1", "item": {
            "id": "native-echo", "type": "userMessage", "content": start["params"]["input"],
        }}})

        self.assertTrue(self.driver.capabilities.prompt_attachment)
        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        resolve.assert_called_once_with("e" * 64, "c1")
        self.assertEqual(steer["params"]["input"], start["params"]["input"])
        self.assertEqual(start["params"]["input"], [
            {"type": "text", "text": "review"}, {"type": "localImage", "path": str(attachment.path)},
        ])
        self.assertEqual([content["text"] for _, content in self.facts.of(FactKind.MESSAGE)], ["review\n\n📎 photo.png"])

    def test_attached_file_uses_one_path_prompt_without_echoing_it(self) -> None:
        ref = "e" * 64
        attachment = Attachment(path=Path("/private-stage/input"), name="review.txt", media_type="application/octet-stream")
        with patch("deskhelm_codex_adapter.app_server.resolve_attachment", side_effect=ValueError):
            missing = self.driver.perform(EffectKind.SUBMIT, {"command_id": "missing", "text": "", "attachment": ref})
        self.assertIs(missing, EffectOutcome.UNDELIVERED)
        self.assertIsNone(self.driver.state().turn_ref)
        with patch("deskhelm_codex_adapter.app_server.resolve_attachment", return_value=attachment):
            outcome = self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "", "attachment": ref})
        start = self.outgoing(lambda message: message.get("method") == "turn/start")
        self.inject({"method": "item/completed", "params": {"threadId": "thread-1", "item": {
            "id": "native-echo", "type": "userMessage", "content": start["params"]["input"],
        }}})

        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        self.assertEqual(start["params"]["input"], [{"type": "text", "text": 'Attached file: "/private-stage/input"'}])
        self.assertEqual([content["text"] for _, content in self.facts.of(FactKind.MESSAGE)], ["📎 review.txt"])

    def test_a_refused_steer_is_a_notice_and_the_turn_goes_on(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "first"})
        self.answer("turn/start", {"turn": {"id": "turn-1", "items": [], "status": "inProgress"}})
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c2", "text": "and this", "steer": True})
        steer = self.outgoing(lambda message: message.get("method") == "turn/steer")
        self.inject({"id": steer["id"], "error": {"code": -32600, "message": "steer refused"}})

        notices = [meta for meta, _ in self.facts.of(FactKind.MESSAGE) if meta["role"] == "system"]
        self.assertEqual(notices[0]["command_id"], "c2")
        self.assertEqual(self.facts.of(FactKind.TURN_TERMINAL), [])
        self.assertEqual(self.driver.state().turn_ref, "c1")

    def test_an_approval_is_answered_on_its_request(self) -> None:
        self.inject(
            {"method": "item/commandExecution/requestApproval", "id": "rpc-1", "params": {
                "threadId": "thread-1", "turnId": "turn-1", "itemId": "item-1", "startedAtMs": 1,
                "command": "make test", "reason": "private reason"}}
        )
        self.facts.wait_for(FactKind.REQUEST_OPENED)
        opened = self.facts.of(FactKind.REQUEST_OPENED)[0][0]

        outcome = self.driver.perform(
            EffectKind.RESPOND, {"command_id": "a1", "provider_ref": opened["provider_ref"], "decision": "approve"}
        )
        reply = self.outgoing(lambda message: message.get("id") == "rpc-1")

        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        self.assertEqual(reply["result"], {"decision": "accept"})
        self.assertEqual((opened["summary"], opened["answerable"]), ("请求执行命令", True))
        self.assertEqual(self.driver.state().open_requests, ())
        self.assertNotIn("private", json.dumps(self.facts.facts))

    def test_a_prompt_answers_a_single_codex_question(self) -> None:
        self.inject(
            self.turn_started(),
            {"method": "item/tool/requestUserInput", "id": 77, "params": {
                "threadId": "thread-1", "turnId": "turn-1", "itemId": "input-1", "isBlocking": True,
                "autoResolutionMs": None, "questions": [{"id": "choice", "header": "Private header",
                "question": "Private question", "isSecret": False, "options": None}]}},
        )
        self.facts.wait_for(FactKind.REQUEST_OPENED)
        opened = self.facts.of(FactKind.REQUEST_OPENED)[0][0]

        with patch("deskhelm_codex_adapter.app_server.resolve_attachment") as resolve:
            rejected = self.driver.perform(
                EffectKind.SUBMIT, {"command_id": "question-file", "text": "option one", "attachment": "e" * 64}
            )
        self.assertIs(rejected, EffectOutcome.UNDELIVERED)
        resolve.assert_not_called()

        outcome = self.driver.perform(EffectKind.SUBMIT, {"command_id": "c9", "text": "option one"})
        reply = self.outgoing(lambda message: message.get("id") == 77)

        question = {"id": "choice", "header": "Private header", "title": "Private question", "options": [],
                    "other": True, "secret": False}
        self.assertEqual((opened["kind"], opened["answerable"]), ("input", True))
        self.assertEqual(self.facts.of(FactKind.REQUEST_OPENED)[0][1],
                         {"detail": "Private question", "questions": [question]})
        self.assertIs(outcome, EffectOutcome.ACCEPTED)
        self.assertEqual(reply["result"], {"answers": {"choice": {"answers": ["option one"]}}})
        self.assertEqual(self.facts.of(FactKind.REQUEST_RESOLVED)[0][0], {"provider_ref": opened["provider_ref"], "by": "deskhelm"})
        # The question is content; no meta carries it.
        self.assertNotIn("Private", json.dumps([meta for _, meta, _ in self.facts.facts]))

    def test_a_model_choice_waits_for_a_fresh_catalog(self) -> None:
        stale = self.driver.perform(EffectKind.CONFIGURE, {"command_id": "m1", "model": "example-model"})
        self.answer("thread/read", {"thread": {"id": "thread-1", "ephemeral": False, "cwd": "/tmp/deskhelm-catalog",
                                               "model": "example-model", "turns": []}})
        self.answer("model/list", {"data": [{"id": "example-model", "model": "example-model", "hidden": False,
                                             "displayName": "Example", "isDefault": True, "defaultReasoningEffort": "medium",
                                             "supportedReasoningEfforts": [{"reasoningEffort": "medium", "description": "balanced"}]}],
                                   "nextCursor": None})
        self.answer("mcpServerStatus/list", {"data": [], "nextCursor": None})
        self.answer("skills/list", {"data": []})
        self.facts.wait_for(FactKind.CATALOG)

        chosen = self.driver.perform(EffectKind.CONFIGURE, {"command_id": "m2", "model": "example-model", "effort": "medium"})
        unknown = self.driver.perform(EffectKind.CONFIGURE, {"command_id": "m3", "model": "missing-model"})
        self.assertEqual((stale, chosen, unknown), (EffectOutcome.UNDELIVERED, EffectOutcome.ACCEPTED, EffectOutcome.UNSUPPORTED))
        self.assertTrue(self.facts.of(FactKind.CATALOG)[0][1]["catalog"]["available"])

    def test_closing_ends_the_open_turn_and_the_session(self) -> None:
        self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "work"})
        self.driver.close()

        terminal = self.facts.of(FactKind.TURN_TERMINAL)[0][0]
        self.assertEqual((terminal["status"], terminal["failure"], terminal["turn_ref"]), ("failed", "process_exit", "c1"))
        self.assertEqual(self.facts.kinds()[-1], "session_ended")


class CodexStartupTests(unittest.TestCase):
    def test_prompts_before_a_thread_is_attached_are_undelivered(self) -> None:
        facts = _Recorder()
        driver = _codex(_QueueTransport())
        driver.start(facts)
        self.addCleanup(driver.close)

        outcome = driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "hello"})
        self.assertIs(outcome, EffectOutcome.UNDELIVERED)
        self.assertEqual(facts.kinds(), [])
        self.assertIsNone(driver.state().turn_ref)


if __name__ == "__main__":
    unittest.main()
