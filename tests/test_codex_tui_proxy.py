from __future__ import annotations

import base64
from concurrent.futures import Future
import hashlib
import json
from pathlib import Path
from queue import Empty, Queue
import socket
import struct
import tempfile
from threading import Event, Lock, Thread
import time
import unittest
from uuid import UUID

from deskhelm_codex_adapter import CodexTuiProxy, UnixWebSocketTransport
from deskhelm_codex_adapter.app_server_transport import WEBSOCKET_GUID
from deskhelm_codex_adapter.controls import ControlUndelivered
from deskhelm_codex_adapter.tui_channel import NativeTuiCallbacks, NativeTuiSender
from deskhelm_codex_adapter.tui_permissions import CodexLaunchPermissions
from deskhelm_protocol import ResolvedBy


class _FakeUpstreamServer:
    def __init__(self, socket_path: Path) -> None:
        self.socket_path = socket_path
        self.ready = Event()
        self.connected = Event()
        self.failure: list[BaseException] = []
        self._listener: socket.socket | None = None
        self._connections: list[socket.socket] = []
        self._connections_lock = Lock()
        self._send_lock = Lock()
        self._worker = Thread(target=self._accept, daemon=True)

    def start(self) -> None:
        self._worker.start()
        if not self.ready.wait(timeout=1):
            raise AssertionError("fake upstream did not start")

    def send(self, value: dict, connection_index: int = 0) -> None:
        connection = self._require_connection(connection_index)
        payload = json.dumps(value, separators=(",", ":")).encode("utf-8")
        with self._send_lock:
            connection.sendall(_server_frame(payload))

    def send_many(self, values: list[dict]) -> None:
        connection = self._require_connection()
        frames = bytearray()
        for value in values:
            payload = json.dumps(value, separators=(",", ":")).encode("utf-8")
            frames.extend(_server_frame(payload))
        with self._send_lock:
            connection.sendall(frames)

    def receive(
        self, timeout_seconds: float = 1.0, connection_index: int = 0
    ) -> dict | None:
        connection = self._require_connection(connection_index)
        connection.settimeout(timeout_seconds)
        try:
            return _read_client_json(connection)
        except TimeoutError:
            return None

    def close(self) -> None:
        with self._connections_lock:
            connections = tuple(self._connections)
            self._connections.clear()
        for connection in connections:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            connection.close()
        listener = self._listener
        self._listener = None
        if listener is not None:
            listener.close()
        self._worker.join(timeout=1)
        self.socket_path.unlink(missing_ok=True)

    def _accept(self) -> None:
        try:
            listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self._listener = listener
            listener.bind(str(self.socket_path))
            listener.listen(2)
            self.ready.set()
            while True:
                connection, _ = listener.accept()
                header = _read_until(connection, b"\r\n\r\n")
                key = _header_value(header, "Sec-WebSocket-Key")
                accept = base64.b64encode(
                    hashlib.sha1(
                        (key + WEBSOCKET_GUID).encode("ascii")
                    ).digest()
                ).decode("ascii")
                connection.sendall(
                    (
                        "HTTP/1.1 101 Switching Protocols\r\n"
                        "Upgrade: websocket\r\n"
                        "Connection: Upgrade\r\n"
                        f"Sec-WebSocket-Accept: {accept}\r\n"
                        "\r\n"
                    ).encode("ascii")
                )
                with self._connections_lock:
                    self._connections.append(connection)
                self.connected.set()
        except BaseException as error:
            if self._listener is not None:
                self.failure.append(error)
                self.connected.set()

    def _require_connection(self, connection_index: int = 0) -> socket.socket:
        if not self.connected.wait(timeout=1):
            raise AssertionError("proxy did not connect upstream")
        if self.failure:
            raise AssertionError("fake upstream failed") from self.failure[0]
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            with self._connections_lock:
                if len(self._connections) > connection_index:
                    return self._connections[connection_index]
            time.sleep(0.01)
        with self._connections_lock:
            connection_count = len(self._connections)
        if connection_count <= connection_index:
            raise AssertionError("fake upstream has no connection")
        raise AssertionError("fake upstream connection index is invalid")


class CodexTuiProxyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary_directory = tempfile.TemporaryDirectory()
        root = Path(self.temporary_directory.name)
        self.upstream = _FakeUpstreamServer(root / "upstream.sock")
        self.upstream.start()
        self.requests: Queue = Queue()
        self.resolved: Queue[tuple[str, ResolvedBy]] = Queue()
        self.resumed: Queue[str | None] = Queue()
        self.proxy = CodexTuiProxy(
            frontend_socket_path=root / "frontend.sock",
            upstream_socket_path=self.upstream.socket_path,
            connect_timeout_seconds=1,
        )
        self.proxy.start(
            self.requests.put,
            self._resolved,
            self.resumed.put,
        )
        self.tui = UnixWebSocketTransport(
            self.proxy.frontend_socket_path,
            connect_timeout_seconds=1,
        )
        self.tui.connect()
        self.assertTrue(self.upstream.connected.wait(timeout=1))

    def _resolved(self, token: str, by: ResolvedBy) -> None:
        self.resolved.put((token, by))

    def tearDown(self) -> None:
        self.tui.close()
        self.proxy.close()
        self.upstream.close()
        self.temporary_directory.cleanup()

    def test_large_inline_terminal_images_and_echo_preserve_the_connection(self):
        # 合成 Codex 0.180.0 数据帧，仅模拟载荷大小，不读取用户图片。
        data = base64.b64encode(bytes(4_627_994)).decode("ascii")
        images = [{"type": "image", "url": "data:image/jpeg;base64," + data}] * 2
        request = {"method": "turn/start", "id": 1, "params": {"threadId": "t", "input": images}}
        self.tui.send_message(request)
        self.assertTrue(self.upstream.receive(4) == request)
        echo = {"method": "item/completed", "params": {"threadId": "t", "turnId": "a",
                "item": {"type": "userMessage", "id": "u", "content": images}}}
        sender = Thread(target=self.upstream.send, args=(echo,), daemon=True)
        sender.start()
        self.assertTrue(self.tui.receive_message(5) == echo)
        sender.join(2)
        self.assertFalse(sender.is_alive())
        following = {"method": "thread/read", "id": 2, "params": {"threadId": "t"}}
        self.tui.send_message(following)
        self.assertEqual(self.upstream.receive(), following)

    def test_oversized_terminal_frame_is_rejected_before_reading_payload(self):
        connection = self.tui._require_socket()
        connection.settimeout(2)
        connection.sendall(bytes((0x81, 0xff)) + struct.pack("!Q", (16 << 20) + 1))
        self.assertEqual(connection.recv(1), b"")
        with self.assertRaises(ConnectionError):
            self.upstream.receive(2)

    def test_forwards_bidirectionally_and_routes_voice_decision_upstream(self) -> None:
        initialize = {"method": "initialize", "id": 1, "params": {}}
        self.tui.send_message(initialize)
        self.assertEqual(self.upstream.receive(), initialize)
        response = {"id": 1, "result": {"userAgent": "test"}}
        self.upstream.send(response)
        self.assertEqual(self.tui.receive_message(1), response)

        approval = _approval("approval-1")
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        request = self.requests.get(timeout=1)

        self.proxy.resolve_approval(request.token, "accept")

        self.assertEqual(
            self.upstream.receive(),
            {"id": "approval-1", "result": {"decision": "accept"}},
        )

    def test_auxiliary_session_picker_connection_keeps_primary_approvals_owned(self) -> None:
        picker = UnixWebSocketTransport(
            self.proxy.frontend_socket_path,
            connect_timeout_seconds=1,
        )
        self.addCleanup(picker.close)
        picker.connect()

        picker_request = {"method": "thread/list", "id": 2, "params": {}}
        picker.send_message(picker_request)
        self.assertEqual(
            self.upstream.receive(connection_index=1),
            picker_request,
        )
        picker_approval = _approval("picker-approval")
        self.upstream.send(picker_approval, connection_index=1)
        self.assertEqual(picker.receive_message(1), picker_approval)
        with self.assertRaises(Empty):
            self.requests.get(timeout=0.05)

        primary_approval = _approval("primary-approval")
        self.upstream.send(primary_approval)
        self.assertEqual(self.tui.receive_message(1), primary_approval)
        request = self.requests.get(timeout=1)
        self.assertEqual(request.rpc_id, "primary-approval")
        self.proxy.resolve_approval(request.token, "accept")
        self.assertEqual(
            self.upstream.receive(),
            {"id": "primary-approval", "result": {"decision": "accept"}},
        )

    def test_auxiliary_session_picker_reports_the_confirmed_thread(self) -> None:
        picker = UnixWebSocketTransport(
            self.proxy.frontend_socket_path,
            connect_timeout_seconds=1,
        )
        self.addCleanup(picker.close)
        picker.connect()
        resume = {
            "method": "thread/resume",
            "id": "picker-resume",
            "params": {"threadId": "thread-resumed"},
        }
        picker.send_message(resume)
        self.assertEqual(self.upstream.receive(connection_index=1), resume)
        response = {
            "id": "picker-resume",
            "result": {"thread": {"id": "thread-resumed"}},
        }
        self.upstream.send(response, connection_index=1)

        self.assertEqual(picker.receive_message(1), response)
        self.assertEqual(self.resumed.get(timeout=1), "thread-resumed")

    def test_native_selection_requires_its_successful_response(self) -> None:
        for request, result, selected in (
            ({"method": "thread/resume", "params": {"threadId": "missing"}},
             {"error": {"code": -32600}}, ""),
            ({"method": "thread/resume", "params": {"threadId": "expected"}},
             {"result": {"thread": {"id": "different"}}}, ""),
            ({"method": "thread/start", "params": {}},
             {"result": {"thread": {"id": "internal", "ephemeral": True}}}, ""),
            ({"method": "thread/start", "params": {}},
             {"result": {"thread": {"id": "new"}}}, "new"),
        ):
            request = {**request, "id": "selector"}
            response = {**result, "id": request["id"]}
            self.tui.send_message(request)
            self.assertEqual(self.upstream.receive(), request)
            self.upstream.send(response)
            self.assertEqual(self.tui.receive_message(1), response)
            if selected:
                self.assertEqual(self.resumed.get(timeout=1), selected)
            else:
                self.assertTrue(self.resumed.empty())

    def test_legacy_managed_resume_keeps_native_sandbox_and_checks_the_selected_policy(self) -> None:
        self.proxy.launch_permissions = CodexLaunchPermissions(Path("/workspace"), "read-only", legacy_sandbox=True)
        start = {"method": "thread/start", "id": 1, "params": {"permissions": ":danger-full-access"}}
        self.tui.send_message(start)
        self.assertEqual(self.upstream.receive(), {**start, "params": {
            "sandbox": "read-only", "approvalPolicy": "on-request", "approvalsReviewer": "user",
        }})
        response = {"id": 1, "result": {"thread": {"id": "other"}, "cwd": "/workspace",
                                        "sandbox": {"type": "dangerFullAccess"}, "approvalPolicy": "never"}}
        self.upstream.send(response)
        self.tui.receive_message(1)
        self.assertTrue(self.resumed.empty())

    def test_managed_start_applies_permissions_and_resume_preserves_compatible_permissions(self) -> None:
        self.proxy.launch_permissions = CodexLaunchPermissions(Path("/workspace"), "read-only")
        start = {"method": "thread/start", "id": 1, "params": {"model": "fixture", "sandbox": "danger-full-access"}}
        self.tui.send_message(start)
        self.assertEqual(self.upstream.receive(), {**start, "params": {
            "model": "fixture", "permissions": ":read-only", "approvalPolicy": "on-request", "approvalsReviewer": "user",
        }})
        selected = {"thread": {"id": "thread-b"}, "cwd": "/workspace", "runtimeWorkspaceRoots": ["/workspace"],
                    "sandbox": {"type": "readOnly", "networkAccess": False},
                    "approvalPolicy": "on-request", "approvalsReviewer": "user", "activePermissionProfile": None}
        self.upstream.send({"id": 1, "result": {**selected, "activePermissionProfile": {"id": ":read-only", "extends": None}}})
        self.assertIn("result", self.tui.receive_message(1))
        self.assertEqual(self.resumed.get(timeout=1), "thread-b")

        resume = {"method": "thread/resume", "id": 2, "params": {"threadId": "thread-b", "excludeTurns": True}}
        self.tui.send_message(resume)
        self.assertEqual(self.upstream.receive(), resume)
        response = {"id": 2, "result": selected}
        self.upstream.send(response)
        self.assertEqual(self.tui.receive_message(1), response)
        self.assertEqual(self.resumed.get(timeout=1), "thread-b")

    def test_paired_launch_names_only_the_first_verified_empty_start(self) -> None:
        self.proxy.launch_permissions = CodexLaunchPermissions(Path("/workspace"), "read-only")
        self.proxy.launch_thread_name = "DeskHelm · work"
        compatible = {"cwd": "/workspace", "runtimeWorkspaceRoots": ["/workspace"],
                      "sandbox": {"type": "readOnly", "networkAccess": False}, "approvalPolicy": "on-request",
                      "approvalsReviewer": "user", "activePermissionProfile": None}
        for request_id, (thread, overrides, should_name) in enumerate((
            ({"id": "wrong-workspace", "ephemeral": False, "turns": []}, {"cwd": "/other"}, False),
            ({"id": "internal", "ephemeral": True, "turns": []}, {}, False),
            ({"id": "fresh", "ephemeral": False, "turns": []}, {}, True),
            ({"id": "later", "ephemeral": False, "turns": []}, {}, False),
        ), 1):
            self.tui.send_message({"id": request_id, "method": "thread/start", "params": {}})
            self.assertEqual(self.upstream.receive()["method"], "thread/start")
            response = {"id": request_id, "result": {**compatible, **overrides, "thread": thread}}
            self.upstream.send(response)
            seen = self.tui.receive_message(1)
            if overrides:
                self.assertIn("error", seen)
            else:
                self.assertEqual(seen, response)
            if should_name:
                write = self.upstream.receive()
                self.assertEqual((write["method"], write["params"]), ("thread/name/set", {
                    "threadId": "fresh", "name": "DeskHelm · work",
                }))
                self.upstream.send({"id": write["id"], "result": {}})
                self.assertIsNone(self.tui.receive_message(0.1))
            else:
                self.assertIsNone(self.upstream.receive(0.1))

    def test_existing_first_selection_does_not_get_a_paired_launch_name(self) -> None:
        self.proxy.launch_permissions = CodexLaunchPermissions(Path("/workspace"), "read-only")
        self.proxy.launch_thread_name = "DeskHelm · work"
        compatible = {"cwd": "/workspace", "runtimeWorkspaceRoots": ["/workspace"],
                      "sandbox": {"type": "readOnly", "networkAccess": False}, "approvalPolicy": "on-request",
                      "approvalsReviewer": "user", "activePermissionProfile": None}
        for request_id, method, params, thread_id in (
            (1, "thread/resume", {"threadId": "existing"}, "existing"),
            (2, "thread/start", {}, "later"),
        ):
            self.tui.send_message({"id": request_id, "method": method, "params": params})
            self.assertEqual(self.upstream.receive()["method"], method)
            thread = {"id": thread_id, "ephemeral": False, "turns": []}
            response = {"id": request_id, "result": {**compatible, "thread": thread}}
            self.upstream.send(response)
            self.assertEqual(self.tui.receive_message(1), response)
            self.assertEqual(self.resumed.get(timeout=1), thread_id)
            self.assertIsNone(self.upstream.receive(0.1))

    def test_managed_resume_refuses_a_different_policy_without_confirming_selection(self) -> None:
        self.proxy.launch_permissions = CodexLaunchPermissions(Path("/workspace"), "workspace-write")
        workspace = {"type": "workspaceWrite", "writableRoots": [], "networkAccess": False,
                     "excludeTmpdirEnvVar": False, "excludeSlashTmp": False}
        compatible = {"thread": {"id": "thread-b"}, "cwd": "/workspace", "runtimeWorkspaceRoots": ["/workspace"],
                      "sandbox": workspace, "approvalPolicy": "on-request", "approvalsReviewer": "user",
                      "activePermissionProfile": {"id": ":workspace", "extends": None}}
        changes = (
            {"thread": {"id": "unexpected"}}, {"cwd": "/other"},
            {"runtimeWorkspaceRoots": ["/workspace", "/other"]}, {"activePermissionProfile": None},
            {"sandbox": {**workspace, "writableRoots": ["/other"]}}, {"sandbox": {**workspace, "networkAccess": True}},
            {"approvalPolicy": "never"}, {"approvalsReviewer": "autoReview"},
        )
        for request_id, change in enumerate(changes, 1):
            with self.subTest(change=change):
                resume = {"method": "thread/resume", "id": request_id, "params": {"threadId": "thread-b"}}
                self.tui.send_message(resume)
                self.assertEqual(self.upstream.receive(), resume)
                self.upstream.send({"id": request_id, "result": {**compatible, **change}})
                response = self.tui.receive_message(1)
                self.assertEqual(response["id"], request_id)
                self.assertIn("permissions do not match", response["error"]["message"])
                self.assertTrue(self.resumed.empty())

    def test_managed_resume_that_can_open_read_only_retires_the_current_selection(self) -> None:
        self.proxy.launch_permissions = CodexLaunchPermissions(Path("/workspace"), "read-only")
        cases = (
            ("thread/resume", {"error": {"code": -32600, "message": "thread not found"}}, False),
            ("thread/read", {"result": {"thread": {"id": "saved"}}}, False),
            ("thread/resume", {
                "error": {"code": -32600, "message": "thread saved already has an active writer"},
            }, True),
            ("thread/turns/list", {"result": {"data": [], "nextCursor": None}}, False),
            ("thread/resume", {
                "error": {"code": -32600, "message": "provider unavailable",
                          "data": {"type": "modelProviderNotConfigured", "modelProvider": "fixture"}},
            }, True),
        )
        for request_id, (method, payload, retires) in enumerate(cases, 1):
            with self.subTest(method=method, request_id=request_id):
                request = {"id": request_id, "method": method, "params": {"threadId": "saved"}}
                response = {"id": request_id, **payload}
                self.tui.send_message(request)
                self.assertEqual(self.upstream.receive(), request)
                self.upstream.send(response)
                self.assertEqual(self.tui.receive_message(1), response)
                if retires:
                    self.assertIsNone(self.resumed.get(timeout=1))
                else:
                    self.assertTrue(self.resumed.empty())

    def test_cancelled_remote_decision_leaves_the_original_tui_answerable(self) -> None:
        approval = _approval("old-approval")
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        request = self.requests.get(timeout=1)
        receipt = Future()
        receipt.cancel()
        self.proxy.resolve_approval(request.token, "accept", receipt=receipt)

        keyboard = {"id": "old-approval", "result": {"decision": "decline"}}
        self.tui.send_message(keyboard)
        self.assertEqual(self.upstream.receive(), keyboard)
        self.assertEqual(self.resolved.get(timeout=1), (request.token, ResolvedBy.NATIVE))

    def test_permissions_approval_grants_exact_subset_for_one_turn(self) -> None:
        permissions = {
            "network": {"enabled": True},
            "fileSystem": {
                "entries": [
                    {
                        "access": "write",
                        "path": {
                            "type": "special",
                            "value": {"kind": "project_roots", "subpath": None},
                        },
                    }
                ]
            },
        }
        approval = _permissions_approval("permissions-accept", permissions)
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        request = self.requests.get(timeout=1)

        self.proxy.resolve_approval(request.token, "accept")

        self.assertEqual(
            self.upstream.receive(),
            {
                "id": "permissions-accept",
                "result": {"permissions": permissions, "scope": "turn"},
            },
        )

        rejected = _permissions_approval(
            "permissions-decline",
            {"network": {"enabled": True}},
        )
        self.upstream.send(rejected)
        self.assertEqual(self.tui.receive_message(1), rejected)
        rejected_request = self.requests.get(timeout=1)

        self.proxy.resolve_approval(rejected_request.token, "decline")

        self.assertEqual(
            self.upstream.receive(),
            {
                "id": "permissions-decline",
                "result": {"permissions": {}, "scope": "turn"},
            },
        )

    def test_keyboard_decision_clears_proxy_approval(self) -> None:
        approval = _approval("approval-keyboard")
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        request = self.requests.get(timeout=1)
        response = {
            "id": "approval-keyboard",
            "result": {"decision": "decline"},
        }

        self.tui.send_message(response)

        self.assertEqual(self.upstream.receive(), response)
        self.assertEqual(self.resolved.get(timeout=1), (request.token, ResolvedBy.NATIVE))
        with self.assertRaisesRegex(RuntimeError, "no longer pending"):
            self.proxy.resolve_approval(request.token, "accept")

    def test_voice_first_suppresses_late_keyboard_response(self) -> None:
        approval = _approval("approval-race")
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        request = self.requests.get(timeout=1)
        self.proxy.resolve_approval(request.token, "decline")
        self.assertEqual(
            self.upstream.receive(),
            {"id": "approval-race", "result": {"decision": "decline"}},
        )

        self.tui.send_message(
            {"id": "approval-race", "result": {"decision": "accept"}}
        )

        self.assertIsNone(self.upstream.receive(0.15))

    def test_resolved_voice_approval_suppresses_late_tui_response_and_reuse(self) -> None:
        approval = _approval("approval-reused")
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        first_request = self.requests.get(timeout=1)
        self.proxy.resolve_approval(first_request.token, "accept")
        self.assertEqual(
            self.upstream.receive(),
            {"id": "approval-reused", "result": {"decision": "accept"}},
        )
        with self.assertRaises(Empty):
            self.resolved.get(timeout=0.05)
        resolved = {
            "method": "serverRequest/resolved",
            "params": {
                "threadId": "thread-manual",
                "requestId": "approval-reused",
            },
        }
        self.upstream.send(resolved)
        self.assertEqual(self.tui.receive_message(1), resolved)
        self.assertEqual(self.resolved.get(timeout=1), (first_request.token, ResolvedBy.DESKHELM))

        self.tui.send_message(
            {"id": "approval-reused", "result": {"decision": "decline"}}
        )

        self.assertIsNone(self.upstream.receive(0.15))
        with self.assertRaises(Empty):
            self.resolved.get(timeout=0.05)
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        second_request = self.requests.get(timeout=1)
        self.assertNotEqual(second_request.token, first_request.token)
        self.proxy.resolve_approval(second_request.token, "decline")
        self.assertEqual(
            self.upstream.receive(),
            {"id": "approval-reused", "result": {"decision": "decline"}},
        )

    def test_disconnect_resolves_all_proxy_owned_approvals(self) -> None:
        approval = _approval("approval-disconnect")
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        request = self.requests.get(timeout=1)

        self.tui.close()

        self.assertEqual(self.resolved.get(timeout=1), (request.token, ResolvedBy.CANCELLED))
        with self.assertRaisesRegex(RuntimeError, "no longer pending"):
            self.proxy.resolve_approval(request.token, "accept")

    def test_vendor_resolution_without_an_observed_answer_does_not_claim_a_keyboard_decision(self) -> None:
        approval = _approval("approval-withdrawn")
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        request = self.requests.get(timeout=1)
        resolved = {
            "method": "serverRequest/resolved",
            "params": {"threadId": "thread-manual", "requestId": "approval-withdrawn"},
        }
        self.upstream.send(resolved)
        self.assertEqual(self.tui.receive_message(1), resolved)
        self.assertEqual(self.resolved.get(timeout=1), (request.token, ResolvedBy.CANCELLED))

    def test_mobile_expiry_sends_no_answer_and_leaves_keyboard_actionable(self) -> None:
        self.proxy.approval_timeout_ms = 30
        approval = _approval("approval-expires")
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        request = self.requests.get(timeout=1)

        self.assertEqual(self.resolved.get(timeout=1), (request.token, ResolvedBy.EXPIRED))
        with self.assertRaisesRegex(RuntimeError, "no longer pending"):
            self.proxy.resolve_approval(request.token, "accept")
        self.assertIsNone(self.upstream.receive(0.05))

        keyboard = {"id": "approval-expires", "result": {"decision": "decline"}}
        self.tui.send_message(keyboard)
        self.assertEqual(self.upstream.receive(), keyboard)
        with self.assertRaises(Empty):
            self.resolved.get(timeout=0.05)

    def test_capacity_keeps_additional_approval_keyboard_actionable(self) -> None:
        self.tui.close()
        self.proxy.close()
        self.upstream.close()
        self.upstream = _FakeUpstreamServer(
            Path(self.temporary_directory.name) / "bounded-upstream.sock"
        )
        self.upstream.start()
        self.proxy = CodexTuiProxy(
            frontend_socket_path=Path(self.temporary_directory.name)
            / "bounded.sock",
            upstream_socket_path=self.upstream.socket_path,
            connect_timeout_seconds=1,
            max_pending_approvals=1,
        )
        self.proxy.start(
            self.requests.put,
            self._resolved,
            self.resumed.put,
        )
        self.tui = UnixWebSocketTransport(
            self.proxy.frontend_socket_path,
            connect_timeout_seconds=1,
        )
        self.tui.connect()
        self.assertTrue(self.upstream.connected.wait(timeout=1))

        first = _approval("approval-first")
        second = _approval("approval-second")
        self.upstream.send(first)
        self.assertEqual(self.tui.receive_message(1), first)
        self.requests.get(timeout=1)
        self.upstream.send(second)
        self.assertEqual(self.tui.receive_message(1), second)

        with self.assertRaises(Empty):
            self.requests.get(timeout=0.05)
        response = {
            "id": "approval-second",
            "result": {"decision": "accept"},
        }
        self.tui.send_message(response)
        self.assertEqual(self.upstream.receive(), response)

    def test_burst_notifications_apply_backpressure_without_disconnect(self) -> None:
        self.tui.close()
        self.proxy.close()
        self.upstream.close()
        self.upstream = _FakeUpstreamServer(
            Path(self.temporary_directory.name) / "burst-upstream.sock"
        )
        self.upstream.start()
        self.proxy = CodexTuiProxy(
            frontend_socket_path=Path(self.temporary_directory.name)
            / "burst-frontend.sock",
            upstream_socket_path=self.upstream.socket_path,
            connect_timeout_seconds=1,
            max_queued_events=1,
        )
        self.proxy.start(
            self.requests.put,
            self._resolved,
            self.resumed.put,
        )
        self.tui = UnixWebSocketTransport(
            self.proxy.frontend_socket_path,
            connect_timeout_seconds=1,
        )
        self.tui.connect()
        self.assertTrue(self.upstream.connected.wait(timeout=1))
        approval = _approval("approval-during-burst")
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        approval_request = self.requests.get(timeout=1)
        notifications = [
            {
                "method": "item/agentMessage/delta",
                "params": {
                    "sequence": sequence,
                    "delta": "x" * 4096,
                },
            }
            for sequence in range(128)
        ]

        send_failures: list[BaseException] = []

        def send_notifications() -> None:
            try:
                self.upstream.send_many(notifications)
            except BaseException as error:
                send_failures.append(error)

        sender = Thread(target=send_notifications, daemon=True)
        sender.start()
        time.sleep(0.05)
        self.proxy.resolve_approval(approval_request.token, "accept")

        received = [self.tui.receive_message(2) for _ in notifications]
        sender.join(timeout=2)
        self.assertFalse(sender.is_alive())
        self.assertEqual(send_failures, [])
        self.assertEqual(received, notifications)
        self.assertEqual(
            self.upstream.receive(),
            {
                "id": "approval-during-burst",
                "result": {"decision": "accept"},
            },
        )
        ping = {"method": "thread/list", "id": 91, "params": {}}
        self.tui.send_message(ping)
        self.assertEqual(self.upstream.receive(), ping)


