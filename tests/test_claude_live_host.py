from base64 import b64encode
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
import os
from pathlib import Path
import socket
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import patch
from types import SimpleNamespace
from uuid import UUID, uuid4

from deskhelm_claude_adapter.live_host import LiveClaude
from deskhelm_claude_adapter import background, discovery, live_host, live_transport
from deskhelm_claude_adapter.live_transport import LiveTransport, process_start_time
from deskhelm_client.connection import BridgeClient
from deskhelm_client.transcript import Transcript
from deskhelm_core.server import BridgeServer
from deskhelm_host.attachments import resolve_attachment, stage_attachment
from deskhelm_host.images import read_image
from deskhelm_protocol import EffectKind, EffectOutcome

# The /config model choices Claude Code 2.1.312 offered in the field probe, abridged.
CLAUDE_MODELS = ["default", "sonnet", "opus", "haiku", "sonnet[1m]", "opusplan"]


class _UnixHTTP(HTTPConnection):
    def __init__(self, path):
        super().__init__("localhost", timeout=3)
        self.path = path

    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(self.timeout)
        self.sock.connect(str(self.path))


class ClaudeLiveHostTests(unittest.TestCase):
    def setUp(self):
        self.project = Path(self.enterContext(TemporaryDirectory(prefix="dcl-")))
        self.enterContext(patch.dict(os.environ, XDG_RUNTIME_DIR=str(self.project)))
        self.path = self.project / "m.sock"
        self.bridge = BridgeServer(self.project / "bridge.sock")
        self.bridge.start()
        self.addCleanup(self.bridge.close)
        pid = os.getpid()
        start = process_start_time(pid)
        self.assertIsNotNone(start)
        self.foreground = True
        self.enterContext(patch.object(live_transport, "process_start_time", side_effect=lambda pid, *, foreground:
                                       start if self.foreground else None))
        self.host = LiveClaude(self.project, self.bridge.socket_path, "fixture", pid, start)
        self.enterContext(patch.object(self.host, "_foreground", side_effect=lambda: self.foreground))
        self.host.link.start()
        self.addCleanup(self.host.close)
        self.session_id = str(uuid4())
        self.selection = 1
        self.token = uuid4().hex
        listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        listener.bind(str(self.path))
        listener.listen(12)
        self.transport = LiveTransport(listener, self.host, self.token, pid, start)
        server = Thread(target=self.transport.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
        server.start()
        self.addCleanup(self.transport.server_close)
        self.addCleanup(server.join, 2)
        self.addCleanup(self.transport.shutdown)
        self.work = self.enterContext(ThreadPoolExecutor(max_workers=2))
        self.interactions = []
        self.client = BridgeClient(self.bridge.socket_path, client_id="fixture", interaction=True,
                                   on_interaction=lambda event, _: self.interactions.append(event))
        self.client.start()
        self.addCleanup(self.client.close)
        self.assertTrue(self.client.wait_ready(2))

    def _until(self, lookup):
        deadline = time.monotonic() + 2
        while time.monotonic() < deadline:
            self.host.tick()
            result = lookup()
            if result:
                return result
            time.sleep(0.01)
        self.fail("expected state did not arrive")

    def _post(self, path, *, token=None, **fields):
        connection = _UnixHTTP(self.path)
        message = {"session_id": self.session_id, "selection": self.selection, **fields}
        try:
            connection.request("POST", path, json.dumps(message), {
                "Content-Type": "application/json", "X-DeskHelm-Launch": self.token if token is None else token,
            })
            response = connection.getresponse()
            return response.status, json.loads(response.read())
        finally:
            connection.close()

    def _event(self, name, /, **fields):
        self.assertEqual(self._post("/event", type=name, **fields), (200, {}))

    def _select(self, approvals=False, controls=None):
        fields = {} if controls is None else {"controls": controls}
        self._event("select", cwd=str(self.project), approvals=approvals, **fields)
        return self._until(lambda: next(iter(self.client.console().sessions), None))

    def _publish_catalog(self, key, revision, **fields):
        self._event("catalog", **{"options": CLAUDE_MODELS, "resolved": "claude-opus-5-5", "effort": "", **fields})
        self._until(lambda: self.client.console().session(key)["catalog_rev"] == revision)
        status, catalog = self.client.catalog(key)
        self.assertEqual(status, "ok")
        return catalog

    def _messages(self):
        return [event["payload"]["text"] for event in self.interactions if event["kind"] == "message"]

    def _tools(self):
        return [tuple(event["payload"][field] for field in ("tool_call_id", "name", "phase", "text", "status", "stream"))
                for event in self.interactions if event["kind"] == "tool"]

    def _wait_for_completed_turn(self, key):
        def idle_after_completion():
            session = self.client.console().session(key)
            return (session is not None and session["activity"] == "idle"
                    and (session["last_outcome"] or {}).get("status") == "completed")

        self._until(idle_after_completion)

    def test_status_line_follows_the_selection_and_the_figures_the_mod_reports(self):
        (self.project / "settings.json").write_text(json.dumps({"statusLine": {"type": "command", "command": "cat"}}))
        self.enterContext(patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.project)))
        self.enterContext(patch("deskhelm_claude_adapter.status_line._MIN_INTERVAL_SECONDS", 0.01))
        self.host._status_line.start(self.host._publish_status_line)

        def line(text):
            return any(text in event["payload"]["text"] for event in self.interactions if event["kind"] == "status_line")

        self._select()
        self._until(lambda: line(self.session_id))
        self._event("usage", model="claude-opus-5-5", context={"window": 200000},
                    limits=[{"kind": "seven_day", "percentUsed": 11}])
        self._until(lambda: line('"seven_day": {"used_percentage": 11}'))
        self.assertEqual(self._post("/event", type="usage", limits=[{"kind": "seven_day"}]), (400, {}))

    def test_a_subagent_reaches_the_operator_apart_from_the_session(self):
        self._select()
        self._event("agent", agent="a1", status="running")
        self._event("agent", agent="a1", name="Probe", role="Explore", task="look")
        self._event("agent", agent="a2", parent="a1", name="Inner")
        # No main turn runs any more.
        self._event("tool_start", agent="a1", id="t1", tool="Bash", title="ls")
        self._event("tool_end", agent="a1", id="t1", failed=False, output="files")
        self._event("reply", agent="a1", text="Done")
        self._event("reply", agent="unknown", text="stray")
        self._event("agent", agent="a1", status="completed")

        def ended():
            agents = [e["payload"] for e in self.interactions if e["kind"] == "agent"]
            return agents if agents and agents[-1]["status"] == "completed" else None

        agents = self._until(ended)
        self.assertEqual((agents[-1]["name"], agents[-1]["role"]), ("Probe", "Explore"))
        self.assertEqual(next(a["parent_ref"] for a in agents if a["agent_ref"] == "a2"), "a1")
        marked = [(e["kind"], e["payload"]["phase"]) for e in self.interactions if e.get("agent_ref") == "a1"]
        self.assertEqual(marked, [("tool", "start"), ("tool", "output"), ("tool", "complete"), ("message", "complete")])
        self.assertNotIn("stray", str(self.interactions))
        self.assertEqual(self._post("/event", type="user", agent="a1", text="x"), (400, {}))
        self.assertEqual(len(self.host.state().agents), 2)

    def test_background_selection_cannot_change_uuid_or_submit_without_fresh_proof(self):
        self.host._background = UUID(self.session_id)
        self.host._executable = "/fixture/claude"
        info = {"mode": "background", "title": "合成标题", "status": "idle"}
        with patch.object(live_host, "verified_background", return_value=info) as proof:
            key = self._select(approvals=True, controls=["model", "interrupt", "steer", "questions"])
            self.assertFalse(self.host.capabilities.steer)
            self.assertFalse(self.host.capabilities.interrupt)
            self.assertFalse(self.host.capabilities.prompt_attachment)
            proof.return_value = None
            outcome = self.host.perform_bound(key, EffectKind.SUBMIT, {"text": "do not send"})
            self.assertEqual(outcome, EffectOutcome.UNDELIVERED)
            self.assertNotIn("command", self._post("/poll", busy=False)[1])
            self.selection += 1
            self.session_id = str(uuid4())
            self.assertEqual(self._post("/event", type="select", cwd=str(self.project))[0], 409)
            self.assertIsNone(self.host.link.connected_session())

    def test_remote_submit_and_keyboard_observation_are_once_on_the_same_lease(self):
        key = self._select()
        self.assertNotIn(self.session_id, key.session_id)
        self.assertEqual(self._messages(), [])
        self._event("user", text="Native first")
        self._event("turn_start", turn_id="native-turn")
        self._event("turn_complete", turn_id="native-turn", reason="answer", answer="Native reply")
        self._until(lambda: self._messages() == ["Native first", "Native reply"])
        self._wait_for_completed_turn(key)
        result = self.work.submit(self.client.command, "submit_prompt", key, {"text": "Remote"}, command_id="remote")
        offered = self._until(lambda: self._post("/poll")[1].get("command"))
        self.assertEqual(offered, {"id": "remote", "kind": "prompt", "text": "Remote"})
        self.assertEqual(self._post("/poll"), (200, {}))
        self._event("user", text="Remote", command_id="remote")
        self._event("turn_start", turn_id="remote-turn", command_id="remote")
        self.assertEqual(self._post("/result", id="remote", status="accepted"), (200, {}))
        self._event("turn_complete", turn_id="remote-turn", reason="answer", answer="Remote reply")
        self.assertEqual(result.result(timeout=2).code, "dispatched")
        self._until(lambda: len(self._messages()) == 4)
        self.assertEqual(self._messages(), ["Native first", "Native reply", "Remote", "Remote reply"])
        self.assertEqual(tuple(self.client.console().sessions), (key,))

    def _upload(self, key, command_id, name, data):
        return stage_attachment({"name": name, "data": b64encode(data).decode()}, "fixture", key, command_id)

    def test_image_only_prompt_hides_staging_path_and_consumes_one_echo(self):
        key = self._select(approvals=True)
        self.assertTrue(self.client.console().session(key)["capabilities"]["prompt_attachment"])
        content = b"GIF89a" + bytes(32)
        ref = self._upload(key, "upload", '图 "1".gif', content)
        path = resolve_attachment(ref, "upload").path
        result = self.work.submit(self.client.command, "submit_prompt", key, {"text": "", "attachment": ref},
                                  command_id="upload")
        offer = self._until(lambda: self._post("/poll")[1].get("command"))
        self.assertEqual(offer["text"], "Attached file: " + json.dumps(str(path), ensure_ascii=False))
        self.assertEqual(self._post("/poll"), (200, {}))
        self._event("user", text=offer["text"], command_id="upload")
        self._event("turn_start", turn_id="upload-turn", command_id="upload")
        self.assertEqual(self._post("/result", id="upload", status="accepted"), (200, {}))
        self.assertEqual(result.result(timeout=2).code, "dispatched")
        self._event("tool_start", id="read", tool="Read", title=str(path))
        permit = self.work.submit(self._post, "/permission", id="read", tool="Read", detail=str(path))
        self._until(lambda: self.client.console().approvals(key))
        self._event("permission_end", id="read", reason="native")
        self.assertEqual(permit.result(timeout=1), (200, {}))
        self.assertEqual(self._post("/permission", id="unknown", tool="Read", detail=str(path) + ".old"), (200, {}))
        self._event("tool_end", id="read", output=str(path))
        self._event("turn_complete", turn_id="upload-turn", reason="answer", answer=str(path))
        self._until(lambda: len(self._messages()) == 2)
        self.assertEqual(self._messages(), ['📎 图 "1".gif'] * 2)
        message = next(event for event in self.interactions if event["kind"] == "message")
        self.assertEqual(message["correlation_id"], "upload")
        image, = message["payload"]["images"]
        self.assertNotEqual(image["ref"], ref)
        self.assertEqual(read_image(image["ref"]), content)
        self.assertNotIn(str(self.project), str(self.interactions))
        self.assertNotIn(ref, str(self.interactions))

    def test_queued_attachment_steered_now_keeps_its_command_and_display_name(self):
        key = self._select(controls=["steer"])
        self._event("turn_start", turn_id="turn")
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        ref = self._upload(key, "queued", "draft.txt", b"hello")
        result = self.client.command("submit_prompt", key, {"text": "Review", "attachment": ref}, command_id="queued")
        self.assertEqual(result.code, "queued")
        steer = self.work.submit(self.client.command, "steer_prompt", key, {"prompt_id": "queued"}, command_id="now")
        command = self._until(lambda: self._post("/poll", busy=True)[1].get("command"))
        self.assertEqual((command["kind"], command["id"]), ("steer", "queued"))
        self.assertIn(str(resolve_attachment(ref, "queued").path), command["text"])
        self.assertEqual(self._post("/result", id="queued", status="accepted"), (200, {}))
        self.assertEqual(steer.result(timeout=2).code, "dispatched")
        self._event("steered", id="queued")
        self._event("steered", id="queued")
        self._until(self._messages)
        self.assertEqual(self._messages(), ["Review\n\n📎 draft.txt"])
        self.assertNotIn(str(self.project), str(self.interactions))

    def test_held_attachment_after_turn_uses_the_original_display_text(self):
        key = self._select(controls=["steer"])
        self._event("turn_start", turn_id="turn")
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        ref = self._upload(key, "held", "next.md", b"test")
        result = self.work.submit(self.client.command, "submit_prompt", key,
                                  {"text": "", "steer": True, "attachment": ref}, command_id="held")
        command = self._until(lambda: self._post("/poll", busy=True)[1].get("command"))
        self.assertEqual(self._post("/result", id="held", status="accepted"), (200, {}))
        self.assertEqual(result.result(timeout=2).code, "dispatched")
        self._event("turn_complete", turn_id="turn", reason="answer", answer="Finished")
        self._event("user", text=command["text"], command_id="held")
        self._event("turn_start", turn_id="second", command_id="held")
        self._until(lambda: len(self._messages()) == 2)
        self.assertEqual(self._messages(), ["Finished", "📎 next.md"])
        self.assertNotIn(str(self.project), str(self.interactions))

    def test_attachment_mismatch_and_native_commands_never_reach_the_mod(self):
        key = self._select()
        ref = self._upload(key, "original", "draft.txt", b"hello")
        self.assertEqual(self.host.perform_bound(key, EffectKind.SUBMIT, {
            "command_id": "another", "text": "", "attachment": ref,
        }), EffectOutcome.UNDELIVERED)
        self.assertEqual(self.host.perform_bound(key, EffectKind.SUBMIT, {
            "command_id": "original", "text": " /clear", "attachment": ref,
        }), EffectOutcome.UNSUPPORTED)
        self.assertEqual(self._post("/poll"), (200, {}))

    def test_private_images_are_one_use_scoped_and_do_not_raise_the_event_limit(self):
        self._select()
        data = b64encode(b"GIF89a" + bytes(512 * 1024)).decode()
        self.assertEqual(self._post("/image", data="invalid"), (400, {}))
        self.assertEqual(self._post("/image", token="invalid", data="invalid"), (403, {}))
        self.assertEqual(self._post("/image", selection=2, data="invalid"), (409, {}))
        for endpoint, limit in (("/event", 512 * 1024), ("/image", 12 * 1024 * 1024)):
            connection = _UnixHTTP(self.path)
            try:
                connection.request("POST", endpoint, headers={
                    "Content-Type": "application/json", "X-DeskHelm-Launch": self.token,
                    "Content-Length": str(limit + 1),
                })
                self.assertEqual(connection.getresponse().status, 413)
            finally:
                connection.close()
        ref = self._post("/image", data=data)[1]["ref"]
        self._event("user", text="", images=[ref, ref])
        self._event("user", text="again", images=[ref])
        self._event("turn_start", turn_id="read-image")
        self._event("tool_start", id="tool", tool="Read")
        second = self._post("/image", data=data)[1]["ref"]
        self._event("tool_end", id="tool", images=[second])
        self._until(lambda: len(self._tools()) == 2)
        self.assertEqual([im["ref"] for event in self.interactions for im in event["payload"].get("images", [])],
                         [ref, second])
        self.assertNotIn(data, str(self.interactions))
        third = self._post("/image", data=data)[1]["ref"]
        self._event("end")
        self.selection += 1
        self._select()
        self._event("user", text="new selection", images=[third])
        self._until(lambda: "new selection" in self._messages())
        self.assertNotIn(third, str(self.interactions))

    def test_api_failure_is_one_operator_notice_before_the_failed_turn(self):
        key = self._select()
        detail = ("API Error: Connection dropped (ECONNRESET). Check the gateway set in "
                  "ANTHROPIC_BASE_URL, then try again.")
        self._event("turn_start", turn_id="one")
        self._event("turn_complete", turn_id="stale", reason="error", failure="stale")
        self._event("turn_complete", turn_id="one", reason="error", answer="", failure=detail)
        self._event("turn_complete", turn_id="one", reason="error", failure=detail)
        self._until(lambda: any(e["kind"] == "task_failed" for e in self.interactions))
        self.assertEqual(self._messages(), [detail])
        self.assertNotIn("ECONNRESET", str(self.client.console().session(key)))
        transcript = Transcript()
        for event in self.interactions * 2:
            transcript.apply(event)
        notice, outcome = transcript.items()
        self.assertEqual((notice["role"], notice["text"]), ("system", detail))
        self.assertEqual((outcome["status"], outcome["code"]), ("failed", "provider"))
        self._event("turn_start", turn_id="two")
        self._event("turn_complete", turn_id="two", reason="aborted", failure=detail)
        self._until(lambda: self.client.console().session(key)["last_outcome"]["status"] == "interrupted")
        self.assertEqual(self._messages(), [detail])

    def test_reply_blocks_and_tools_reach_the_operator_while_the_turn_runs(self):
        key = self._select()
        self._event("user", text="Check it")
        self._event("turn_start", turn_id="tool-turn")
        self._event("reply", text="Checking.")
        self._event("tool_start", id="toolu-1", tool="Bash", title="echo hi")
        self._event("tool_end", id="toolu-1", failed=False, output="hi\n")
        self._until(lambda: len(self._tools()) == 3)
        self.assertEqual(self._messages(), ["Check it", "Checking."])
        self.assertEqual(self._tools(), [
            ("toolu-1", "Bash", "start", "echo hi", None, None),
            ("toolu-1", "Bash", "output", "hi\n", None, "stdout"),
            ("toolu-1", "Bash", "complete", "", "completed", None),
        ])
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        self._event("reply", text="Done.")
        self._event("turn_complete", turn_id="tool-turn", reason="answer", answer="Done.")
        self._until(lambda: len(self._messages()) == 3)
        self._wait_for_completed_turn(key)
        self.assertEqual(self._messages(), ["Check it", "Checking.", "Done."])
        transcript = Transcript()
        for event in self.interactions:
            transcript.apply(event)
        shown = [(item["type"], item.get("text", item.get("title"))) for item in transcript.items()]
        self.assertEqual(shown[:4], [("message", "Check it"), ("message", "Checking."), ("tool", "echo hi"),
                                     ("message", "Done.")])
        tool = transcript.item("t:toolu-1")
        self.assertEqual((tool["kind"], tool["output"], tool["status"]), ("Bash", "hi\n", "done"))

    def test_answer_is_published_when_its_reply_block_did_not_arrive(self):
        key = self._select()
        self._event("turn_start", turn_id="turn")
        self._event("reply", text="Working on it.")
        self._event("turn_complete", turn_id="turn", reason="answer", answer="Final answer.")
        self._until(lambda: len(self._messages()) == 2)
        self._wait_for_completed_turn(key)
        self.assertEqual(self._messages(), ["Working on it.", "Final answer."])

    def test_remote_rejection_declines_its_tool_and_any_other_error_fails(self):
        key = self._select(approvals=True)
        self._event("turn_start", turn_id="tool-turn")
        self._event("tool_start", id="remote-request", tool="Bash", title="touch marker")
        remote = self.work.submit(self._post, "/permission", id="remote-request", tool="Bash", detail="touch marker")
        ticket = self._until(lambda: self.client.console().approvals(key))[0]
        decision = self.work.submit(self.client.command, "reject", key, {"approval_id": ticket["approval_id"]})
        self.assertEqual(remote.result(timeout=1), (200, {"decision": "reject"}))
        self.assertEqual(self._post("/permission-result", id="remote-request", status="accepted"), (200, {}))
        self.assertEqual(decision.result(timeout=2).code, "dispatched")
        self._event("tool_end", id="remote-request", failed=True, output="Rejected in DeskHelm.")
        # A keyboard refusal reaches the mod as an error result like any failure.
        self._event("tool_start", id="keyboard-request", tool="Bash", title="touch other")
        self._event("tool_end", id="keyboard-request", failed=True, output="The user doesn't want to proceed.")
        self._until(lambda: sum(tool[2] == "complete" for tool in self._tools()) == 2)
        self.assertEqual([tool for tool in self._tools() if tool[2] != "start"], [
            ("remote-request", "Bash", "output", "Rejected in DeskHelm.", None, "stderr"),
            ("remote-request", "Bash", "complete", "", "declined", None),
            ("keyboard-request", "Bash", "output", "The user doesn't want to proceed.", None, "stderr"),
            ("keyboard-request", "Bash", "complete", "", "failed", None),
        ])

    def test_display_events_need_well_formed_fields_and_a_running_turn(self):
        key = self._select()
        for fields in ({"type": "reply", "text": 3}, {"type": "tool_start", "tool": "Bash"},
                       {"type": "tool_start", "id": "toolu-1", "tool": "Bash", "title": ["echo"]},
                       {"type": "tool_end", "id": " toolu-1", "failed": True}):
            self.assertEqual(self._post("/event", **fields), (400, {}))
        self._event("reply", text="Before the turn")
        self._event("tool_start", id="early", tool="Bash", title="echo early")
        self._event("tool_end", id="early", failed=True, output="early")
        self._event("turn_start", turn_id="turn")
        self._event("turn_complete", turn_id="turn", reason="answer", answer="Reply")
        self._until(self._messages)
        self._wait_for_completed_turn(key)
        self.assertEqual(self._messages(), ["Reply"])
        self.assertEqual(self._tools(), [])

    def test_retry_and_wrong_scope_cannot_deliver_a_command(self):
        key = self._select()
        outcome = self.host.perform_bound(key, EffectKind.SUBMIT, {"command_id": "offered", "text": "once"})
        self.assertEqual(self._post("/poll")[1]["command"]["text"], "once")
        self.assertEqual(self._post("/poll"), (200, {}))
        self._event("end")
        with self.assertRaisesRegex(RuntimeError, "unknown"):
            outcome.result(timeout=1)
        self.assertEqual(self._post("/result", id="offered", status="accepted"), (409, {}))
        self.assertEqual(self._post("/event", type="select", cwd=str(self.project)), (409, {}))
        self._until(lambda: not self.client.console().sessions)
        self.selection += 1
        current = self._select()
        self.assertNotEqual(current, key)
        self.assertEqual(self.host.perform_bound(key, EffectKind.SUBMIT, {"text": "stale"}),
                         EffectOutcome.UNDELIVERED)
        self.assertEqual(self._post("/poll"), (200, {}))
        for text in (" /clear", "\ufeff\t /path", "\x1b[A"):
            self.assertEqual(self.client.command("submit_prompt", current, {"text": text}).code, "unsupported")

    def test_idle_poll_wakes_for_a_single_offer(self):
        key = self._select()
        waiter = self.work.submit(self._post, "/poll", wait=True)
        self._until(lambda: self.host._poll_waiter is not None)
        self.assertEqual(self._post("/poll", wait=True), (200, {}))
        result = self.work.submit(self.client.command, "submit_prompt", key, {"text": "Wake"}, command_id="wake")
        self.assertEqual(waiter.result(timeout=1), (200, {"command": {"id": "wake", "kind": "prompt", "text": "Wake"}}))
        self.assertEqual(self._post("/poll", wait=True), (200, {}))
        self.assertEqual(self._post("/result", id="wake", status="accepted"), (200, {}))
        self.assertEqual(result.result(timeout=2).code, "dispatched")

    def test_waiting_poll_tears_down_on_selection_change_and_host_close(self):
        key = self._select()
        old_waiter = self.work.submit(self._post, "/poll", wait=True)
        self._until(lambda: self.host._poll_waiter is not None)
        self.selection += 1
        self._event("select", cwd=str(self.project))
        self.assertEqual(old_waiter.result(timeout=1), (409, {}))
        self._until(lambda: any(current != key for current in self.client.console().sessions))
        current_waiter = self.work.submit(self._post, "/poll", wait=True)
        self._until(lambda: self.host._poll_waiter is not None)
        self.host.close()
        self.assertEqual(current_waiter.result(timeout=1), (409, {}))

    def test_idle_poll_expires_and_busy_poll_returns_immediately(self):
        self._select()
        self.assertEqual(self._post("/poll", wait=True, busy=True), (200, {}))
        with patch.object(live_host, "_POLL_WAIT_SECONDS", 0.15):
            waiter = self.work.submit(self._post, "/poll", wait=True)
            self._until(lambda: self.host._poll_waiter is not None)
            self.assertEqual(waiter.result(timeout=1), (200, {}))
            self.assertIsNone(self.host._poll_waiter)

    def test_token_wrong_peer_and_nested_events_cannot_replace_the_selection(self):
        self.assertEqual(self._post("/event", type="select", token="wrong", cwd=str(self.project)), (403, {}))
        key = self._select()
        self.assertEqual(self._post("/event", type="select", selection=2, cwd=str(self.project),
                                    agent_id="subagent"), (400, {}))
        body = json.dumps({"type": "select", "selection": 2, "session_id": str(uuid4()), "cwd": str(self.project)})
        request = (f"POST /event HTTP/1.1\r\nHost: localhost\r\nX-DeskHelm-Launch: {self.token}\r\n"
                   f"Content-Type: application/json\r\nContent-Length: {len(body)}\r\n\r\n{body}")
        completed = subprocess.run([sys.executable, "-c", """
import socket, sys
with socket.socket(socket.AF_UNIX) as sock:
    sock.connect(sys.argv[1])
    try:
        sock.sendall(sys.stdin.buffer.read())
        assert sock.recv(4096) == b''
    except (BrokenPipeError, ConnectionResetError):
        pass
""", str(self.path)], input=request, text=True, timeout=3, capture_output=True)
        self.assertEqual(completed.returncode, 0, completed.stderr)
        self.assertEqual(tuple(self.client.console().sessions), (key,))

    def test_background_job_loses_the_lease_and_foreground_gets_a_fresh_key(self):
        key = self._select()
        self.foreground = False
        with self.assertRaises(OSError):
            self._post("/poll")
        self._until(lambda: not self.client.console().sessions)
        self.foreground = True
        self.selection += 1
        self.assertNotEqual(self._select(), key)

    def test_approval_uses_one_native_exchange_and_native_settlement_retires_ticket(self):
        key = self._select(approvals=True)
        self._event("turn_start", turn_id="tool-turn")
        self.assertEqual(self._post("/permission", id="question", tool="AskUserQuestion"), (200, {}))

        native = self.work.submit(self._post, "/permission", id="native-request", tool="Bash", detail="native")
        ticket = self._until(lambda: self.client.console().approvals(key))[0]
        self._event("permission_end", id="native-request", reason="native")
        self.assertEqual(native.result(timeout=1), (200, {}))
        self._until(lambda: not self.client.console().approvals(key))
        self.assertEqual(self.client.command("approve", key, {"approval_id": ticket["approval_id"]}).code,
                         "approval_already_decided")

        remote = self.work.submit(self._post, "/permission", id="remote-request", tool="Bash", detail="remote")
        ticket = self._until(lambda: self.client.console().approvals(key))[0]
        decision = self.work.submit(self.client.command, "reject", key, {"approval_id": ticket["approval_id"]})
        self.assertEqual(remote.result(timeout=1), (200, {"decision": "reject"}))
        self.assertFalse(decision.done())
        self.assertEqual(self._post("/permission-result", id="remote-request", status="accepted"), (200, {}))
        self.assertEqual(decision.result(timeout=2).code, "dispatched")
        self.assertEqual(self._post("/permission", id="remote-request", tool="Bash", detail="remote"), (200, {}))
        self._until(lambda: not self.client.console().approvals(key))

    def test_an_approval_stays_open_across_exchanges_while_the_dialog_waits(self):
        key = self._select(approvals=True)
        self._event("turn_start", turn_id="edit-turn")
        ask = {"id": "slow-request", "tool": "Edit", "detail": "/work/notes.md"}
        with patch.object(live_host, "_PERMISSION_EXCHANGE_SECONDS", 0.2):
            self.assertEqual(self._post("/permission", **ask), (200, {"wait": True}))
            ticket = self._until(lambda: self.client.console().approvals(key))[0]
            self.assertGreater(ticket["expires_at"] - time.time() * 1000, 25 * 60 * 1000)
            self.assertEqual(self._post("/permission", **ask), (200, {"wait": True}))
            self.assertEqual([item["approval_id"] for item in self.client.console().approvals(key)],
                             [ticket["approval_id"]])
            decision = self.work.submit(self.client.command, "approve", key, {"approval_id": ticket["approval_id"]})
            self._until(lambda: getattr(self.host._permissions.get("slow-request"), "decision", None))
            self.assertEqual(self._post("/permission", **ask), (200, {"decision": "approve"}))
        self.assertEqual(self._post("/permission-result", id="slow-request", status="accepted"), (200, {}))
        self.assertEqual(decision.result(timeout=2).code, "dispatched")
        self._until(lambda: not self.client.console().approvals(key))

    def test_questions_are_one_blocking_input_and_only_an_answer_completes_them(self):
        key = self._select(approvals=True, controls=["questions"])
        self._event("turn_start", turn_id="ask-turn")
        questions = [
            {"header": "Theme", "question": "Which theme?", "multiSelect": False,
             "options": [{"label": "Blue"}, {"label": "Green", "description": "Forest green"}]},
            {"header": "Formats", "question": "Which formats?", "multiSelect": True,
             "options": [{"label": "PNG"}, {"label": "SVG"}, {"label": "PDF"}]},
        ]
        ask = {"id": "tool-ask", "tool": "AskUserQuestion", "questions": questions}
        with patch.object(live_host, "_PERMISSION_EXCHANGE_SECONDS", 0.1):
            self.assertEqual(self._post("/permission", **ask), (200, {"wait": True}))
            self.assertEqual(self._post("/permission", **{**ask, "questions": questions[::-1]}), (200, {}))
        ticket = self._until(lambda: self.client.console().session(key)["approvals"])[0]
        self.assertEqual(ticket["kind"], "input")
        self.assertNotIn("Which theme?", repr(self.client.console().session(key)))
        opened = self._until(lambda: [e["payload"] for e in self.interactions if e["kind"] == "user_input_required"])
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0]["blocking"])
        single, multi = opened[0]["questions"]
        self.assertEqual((single["title"], single["header"], single["options"][1]["description"]),
                         ("Which theme?", "Theme", "Forest green"))
        self.assertNotIn("multi", single)
        self.assertTrue(multi["multi"] and multi["other"])
        target = {"approval_id": ticket["approval_id"]}
        self.assertEqual(self.client.command("approve", key, target).code, "approval_not_found")
        for invalid in ({"0": ["Green"]}, {"0": ["Green", "Blue"], "1": ["PNG"]}):
            self.assertEqual(self.client.command("answer", key, {**target, "answers": invalid}).code, "undelivered")
        remote = self.work.submit(self._post, "/permission", **ask)
        answers = {"0": ["Green"], "1": ["PNG", "PDF", "WebP"]}
        reply = self.work.submit(self.client.command, "answer", key, {**target, "answers": answers})
        self.assertEqual(remote.result(timeout=2), (200, {"answers": {
            "Which theme?": "Green", "Which formats?": "PNG, PDF, WebP",
        }}))
        self.assertFalse(reply.done())
        self.assertEqual(self._post("/permission-result", id=ask["id"], status="accepted"), (200, {}))
        self.assertEqual(reply.result(timeout=2).code, "dispatched")
        closed = self._until(lambda: [e["payload"] for e in self.interactions if e["kind"] == "input_resolved"])
        self.assertEqual(closed, [{"request_id": ticket["approval_id"], "by": "deskhelm", "answers": answers}])
        self.assertEqual(self._post("/permission", **ask), (200, {}))

    def test_native_question_settlement_fences_late_replies(self):
        key = self._select(approvals=True, controls=["questions"])
        self._event("turn_start", turn_id="ask-turn")
        question = {"question": "Which theme?", "options": [{"label": "Blue"}, {"label": "Green"}]}
        ask = {"id": "ask", "tool": "AskUserQuestion", "questions": [question]}
        remote = self.work.submit(self._post, "/permission", **ask)
        ticket = self._until(lambda: self.client.console().session(key)["approvals"])[0]
        self._event("permission_end", id="ask", reason="native")
        self.assertEqual(remote.result(timeout=1), (200, {}))
        self._until(lambda: not self.client.console().session(key)["approvals"])
        payload = {"approval_id": ticket["approval_id"], "answers": {"0": ["Blue"]}}
        self.assertEqual(self.client.command("answer", key, payload).code, "approval_already_decided")
        closed = self._until(lambda: [e["payload"] for e in self.interactions if e["kind"] == "input_resolved"])
        self.assertEqual(closed, [{"request_id": ticket["approval_id"], "by": "native"}])

    def test_an_approval_ends_when_the_mod_stops_asking_or_its_limit_passes(self):
        key = self._select(approvals=True)
        self._event("turn_start", turn_id="tool-turn")

        def resolutions():
            return [event["payload"]["by"] for event in self.interactions if event["kind"] == "approval_resolved"]

        with patch.object(live_host, "_PERMISSION_EXCHANGE_SECONDS", 0.1), \
                patch.object(live_host, "_PERMISSION_GRACE_SECONDS", 0.3):
            self.assertEqual(self._post("/permission", id="left", tool="Bash", detail="make"), (200, {"wait": True}))
            left = self._until(lambda: self.client.console().approvals(key))[0]
            # Nobody asks again: the mod's hook has left the dialog.
            self._until(lambda: not self.client.console().approvals(key))
        with patch.object(live_host, "_APPROVAL_SECONDS", 0.3):
            self.assertEqual(self._post("/permission", id="old", tool="Bash", detail="make"), (200, {}))
        self._until(lambda: len(resolutions()) == 2)
        self.assertEqual(resolutions(), ["cancelled", "expired"])
        self.assertEqual(self.client.command("approve", key, {"approval_id": left["approval_id"]}).code,
                         "approval_already_decided")

    def test_competing_writer_fences_remote_decisions_and_leaves_native_terminal_usable(self):
        self.host._executable = "claude"
        key = self._select(approvals=True)
        self._event("turn_start", turn_id="tool-turn")
        permission = self.work.submit(self._post, "/permission", id="permission", tool="Bash", detail="test")
        ticket = self._until(lambda: self.client.console().approvals(key))[0]
        with patch.object(discovery, "_competing_writer", return_value=True) as writer:
            self.assertEqual(self.client.command("approve", key, {"approval_id": ticket["approval_id"]}).code,
                             "undelivered")
            self.assertEqual(permission.result(timeout=1), (200, {}))
            self._event("turn_complete", turn_id="tool-turn", reason="answer", answer="Native reply")
            self._wait_for_completed_turn(key)
            # The fenced host refuses the prompt, which waits in the Bridge's bounded queue.
            self.assertEqual(self.client.command("submit_prompt", key, {"text": "Blocked"}).code, "queued")
            self.assertEqual(self._post("/poll"), (200, {}))
            self._until(lambda: "Native reply" in self._messages())
            self.assertEqual(sum("Another Claude process" in text for text in self._messages()), 1)
            self.assertEqual(writer.call_count, 1)

    def test_a_mod_without_controls_leaves_model_and_interrupt_to_the_terminal(self):
        key = self._select()
        capabilities = self.client.console().session(key)["capabilities"]
        self.assertEqual((capabilities["configure"], capabilities["catalog"], capabilities["interrupt"]),
                         ([], [], False))
        self._event("catalog", model="opus", options=CLAUDE_MODELS, resolved="claude-opus-5-5", effort="")
        self.assertEqual(self.client.catalog(key)[0], "unavailable")
        self.assertEqual(self.client.command("configure_session", key, {"model": "sonnet"}).code, "unsupported")
        self.assertEqual(self.client.command("interrupt", key).code, "unsupported")

    def test_catalog_offers_the_native_model_choices_with_the_model_in_use(self):
        key = self._select(controls=["model", "effort", "interrupt", "unknown"])
        capabilities = self.client.console().session(key)["capabilities"]
        self.assertEqual((capabilities["configure"], capabilities["catalog"], capabilities["interrupt"]),
                         (["effort", "model"], ["models"], True))
        for fields in ({"options": "opus"}, {"options": ["opus"] * 41}):
            self.assertEqual(self._post("/event", type="catalog", model="opus", **fields), (400, {}))
        catalog = self._publish_catalog(key, 1, model="Default (recommended)",
                                        options=[*CLAUDE_MODELS, "two words", 7, "opus"])
        self.assertEqual((catalog["model"], catalog["reasoning_effort"], catalog["settings_scope"]),
                         ("default", "", "vendor_default"))
        self.assertEqual([(model["id"], model["name"]) for model in catalog["models"]], [
            ("default", "默认（推荐） · Opus 5.5"), ("sonnet", "Sonnet"), ("opus", "Opus"), ("haiku", "Haiku"),
            ("sonnet[1m]", "Sonnet (1M)"), ("opusplan", "Opusplan"),
        ])
        self.assertEqual([level["id"] for level in catalog["models"][2]["efforts"]],
                         ["low", "medium", "high", "xhigh", "max"])
        # An unchanged catalog is not published again.
        self._event("catalog", model="Default (recommended)", options=CLAUDE_MODELS,
                    resolved="claude-opus-5-5", effort="")
        # A full model id from settings or --model is offered beside the aliases.
        catalog = self._publish_catalog(key, 2, model="claude-sonnet-5-5", resolved="claude-sonnet-5-5",
                                        effort="high")
        self.assertEqual((catalog["model"], catalog["reasoning_effort"]), ("claude-sonnet-5-5", "high"))
        self.assertEqual(catalog["models"][0]["name"], "Sonnet 5.5")
        self.assertEqual(len(catalog["models"]), len(CLAUDE_MODELS) + 1)

    def test_settings_change_waits_for_an_idle_session_and_goes_before_a_prompt(self):
        key = self._select(controls=["model", "effort"])
        self._publish_catalog(key, 1, model="opus")
        self.assertEqual(self.client.command("interrupt", key).code, "unsupported")
        for payload, code in (({"model": "gpt-9"}, "undelivered"), ({"effort": "extreme"}, "unsupported")):
            self.assertEqual(self.client.command("configure_session", key, payload).code, code)
        change = self.work.submit(self.client.command, "configure_session", key,
                                  {"model": "sonnet", "effort": "low"}, command_id="change-1")
        self._until(lambda: self.host._control is not None)
        prompt = self.work.submit(self.client.command, "submit_prompt", key, {"text": "After"}, command_id="prompt-1")
        self._until(lambda: self.host._submit is not None)
        self.assertEqual(self._post("/poll", busy=True), (200, {}))
        self.assertEqual(self._post("/poll"), (200, {"command": {
            "id": "change-1", "kind": "configure", "model": "sonnet", "effort": "low",
        }}))
        self.assertEqual(self._post("/poll"), (200, {}))
        catalog = self._publish_catalog(key, 2, model="sonnet", resolved="claude-sonnet-5-5", effort="low")
        self.assertEqual((catalog["model"], catalog["reasoning_effort"]), ("sonnet", "low"))
        self.assertEqual(catalog["models"][1]["name"], "Sonnet 5.5")
        self.assertEqual(self._post("/result", id="change-1", status="accepted"), (200, {}))
        self.assertEqual(change.result(timeout=2).code, "dispatched")
        self.assertEqual(self._post("/poll")[1]["command"], {"id": "prompt-1", "kind": "prompt", "text": "After"})
        self.assertEqual(self._post("/result", id="prompt-1", status="accepted"), (200, {}))
        self.assertEqual(prompt.result(timeout=2).code, "dispatched")
        reset = self.work.submit(self.client.command, "configure_session", key,
                                 {"model": None, "effort": None}, command_id="reset-1")
        offered = self._until(lambda: self._post("/poll")[1].get("command"))
        self.assertEqual(offered, {"id": "reset-1", "kind": "configure", "model": None, "effort": None})
        self.assertEqual(self._post("/result", id="reset-1", status="undelivered"), (200, {}))
        self.assertEqual(reset.result(timeout=2).code, "undelivered")
        self._event("turn_start", turn_id="busy-turn")
        self.assertEqual(self.client.command("configure_session", key, {"effort": "high"}).code, "undelivered")

    def test_interrupt_reaches_only_the_turn_that_is_running(self):
        key = self._select(controls=["interrupt"])
        self.assertEqual(self.client.console().session(key)["capabilities"]["configure"], [])
        self.assertEqual(self.client.command("interrupt", key).code, "undelivered")
        self._event("turn_start", turn_id="long-turn")
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        stop = self.work.submit(self.client.command, "interrupt", key, command_id="stop-1")
        offered = self._until(lambda: self._post("/poll", busy=True)[1].get("command"))
        self.assertEqual(offered, {"id": "stop-1", "kind": "interrupt", "turn_id": "long-turn"})
        self.assertEqual(self._post("/poll", busy=True), (200, {}))
        self.assertEqual(self._post("/result", id="stop-1", status="accepted"), (200, {}))
        self.assertEqual(stop.result(timeout=2).code, "dispatched")
        self._event("turn_complete", turn_id="long-turn", reason="aborted", answer="")
        self._until(lambda: (self.client.console().session(key)["last_outcome"] or {}).get("status") == "interrupted")
        self.assertEqual(self.client.command("interrupt", key).code, "undelivered")

    def test_a_message_sent_now_joins_the_running_turn_after_its_next_tool_batch(self):
        key = self._select(controls=["interrupt", "steer"])
        self.assertTrue(self.client.console().session(key)["capabilities"]["steer"])
        self._event("turn_start", turn_id="long-turn")
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        self.assertEqual(self.client.command("submit_prompt", key, {"text": "Later"}, command_id="later-1").code, "queued")
        steer = self.work.submit(self.client.command, "steer_prompt", key, {"prompt_id": "later-1"}, command_id="steer-1")
        offered = self._until(lambda: self._post("/poll", busy=True)[1].get("command"))
        self.assertEqual(offered, {"id": "later-1", "kind": "steer", "text": "Later", "turn_id": "long-turn"})
        self.assertEqual(self._post("/result", id="later-1", status="accepted"), (200, {}))
        self.assertEqual(steer.result(timeout=2).code, "dispatched")
        # The mod holds one message at a time, so the next one waits for the turn to end.
        more = self.client.command("submit_prompt", key, {"text": "More", "steer": True}, command_id="more-1")
        self.assertEqual(more.code, "queued")
        self._event("steered", id="later-1")
        self._until(lambda: self._messages() == ["Later"])
        self._event("turn_complete", turn_id="long-turn", reason="answer", answer="Done")
        offered = self._until(lambda: self._post("/poll")[1].get("command"))
        self.assertEqual(offered, {"id": "more-1", "kind": "prompt", "text": "More"})
        self._until(lambda: self._messages() == ["Later", "Done"])

    def test_a_message_held_past_its_turn_goes_in_as_the_next_prompt(self):
        key = self._select(controls=["steer"])
        self._event("turn_start", turn_id="short-turn")
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        sent = self.work.submit(self.client.command, "submit_prompt", key, {"text": "Next", "steer": True},
                                command_id="next-1")
        offered = self._until(lambda: self._post("/poll", busy=True)[1].get("command"))
        self.assertEqual(offered, {"id": "next-1", "kind": "steer", "text": "Next", "turn_id": "short-turn"})
        self.assertEqual(self._post("/result", id="next-1", status="accepted"), (200, {}))
        self.assertEqual(sent.result(timeout=2).code, "dispatched")
        self._event("turn_complete", turn_id="short-turn", reason="answer", answer="First")
        self._wait_for_completed_turn(key)
        # Claude is idle but the mod is about to send the held message, so a prompt waits.
        self.assertEqual(self.client.command("submit_prompt", key, {"text": "Queued"}, command_id="queued-1").code,
                         "queued")
        self.assertEqual(self._post("/poll"), (200, {}))
        self._event("user", text="Next", command_id="next-1")
        self._event("turn_start", turn_id="held-turn", command_id="next-1")
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        self._event("turn_complete", turn_id="held-turn", reason="answer", answer="Second")
        offered = self._until(lambda: self._post("/poll")[1].get("command"))
        self.assertEqual(offered, {"id": "queued-1", "kind": "prompt", "text": "Queued"})
        self._until(lambda: self._messages() == ["First", "Next", "Second"])

    def test_a_held_message_claude_did_not_take_is_named_in_the_transcript(self):
        key = self._select(controls=["steer"])
        self._event("turn_start", turn_id="turn")
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        sent = self.work.submit(self.client.command, "submit_prompt", key, {"text": "Lost", "steer": True},
                                command_id="lost-1")
        self._until(lambda: self._post("/poll", busy=True)[1].get("command"))
        self.assertEqual(self._post("/result", id="lost-1", status="accepted"), (200, {}))
        self.assertEqual(sent.result(timeout=2).code, "dispatched")
        self._event("turn_complete", turn_id="turn", reason="answer", answer="")
        self._event("steer_dropped", id="lost-1")
        self._until(lambda: any("Lost" in text for text in self._messages()))
        self.assertIsNone(self.host._steer)
        self.assertEqual([event["payload"]["role"] for event in self.interactions if event["kind"] == "message"],
                         ["system"])

    def test_an_effort_pinned_by_the_environment_leaves_only_the_model_to_switch(self):
        # The mod offers no effort when CLAUDE_CODE_EFFORT_LEVEL overrides /effort.
        key = self._select(controls=["model", "interrupt"])
        capabilities = self.client.console().session(key)["capabilities"]
        self.assertEqual((capabilities["configure"], capabilities["catalog"]), (["model"], ["models"]))
        catalog = self._publish_catalog(key, 1, model="opus", effort="high")
        self.assertEqual(catalog["reasoning_effort"], "high")
        self.assertEqual({len(model["efforts"]) for model in catalog["models"]}, {0})
        for payload in ({"effort": "low"}, {"model": "sonnet", "effort": None}):
            self.assertEqual(self.client.command("configure_session", key, payload).code, "unsupported")
        change = self.work.submit(self.client.command, "configure_session", key, {"model": "sonnet"},
                                  command_id="model-only")
        offered = self._until(lambda: self._post("/poll")[1].get("command"))
        self.assertEqual(offered, {"id": "model-only", "kind": "configure", "model": "sonnet"})
        self.assertEqual(self._post("/result", id="model-only", status="accepted"), (200, {}))
        self.assertEqual(change.result(timeout=2).code, "dispatched")

    def test_heartbeat_gap_reopens_same_turn_only_after_proof(self):
        key = self._select()
        self._event("user", text="Before gap")
        self._event("turn_start", turn_id="ongoing")
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        self.host._last_seen -= 45
        self._until(lambda: self.client.console().session(key)["lifecycle"] == "disconnected")
        self.assertEqual(self._post("/poll"), (200, {"verify": True}))
        self.assertEqual(self._post("/poll", selection=2, cwd=str(self.project), terminal=True), (409, {}))
        self.assertIsNone(self.host.link.connected_session())
        self.assertEqual(self._post("/poll", cwd=str(self.project), terminal=True), (200, {}))
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        self._event("turn_complete", turn_id="ongoing", reason="answer", answer="After gap")
        self._until(lambda: "After gap" in self._messages())
        self.assertEqual(self._messages(), ["Before gap", "After gap"])

    def test_answer_arriving_before_the_verification_poll_is_kept_once(self):
        key = self._select()
        self._event("turn_start", turn_id="ending")
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        self.host._last_seen -= 45
        self._event("turn_complete", turn_id="ending", reason="answer", answer="Done during wake")
        self.assertEqual(self._post("/poll"), (200, {"verify": True}))
        self.assertEqual(self._post("/poll", cwd=str(self.project), terminal=True), (200, {}))
        self._until(lambda: "Done during wake" in self._messages())
        self.assertEqual(self._messages(), ["Done during wake"])
        self.assertEqual(self.client.console().session(key)["activity"], "idle")

    def test_reselection_can_report_a_turn_already_running(self):
        self._event("select", cwd=str(self.project), turn_id="existing")
        key = self._until(lambda: next(iter(self.client.console().sessions), None))
        self._until(lambda: self.client.console().session(key)["activity"] == "working")
        self._event("turn_complete", turn_id="existing", reason="answer", answer="Finished")
        self._wait_for_completed_turn(key)
        self.assertEqual(self._messages(), ["Finished"])

    def test_gap_fences_submit_and_rejects_changed_directory(self):
        key = self._select()
        pending = self.host.perform_bound(key, EffectKind.SUBMIT, {"command_id": "old", "text": "once"})
        self.host._last_seen -= 45
        self.assertEqual(self._post("/poll"), (200, {"verify": True}))
        self.assertEqual(pending.result(timeout=1), EffectOutcome.UNDELIVERED)
        self.assertEqual(self._post("/poll", cwd="/other", terminal=True), (409, {}))
        self.assertEqual(self._post("/poll", cwd=str(self.project), terminal=True), (409, {}))
        self.assertIsNone(self.host.link.connected_session())

    def test_bridge_restart_drops_unoffered_submit(self):
        key = self._select()
        pending = self.host.perform_bound(key, EffectKind.SUBMIT, {"command_id": "lost", "text": "once"})
        self.bridge.close()
        self.assertEqual(pending.result(timeout=1), EffectOutcome.UNDELIVERED)
        replacement = BridgeServer(self.bridge.socket_path)
        replacement.start()
        self.addCleanup(replacement.close)
        self._until(lambda: self.host.link.connected_session() == key)
        self.assertEqual(self._post("/poll"), (200, {}))

    def test_restart_restores_completed_display_only_once_without_a_new_submit(self):
        key = self._select()
        self._event("user", text="original")
        self._event("turn_start", turn_id="first")
        self._event("turn_complete", turn_id="first", reason="answer", answer="done")
        self._wait_for_completed_turn(key)
        self._until(lambda: self._messages() == ["original", "done"])
        original = self.client.console().instance_id
        self.interactions.clear()
        self.bridge.close()
        replacement = BridgeServer(self.bridge.socket_path)
        replacement.start()
        self.addCleanup(replacement.close)
        self._until(lambda: self.client.console().instance_id != original and len(self._messages()) >= 2)
        self.assertEqual(self._messages(), ["original", "done"])
        self.assertFalse(self.client.console().session(key)["last_outcome"])
        self.assertNotIn("command", self._post("/poll", busy=False)[1])
        self.host.link._drop()
        self._until(lambda: self.host.link.connected_session() == key)
        self._event("user", text="second")
        self._until(lambda: "second" in self._messages())
        self.assertEqual(self._messages(), ["original", "done", "second"])

    def test_bridge_restart_reopens_the_same_key_with_native_turn_and_pending_approval(self):
        key = self._select(approvals=True, controls=["model", "effort", "interrupt"])
        self._publish_catalog(key, 1, model="opus")
        self._event("turn_start", turn_id="tool-turn")
        native = self.work.submit(self._post, "/permission", id="native-request", tool="Bash", detail="native")
        self._until(lambda: self.client.console().approvals(key))
        original = self.client.console().instance_id
        self.bridge.close()
        replacement = BridgeServer(self.bridge.socket_path)
        replacement.start()
        self.addCleanup(replacement.close)
        self._until(lambda: self.client.console().instance_id != original and self.client.console().approvals(key))
        self.assertEqual(tuple(self.client.console().sessions), (key,))
        status, catalog = self.client.catalog(key)
        self.assertEqual((status, catalog.get("model")), ("ok", "opus"))
        self._event("permission_end", id="native-request", reason="native")
        self.assertEqual(native.result(timeout=1), (200, {}))
        self._event("turn_complete", turn_id="tool-turn", reason="answer", answer="Continued")
        self._until(lambda: "Continued" in self._messages())


