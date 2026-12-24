from __future__ import annotations

from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from deskhelm_claude_adapter import command, discovery
from deskhelm_claude_adapter.driver import ClaudeSession
from deskhelm_host import __main__ as host
from deskhelm_protocol import EffectKind, EffectOutcome, FactKind

from tests.helpers.replay import _FakeVendor


NATIVE_ID = UUID("840e9d7c-2bf1-41ba-bf00-baf295456ae8")
OTHER_ID = UUID("9cb78eb3-fdf5-44e4-bf8d-5860599be2e5")
NATIVE_FLAGS = frozenset({b"--resume", b"--session-id", b"--settings", b"--include-hook-events"})


class ClaudeStartupProofTests(unittest.TestCase):
    def start(self, *, resume: bool = True, native_id: UUID | None = NATIVE_ID) -> None:
        self.vendor = _FakeVendor()
        self.facts = []
        self.announced = []
        self.driver = ClaudeSession(Path.cwd(), vendor=self.vendor, native_id=native_id,
                                    resume=resume, on_native_confirmed=self.announced.append)
        self.driver.start(lambda *fact, **data: self.facts.append((fact, data)))
        self.addCleanup(self.driver.close)
        request = self.vendor.written.get(timeout=1)
        self.assertEqual(request["request"], {"subtype": "initialize"})
        self.initialized = {"type": "control_response", "response": {
            "subtype": "success", "request_id": request["request_id"], "response": {"account": "private-account"},
        }}

    def proof(self, *, native_id: UUID = NATIVE_ID, source: str = "resume") -> dict:
        return {"type": "system", "subtype": "hook_response", "hook_event": "SessionStart",
                "hook_name": f"SessionStart:{source}", "session_id": str(native_id),
                "outcome": "success", "stdout": "private-hook-output"}

    def test_exact_resume_proof_required_upstream_of_commands_and_facts(self) -> None:
        self.start()
        self.vendor.batches.put([self.initialized, {"type": "user", "message": {"content": "saved history"}}])
        self.assertFalse(self.driver.wait_ready(0.05))
        self.assertEqual(self.driver.perform(EffectKind.SUBMIT, {"command_id": "x", "text": "hello"}),
                         EffectOutcome.UNDELIVERED)
        self.assertTrue(self.vendor.written.empty())
        self.assertEqual(self.facts, [])

        self.vendor.batches.put([self.proof(), self.proof(),
                                 {**self.proof(native_id=OTHER_ID), "parent_tool_use_id": "subagent"}])
        self.assertTrue(self.driver.wait_ready(1))
        self.assertEqual(self.announced, [NATIVE_ID])
        self.assertEqual(self.facts, [((FactKind.READY,), {})])
        self.assertTrue(self.vendor.written.empty())
        self.assertFalse(self.driver.capabilities.resume)

    def test_wrong_uuid_or_fresh_start_cannot_become_a_resume(self) -> None:
        for wrong_proof in (self.proof(native_id=OTHER_ID), self.proof(source="startup")):
            with self.subTest(proof=wrong_proof):
                self.start()
                self.vendor.batches.put([wrong_proof, self.initialized, self.proof()])
                self.assertFalse(self.driver.wait_ready(1))
                self.assertEqual(self.announced, [])
                self.assertFalse(any(fact[0][0] is FactKind.READY for fact in self.facts))

    def test_conflicting_top_level_session_id_revokes_writable_stream(self) -> None:
        self.start()
        self.vendor.batches.put([self.proof(), self.initialized])
        self.assertTrue(self.driver.wait_ready(1))
        self.vendor.batches.put([{"type": "system", "subtype": "init", "session_id": str(OTHER_ID)}])
        self.driver.wait()
        self.assertFalse(self.driver.state().ready)
        self.assertEqual(self.driver.perform(EffectKind.SUBMIT, {"command_id": "x", "text": "hello"}),
                         EffectOutcome.UNDELIVERED)
        self.assertTrue(self.vendor.written.empty())

    def test_competing_writer_fences_legacy_prompts_and_approval_decisions(self) -> None:
        self.start()
        self.vendor.pid = 123
        self.vendor.batches.put([self.proof(), self.initialized])
        self.assertTrue(self.driver.wait_ready(1))
        with patch.object(discovery, "_competing_writer", side_effect=[False, True]) as writer:
            self.assertEqual(self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "first"}),
                             EffectOutcome.ACCEPTED)
            self.assertEqual(self.vendor.written.get(timeout=1)["type"], "user")
            with self.driver._lock:
                self.driver._feed({"type": "control_request", "request_id": "permission", "request": {
                    "subtype": "can_use_tool", "tool_name": "Bash", "input": {"command": "pwd"},
                }})
            self.assertEqual(self.driver.perform(EffectKind.RESPOND, {
                "provider_ref": "permission", "decision": "approve",
            }), EffectOutcome.UNDELIVERED)
            self.assertEqual(self.driver.perform(EffectKind.SUBMIT, {"command_id": "c2", "text": "second"}),
                             EffectOutcome.UNDELIVERED)
            self.assertEqual(writer.call_count, 2)
            self.assertTrue(self.vendor.written.empty())
            self.assertTrue(self.vendor.alive())
            notices = [fact for fact, _ in self.facts if fact[0] is FactKind.MESSAGE and fact[1]["role"] == "system"]
            self.assertEqual(len(notices), 1)
            self.assertIn("Another Claude process", notices[0][2]["text"])

    def test_fresh_initialize_fallback_advertises_uuid_when_vendor_reports_it(self) -> None:
        self.start(resume=False, native_id=None)
        self.vendor.batches.put([self.initialized])
        self.assertTrue(self.driver.wait_ready(1))
        self.assertEqual(self.announced, [])
        self.vendor.batches.put([{"type": "system", "subtype": "init", "session_id": str(NATIVE_ID)}])
        self.vendor.terminate()
        self.driver.wait()
        self.assertEqual(self.announced, [NATIVE_ID])
        self.assertEqual([fact[0][0] for fact in self.facts].count(FactKind.READY), 1)

    def test_fresh_vendor_can_initialize_on_its_first_explicit_prompt(self) -> None:
        self.start(resume=False)
        denied = {"type": "control_response", "response": {
            **self.initialized["response"], "subtype": "error",
        }}
        self.vendor.batches.put([denied])
        self.assertFalse(self.driver.state().ready)
        self.assertEqual(self.announced, [])
        self.assertEqual(self.driver.perform(EffectKind.SUBMIT, {"command_id": "c1", "text": "Hello"}),
                         EffectOutcome.ACCEPTED)
        self.assertEqual(self.vendor.written.get(timeout=1)["type"], "user")
        native_init = {"type": "system", "subtype": "init", "session_id": str(NATIVE_ID)}
        snapshot = self.driver.state(on_capture=lambda: self.vendor.batches.put([native_init]))
        self.assertFalse(snapshot.ready)
        self.assertTrue(self.driver.wait_ready(1))
        self.assertEqual(self.announced, [NATIVE_ID])
        self.assertTrue(self.vendor.written.empty())