class _NativeProxyFixture(unittest.TestCase):
    workspace: Path | None = None
    timeout = 1.0
    permissions: CodexLaunchPermissions | None = None

    def setUp(self) -> None:
        temporary_directory = tempfile.TemporaryDirectory()
        self.addCleanup(temporary_directory.cleanup)
        root = Path(temporary_directory.name)
        self.upstream = _FakeUpstreamServer(root / "upstream.sock")
        self.upstream.start()
        self.addCleanup(self.upstream.close)
        self.selections: Queue[dict | None] = Queue()
        self.received: Queue[dict] = Queue()
        self.outbound: Queue[dict] = Queue()
        self.undelivered: Queue[dict] = Queue()
        self.approvals: Queue = Queue()
        self.resolved: Queue = Queue()
        self.proxy = CodexTuiProxy(
            root / "frontend.sock", self.upstream.socket_path,
            launch_permissions=self.permissions,
            native_callbacks=NativeTuiCallbacks(self._on_selection, self.received.put, self._flush),
            native_workspace=self.workspace, connect_timeout_seconds=self.timeout,
        )
        self.proxy.start(self.approvals.put, lambda *resolution: self.resolved.put(resolution), self._unexpected_selection)
        self.addCleanup(self.proxy.close)
        self.tui = self._connect_tui()

    def _connect_tui(self) -> UnixWebSocketTransport:
        tui = UnixWebSocketTransport(self.proxy.frontend_socket_path, connect_timeout_seconds=1)
        tui.connect()
        self.addCleanup(tui.close)
        return tui

    def _unexpected_selection(self, thread_id: str | None) -> None:
        self.received.put({"unexpected selection": thread_id})

    def _on_selection(self, result: dict | None) -> bool:
        self.selections.put(result)
        return result is not None

    def _flush(self, sender: NativeTuiSender) -> None:
        try:
            message = self.outbound.get_nowait()
        except Empty:
            return
        try:
            sender.send_message(message)
        except ControlUndelivered:
            self.undelivered.put(message)

    def _select(self, request_id: int, thread_id: str, connection_index: int = 0) -> None:
        request = {"id": request_id, "method": "thread/start", "params": {"cwd": "/workspace", "permissions": ":read-only"}}
        self.tui.send_message(request)
        self.assertEqual(self.upstream.receive(connection_index=connection_index), request)
        result = {"cwd": "/workspace", "thread": {"id": thread_id, "ephemeral": False, "threadSource": "user"}}
        response = {"id": request_id, "result": result}
        self.upstream.send(response, connection_index=connection_index)
        self.assertEqual(self.tui.receive_message(1), response)
        self.assertEqual(self.selections.get(timeout=1), result)

    def _read_metadata(self, thread_id: str, connection_index: int = 0) -> str:
        read = self.upstream.receive(connection_index=connection_index)
        self.assertIsInstance(read["id"], str)
        self.assertEqual(read["method"], "thread/read")
        self.assertEqual(read["params"], {"threadId": thread_id, "includeTurns": False})
        return read["id"]