class BackgroundRegistryTests(unittest.TestCase):
    def test_registry_accepts_only_verified_registration_and_reuses_one_child(self):
        directory = Path(self.enterContext(TemporaryDirectory(prefix="dcr-")))
        args = SimpleNamespace(native_pid=-1, native_start_time=1, claude_executable="/fixture/claude")
        registry = background.Registry(directory, args)
        self.addCleanup(registry.close)
        session = uuid4()
        fields = {"session_id": str(session)}

        def post(route, body):
            connection = _UnixHTTP(registry.path)
            try:
                connection.request("POST", route, json.dumps(body), {
                    "Content-Type": "application/json", "X-DeskHelm-Launch": "register",
                })
                response = connection.getresponse()
                return response.status, json.loads(response.read())
            finally:
                connection.close()

        child = background.Child(SimpleNamespace(poll=lambda: None), directory / "child.sock", "fixture", session)
        with patch.object(background, "process_start_time", return_value=123), \
                patch.object(background, "verified_background", return_value=None) as proof, \
                patch.object(registry, "spawn", return_value=child) as spawn:
            self.assertEqual(post("/event", fields), (400, {}))
            self.assertEqual(post("/register", {**fields, "pid": 1}), (400, {}))
            self.assertEqual(post("/register", fields), (403, {}))
            spawn.assert_not_called()
            proof.return_value = {"mode": "background"}
            first = post("/register", fields)
            self.assertEqual(first, (200, {"socketPath": str(child.path), "token": "fixture"}))
            self.assertEqual(post("/register", fields), first)
            self.assertEqual(post("/register", {"session_id": str(uuid4())}), (409, {}))
            spawn.assert_called_once_with(os.getpid(), 123, session)
            self.assertTrue(registry.active(finish=True))
            child.process.poll = lambda: 0
            self.assertFalse(registry.active(finish=True))
            self.assertEqual(post("/register", fields), (403, {}))