class ClaudeNativeCommandTests(unittest.TestCase):
    def test_arming_access_keeps_default_approvals_until_explicitly_selected(self):
        for full, mode in ((False, "default"), (True, "bypassPermissions")):
            argv = command.claude_argv(NATIVE_ID, allow_access=True, full_access=full)
            self.assertIn("--allow-dangerously-skip-permissions", argv)
            self.assertEqual(argv[argv.index("--permission-mode") + 1], mode)
        with self.assertRaises(ValueError):
            command.claude_argv(NATIVE_ID, allow_access=True, full_access=True, resume=True)

    def test_fresh_and_resume_use_only_the_corresponding_native_option(self) -> None:
        fresh = command.claude_argv(NATIVE_ID)
        resumed = command.claude_argv(NATIVE_ID, resume=True)
        self.assertEqual(fresh[fresh.index("--session-id") + 1], str(NATIVE_ID))
        self.assertEqual(resumed[resumed.index("--resume") + 1], str(NATIVE_ID))
        self.assertNotIn("--resume", fresh)
        self.assertNotIn("--include-hook-events", fresh)
        self.assertNotIn("--settings", fresh)
        self.assertNotIn("--session-id", resumed)
        self.assertNotIn("--fork-session", resumed)
        self.assertIn("--include-hook-events", resumed)

    def test_resume_requires_an_explicit_uuid_and_is_claude_only(self) -> None:
        for argv in (["claude", "resume"], ["claude", "resume", "not-a-uuid"],
                     ["grok", "resume", str(NATIVE_ID)]):
            with self.subTest(argv=argv), redirect_stderr(StringIO()), self.assertRaises(SystemExit) as error:
                host.agent_main(argv)
            self.assertEqual(error.exception.code, 2)
        with patch.object(host, "run", return_value=0) as run:
            self.assertEqual(host.agent_main(["claude", "--session-id", "label", "resume", str(NATIVE_ID)]), 0)
        self.assertEqual(run.call_args.args[1].native_session_id, NATIVE_ID)

    def test_running_native_writer_and_unknown_inventory_are_rejected(self) -> None:
        for active in (True, None):
            with (self.subTest(active=active), patch.object(command, "active_session", return_value=active),
                  self.assertRaises(command.NativeSessionUnavailable)):
                with command.native_session_lease(NATIVE_ID, resume=True, executable="claude"):
                    self.fail("opened an unverifiable native writer")

    def test_native_inventory_checks_background_writers_and_discards_dead_rows(self) -> None:
        row = {"kind": "background", "sessionId": str(NATIVE_ID), "pid": 123}
        with patch.object(discovery, "_inventory", return_value=("claude", [row])):
            with patch.object(discovery.os, "kill") as kill:
                self.assertTrue(discovery.active_session(NATIVE_ID, "claude"))
                kill.assert_called_once_with(123, 0)
            with patch.object(discovery.os, "kill", side_effect=ProcessLookupError):
                self.assertFalse(discovery.active_session(NATIVE_ID, "claude"))

    def test_malformed_native_writer_inventory_cannot_confirm_absence(self) -> None:
        for row in ({"id": str(NATIVE_ID)}, {"sessionId": "invalid"}):
            with self.subTest(row=row), patch.object(discovery, "_inventory", return_value=("claude", [row])):
                self.assertIsNone(discovery.active_session(NATIVE_ID, "claude"))

    def test_uuid_lease_excludes_second_managed_writer_and_releases(self) -> None:
        with patch.object(command, "active_session", return_value=False):
            self.assertFalse(command.native_session_reserved(NATIVE_ID))
            with command.native_session_lease(NATIVE_ID, resume=False, executable="claude"):
                self.assertTrue(command.native_session_reserved(NATIVE_ID))
                self.assertFalse(command.native_session_reserved(OTHER_ID))
                with self.assertRaisesRegex(command.NativeSessionUnavailable, "already open in DeskHelm"):
                    with command.native_session_lease(NATIVE_ID, resume=True, executable="claude"):
                        self.fail("opened an overlapping writer")
            self.assertFalse(command.native_session_reserved(NATIVE_ID))
            with command.native_session_lease(NATIVE_ID, resume=True, executable="claude"):
                pass