class NativeCodexTuiProxyTests(_NativeProxyFixture):
    def test_questions_use_the_original_rpc_once_and_leave_secrets_in_the_tui(self):
        self._select(1, "thread-a")
        params = {"threadId": "thread-a", "turnId": "turn", "questions": [
            {"id": "color", "question": "Color?", "options": [{"label": "red"}]},
            {"id": "why", "question": "Why?", "options": None},
        ]}
        request = {"method": "item/tool/requestUserInput", "id": 20, "params": params}
        self.upstream.send(request)
        self.assertEqual(self.tui.receive_message(1), request)
        ticket = self.approvals.get(timeout=1)
        with self.assertRaises(ControlUndelivered):
            self.proxy.resolve_approval(ticket.token, "accept")
        with self.assertRaises(ControlUndelivered):
            self.proxy.resolve_input(ticket.token, {"color": ("red",)})
        self.proxy.resolve_input(ticket.token, {"color": ("red",), "why": ("I like it",)})
        response = {"id": 20, "result": {"answers": {
            "color": {"answers": ["red"]}, "why": {"answers": ["I like it"]},
        }}}
        self.assertEqual(self.upstream.receive(), response)
        resolved = {"method": "serverRequest/resolved", "params": {"threadId": "thread-a", "requestId": 20}}
        self.upstream.send(resolved)
        self.assertEqual(self.tui.receive_message(1), resolved)
        self.tui.send_message(response)
        self.assertIsNone(self.upstream.receive(timeout_seconds=0.1))

        request["id"] = 21
        params["questions"][1]["isSecret"] = True
        self.upstream.send(request)
        self.assertEqual(self.tui.receive_message(1), request)
        with self.assertRaises(Empty):
            self.approvals.get(timeout=0.1)

    def test_shares_native_connection_and_routes_colliding_rpc_ids(self) -> None:
        initialize = {"id": 1, "method": "initialize", "params": {"clientInfo": {"name": "codex-tui"}}}
        self.tui.send_message(initialize)
        self.assertEqual(self.upstream.receive(), initialize)
        initialize_response = {"id": 1, "result": {"userAgent": "codex-tui"}}
        self.upstream.send(initialize_response)
        self.assertEqual(self.tui.receive_message(1), initialize_response)
        self._select(2, "thread-a")
        self.assertIsNone(self.upstream.receive(timeout_seconds=0.05))

        operator_turn = {"id": 3, "method": "turn/start", "params": {"threadId": "thread-a", "input": []}}
        self.outbound.put(operator_turn)
        sent = self.upstream.receive()
        self.assertIsInstance(sent["id"], str)
        self.assertEqual({**sent, "id": 3}, operator_turn)

        native_request = {"id": sent["id"], "method": "model/list", "params": {}}
        self.tui.send_message(native_request)
        native_wire = self.upstream.receive()
        self.assertNotEqual(native_wire["id"], sent["id"])
        self.assertEqual({**native_wire, "id": sent["id"]}, native_request)
        self.upstream.send({"id": sent["id"], "result": {"turn": "operator"}})
        self.upstream.send({"id": native_wire["id"], "result": {"models": []}})
        self.assertEqual(self.tui.receive_message(1), {"id": sent["id"], "result": {"models": []}})
        self.assertEqual(self.received.get(timeout=1), {"id": 3, "result": {"turn": "operator"}})

        for thread_id in ("another-thread", "thread-a"):
            event = {"method": "turn/started", "params": {"threadId": thread_id, "turn": {"id": "turn"}}}
            self.upstream.send(event)
            self.assertEqual(self.tui.receive_message(1), event)
        self.assertEqual(self.received.get(timeout=1), event)
        self.assertTrue(self.received.empty())

        for thread_id in ("another-thread", "thread-a"):
            event = {"method": "thread/settings/updated", "params": {
                "threadId": thread_id, "threadSettings": {"model": "gpt-6-luna", "effort": "low"},
            }}
            self.upstream.send(event)
            self.assertEqual(self.tui.receive_message(1), event)
        self.assertEqual(self.received.get(timeout=1), event)
        self.assertTrue(self.received.empty())

        unloaded = {"method": "thread/status/changed", "params": {"threadId": "thread-a", "status": {"type": "notLoaded"}}}
        self.upstream.send(unloaded)
        self.assertEqual(self.tui.receive_message(1), unloaded)
        self.assertIsNone(self.selections.get(timeout=1))

        self._select(4, "thread-a")
        native_turn = {"id": 5, "method": "turn/start", "params": {"threadId": "thread-a", "cwd": "/workspace", "input": []}}
        self.tui.send_message(native_turn)
        self.assertEqual(self.upstream.receive(), native_turn)
        self.assertTrue(self.selections.empty())
        changed_workspace = {**native_turn, "id": 6, "params": {**native_turn["params"], "cwd": "/different"}}
        self.tui.send_message(changed_workspace)
        self.assertEqual(self.upstream.receive(), changed_workspace)
        self.assertIsNone(self.selections.get(timeout=1))

    def test_cutover_blocks_stale_effects_and_leaves_keyboard_approval_available(self) -> None:
        self._select(1, "thread-a")
        old_read = {"id": 2, "method": "thread/read", "params": {"threadId": "thread-a", "includeTurns": False}}
        self.outbound.put(old_read)
        sent = self.upstream.receive()
        approval = _approval("thread-a-approval")
        approval["params"]["threadId"] = "thread-a"
        self.upstream.send(approval)
        self.assertEqual(self.tui.receive_message(1), approval)
        pending = self.approvals.get(timeout=1)

        resume = {"id": 4, "method": "thread/resume", "params": {"threadId": "thread-b"}}
        self.tui.send_message(resume)
        self.assertEqual(self.upstream.receive(), resume)
        self.assertIsNone(self.selections.get(timeout=1))
        self.assertEqual(self.resolved.get(timeout=1), (pending.token, ResolvedBy.CANCELLED))
        with self.assertRaises(ControlUndelivered):
            self.proxy.resolve_approval(pending.token, "accept")
        native_answer = {"id": approval["id"], "result": {"decision": "decline"}}
        self.tui.send_message(native_answer)
        self.assertEqual(self.upstream.receive(), native_answer)

        self.upstream.send({"id": sent["id"], "result": {"thread": {"id": "thread-a"}}})
        resumed = {"id": 4, "result": {"thread": {"id": "thread-b", "ephemeral": False}}}
        self.upstream.send(resumed)
        self.assertEqual(self.tui.receive_message(1), resumed)
        self.assertEqual(self.selections.get(timeout=1), resumed["result"])
        self.assertTrue(self.received.empty())
        self.outbound.put(old_read)
        self.assertEqual(self.undelivered.get(timeout=1), old_read)
        overridden_permissions = {"id": 5, "method": "turn/start", "params": {"threadId": "thread-b", "input": [], "approvalPolicy": "never"}}
        self.outbound.put(overridden_permissions)
        self.assertEqual(self.undelivered.get(timeout=1), overridden_permissions)
        self.assertIsNone(self.upstream.receive(timeout_seconds=0.05))

    def test_picker_background_and_overlapping_selections_never_take_control(self) -> None:
        self._select(1, "thread-a")
        picker = self._connect_tui()
        for tui, connection_index, request_id in ((picker, 1, 1), (self.tui, 0, "tui-dynamic-task")):
            request = {"id": request_id, "method": "thread/resume", "params": {"threadId": "background"}}
            response = {"id": request_id, "result": {"thread": {"id": "background", "ephemeral": False}}}
            tui.send_message(request)
            self.assertEqual(self.upstream.receive(connection_index=connection_index), request)
            self.upstream.send(response, connection_index=connection_index)
            self.assertEqual(tui.receive_message(1), response)
        self.assertTrue(self.selections.empty())

        for request_id, thread_id in ((2, "thread-b"), (3, "thread-c")):
            request = {"id": request_id, "method": "thread/resume", "params": {"threadId": thread_id}}
            self.tui.send_message(request)
            self.assertEqual(self.upstream.receive(), request)
        self.assertIsNone(self.selections.get(timeout=1))
        for request_id, thread_id in ((3, "thread-c"), (2, "thread-b")):
            response = {"id": request_id, "result": {"thread": {"id": thread_id, "ephemeral": False}}}
            self.upstream.send(response)
            self.assertEqual(self.tui.receive_message(1), response)
        self.assertTrue(self.selections.empty())
        self._select(4, "thread-d")
        self.tui.close()
        self.assertIsNone(self.selections.get(timeout=1))