class ClaudeLiveCleanupTests(unittest.TestCase):
    def test_sidecar_cleans_only_the_private_mod_and_listener(self):
        for stop_sidecar in (False, True):
            with self.subTest(stop_sidecar=stop_sidecar):
                self._check_cleanup(stop_sidecar)

    def _check_cleanup(self, stop_sidecar):
        with TemporaryDirectory(prefix="dcl-") as directory:
            runtime = Path(directory) / "deskhelm"
            runtime.mkdir(mode=0o700)
            private = runtime / "cl-fixture"
            private.mkdir(mode=0o700)
            original = runtime / "original-assets"
            original.mkdir(mode=0o700)
            original_file = original / "mod.js"
            original_file.write_text("original")
            shutil.copytree(original, private / "mod")
            (private / "mod" / "generated.d.ts").write_text("vendor managed")
            unrelated = runtime / "unrelated"
            unrelated.write_text("unrelated")
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
                path = private / "m.sock"
                listener.bind(str(path))
                path.chmod(0o600)
                listener.listen(12)
                with subprocess.Popen([sys.executable, "-c", "import sys; sys.stdin.read()"],
                                      stdin=subprocess.PIPE) as native:
                    start_time = process_start_time(native.pid)
                    self.assertIsNotNone(start_time)
                    args = [sys.executable, "-m", "deskhelm_claude_adapter.live_host", "--listener-fd",
                            str(listener.fileno()), "--bridge", str(runtime / "bridge.sock"),
                            "--native-pid", str(native.pid), "--native-start-time", str(start_time),
                            "--version", "fixture"]
                    env = {**os.environ, "XDG_RUNTIME_DIR": directory, "DESKHELM_CLAUDE_LIVE_TOKEN": uuid4().hex}
                    with subprocess.Popen(args, pass_fds=(listener.fileno(),), env=env,
                                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as sidecar:
                        if stop_sidecar:
                            # Wait for the sidecar to reject a different peer.
                            # Its signal handler is installed by then.
                            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
                                probe.settimeout(2)
                                probe.connect(str(path))
                                self.assertEqual(probe.recv(4096), b"")
                            sidecar.terminate()
                        else:
                            native.communicate(timeout=2)
                        _, stderr = sidecar.communicate(timeout=3)
                        self.assertEqual(sidecar.returncode, 0, stderr.decode())
                    if stop_sidecar:
                        native.communicate(timeout=2)
            self.assertFalse(private.exists())
            self.assertEqual(original_file.read_text(), "original")
            self.assertEqual(unrelated.read_text(), "unrelated")
            self.assertFalse((runtime / "bridge.sock").exists())


if __name__ == "__main__":
    unittest.main()
