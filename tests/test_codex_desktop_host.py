"""The Codex desktop host against a real Bridge (ADR 0079).

Every envelope and Codex message here is synthetic: a scripted peer stands in
for ``deskhelm-codex``. Nothing was captured from a real app or session.
"""

from __future__ import annotations

import json
from pathlib import Path
import select
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import patch

from deskhelm_client import BridgeClient
from deskhelm_codex_adapter.desktop_host import CodexDesktopHost, _same_directory
from deskhelm_core.server import BridgeServer
from deskhelm_protocol import local

APPROVAL = "item/commandExecution/requestApproval"


class _Proxy:
    """A scripted deskhelm-codex: envelopes in, envelopes out."""

    def __init__(self, endpoint: Path, instance: str = "a" * 32) -> None:
        self.sock = local.connect_local(endpoint, 3)
        self.buffer = b""
        self.pending: list[dict] = []
        self.send({"type": "hello", "version": 1, "instance": instance, "experimentalApi": True,
                   "userAgent": "Codex Desktop/0.180.0 (synthetic)"})

    def send(self, envelope: dict) -> None:
        self.sock.sendall(json.dumps(envelope).encode() + b"\n")

    def thread(self, thread_id: str, cwd: str, **thread) -> None:
        self.send({"type": "thread", "result": {"cwd": cwd, "thread": {
            "id": thread_id, "cwd": cwd, "ephemeral": False, "threadSource": "user",
            "canAcceptDirectInput": True, "status": {"type": "idle"}, "turns": [], **thread,
        }}})

    def codex(self, message: dict) -> None:
        self.send({"type": "message", "from": "codex", "message": message})

    def app(self, message: dict, **more) -> None:
        self.send({"type": "message", "from": "app", "message": message, **more})

    def approval(self, rpc_id: int, thread_id: str) -> None:
        self.codex({"id": rpc_id, "method": APPROVAL, "params": {
            "threadId": thread_id, "turnId": "turn", "itemId": f"item-{rpc_id}", "command": "pwd"}})

    def next(self, where=lambda envelope: True, timeout: float = 3.0) -> dict:
        deadline = time.monotonic() + timeout
        while True:
            for index, envelope in enumerate(self.pending):
                if where(envelope):
                    return self.pending.pop(index)
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise AssertionError("the host sent nothing that matches")
            if not select.select([self.sock], [], [], remaining)[0]:
                continue
            data = self.sock.recv(65536)
            if not data:
                raise AssertionError("the host closed the connection")
            *lines, self.buffer = (self.buffer + data).split(b"\n")
            self.pending.extend(json.loads(line) for line in lines)

    def quiet(self, where, seconds: float = 0.4) -> None:
        try:
            self.next(where, seconds)
        except AssertionError as error:
            if "nothing" in str(error):
                return
            raise
        raise AssertionError("the host sent something it should not have")

    def close(self) -> None:
        self.sock.close()


def _method(name: str):
    return lambda envelope: envelope["type"] == "request" and envelope["message"]["method"] == name


def _wait(check, timeout: float = 5.0):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        value = check()
        if value:
            return value
        time.sleep(0.02)
    raise AssertionError("the expected state never arrived")