class NativeCodexWorkspaceTests(_NativeProxyFixture):
    workspace = Path("/workspace")
    timeout = 0.35

    def test_same_workspace_passes_the_original_resume_and_fences_old_writes(self) -> None:
        self._select(1, "thread-a")
        request = {"id": 2, "method": "thread/resume", "params": {
            "threadId": "thread-b", "cwd": "/workspace", "excludeTurns": True, "permissions": ":read-only",
        }}
        self.tui.send_message(request)
        read_id = self._read_metadata("thread-b")
        self.assertTrue(self.selections.empty())
        old_turn = {"id": 8, "method": "turn/start", "params": {"threadId": "thread-a", "input": []}}
        self.outbound.put(old_turn)
        self.assertIsNone(self.upstream.receive(timeout_seconds=0.05))
        self.upstream.send({"id": read_id, "result": {"thread": {"id": "thread-b", "cwd": "/workspace"}}})
        self.assertEqual(self.upstream.receive(), request)
        self.assertIsNone(self.selections.get(timeout=1))
        response = {"id": 2, "result": {"thread": {"id": "thread-b", "cwd": "/workspace"}}}
        self.upstream.send(response)
        self.assertEqual(self.tui.receive_message(1), response)
        self.assertEqual(self.selections.get(timeout=1), response["result"])
        self.assertEqual(self.undelivered.get(timeout=1), old_turn)
        self.assertIsNone(self.upstream.receive(timeout_seconds=0.05))

    def test_cross_workspace_refusal_keeps_native_and_operator_on_the_original_thread(self) -> None:
        self._select(1, "thread-a")
        request = {"id": 2, "method": "thread/resume", "params": {"threadId": "outside", "cwd": "/workspace"}}
        self.tui.send_message(request)
        read_id = self._read_metadata("outside")
        old_turn = {"id": 8, "method": "turn/start", "params": {"threadId": "thread-a", "input": []}}
        self.outbound.put(old_turn)
        self.assertIsNone(self.upstream.receive(timeout_seconds=0.05))
        self.upstream.send({"id": read_id, "result": {"thread": {"id": "outside", "cwd": "/other"}}})
        reply = self.tui.receive_message(1)
        self.assertEqual(reply["id"], 2)
        self.assertIn("native codex resume", reply["error"]["message"])
        forwarded = self.upstream.receive()
        self.assertEqual({**forwarded, "id": 8}, old_turn)
        self.assertTrue(self.selections.empty())

    def test_auxiliary_picker_reads_work_and_its_fork_is_verified_before_forwarding(self) -> None:
        self._select(1, "thread-a")
        picker = self._connect_tui()
        picker_read = {"id": 1, "method": "thread/list", "params": {}}
        picker.send_message(picker_read)
        self.assertEqual(self.upstream.receive(connection_index=1), picker_read)
        listed = {"id": 1, "result": {"data": []}}
        self.upstream.send(listed, connection_index=1)
        self.assertEqual(picker.receive_message(1), listed)

        fork = {"id": 2, "method": "thread/fork", "params": {"threadId": "thread-b"}}
        picker.send_message(fork)
        read_id = self._read_metadata("thread-b", connection_index=1)
        self.upstream.send({"id": read_id, "result": {"thread": {"id": "thread-b", "cwd": "/workspace"}}}, connection_index=1)
        self.assertEqual(self.upstream.receive(connection_index=1), fork)
        self.assertTrue(self.selections.empty())

    def test_metadata_timeout_duplicate_and_alternate_history_cannot_release_a_request(self) -> None:
        self._select(1, "thread-a")
        for request_id, overrides in ((2, {"history": []}), (3, {"path": "/other/rollout.jsonl"})):
            request = {"id": request_id, "method": "thread/resume", "params": {"threadId": "thread-b", **overrides}}
            self.tui.send_message(request)
            self.assertEqual(self.tui.receive_message(1)["id"], request_id)
            self.assertIsNone(self.upstream.receive(timeout_seconds=0.03))

        request = {"id": 4, "method": "thread/resume", "params": {"threadId": "thread-b"}}
        self.tui.send_message(request)
        read_id = self._read_metadata("thread-b")
        self.tui.send_message(request)
        self.tui.send_message({**request, "id": 5})
        busy = self.tui.receive_message(1)
        self.assertEqual(busy["id"], 5)
        self.assertIn("error", busy)
        timeout = self.tui.receive_message(1)
        self.assertEqual(timeout["id"], 4)
        self.assertIn("error", timeout)
        self.upstream.send({"id": read_id, "result": {"thread": {"id": "thread-b", "cwd": "/workspace"}}})
        self.assertIsNone(self.upstream.receive(timeout_seconds=0.05))
        self.assertIsNone(self.tui.receive_message(0.05))
        self.assertTrue(self.selections.empty())


