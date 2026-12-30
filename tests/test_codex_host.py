from __future__ import annotations

from concurrent.futures import Future
import io
import json
import os
from pathlib import Path
from queue import Empty, Queue
import sys
import tempfile
from threading import Event, Thread
import unittest
from unittest import mock
from uuid import UUID

from deskhelm_codex_adapter.tui_channel import NativeTuiCallbacks, NativeTuiChannel  # noqa: E402
from deskhelm_codex_adapter import ProxiedApprovalRequest
from deskhelm_codex_adapter.controls import ControlUndelivered
from deskhelm_codex_adapter.driver import CodexSession
from deskhelm_codex_adapter.host import accepts_remote_tui_options, codex_sockets, run_codex_host, tui_command
from deskhelm_codex_adapter.tui_permissions import CodexLaunchPermissions
from deskhelm_core.server import BridgeServer
from deskhelm_host import BridgeLink
from deskhelm_protocol import ApprovalSupport, EffectKind, EffectOutcome, FactKind, InputSupport, ResolvedBy, SessionKey
from tests.helpers.v2 import command, operator, session_view


class CodexHostTests(unittest.TestCase):
    def test_the_tui_asks_for_approval_unless_yolo_is_explicit(self) -> None:
        proxy = Path("/run/user/1000/deskhelm/codex-abc-tui.sock")

        normal = tui_command("codex", proxy, sandbox="read-only", yolo=False, version="codex-cli 0.166.0")
        yolo = tui_command("codex", proxy, sandbox="read-only", yolo=True, version="codex-cli 0.166.0")

        self.assertEqual(normal, ["codex", "--remote", f"unix://{proxy}", "--sandbox", "read-only", "--ask-for-approval", "on-request"])
        self.assertEqual(yolo, ["codex", "--remote", f"unix://{proxy}", "--yolo"])

    def test_current_remote_tui_leaves_launch_permissions_to_its_proxy(self) -> None:
        proxy = Path("/run/user/1000/deskhelm/codex-abc-tui.sock")

        for sandbox, yolo in (("read-only", False), ("workspace-write", False), ("read-only", True)):
            with self.subTest(sandbox=sandbox, yolo=yolo):
                command = tui_command("codex", proxy, sandbox=sandbox, yolo=yolo, version="codex-cli 0.172.0")
                self.assertEqual(command, ["codex", "--remote", f"unix://{proxy}"])

    def test_startup_resume_passes_only_the_native_thread_uuid(self) -> None:
        proxy = Path("/run/user/1000/deskhelm/codex-abc-tui.sock")
        thread_id = UUID("018f0000-0000-7000-8000-000000000001")
        for version in ("codex-cli 0.172.0", "codex-cli 0.173.0", "codex-cli 1.0.0-rc.1", "development build"):
            with self.subTest(version=version):
                command = tui_command("codex", proxy, sandbox="workspace-write", yolo=False,
                                      version=version, resume_thread_id=thread_id)
                self.assertEqual(command, ["codex", "--remote", f"unix://{proxy}", "resume", str(thread_id)])
        legacy = tui_command("codex", proxy, sandbox="read-only", yolo=False,
                             version="codex-cli 0.166.0", resume_thread_id=thread_id)
        self.assertEqual(legacy[3:], ["--sandbox", "read-only", "--ask-for-approval", "on-request",
                                      "resume", str(thread_id)])

    def test_sockets_are_per_directory_and_apart_from_the_bridge(self) -> None:
        with tempfile.TemporaryDirectory() as directory, mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": directory}):
            app, tui = codex_sockets("0123456789ab")
            other = codex_sockets("ba9876543210")

        self.assertEqual((app.parent, tui.parent), (Path(directory) / "deskhelm",) * 2)
        self.assertEqual((app.name, tui.name), ("codex-0123456789ab-app.sock", "codex-0123456789ab-tui.sock"))
        self.assertFalse({app, tui} & set(other))
        self.assertNotIn("bridge.sock", (app.name, tui.name))

    def test_a_terminal_is_required(self) -> None:
        stderr = io.StringIO()
        with mock.patch.object(sys, "stdin", io.StringIO()), mock.patch.object(sys, "stderr", stderr):
            code = run_codex_host(
                cwd=Path.cwd(),
                session=SessionKey("codex", "local-1", "demo"),
                digest="0123456789ab",
                socket_path=Path("/tmp/deskhelm-unused.sock"),
                client_id="test",
            )

        self.assertEqual(code, 2)
        self.assertIn("interactive terminal", stderr.getvalue())

    def test_shell_launch_execs_vendor_directly_when_native_channel_is_unavailable(self) -> None:
        thread_id = UUID("018f0000-0000-7000-8000-000000000001")
        host = "deskhelm_codex_adapter.host"
        for options_supported, resume, environment, yolo, native_args in (
            (False, None, {}, False, None),
            (True, thread_id, {}, False, None),
            (False, None, {}, True, None),
            (True, None, {"OPENAI_IDENTITY_TOKEN_SOURCE": ""}, True,
             ("--dangerously-bypass-approvals-and-sandbox",)),
            (False, None, {}, False, ("resume", "--last", "--model", "fixture")),
        ):
            with (
                self.subTest(options_supported=options_supported, resume=resume, environment=environment, yolo=yolo),
                mock.patch.dict(os.environ, environment, clear=True),
                mock.patch(f"{host}._interactive_terminal", return_value=True),
                mock.patch(f"{host}.detect_codex_version", return_value="codex-cli 0.173.0"),
                mock.patch(f"{host}.accepts_remote_tui_options", return_value=options_supported) as probe,
                mock.patch(f"{host}.os.execvp", side_effect=SystemExit(7)) as execute,
                mock.patch(f"{host}.subprocess.Popen") as launch,
            ):
                with self.assertRaises(SystemExit):
                    run_codex_host(
                        cwd=Path.cwd(), session=SessionKey("codex", "local-1", "demo"),
                        digest="0123456789ab", socket_path=Path("/tmp/deskhelm-unused.sock"),
                        client_id="test", codex="/usr/bin/codex", resume_thread_id=resume, native_launch=True,
                        yolo=yolo, native_args=native_args,
                    )
                arguments = ([] if resume is None else ["resume", str(resume)]) if native_args is None else list(native_args)
                if yolo and native_args is None:
                    arguments.append("--yolo")
                execute.assert_called_once_with("/usr/bin/codex", ["/usr/bin/codex", *arguments])
                launch.assert_not_called()
                self.assertEqual(probe.called, resume is None and not environment)

    def test_shell_integration_checks_the_interface_across_version_labels(self) -> None:
        for version in ("codex-cli 0.172.0", "codex-cli 0.174.0", "codex-cli 1.0.0-rc.1",
                        "development build", "unknown"):
            with self.subTest(version=version):
                self._assert_native_shell_launch(("resume", "--last"), resume=True, version=version)

    def test_remote_tui_option_probe_only_asks_the_cli_for_help(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            codex = Path(directory) / "codex"
            codex.write_text('#!/bin/sh\n[ "$*" = "--remote unix:///dev/null --cd . --help" ]\n')
            codex.chmod(0o700)
            self.assertTrue(accepts_remote_tui_options(str(codex), "--cd", "."))
            codex.write_text("#!/bin/sh\nexit 2\n")
            self.assertFalse(accepts_remote_tui_options(str(codex)))

    def test_unavailable_app_server_returns_original_arguments_before_the_tui_starts(self) -> None:
        host = "deskhelm_codex_adapter.host"
        args = ("resume", "--last", "--model", "sample")
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            codex = root / "codex"
            codex.write_text(
                '#!/bin/sh\ncase "$1" in\n--version) exit 1;;\n--remote) exit 0;;\n*) exit 2;;\nesac\n'
            )
            codex.chmod(0o700)
            sockets = root / "app.sock", root / "tui.sock"
            with (
                mock.patch.dict(os.environ, {"XDG_RUNTIME_DIR": directory}, clear=True),
                mock.patch(f"{host}._interactive_terminal", return_value=True),
                mock.patch(f"{host}.termios.tcgetattr", return_value=[]),
                mock.patch(f"{host}._restore_terminal") as restore,
                mock.patch(f"{host}.codex_sockets", return_value=sockets),
                mock.patch(f"{host}._exec_native_codex", return_value=17) as execute,
                mock.patch.object(sys, "stderr", io.StringIO()),
            ):
                code = run_codex_host(cwd=root, session=SessionKey("codex", "local", "sample"),
                                      digest="test", socket_path=root / "bridge.sock", client_id="test",
                                      codex=str(codex), native_args=args, native_resume=True, native_launch=True)
            self.assertEqual(code, 17)
            execute.assert_called_once_with(str(codex), args)
            restore.assert_called_once_with([])
            self.assertFalse(any(path.exists() for path in sockets))

    def test_exited_tui_is_not_launched_again(self) -> None:
        self._assert_native_shell_launch(("-m", "fixture"), exit_code=2)

    def test_shell_launch_uses_the_guarded_workspace_on_the_native_terminal(self) -> None:
        for args, yolo, resume in (
            ((), False, False), (("--yolo",), True, False),
            (("-m", "fixture"), False, False),
            (("-m", "fixture", "--yolo"), True, False),
            (("resume",), False, True), (("resume", "--last"), False, True),
            (("resume", "--all", "-m", "fixture"), False, True),
            (("--model", "fixture", "resume", "018f0000-0000-7000-8000-000000000001"), False, True),
        ):
            with self.subTest(args=args):
                self._assert_native_shell_launch(args, yolo=yolo, resume=resume)

    def test_cross_workspace_startup_resumes_the_selected_uuid_after_cleaning_up(self) -> None:
        thread_id = UUID("018f0000-0000-7000-8000-000000000001")
        self._assert_native_shell_launch(("resume", "--all", "-m", "fixture"), resume=True, fallback=thread_id)

    def _assert_native_shell_launch(
        self, args: tuple[str, ...], *, yolo: bool = False, resume: bool = False, fallback: UUID | None = None,
        version: str = "codex-cli 0.173.0", exit_code: int = 0,
    ) -> None:
        host = "deskhelm_codex_adapter.host"
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            cwd = root / "workspace"
            app_socket, proxy_socket = root / "app.sock", root / "tui.sock"
            app_server, terminal = mock.Mock(), mock.Mock()
            terminal.poll.return_value = None if fallback is not None else exit_code
            callbacks = object()

            def launch_processes():
                yield app_server
                driver.call_args.kwargs["native_tui_factory"](callbacks)
                if fallback is not None:
                    proxy.call_args.kwargs["fallback_startup_resume"](fallback)
                yield terminal

            def check_fallback(executable, arguments):
                self.assertEqual(executable, "/usr/bin/codex")
                self.assertEqual(arguments, ["resume", str(fallback), "--model", "fixture"])
                self.assertEqual(stop.call_args_list, [mock.call(terminal, group=False), mock.call(app_server, group=True)])
                restore.assert_called_once_with([])
                return 7

            with (
                mock.patch.dict(os.environ, {}, clear=True),
                mock.patch(f"{host}._interactive_terminal", return_value=True),
                mock.patch(f"{host}.detect_codex_version", return_value=version),
                mock.patch(f"{host}.accepts_remote_tui_options", return_value=True),
                mock.patch(f"{host}.runtime_directory", return_value=root),
                mock.patch(f"{host}.codex_sockets", return_value=(app_socket, proxy_socket)) as sockets,
                mock.patch(f"{host}._wait_for_socket"),
                mock.patch(f"{host}._stop") as stop,
                mock.patch(f"{host}.termios.tcgetattr", return_value=[]),
                mock.patch(f"{host}._restore_terminal") as restore,
                mock.patch(f"{host}.CodexSession") as driver,
                mock.patch(f"{host}.CodexTuiProxy") as proxy,
                mock.patch(f"{host}.BridgeLink"),
                mock.patch(f"{host}.subprocess.Popen", side_effect=launch_processes()) as launch,
                mock.patch(f"{host}._exec_native_codex", side_effect=check_fallback) as execute,
            ):
                status = run_codex_host(
                    cwd=cwd, session=SessionKey("codex", "local-1", "workspace"),
                    digest="directory-digest", socket_path=root / "bridge.sock",
                    client_id="test", codex="/usr/bin/codex", native_launch=True, yolo=yolo,
                    native_args=args, native_resume=resume, native_model="fixture" if "fixture" in args else None,
                )
                self.assertEqual(status, 7 if fallback is not None else exit_code)
                self.assertEqual(execute.call_count, int(fallback is not None))
                self.assertNotEqual(sockets.call_args.args[0], "directory-digest")
                expected_args = args if not yolo else (("--model", "fixture") if "fixture" in args else ())
                launch.assert_called_with(
                    ["/usr/bin/codex", "--remote", f"unix://{proxy_socket}", "--cd", str(cwd), *expected_args],
                    cwd=cwd,
                )
                permissions = CodexLaunchPermissions(cwd, "danger-full-access", native_defaults=True) if yolo else None
                proxy.assert_called_once_with(
                    proxy_socket, app_socket, launch_permissions=permissions,
                    native_callbacks=callbacks, native_workspace=cwd,
                    fallback_startup_resume=mock.ANY if resume else None,
                )
                self.assertIs(driver.call_args.kwargs["user_input"], InputSupport.ANSWERABLE)
                self.assertIs(driver.call_args.kwargs["approvals"], ApprovalSupport.ANSWERABLE)


class _ScriptedAppServer:
    def __init__(self):
        self.incoming = Queue()
        self.outgoing = Queue()
        self.paused = Event()
        self.release = Event()

    def connect(self):
        pass

    def close(self):
        self.release.set()

    def send_message(self, message):
        self.outgoing.put(message)

    def receive_message(self, timeout_seconds):
        try:
            message = self.incoming.get(timeout=timeout_seconds)
        except Empty:
            return None
        if isinstance(message, OSError):
            raise message
        if message is None:
            self.paused.set()
            self.release.wait(3)
        return message

    def request(self, method):
        while (message := self.outgoing.get(timeout=3)).get("method") != method:
            pass
        return message

    def answer(self, request, result):
        self.incoming.put({"id": request["id"], "result": result})


class _ScriptedProxy:
    def __init__(self):
        self.decisions = Queue()

    def start(self, approve, resolve, resume):
        self.approve, self.resolve, self.resume = approve, resolve, resume

    def close(self):
        pass

    def resolve_approval(self, token, decision, *, receipt=None):
        self.decisions.put((token, decision, receipt))

    def resolve_input(self, token, answers, *, receipt=None):
        self.decisions.put((token, answers, receipt))

    def approval(self, thread, token="approval"):
        self.approve(ProxiedApprovalRequest(
            token, token, "item/commandExecution/requestApproval",
            {"threadId": thread, "turnId": "manual-turn", "itemId": "tool", "command": "pwd"},
        ))


class CodexNativeChannelBindingTests(unittest.TestCase):
    def setUp(self):
        self.proxy = _ScriptedProxy()
        self.bindings = []
        self.facts = []
        self.sent = []
        self.cwd = Path("/work/demo")

        def create_proxy(callbacks):
            self.callbacks = callbacks
            return self.proxy

        self.driver = CodexSession(
            SessionKey("codex", "local", "demo"), socket_path=Path("/tmp/deskhelm-native-test.sock"),
            runtime_version="codex-cli 0.173.0", bind=self.bindings.append, refresh_catalog=False,
            suspend=lambda: self.bindings.append(None),
            native_tui_factory=create_proxy, native_cwd=self.cwd,
            transport_factory=lambda: self.fail("native TUI must not open an independent RPC transport"),
        )
        self.driver.start(lambda kind, meta=None, content=None: self.facts.append((kind, meta, content)))
        self.addCleanup(self.driver.close)
        self.sender = mock.Mock(send_message=self.sent.append)

    def _select(self, thread_id, cwd=None, status="idle", **settings):
        self.callbacks.select({"cwd": str(cwd or self.cwd), **settings, "thread": {
            "id": thread_id, "cwd": str(cwd or self.cwd), "ephemeral": False,
            "threadSource": "user", "canAcceptDirectInput": True, "status": {"type": status},
        }})
        return self.bindings[-1] if self.bindings else None

    def _submit(self, key, command_id, steer=False):
        payload = {"command_id": command_id, "text": "hello", **({"steer": True} if steer else {})}
        return self.driver.perform_bound(key, EffectKind.SUBMIT, payload)

    def test_access_needs_a_matching_vendor_update_and_an_idle_selection(self):
        # Codex 0.180.0 合成边界，不包含真实会话数据。
        settings = dict(cwd=str(self.cwd), runtimeWorkspaceRoots=[str(self.cwd)], approvalsReviewer="user",
                        approvalPolicy="on-request", activePermissionProfile={"id": ":read-only", "extends": None},
                        sandbox={"type": "readOnly", "networkAccess": False})
        change = lambda key: self.driver.perform_bound(key, EffectKind.CONFIGURE, {"command_id": "a", "access": "full"})
        self.assertIs(change(self._select("busy", status="active", **settings)), EffectOutcome.UNDELIVERED)
        custom = {**settings, "activePermissionProfile": {"id": "other", "extends": None}}
        self.assertIs(change(self._select("custom", **custom)), EffectOutcome.UNDELIVERED)
        key = self._select("a", **settings)
        receipt = change(key)
        self.callbacks.flush(self.sender)
        self.assertIs(receipt.result(1), EffectOutcome.ACCEPTED)
        request, = self.sent
        self.assertEqual(request["method"], "thread/settings/update")
        self.assertEqual(request["params"], {"threadId": "a", "permissions": ":danger-full-access",
                                             "approvalPolicy": "never", "approvalsReviewer": "user"})
        self.callbacks.receive({"id": request["id"], "result": {}})
        self.assertIs(change(key), EffectOutcome.UNDELIVERED)
        event = {"method": "thread/settings/updated", "params": {"threadId": "other", "threadSettings": {
            "approvalPolicy": "never", "approvalsReviewer": "user", "sandboxPolicy": {"type": "dangerFullAccess"},
            "activePermissionProfile": {"id": ":danger-full-access", "extends": None}}}}
        self.callbacks.receive(event)
        self.assertEqual(self.driver._access, "pending")
        event["params"]["threadId"] = "a"
        self.callbacks.receive(event)
        self.assertEqual(self.driver._access, "full")
        key2 = self._select("b", **settings)
        self.assertIs(change(key), EffectOutcome.UNDELIVERED)
        change(key2)
        self.callbacks.flush(self.sender)
        self.callbacks.receive({"id": self.sent[-1]["id"], "error": {"code": -32600}})
        self.assertEqual(self.driver._access, "read-only")
        self.assertTrue(any(kind == FactKind.MESSAGE and "拒绝" in data["text"] for kind, _, data in self.facts))
        change(key2)
        self.callbacks.flush(self.sender)
        self.driver._adapter._access_deadline = 0
        self.callbacks.flush(self.sender)
        self.assertEqual(self.driver._access, "unknown")
        # Which access applies is open, so a prompt waits. Choosing again settles it.
        self.assertIs(self._submit(key2, "p"), EffectOutcome.UNDELIVERED)
        self.assertEqual(len(self.sent), 3)
        change(key2)
        self.callbacks.flush(self.sender)
        event["params"]["threadId"] = "b"
        self.callbacks.receive(event)
        self.assertEqual(self.driver._access, "full")

    def test_the_apps_own_permission_format_keeps_the_session_usable(self):
        """Codex 0.180.0 reports a bare sandbox without a profile. Synthetic values, checked against the real program."""
        key = self._select("a", cwd=str(self.cwd), runtimeWorkspaceRoots=[str(self.cwd)], approvalsReviewer="user",
                           approvalPolicy="on-request", activePermissionProfile={"id": ":read-only", "extends": None},
                           sandbox={"type": "readOnly", "networkAccess": False})

        def report(policy, sandbox, reviewer="user"):
            self.callbacks.receive({"method": "thread/settings/updated", "params": {"threadId": "a", "threadSettings": {
                "approvalPolicy": policy, "approvalsReviewer": reviewer, "sandboxPolicy": sandbox, "activePermissionProfile": None}}})
            return self.driver._access

        full, read_only = {"type": "dangerFullAccess"}, {"type": "readOnly", "networkAccess": False}
        workspace = {"type": "workspaceWrite", "writableRoots": ["/other"], "networkAccess": False,
                     "excludeTmpdirEnvVar": False, "excludeSlashTmp": False}
        self.assertEqual(report("never", full), "full")
        self.assertEqual(report("never", full, "auto_review"), "full")
        self.assertEqual(report("on-request", read_only), "read-only")
        # Full access that still asks, and automatic review, are not what those names promise.
        self.assertEqual(report("on-request", full), "unknown")
        self.assertEqual(report("on-request", read_only, "auto_review"), "unknown")
        self.assertEqual(report("on-request", workspace), "unknown")
        # A policy without a name of ours stops neither another choice nor a prompt.
        change = self.driver.perform_bound(key, EffectKind.CONFIGURE, {"command_id": "c", "access": "workspace"})
        self.callbacks.flush(self.sender)
        self.assertIs(change.result(1), EffectOutcome.ACCEPTED)
        self.assertEqual(report("on-request", workspace), "pending")
        self.callbacks.receive({"id": self.sent[-1]["id"], "error": {"code": -32600}})
        self.assertEqual(self.driver._access, "unknown")
        self._submit(key, "p")
        self.callbacks.flush(self.sender)
        self.assertEqual(self.sent[-1]["method"], "turn/start")

    def test_subagents_are_kept_apart_and_dropped_with_their_selection(self):
        self._select("a")
        def tell(method, thread, **params):
            self.callbacks.receive({"method": method, "params": {"threadId": thread, **params}})
        tell("item/completed", "a", item={"type": "collabAgentToolCall", "id": "i", "tool": "spawnAgent", "status": "completed",
             "senderThreadId": "a", "receiverThreadIds": ["s"], "prompt": "look", "agentsStates": {"s": {"status": "running"}}})
        tell("turn/started", "s", turn={"id": "t", "status": "inProgress"})
        tell("item/completed", "s", item={"type": "userMessage", "id": "u", "content": [{"type": "text", "text": "look"}]})
        tell("item/completed", "s", item={"type": "agentMessage", "id": "m", "text": "Done"})
        tell("turn/completed", "s", turn={"id": "t", "status": "interrupted"})
        self.assertEqual([(kind, meta, body) for kind, meta, body in self.facts if meta and "agent_ref" in meta], [
            (FactKind.AGENT, {"agent_ref": "s", "status": "running"}, {"task": "look"}),
            (FactKind.MESSAGE, {"message_ref": "m", "role": "assistant", "phase": "complete", "agent_ref": "s"}, {"text": "Done"}),
            (FactKind.AGENT, {"agent_ref": "s", "status": "interrupted"}, {"task": "look"})])
        self.assertFalse(any(kind in (FactKind.TURN_STARTED, FactKind.TURN_TERMINAL) for kind, _, _ in self.facts))
        self.assertEqual(len(self.driver.state().agents), 1)
        self._select("b")
        self.assertFalse(self.driver.state().agents)

    def test_the_native_channel_forwards_only_subagents_its_thread_named(self):
        received = []
        channel = NativeTuiChannel(self.sender, NativeTuiCallbacks(select=lambda _: True, receive=received.append, flush=lambda _: None))
        channel.confirm(channel.epoch, {}, {"id": "a"})
        def tell(method, thread, **params):
            channel.notify({"method": method, "params": {"threadId": thread, **params}})
        tell("turn/started", "s")
        tell("item/started", "a", item={"type": "subAgentActivity", "kind": "started", "agentThreadId": "s"})
        tell("item/started", "s", item={"type": "subAgentActivity", "kind": "started", "agentThreadId": "s2"})
        for method in ("turn/started", "thread/settings/updated", "thread/status/changed"):
            tell(method, "s2")
        tell("turn/started", "other")
        self.assertEqual([(m["method"], m["params"]["threadId"]) for m in received],
                         [("item/started", "a"), ("item/started", "s"), ("turn/started", "s2")])
        channel.retire()
        channel.confirm(channel.epoch, {}, {"id": "b"})
        tell("turn/started", "s")
        self.assertEqual(len(received), 3)

    def test_completed_plan_explains_the_terminal_picker_once_without_submitting(self):
        self._select("a", status="active")
        params = {"threadId": "a", "turnId": "t"}
        for item_id in ("plan-1", "plan-2"):
            self.callbacks.receive({"method": "item/completed", "params": {
                **params, "item": {"type": "plan", "id": item_id, "text": "Proposed plan"}}})
        self.assertFalse(any(meta.get("role") == "system" for _, meta, _ in self.facts if meta))
        for turn_id in ("t", "next"):
            self.callbacks.receive({"method": "turn/completed", "params": {
                "threadId": "a", "turn": {"id": turn_id, "status": "completed", "items": []}}})
        notice, = [body["text"] for kind, meta, body in self.facts
                   if kind is FactKind.MESSAGE and meta["role"] == "system"]
        self.assertIn("电脑的 Codex 终端", notice)
        self.assertIn("Implement this plan?", notice)
        self.assertEqual(len(notice.splitlines()), 4)
        self.assertFalse(self.driver.state().open_requests)
        self.callbacks.flush(self.sender)
        self.assertEqual(self.sent, [])

    def test_no_terminal_picker_notice_for_interruption_prose_or_an_old_selection(self):
        self._select("a")
        for turn_id, item_type, status in (("t", "plan", "interrupted"), ("u", "agentMessage", "completed"),
                                           ("v", "plan", "completed")):
            self.callbacks.receive({"method": "item/completed", "params": {
                "threadId": "a", "turnId": turn_id,
                "item": {"type": item_type, "id": "item-" + turn_id, "text": "Implement this plan?"}}})
            if turn_id == "v":
                self._select("b")
            self.callbacks.receive({"method": "turn/completed", "params": {
                "threadId": "b" if turn_id == "v" else "a",
                "turn": {"id": turn_id, "status": status, "items": []}}})
        self.assertFalse(any(meta.get("role") == "system" for _, meta, _ in self.facts if meta))

    def test_native_async_questions_use_the_selected_turn_and_survive_failed_delivery(self):
        key = self._select("a", status="active")
        question = {"method": "item/completed", "params": {"threadId": "a", "turnId": "t", "item": {
            "type": "agentMessage", "id": "call_1", "text": "Choose", "questions": [
                {"title": "Which?", "options": ["A", "B"]}, {"title": "Why?", "options": None},
            ]}}}
        self.callbacks.receive(question)
        request, = self.driver.state().open_requests
        self.assertTrue(request.answerable)
        self.assertFalse(request.blocking)
        self.assertEqual(request.questions[0]["options"][1]["label"], "B")
        payload = {"command_id": "c1", "provider_ref": request.provider_ref, "answers": {"0": ["B"], "1": ["理由"]}}
        failed = self.driver.perform_bound(key, EffectKind.ANSWER, payload)
        self.callbacks.flush(mock.Mock(send_message=mock.Mock(side_effect=ControlUndelivered())))
        self.assertIs(failed.result(), EffectOutcome.UNDELIVERED)
        self.assertTrue(self.driver.state().open_requests)
        pending = self.driver.perform_bound(key, EffectKind.ANSWER, dict(payload, command_id="c2"))
        self.callbacks.flush(self.sender)
        self.assertIs(pending.result(), EffectOutcome.ACCEPTED)
        sent, = self.sent
        self.assertEqual(sent["method"], "turn/steer")
        self.assertEqual(sent["params"]["expectedTurnId"], "t")
        replies = json.loads(sent["params"]["input"][0]["text"].splitlines()[1])
        self.assertEqual([reply["answer"] for reply in replies], ["B", "理由"])
        self.assertEqual(json.loads(replies[1]["questionItemId"]), ["request_user_input_async", "call_1", 1])
        self.callbacks.receive(question)
        self.assertFalse(self.driver.state().open_requests)

    def test_keyboard_answer_cancels_an_unwritten_async_reply(self):
        key = self._select("a")
        self.callbacks.receive({"method": "item/completed", "params": {"threadId": "a", "item": {
            "type": "agentMessage", "id": "call_1", "text": "Choose",
            "questions": [{"title": "Which?", "options": ["A", "B"]}]}}})
        request, = self.driver.state().open_requests
        pending = self.driver.perform_bound(key, EffectKind.ANSWER, {
            "command_id": "c1", "provider_ref": request.provider_ref, "answers": {"0": ["B"]}})
        reply = json.dumps([{"answer": "A", "question": "Which?",
                             "questionItemId": json.dumps(["request_user_input_async", "call_1", 0])}])
        text = f"<send_user_message_question_reply>\n{reply}\n</send_user_message_question_reply>"
        self.callbacks.receive({"method": "item/completed", "params": {"threadId": "a", "item": {
            "type": "userMessage", "id": "reply", "content": [{"type": "text", "text": text}]}}})
        self.callbacks.flush(self.sender)
        self.assertTrue(pending.cancelled())
        self.assertEqual(self.sent, [])
        self.assertFalse(self.driver.state().open_requests)
        self.assertEqual([body for kind, _, body in self.facts if kind is FactKind.REQUEST_RESOLVED],
                         [{"answers": {"0": ["A"]}}])
        next_prompt = self._submit(key, "next")
        self.callbacks.flush(self.sender)
        self.assertIs(next_prompt.result(), EffectOutcome.ACCEPTED)

    def test_native_input_uses_proxy_receipt_and_keyboard_can_still_answer(self):
        key = self._select("a")
        params = {"threadId": "a", "turnId": "t", "questions": [
            {"id": "color", "question": "Color?", "options": [{"label": "red"}]}]}
        self.proxy.approve(ProxiedApprovalRequest("token", 4, "item/tool/requestUserInput", params))
        request, = self.driver.state().open_requests
        self.assertTrue(request.answerable and request.blocking)
        payload = {"command_id": "c1", "provider_ref": request.provider_ref, "answers": {"color": ["red"]}}
        pending = self.driver.perform_bound(key, EffectKind.ANSWER, payload)
        token, answers, receipt = self.proxy.decisions.get(timeout=1)
        self.assertEqual((token, answers), ("token", {"color": ("red",)}))
        self.assertIs(pending, receipt)
        receipt.cancel()
        self.assertTrue(self.driver.state().open_requests)
        self.proxy.resolve(token, ResolvedBy.NATIVE)
        self.assertFalse(self.driver.state().open_requests)
        self.assertIs(self.driver.perform_bound(key, EffectKind.ANSWER, payload), EffectOutcome.UNDELIVERED)
        self.callbacks.flush(self.sender)
        self.assertEqual(self.sent, [])

    def test_nonblocking_native_rpc_stays_answerable_after_turn_completion(self):
        key = self._select("a", status="active")
        params = {"threadId": "a", "turnId": "t", "isBlocking": False,
                  "questions": [{"id": "why", "question": "Why?", "options": None}]}
        self.proxy.approve(ProxiedApprovalRequest("token", 5, "item/tool/requestUserInput", params))
        self.callbacks.receive({"method": "turn/completed", "params": {
            "threadId": "a", "turn": {"id": "t", "status": "completed", "items": []}}})
        request, = self.driver.state().open_requests
        self.assertFalse(request.blocking)
        pending = self.driver.perform_bound(key, EffectKind.ANSWER, {
            "command_id": "c2", "provider_ref": request.provider_ref, "answers": {"why": ["free text"]}})
        token, answers, receipt = self.proxy.decisions.get(timeout=1)
        self.assertEqual((token, answers), ("token", {"why": ("free text",)}))
        receipt.set_result(EffectOutcome.ACCEPTED)
        self.assertIs(pending.result(), EffectOutcome.ACCEPTED)
        self.assertFalse(self.driver.state().open_requests)

    def test_lost_bridge_lease_cancels_only_its_unsent_writes(self):
        key = self._select("a")
        pending = self._submit(key, "lost")
        self.driver.lease_lost(key)
        self.assertTrue(pending.cancelled())
        self.callbacks.flush(self.sender)
        self.assertEqual(self.sent, [])
        new_key = self._select("b")
        next_write = self._submit(new_key, "new")
        self.driver.lease_lost(key)
        self.callbacks.flush(self.sender)
        self.assertEqual(next_write.result(timeout=1), EffectOutcome.ACCEPTED)
        self.assertEqual(len(self.sent), 1)

    def test_native_transport_requires_new_proof_and_drops_unsent_work(self):
        key = self._select("a")
        queued = self._submit(key, "old")
        self.callbacks.disconnected()
        self.assertTrue(queued.cancelled())
        self.assertIsNone(self.bindings[-1])
        self.assertIs(self._submit(key, "stale"), EffectOutcome.UNDELIVERED)
        self.assertEqual(self._select("a"), key)
        self.callbacks.flush(self.sender)
        self.assertEqual(self.sent, [])
        self.callbacks.disconnected()
        self.assertIsNone(self._select("a", Path("/work/other")))
        self.assertNotEqual(self._select("a"), key)

    def test_native_selection_is_passive_and_rejects_previous_lease(self):
        self.callbacks.flush(self.sender)
        self.assertEqual(self.sent, [])
        self.assertIsNone(self._select("other-workspace", Path("/work/other")))
        first = self._select("a")
        self.assertIsInstance(first, SessionKey)
        self.callbacks.flush(self.sender)
        self.assertEqual(self.sent, [])
        queued = self._submit(first, "old")
        self.assertIsInstance(queued, Future)

        self.callbacks.select(None)
        self.assertTrue(queued.cancelled())
        second = self._select("a")
        self.assertIsInstance(second, SessionKey)
        self.assertNotEqual(first, second)
        self.assertIs(self._submit(first, "old-lease"), EffectOutcome.UNDELIVERED)
        self.callbacks.flush(self.sender)
        self.assertEqual(self.sent, [])

    def test_native_catalog_reports_selection_and_matching_model_updates(self):
        adapter = self.driver._adapter

        def respond(method, params, *, epoch):
            if method == "thread/read":
                return {"thread": {"id": params["threadId"], "cwd": str(self.cwd)}}
            return {"data": []}

        def settings():
            key = self.driver._key
            catalog = adapter.session_catalog(key.agent_id, key.session_id, key.project_id)
            self.assertTrue(catalog["available"])
            return catalog["model"], catalog["reasoning_effort"]

        def update(thread_id, model, effort):
            self.callbacks.receive({"method": "thread/settings/updated", "params": {
                "threadId": thread_id, "threadSettings": {"model": model, "effort": effort},
            }})

        with mock.patch.object(adapter, "_call_app_server", side_effect=respond):
            first = self._select("a", model="gpt-6-luna", reasoningEffort="low")
            self.assertEqual(settings(), ("gpt-6-luna", "low"))
            update("other-thread", "gpt-6.1-sol", "high")
            self.assertEqual(settings(), ("gpt-6-luna", "low"))
            update("a", "gpt-6.1-sol", "medium")
            self.assertEqual(settings(), ("gpt-6.1-sol", "medium"))
            update("a", "gpt-6.1-sol", None)
            self.assertEqual(settings(), ("gpt-6.1-sol", ""))

            self.callbacks.select(None)
            self.assertNotEqual(self._select("a"), first)
            self.assertEqual(settings(), ("", ""))
            self.assertEqual(self.sent, [])

    def test_resumed_active_turn_waits_for_vendor_turn_id(self):
        key = self._select("a", status="active")
        self.assertIs(self._submit(key, "too-early"), EffectOutcome.UNDELIVERED)
        self.callbacks.flush(self.sender)
        self.assertEqual(self.sent, [])

        self.callbacks.receive({"method": "turn/started", "params": {
            "threadId": "a", "turn": {"id": "existing"},
        }})
        pending = self._submit(key, "steer", steer=True)
        self.callbacks.flush(self.sender)
        self.assertIs(pending.result(), EffectOutcome.ACCEPTED)
        self.assertEqual(self.sent[0]["method"], "turn/steer")
        self.assertEqual(self.sent[0]["params"]["expectedTurnId"], "existing")

    def test_channel_rejection_is_undelivered_and_keeps_binding(self):
        key = self._select("a")
        pending = self._submit(key, "first")
        self.callbacks.flush(mock.Mock(send_message=mock.Mock(side_effect=ControlUndelivered)))
        self.assertIs(pending.result(), EffectOutcome.UNDELIVERED)
        next_prompt = self._submit(key, "second")
        self.callbacks.flush(self.sender)
        self.assertIs(next_prompt.result(), EffectOutcome.ACCEPTED)
        self.assertEqual(self.sent[0]["params"]["clientUserMessageId"], "deskhelm-second")

    def test_operator_echo_is_correlated_by_id_when_keyboard_text_matches(self):
        key = self._select("a")
        pending = self._submit(key, "operator-prompt")
        self.callbacks.flush(self.sender)
        self.assertIs(pending.result(), EffectOutcome.ACCEPTED)
        self.assertEqual(len(self.sent), 1)
        self.assertEqual(self.sent[0]["method"], "turn/start")
        client_id = self.sent[0]["params"]["clientUserMessageId"]
        self.assertEqual(self.sent[0]["params"]["threadId"], "a")

        for item_id, echoed_client in (("native-message", "native-client"), ("operator-echo", client_id)):
            self.callbacks.receive({"method": "item/completed", "params": {
                "threadId": "a", "item": {"type": "userMessage", "id": item_id, "clientId": echoed_client,
                                         "content": [{"type": "text", "text": "hello"}]},
            }})
        messages = [(meta, content) for kind, meta, content in self.facts if kind is FactKind.MESSAGE]
        self.assertEqual([content["text"] for _, content in messages], ["hello", "hello"])
        self.assertEqual([meta.get("command_id") for meta, _ in messages], ["operator-prompt", None])


class CodexBindingTests(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "bridge.sock"
        self.server = self._start_bridge()
        self._start_host()

    def _start_host(self, *, require_tui_selection=False):
        self.proxy = _ScriptedProxy()
        self.transports = Queue()
        self.performed = Queue()
        self.driver = CodexSession(
            SessionKey("codex", "local", "demo"), socket_path=self.path,
            runtime_version="synthetic", tui_proxy_factory=lambda: self.proxy,
            transport_factory=self._transport, discovery_interval_seconds=0.05,
            refresh_catalog=False, bind=lambda key: self.link.bind(key),
            suspend=lambda: self.link.suspend(),
            session_id_prefix="phone",
            require_tui_selection=require_tui_selection,
        )
        self.link = BridgeLink(
            self.path, None, self.driver, client_id="binding-host",
            perform_bound=self._perform, capture_state=self.driver.state, lease_lost=self.driver.lease_lost,
            reconnect_initial=0.01, reconnect_max=0.05,
        )
        self.link.start()
        self.addCleanup(self.link.close)
        self.driver.start(self.link.emit)
        self.addCleanup(self.driver.close)
        self.app = self._app()
        if not require_tui_selection:
            self.app.answer(self.app.request("thread/loaded/list"), {"data": ["thread-a"], "nextCursor": None})

    def _start_bridge(self):
        server = BridgeServer(self.path, tick_seconds=0.02)
        server.start()
        self.addCleanup(server.close)
        return server

    def _transport(self):
        app = _ScriptedAppServer()
        self.transports.put(app)
        return app

    def _app(self):
        app = self.transports.get(timeout=3)
        self.addCleanup(app.release.set)
        app.answer(app.request("initialize"), {})
        return app

    def _perform(self, key, kind, payload):
        outcome = self.driver.perform_bound(key, kind, payload)
        self.performed.put((key, kind, outcome))
        return outcome

    def _peer(self, streams=("console",)):
        peer = operator(self.path, streams=streams)
        self.addCleanup(peer.close)
        return peer

    def _confirm(self, app, thread, request=None):
        request = request or app.request("thread/resume")
        self.assertEqual(request["params"]["threadId"], thread)
        app.answer(request, {"thread": {"id": thread, "turns": []}})
        self.assertTrue(self.link.opened.wait(3))
        key = self.link.connected_session()
        self.assertIsNotNone(key)
        return key

    def _view(self, peer, key, *, approval=False):
        def present(frame):
            view = session_view(frame, key)
            return view and (not approval or view["approvals"])

        frame = peer.next(where=lambda frame: frame.get("stream") == "console" and present(frame))
        return session_view(frame, key)

    def test_subscription_loss_requires_proof_before_reopening_the_same_key(self):
        key = self._confirm(self.app, "thread-a")
        peer = self._peer()
        self._view(peer, key)
        self.app.incoming.put(OSError("synthetic transport loss"))
        replacement = self._app()
        request = replacement.request("thread/resume")
        self.assertIsNone(self.link.connected_session())
        peer.next(where=lambda frame: frame.get("stream") == "console"
                  and (session_view(frame, key) or {}).get("lifecycle") == "disconnected")
        self.assertEqual(self._confirm(replacement, "thread-a", request), key)
        self.assertTrue(self.performed.empty())

    def test_missing_rollout_keeps_a_fresh_tui_thread_off_the_bridge(self):
        request = self.app.request("thread/resume")
        self.app.incoming.put({
            "id": request["id"],
            "error": {"code": -32600, "message": "no rollout found for thread id thread-a"},
        })
        retry = self.app.request("thread/resume")
        peer = self._peer()
        self.assertEqual(peer.next("snapshot")["state"]["sessions"], [])
        unavailable = command(peer, "submit_prompt", SessionKey("codex", "local", "demo"),
                              {"text": "unconfirmed"}, command_id="too-early")
        self.assertEqual(unavailable["code"], "target_not_found")
        first = self._confirm(self.app, "thread-a", retry)
        self.assertTrue(first.session_id.startswith("phone-"))
        self.assertNotIn("thread-a", first.session_id)

    def test_managed_permissions_require_selection_before_discovering_any_thread(self):
        self.driver.close()
        self.link.close()
        self._start_host(require_tui_selection=True)
        self.app.request("initialized")
        self.app.incoming.put({"method": "turn/started", "params": {
            "threadId": "unverified", "turn": {"id": "unsolicited"},
        }})
        self.proxy.approval("unverified")
        with self.assertRaises(Empty):
            self.app.outgoing.get(timeout=0.3)
        self.assertFalse(self.link.opened.is_set())

        self.proxy.resume("confirmed")
        attached = self._app()
        self._confirm(attached, "confirmed")

    def test_read_only_navigation_retires_the_old_binding_until_a_native_retry_succeeds(self):
        self.driver.close()
        self.link.close()
        self._start_host(require_tui_selection=True)
        self.proxy.resume("thread-a")
        first = self._confirm(self._app(), "thread-a")
        peer = self._peer()
        self._view(peer, first)

        self.proxy.resume(None)
        detached = self._app()
        detached.request("initialized")
        peer.next("delta", where=lambda frame: any(
            change["op"] == "session_removed" and SessionKey.from_dict(change) == first
            for change in frame["changes"]
        ))
        stale = command(peer, "submit_prompt", first, {"text": "stale"}, command_id="read-only-stale")
        self.assertEqual(stale["code"], "target_not_found")
        self.assertIsNone(self.link.connected_session())
        with self.assertRaises(Empty):
            detached.outgoing.get(timeout=0.15)

        self.proxy.resume("thread-b")
        second = self._confirm(self._app(), "thread-b")
        self.assertNotEqual(second, first)

    def test_restarting_the_host_with_the_same_prefix_never_reuses_the_key(self):
        first = self._confirm(self.app, "thread-a")
        self.driver.close()
        self.link.close()
        self._start_host()
        second = self._confirm(self.app, "thread-a")
        self.assertTrue(second.session_id.startswith("phone-"))
        self.assertNotEqual(first, second)

    def test_proxy_expiry_preserves_codex_waiting_status_without_a_native_resolution(self):
        first = self._confirm(self.app, "thread-a")
        peer = self._peer(("console", "interaction"))
        self.app.incoming.put({"method": "turn/started", "params": {
            "threadId": "thread-a", "turn": {"id": "manual-turn"},
        }})
        self.proxy.approval("thread-a")
        ticket = self._view(peer, first, approval=True)["approvals"][0]

        def status(active):
            self.app.incoming.put({"method": "thread/status/changed", "params": {
                "threadId": "thread-a", "status": {"type": "active", "activeFlags": ["waitingOnApproval"] if active else []},
            }})
            return peer.next("interaction", where=lambda frame: frame["event"]["kind"] == "attention")["event"]

        self.assertTrue(status(True)["payload"]["active"])
        self.proxy.resolve("approval", ResolvedBy.EXPIRED)

        resolved = peer.next("interaction", where=lambda frame: frame["event"]["kind"] == "approval_resolved")["event"]
        self.assertEqual(resolved["payload"], {"request_id": ticket["approval_id"], "by": "expired"})
        def current(frame):
            view = session_view(frame, first)
            return view is not None and not view["approvals"] and view["activity"] == "waiting_approval"
        peer.next("delta", where=current)
        self.assertTrue(self.proxy.decisions.empty())

        self.assertFalse(status(False)["payload"]["active"])
        peer.next("delta", where=lambda frame: (view := session_view(frame, first)) and view["activity"] == "working")

    def test_cutover_drops_queued_prompt_and_approval_and_each_selection_gets_a_new_key(self):
        first = self._confirm(self.app, "thread-a")
        peer = self._peer()
        self.proxy.approval("thread-a")
        ticket = self._view(peer, first, approval=True)["approvals"][0]

        self.app.incoming.put(None)
        self.assertTrue(self.app.paused.wait(3))
        results = Queue()

        def send(client, kind, payload, command_id):
            results.put(command(client, kind, first, payload, command_id=command_id, client_id=command_id))

        for kind, payload, command_id in (
            ("submit_prompt", {"text": "queued A", "steer": True}, "queued-prompt"),
            ("approve", {"approval_id": ticket["approval_id"]}, "queued-approval"),
        ):
            client_id = command_id
            client = operator(self.path, client_id=client_id, streams=())
            self.addCleanup(client.close)
            thread = Thread(target=send, args=(client, kind, payload, command_id), daemon=True)
            thread.start()
            key, _, receipt = self.performed.get(timeout=3)
            self.assertEqual(key, first)
            self.assertIsInstance(receipt, Future)
        _, _, approval_receipt = self.proxy.decisions.get(timeout=3)

        self.proxy.resume("thread-b")
        self.assertTrue(approval_receipt.cancelled())
        self.app.release.set()
        # The refused prompt waits in the Bridge's queue, which leaves with the old session.
        self.assertEqual(sorted(results.get(timeout=3)["code"] for _ in range(2)), ["queued", "undelivered"])
        self.assertFalse(any(message.get("method") in {"turn/start", "turn/steer"}
                             for message in self.app.outgoing.queue))

        app_b = self._app()
        pending_b = app_b.request("thread/resume")
        peer.next("delta", where=lambda frame: any(
            change["op"] == "session_removed" and SessionKey.from_dict(change) == first
            for change in frame["changes"]
        ))
        self.assertEqual(self._peer().next("snapshot")["state"]["sessions"], [])
        old = command(peer, "submit_prompt", first, {"text": "late"}, command_id="late-prompt")
        self.assertEqual(old["code"], "target_not_found")
        second = self._confirm(app_b, "thread-b", pending_b)
        self.assertNotEqual(first, second)
        self.assertEqual(
            self.driver.perform_bound(first, EffectKind.RESPOND, {"provider_ref": "approval"}),
            EffectOutcome.UNDELIVERED,
        )

        self.proxy.resume("thread-a")
        third = self._confirm(self._app(), "thread-a")
        self.assertEqual(len({first, second, third}), 3)

    def test_late_vendor_reply_stays_on_its_old_binding_and_reconnect_keeps_current_request(self):
        first = self._confirm(self.app, "thread-a")
        peer = self._peer(("console", "interaction"))
        result = command(peer, "submit_prompt", first, {"text": "sent to A"}, command_id="sent-a")
        self.assertEqual(result["code"], "dispatched")
        old_turn = self.app.request("turn/start")
        self.assertEqual(old_turn["params"]["threadId"], "thread-a")
        for item in (
            {"type": "userMessage", "id": "native-echo", "content": [{"type": "text", "text": "sent to A"}]},
            {"type": "agentMessage", "id": "reply", "text": "response from A"},
        ):
            self.app.incoming.put({"method": "item/completed", "params": {"threadId": "thread-a", "item": item}})
        messages = []
        while True:
            event = peer.next("interaction")["event"]
            if event["kind"] == "message":
                messages.append((event["payload"]["text"], event["correlation_id"]))
                if event["payload"]["text"] == "response from A":
                    break
        self.assertEqual(messages, [("sent to A", "sent-a"), ("response from A", "reply")])

        self.proxy.resume("thread-b")
        app_b = self._app()
        second = self._confirm(app_b, "thread-b")
        app_b.answer(old_turn, {"turn": {"id": "late-a"}})
        self.proxy.approval("thread-b")
        self._view(peer, second, approval=True)
        self.server.close()
        self.server = self._start_bridge()
        restarted_peer = self._peer()
        view = self._view(restarted_peer, second, approval=True)
        self.assertEqual(len(view["approvals"]), 1)
        self.assertTrue(self.link.opened.wait(3))
        self.assertEqual(self.link.connected_session(), second)
        response = command(restarted_peer, "submit_prompt", second, {"text": "sent to B", "steer": True}, command_id="sent-b")
        self.assertEqual(response["code"], "dispatched")
        next_turn = app_b.request("turn/start")
        self.assertEqual(next_turn["params"]["threadId"], "thread-b")


if __name__ == "__main__":
    unittest.main()