class CodexDesktopHostTests(unittest.TestCase):
    loopback = False

    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.object(local, "LOOPBACK", self.loopback))
        self.bridge = self.root / "bridge.sock"
        server = BridgeServer(self.bridge, tick_seconds=0.05, handshake_seconds=1)
        server.start()
        self.addCleanup(server.close)
        self.host = CodexDesktopHost(self.bridge, self.root / "codex-desktop.sock", start_bridge=False, return_seconds=5)
        self.host.start()
        self.addCleanup(self.host.close)
        self.client = BridgeClient(self.bridge, client_id="web")
        self.client.start()
        self.addCleanup(self.client.close)
        self.assertTrue(self.client.wait_ready(3))

    def proxy(self, **options) -> _Proxy:
        proxy = _Proxy(self.host.endpoint, **options)
        self.addCleanup(proxy.close)
        return proxy

    def sessions(self) -> dict:
        return {key.project_id: key for key, view in self.client.console().sessions.items()
                if key.agent_id == "codex" and view.get("lifecycle") == "active"}

    def open(self, proxy: _Proxy, *projects: str) -> list:
        for project in projects:
            proxy.thread(f"thread-{project}", str(self.root / project))
        proxy.send({"type": "ready"})
        return [_wait(lambda: self.sessions().get(project)) for project in projects]

    def ticket(self, key):
        return _wait(lambda: self.client.console().approvals(key))[0]

    def test_each_open_thread_is_its_own_session_and_a_prompt_is_delivered_once(self):
        proxy = self.proxy()
        alpha, beta = self.open(proxy, "alpha", "beta")
        self.assertNotEqual(alpha.session_id, beta.session_id)
        for key in (alpha, beta):
            self.assertTrue(key.session_id.startswith("codex-desktop-"))
        # No frame names a directory.
        self.assertNotIn(str(self.root), json.dumps([dict(view) for view in self.client.console().sessions.values()], default=str))

        self.assertEqual(self.client.command("submit_prompt", beta, {"text": "hello"}).code, "dispatched")
        request = proxy.next(_method("turn/start"))["message"]
        self.assertEqual(request["params"]["threadId"], "thread-beta")
        self.assertTrue(request["id"].startswith("deskhelm-"))
        proxy.codex({"id": request["id"], "result": {"turn": {"id": "turn-1", "status": "inProgress", "items": []}}})
        proxy.codex({"method": "turn/started", "params": {"threadId": "thread-beta", "turn": {"id": "turn-1", "status": "inProgress"}}})
        _wait(lambda: self.client.console().session(beta)["activity"] == "working")
        self.assertEqual(self.client.console().session(alpha)["activity"], "idle")
        proxy.quiet(_method("turn/start"))

        # The app names the thread's own directory on each of its turns.
        proxy.app({"id": 5, "method": "turn/start", "params": {
            "threadId": "thread-alpha", "runtimeWorkspaceRoots": None,
            "environments": [{"cwd": str(self.root / "alpha")}]}}, digest=True)
        # The app resumes a thread it already has open: the session keeps its key.
        proxy.thread("thread-alpha", str(self.root / "alpha"))
        proxy.thread("thread-alpha", str(self.root / "alpha"))
        time.sleep(0.3)
        self.assertEqual(self.sessions()["alpha"], alpha)

    def test_an_approval_can_be_given_from_the_bridge_or_in_the_app(self):
        proxy = self.proxy()
        alpha, beta = self.open(proxy, "alpha", "beta")

        proxy.approval(7, "thread-alpha")
        ticket = self.ticket(alpha)
        self.assertEqual(self.client.console().approvals(beta), [])
        proxy_answer = []

        def acknowledge():
            answer = proxy.next(lambda envelope: envelope["type"] == "answer")
            proxy_answer.append(answer)
            proxy.send({"type": "answered", "seq": answer["seq"], "written": True})
            proxy.codex({"method": "serverRequest/resolved", "params": {"threadId": "thread-alpha", "requestId": 7}})

        worker = Thread(target=acknowledge)
        worker.start()
        result = self.client.command("approve", alpha, {"approval_id": ticket["approval_id"]})
        worker.join(5)
        self.assertEqual(result.code, "dispatched")
        self.assertEqual((proxy_answer[0]["id"], proxy_answer[0]["result"]), (7, {"decision": "accept"}))
        _wait(lambda: not self.client.console().approvals(alpha))

        # Answered in the app: the card closes and nothing is written from here.
        proxy.approval(8, "thread-beta")
        ticket = self.ticket(beta)
        proxy.app({"id": 8, "result": {"decision": "accept"}})
        proxy.codex({"method": "serverRequest/resolved", "params": {"threadId": "thread-beta", "requestId": 8}})
        _wait(lambda: not self.client.console().approvals(beta))
        self.assertNotEqual(self.client.command("approve", beta, {"approval_id": ticket["approval_id"]}).code, "dispatched")
        proxy.quiet(lambda envelope: envelope["type"] == "answer")

        # The app's answer reached codex first: the receipt says nothing was delivered.
        proxy.approval(9, "thread-beta")
        ticket = self.ticket(beta)

        def lose():
            answer = proxy.next(lambda envelope: envelope["type"] == "answer")
            proxy.app({"id": 9, "result": {"decision": "decline"}})
            proxy.send({"type": "answered", "seq": answer["seq"], "written": False})

        worker = Thread(target=lose)
        worker.start()
        result = self.client.command("approve", beta, {"approval_id": ticket["approval_id"]})
        worker.join(5)
        self.assertEqual(result.code, "undelivered")
        _wait(lambda: not self.client.console().approvals(beta))

    def test_a_proxy_lost_after_the_write_leaves_the_outcome_unknown(self):
        proxy = self.proxy()
        alpha, = self.open(proxy, "alpha")
        proxy.approval(7, "thread-alpha")
        ticket = self.ticket(alpha)

        def vanish():
            proxy.next(lambda envelope: envelope["type"] == "answer")
            proxy.close()

        worker = Thread(target=vanish)
        worker.start()
        result = self.client.command("approve", alpha, {"approval_id": ticket["approval_id"]})
        worker.join(5)
        self.assertEqual(result.code, "dispatch_failed")
        _wait(lambda: "alpha" not in self.sessions())

    def test_the_same_proxy_returns_to_its_sessions_and_nothing_is_sent_again(self):
        proxy = self.proxy()
        alpha, beta = self.open(proxy, "alpha", "beta")
        self.assertEqual(self.client.command("submit_prompt", alpha, {"text": "hello"}).code, "dispatched")
        proxy.next(_method("turn/start"))
        proxy.close()
        _wait(lambda: not self.sessions())

        back = self.proxy()
        # Only one thread is still open in the app.
        self.assertEqual(self.open(back, "alpha"), [alpha])
        time.sleep(0.4)
        self.assertEqual(self.sessions(), {"alpha": alpha})
        self.assertNotIn(beta, [key for key, view in self.client.console().sessions.items() if view.get("lifecycle") == "active"])
        back.quiet(_method("turn/start"))

        # Another app-server process is another set of sessions.
        back.close()
        _wait(lambda: not self.sessions())
        other = self.proxy(instance="b" * 32)
        fresh, = self.open(other, "alpha")
        self.assertNotEqual(fresh, alpha)

    def test_only_open_user_threads_in_one_directory_become_sessions(self):
        proxy = self.proxy()
        cwd = str(self.root / "alpha")
        proxy.thread("ephemeral", cwd, ephemeral=True)
        proxy.thread("subagent", cwd, threadSource="subagent")
        proxy.thread("child", cwd, parentThreadId="thread-alpha")
        proxy.thread("background", cwd, canAcceptDirectInput=False)
        proxy.thread("relative", "alpha")
        alpha, beta, gamma, delta = self.open(proxy, "alpha", "beta", "gamma", "delta")
        self.assertEqual(set(self.sessions()), {"alpha", "beta", "gamma", "delta"})

        # A request for a thread that is no session stays in the app.
        proxy.approval(3, "subagent")
        proxy.app({"id": 4, "method": "thread/unsubscribe", "params": {"threadId": "thread-alpha"}}, digest=True)
        proxy.codex({"method": "thread/closed", "params": {"threadId": "thread-beta"}})
        proxy.codex({"method": "thread/status/changed", "params": {"threadId": "thread-gamma", "status": {"type": "notLoaded"}}})
        proxy.app({"id": 5, "method": "turn/start", "params": {
            "threadId": "thread-delta", "environments": True}}, digest=True)
        _wait(lambda: not self.sessions())
        for key in (alpha, beta, gamma, delta):
            self.assertEqual(self.client.console().approvals(key), [])

        # A thread that left comes back when the app opens it again.
        proxy.thread("thread-delta", str(self.root / "else"))
        moved = _wait(lambda: self.sessions().get("else"))
        self.assertNotEqual(moved.session_id, delta.session_id)

    def test_sending_a_message_keeps_the_session_or_follows_it_to_its_new_directory(self):
        proxy = self.proxy()
        alpha, = self.open(proxy, "alpha")
        cwd = str(self.root / "alpha")
        for number, params in enumerate((
            {"environments": [{"cwd": cwd + "/"}]}, {"environments": []}, {"cwd": cwd}, {},
            {"runtimeWorkspaceRoots": [cwd, "/elsewhere"], "environments": [{"cwd": cwd}]},
        )):
            proxy.app({"id": number, "method": "turn/start", "params": {"threadId": "thread-alpha", **params}}, digest=True)
        time.sleep(0.4)
        self.assertEqual(self.sessions(), {"alpha": alpha})

        # A chat without a project gets its directory from its first message.
        proxy.app({"id": 9, "method": "turn/start", "params": {
            "threadId": "thread-alpha", "environments": [{"cwd": str(self.root / "first words")}]}}, digest=True)
        proxy.codex({"method": "turn/started", "params": {"threadId": "thread-alpha", "turn": {"id": "t1", "status": "inProgress"}}})
        proxy.codex({"method": "item/completed", "params": {"threadId": "thread-alpha", "turnId": "t1", "item": {
            "type": "userMessage", "id": "u1", "content": [{"type": "text", "text": "first words"}]}}})
        moved = _wait(lambda: self.sessions().get("first words"))
        self.assertNotEqual(moved.session_id, alpha.session_id)
        _wait(lambda: set(self.sessions()) == {"first words"})
        _wait(lambda: self.client.console().sessions[moved]["activity"] == "working")

    def test_a_windows_directory_has_several_spellings(self):
        known = "C:\\Users\\Li\\Proj"
        for other in ("c:\\users\\li\\proj", "C:/Users/Li/Proj", "C:\\Users\\Li\\Proj\\", "\\\\?\\C:\\Users\\Li\\Proj"):
            self.assertTrue(_same_directory(known, other), other)
        self.assertTrue(_same_directory("\\\\host\\share\\a", "\\\\?\\UNC\\HOST\\share\\a\\"))
        for left, right in ((known, known + "2"), (known, known + "\\sub"), ("/work/a", "/work/A"), ("/work/a\\b", "/work/a/b")):
            self.assertFalse(_same_directory(left, right), right)

    def test_a_second_host_and_a_peer_without_the_key_are_refused(self):
        with self.assertRaisesRegex(RuntimeError, "already runs"):
            CodexDesktopHost(self.bridge, self.host.endpoint, start_bridge=False).start()
        if not self.loopback:
            return
        endpoint = json.loads(self.host.endpoint.read_text())
        self.host.endpoint.write_text(json.dumps({**endpoint, "key": "00" * 32}))
        with self.assertRaises(OSError):
            local.connect_local(self.host.endpoint, 1)
        self.host.endpoint.write_text(json.dumps(endpoint))
        self.open(self.proxy(), "alpha")


class CodexDesktopHostLoopbackTests(CodexDesktopHostTests):
    """The same behaviour through the endpoint Windows uses."""

    loopback = True


if __name__ == "__main__":
    unittest.main()