class NativeCodexStartupResumeTests(_NativeProxyFixture):
    workspace = Path("/workspace")
    target = UUID("018f0000-0000-7000-8000-000000000001")

    def setUp(self) -> None:
        super().setUp()
        self.fallbacks: Queue[UUID] = Queue()
        self.proxy.fallback_startup_resume = self.fallbacks.put

    def _resume(self, request_id: int, cwd: str) -> dict:
        thread_id = str(self.target)
        request = {"id": request_id, "method": "thread/resume", "params": {
            "threadId": thread_id, "cwd": "/workspace", "model": "fixture", "excludeTurns": True,
        }}
        self.tui.send_message(request)
        read_id = self._read_metadata(thread_id)
        self.upstream.send({"id": read_id, "result": {"thread": {"id": thread_id, "cwd": cwd}}})
        return request

    def test_startup_cross_workspace_hands_the_selected_uuid_back_before_resume(self) -> None:
        self._resume(1, "/other/workspace")
        self.assertEqual(self.fallbacks.get(timeout=1), self.target)
        turn = {"id": 2, "method": "turn/start", "params": {"threadId": str(self.target), "input": []}}
        self.tui.send_message(turn)
        self.assertIsNone(self.upstream.receive(timeout_seconds=0.05))
        self.assertTrue(self.selections.empty())
        self.assertIsNone(self.tui.receive_message(0.05))

    def test_startup_same_workspace_forwards_the_original_resume_and_disarms_fallback(self) -> None:
        request = self._resume(1, "/workspace")
        self.assertEqual(self.upstream.receive(), request)
        result = {"cwd": "/workspace", "thread": {"id": str(self.target), "ephemeral": False}}
        response = {"id": 1, "result": result}
        self.upstream.send(response)
        self.assertEqual(self.tui.receive_message(1), response)
        self.assertEqual(self.selections.get(timeout=1), result)

        self._resume(2, "/other/workspace")
        self.assertIn("error", self.tui.receive_message(1))
        self.assertTrue(self.fallbacks.empty())
        self.assertIsNone(self.upstream.receive(timeout_seconds=0.05))

    def test_startup_picker_releases_the_primary_channel_to_an_overlapping_connection(self) -> None:
        picker = self.tui
        listing = {"id": 1, "method": "thread/list", "params": {}}
        picker.send_message(listing)
        self.assertEqual(self.upstream.receive(), listing)
        conversation = self._connect_tui()
        request = {"id": 2, "method": "thread/resume", "params": {"threadId": str(self.target)}}
        conversation.send_message(request)
        picker.close()
        read_id = self._read_metadata(str(self.target), connection_index=1)
        thread = {"id": str(self.target), "cwd": "/workspace", "ephemeral": False}
        self.upstream.send({"id": read_id, "result": {"thread": thread}}, connection_index=1)
        self.assertEqual(self.upstream.receive(connection_index=1), request)
        result = {"thread": thread, "cwd": "/workspace"}
        response = {"id": 2, "result": result}
        self.upstream.send(response, connection_index=1)
        self.assertEqual(conversation.receive_message(1), response)
        self.assertEqual(self.selections.get(timeout=1), result)

    def test_startup_with_an_already_forwarded_turn_refuses_cross_workspace_handoff(self) -> None:
        turn = {"id": 1, "method": "turn/start", "params": {"threadId": str(self.target), "input": []}}
        self.tui.send_message(turn)
        self.assertEqual(self.upstream.receive(), turn)
        self._resume(2, "/other/workspace")
        self.assertIn("error", self.tui.receive_message(1))
        self.assertTrue(self.fallbacks.empty())
        self.assertIsNone(self.upstream.receive(timeout_seconds=0.05))