class ClaudeHostStartupTests(unittest.TestCase):
    def setUp(self) -> None:
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.cwd = Path(directory.name)
        self.output = StringIO()
        patches = (
            patch.object(host, "runtime_directory", return_value=self.cwd),
            patch.object(command, "active_session", return_value=False),
            patch.object(host.shutil, "which", return_value="/fake/claude"),
            patch.object(host, "bridge_protocol", return_value="v2"),
            patch.object(command, "native_flags", return_value=NATIVE_FLAGS),
            patch.object(command, "runtime_version", return_value="fake"),
            patch.object(host, "BridgeLink"),
            patch("deskhelm_claude_adapter.driver.ClaudeSession"),
            redirect_stderr(self.output),
        )
        for context in patches:
            self.enterContext(context)

    def resume(self) -> int:
        return host.agent_main(["claude", "resume", str(NATIVE_ID), "--agent-workdir", str(self.cwd),
                                "--session-id", "same-prefix", "--no-start-bridge"])

    def test_refused_or_unconfirmed_native_start_never_opens_a_bridge_lease(self) -> None:
        from deskhelm_claude_adapter.driver import ClaudeSession

        driver = ClaudeSession.return_value
        driver.wait_ready.return_value = False
        self.assertEqual(self.resume(), 1)
        host.BridgeLink.return_value.start.assert_not_called()
        driver.close.assert_called_once()
        driver.wait.assert_called_once()
        self.assertNotIn(str(NATIVE_ID), self.output.getvalue())

    def test_fresh_vendor_opens_without_waiting_for_native_initialization(self) -> None:
        from deskhelm_claude_adapter.driver import ClaudeSession

        driver = ClaudeSession.return_value
        driver.wait_ready.return_value = False
        driver.wait.return_value = 0
        self.assertEqual(host.agent_main(["claude", "--agent-workdir", str(self.cwd), "--no-start-bridge"]), 0)
        driver.wait_ready.assert_not_called()
        host.BridgeLink.return_value.start.assert_called_once()
        self.assertIs(host.BridgeLink.call_args.kwargs["capture_state"], driver.state)
        self.assertIsInstance(ClaudeSession.call_args.kwargs["native_id"], UUID)

    def test_full_access_requires_a_new_managed_process_with_native_support(self):
        from deskhelm_claude_adapter.driver import ClaudeSession

        args = ["claude", "--agent-workdir", str(self.cwd), "--no-start-bridge", "--claude-full-access"]
        self.assertEqual(host.main(args), 1)
        with self.assertRaises(SystemExit):
            host.main([*args, "resume", str(NATIVE_ID)])
        with self.assertRaises(SystemExit):
            host.main(["grok", "--claude-full-access"])
        ClaudeSession.assert_not_called()
        ClaudeSession.return_value.wait.return_value = 0
        with patch.object(command, "native_flags", return_value=NATIVE_FLAGS | {b"--allow-dangerously-skip-permissions"}):
            for full in (False, True):
                self.assertEqual(host.main(args if full else args[:-1]), 0)
                self.assertTrue(ClaudeSession.call_args.kwargs["allow_access"])
                self.assertIs(ClaudeSession.call_args.kwargs["full_access"], full)

    def test_explicit_resume_on_unsupported_cli_never_starts_a_vendor(self) -> None:
        from deskhelm_claude_adapter.driver import ClaudeSession

        with patch.object(command, "native_flags", return_value=frozenset({b"--resume"})):
            self.assertEqual(self.resume(), 1)
        ClaudeSession.assert_not_called()
        host.BridgeLink.assert_not_called()

    def test_reopening_same_uuid_and_workdir_generates_new_bridge_and_client_ids(self) -> None:
        from deskhelm_claude_adapter.driver import ClaudeSession

        driver = ClaudeSession.return_value
        driver.wait_ready.return_value = True
        driver.wait.return_value = 0
        self.assertEqual(self.resume(), 0)
        self.assertEqual(self.resume(), 0)
        first, second = host.BridgeLink.call_args_list
        self.assertNotEqual(first.args[1], second.args[1])
        self.assertNotEqual(first.kwargs["client_id"], second.kwargs["client_id"])
        for call in (first, second):
            self.assertRegex(call.args[1].session_id, r"^same-prefix-[0-9a-f]{32}$")
        self.assertNotIn(str(NATIVE_ID), repr((first, second)))
