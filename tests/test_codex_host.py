from __future__ import annotations

from concurrent.futures import Future
import io
import os
from pathlib import Path
from queue import Empty, Queue
import sys
import tempfile
from threading import Event, Thread
import unittest
from unittest import mock

from deskhelm_codex_adapter import ProxiedApprovalRequest
from deskhelm_codex_adapter.driver import CodexSession
from deskhelm_codex_adapter.host import codex_sockets, run_codex_host, tui_command
from deskhelm_core.server import BridgeServer
from deskhelm_host import BridgeLink
from deskhelm_protocol import EffectKind, EffectOutcome, SessionKey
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

    def approval(self, thread, token="approval"):
        self.approve(ProxiedApprovalRequest(
            token, token, "item/commandExecution/requestApproval",
            {"threadId": thread, "turnId": "manual-turn", "itemId": "tool", "command": "pwd"},
        ))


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
            session_id_prefix="phone",
            require_tui_selection=require_tui_selection,
        )
        self.link = BridgeLink(
            self.path, None, self.driver, client_id="binding-host",
            perform_bound=self._perform, capture_state=self.driver.state,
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
            ("submit_prompt", {"text": "queued A"}, "queued-prompt"),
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
        self.assertEqual({results.get(timeout=3)["code"] for _ in range(2)}, {"undelivered"})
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
        response = command(restarted_peer, "submit_prompt", second, {"text": "sent to B"}, command_id="sent-b")
        self.assertEqual(response["code"], "dispatched")
        next_turn = app_b.request("turn/start")
        self.assertEqual(next_turn["params"]["threadId"], "thread-b")


if __name__ == "__main__":
    unittest.main()