class NativeCodexYoloTests(_NativeProxyFixture):
    workspace = Path("/workspace")
    permissions = CodexLaunchPermissions(workspace, "danger-full-access", native_defaults=True)

    def _start_yolo(self) -> dict:
        params = {"cwd": "/workspace", "model": "fixture", "sandbox": "read-only", "approvalsReviewer": "autoReview"}
        request = {"id": 1, "method": "thread/start", "params": params}
        self.tui.send_message(request)
        expected = {**params, "permissions": ":danger-full-access", "approvalPolicy": "never"}
        del expected["sandbox"]
        self.assertEqual(self.upstream.receive(), {**request, "params": expected})
        return {
            "cwd": "/workspace", "runtimeWorkspaceRoots": ["/workspace"],
            "thread": {"id": "thread-a", "cwd": "/workspace", "ephemeral": False},
            "sandbox": {"type": "dangerFullAccess"}, "approvalPolicy": "never",
            "approvalsReviewer": "autoReview",
            "activePermissionProfile": {"id": ":danger-full-access", "extends": None},
        }

    def test_yolo_start_checks_effective_policy_before_binding(self) -> None:
        result = self._start_yolo()
        mismatched = {**result, "approvalPolicy": "on-request"}
        self.upstream.send({"id": 1, "result": mismatched})
        response = self.tui.receive_message(1)
        self.assertEqual(response["id"], 1)
        self.assertIn("do not match this --yolo launch", response["error"]["message"])
        self.assertTrue(self.selections.empty())

    def test_yolo_fences_policy_changes_from_a_native_turn(self) -> None:
        result = self._start_yolo()
        self.upstream.send({"id": 1, "result": result})
        self.assertEqual(self.tui.receive_message(1)["result"], result)
        self.assertEqual(self.selections.get(timeout=1), result)
        native = {"id": 2, "method": "turn/start", "params": {
            "threadId": "thread-a", "input": [], "approvalPolicy": "on-request", "permissions": ":workspace",
        }}
        self.tui.send_message(native)
        self.assertEqual(self.upstream.receive(), native)
        self.assertIsNone(self.selections.get(timeout=1))

    def test_yolo_fences_a_native_permission_selection_but_keeps_the_same_policy(self) -> None:
        result = self._start_yolo()
        self.upstream.send({"id": 1, "result": result})
        self.assertEqual(self.tui.receive_message(1)["result"], result)
        self.assertEqual(self.selections.get(timeout=1), result)
        params = {"threadId": "thread-a", "approvalPolicy": "never", "permissions": ":danger-full-access"}
        native = {"id": 2, "method": "thread/settings/update", "params": params}
        self.tui.send_message(native)
        self.assertEqual(self.upstream.receive(), native)
        self.assertTrue(self.selections.empty())
        changed = {**native, "id": 3, "params": {**params, "permissions": ":workspace"}}
        self.tui.send_message(changed)
        self.assertEqual(self.upstream.receive(), changed)
        self.assertIsNone(self.selections.get(timeout=1))

    def test_yolo_resume_and_fork_use_saved_permissions(self) -> None:
        result = self._start_yolo()
        self.upstream.send({"id": 1, "result": result})
        self.assertEqual(self.tui.receive_message(1)["result"], result)
        self.assertEqual(self.selections.get(timeout=1), result)
        for request_id, method in ((2, "thread/resume"), (3, "thread/fork")):
            with self.subTest(method=method):
                request = {"id": request_id, "method": method, "params": {"threadId": "thread-b"}}
                self.tui.send_message(request)
                read_id = self._read_metadata("thread-b")
                source = {"id": "thread-b", "cwd": "/workspace", "ephemeral": False}
                self.upstream.send({"id": read_id, "result": {"thread": source}})
                self.assertEqual(self.upstream.receive(), request)
                selected = {**result, "thread": source}
                if method == "thread/fork":
                    selected = {
                        **selected, "thread": {**source, "id": "thread-c"},
                        "sandbox": {"type": "readOnly", "networkAccess": False},
                        "activePermissionProfile": None,
                    }
                response = {"id": request_id, "result": selected}
                self.upstream.send(response)
                self.assertIsNone(self.selections.get(timeout=1))
                reply = self.tui.receive_message(1)
                if method == "thread/resume":
                    self.assertEqual(reply, response)
                    self.assertEqual(self.selections.get(timeout=1), selected)
                else:
                    self.assertEqual(reply["id"], request_id)
                    self.assertIn("do not match this --yolo launch", reply["error"]["message"])
                    self.assertTrue(self.selections.empty())


def _approval(request_id: str) -> dict:
    return {
        "method": "item/commandExecution/requestApproval",
        "id": request_id,
        "params": {
            "threadId": "thread-manual",
            "turnId": "turn-manual",
            "itemId": "item-private",
            "command": "private command",
        },
    }


def _permissions_approval(request_id: str, permissions: dict) -> dict:
    return {
        "method": "item/permissions/requestApproval",
        "id": request_id,
        "params": {
            "threadId": "thread-manual",
            "turnId": "turn-manual",
            "itemId": "item-permissions",
            "startedAtMs": 1,
            "cwd": "/private/project",
            "reason": "private permission reason",
            "permissions": permissions,
        },
    }


def _read_until(connection: socket.socket, marker: bytes) -> bytes:
    value = bytearray()
    while marker not in value:
        chunk = connection.recv(4096)
        if not chunk:
            raise ConnectionError("connection closed")
        value.extend(chunk)
    return bytes(value)


def _header_value(header: bytes, name: str) -> str:
    prefix = name.lower() + ":"
    for line in header.decode("ascii").split("\r\n"):
        if line.lower().startswith(prefix):
            return line.split(":", 1)[1].strip()
    raise AssertionError(f"missing {name}")


def _server_frame(payload: bytes) -> bytes:
    length = len(payload)
    if length < 126:
        header = bytes((0x81, length))
    elif length <= 0xFFFF:
        header = bytes((0x81, 126)) + struct.pack("!H", length)
    else:
        header = bytes((0x81, 127)) + struct.pack("!Q", length)
    return header + payload


def _read_client_json(connection: socket.socket) -> dict:
    first, second = _read_exact(connection, 2)
    if first & 0x0F != 0x1 or not second & 0x80:
        raise AssertionError("client did not send a masked text frame")
    length = second & 0x7F
    if length == 126:
        length = struct.unpack("!H", _read_exact(connection, 2))[0]
    elif length == 127:
        length = struct.unpack("!Q", _read_exact(connection, 8))[0]
    mask = _read_exact(connection, 4)
    payload = _read_exact(connection, length)
    decoded = bytes(
        value ^ mask[index % 4] for index, value in enumerate(payload)
    )
    return json.loads(decoded.decode("utf-8"))


def _read_exact(connection: socket.socket, count: int) -> bytes:
    value = bytearray()
    while len(value) < count:
        chunk = connection.recv(count - len(value))
        if not chunk:
            raise ConnectionError("connection closed")
        value.extend(chunk)
    return bytes(value)


if __name__ == "__main__":
    unittest.main()
