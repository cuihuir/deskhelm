"""The connection service over the local endpoint that Windows uses (ADR 0079), exercised on this platform."""

from __future__ import annotations

from argparse import Namespace
import json
import os
from pathlib import Path
import signal
import socket
from threading import Event, Thread
import time
import unittest
from unittest.mock import Mock, patch

from deskhelm_cli import codex_desktop, serve_control
from deskhelm_cli.manager import Manager
from deskhelm_cli.serve_control import _Lines, _endpoint, _host
from deskhelm_cli.serve_manage import REPLY_LIMIT, REQUEST_LIMIT
from deskhelm_cli.windows_net import Adapter, choose
from deskhelm_protocol import local
from tests.test_serve_manage import _Isolated

_WINDOWS = ("relays", "roots", "discovery", "terminal")


class LineTests(unittest.TestCase):
    def setUp(self):
        left, right = socket.socketpair()
        self.addCleanup(left.close)
        self.addCleanup(right.close)
        left.settimeout(2)
        right.settimeout(2)
        self.raw, self.lines = left, _Lines(right)

    def test_messages_sent_together_arrive_one_at_a_time(self):
        self.raw.sendall(b'{"id": 1}\n{"id": 2}\n')
        self.assertEqual(self.lines.recv(REQUEST_LIMIT + 1), b'{"id": 1}')
        self.assertEqual(self.lines.recv(REQUEST_LIMIT + 1), b'{"id": 2}')

    def test_a_notice_with_line_breaks_stays_one_message(self):
        sender = _Lines(self.raw)
        self.assertEqual(sender.send("error web: 端口已占用\nlan: 已跳过".encode()), len("error web: 端口已占用\nlan: 已跳过".encode()))
        sender.send(b'{"id": 3, "result": {}}')
        self.assertEqual(self.lines.recv(REPLY_LIMIT + 1).decode(), "error web: 端口已占用\nlan: 已跳过")
        self.assertEqual(self.lines.recv(REPLY_LIMIT + 1), b'{"id": 3, "result": {}}')

    def test_a_long_message_is_cut_at_the_limit_and_a_closed_peer_reads_empty(self):
        self.raw.sendall(b"x" * 64 + b"\n")
        self.assertEqual(len(self.lines.recv(17)), 17)
        self.raw.sendall(b'{"half"')
        self.raw.close()
        self.assertEqual(_Lines(self.lines._peer).recv(REQUEST_LIMIT + 1)[:1], b"x")
        self.assertEqual(self.lines.recv(REQUEST_LIMIT + 1), b"")


def host_processes(bridge: Path) -> list[int]:
    found = []
    for entry in Path("/proc").glob("[0-9]*/cmdline"):
        try:
            argv = entry.read_bytes().split(b"\0")
        except OSError:
            continue
        if b"deskhelm_codex_adapter.desktop_host" in argv and os.fsencode(bridge) in argv:
            found.append(int(entry.parent.name))
    return found


class EndpointServiceTests(_Isolated):
    def setUp(self):
        # Before the Bridge starts, so that it serves the same kind of endpoint.
        self.enterContext(patch.object(local, "LOOPBACK", True))
        super().setUp()
        self.enterContext(patch.object(serve_control, "_spawn", self.spawn))
        self.enterContext(patch("deskhelm_cli.pair._lan_addresses", return_value={}))
        self.manager = Manager(self.path, lan_port=0)
        self.addCleanup(self.manager.close)
        self.addCleanup(self.call, "stop", check=False)

    def spawn(self, config: bytes) -> Mock:
        """The detached service as a thread of this process."""
        args = Namespace(**json.loads(config))
        args.socket = Path(args.socket)
        stop = Event()
        thread = Thread(target=_host, args=(args, stop), daemon=True)
        thread.start()
        self.addCleanup(thread.join, 10)
        self.addCleanup(stop.set)
        return Mock(poll=lambda: None if thread.is_alive() else 0, wait=thread.join)

    def call(self, method, *, check=True, manager=None, **params):
        answer = json.loads((manager or self.manager).handle({"id": 7, "method": method, "params": params}))
        if check:
            self.assertNotIn("error", answer)
            return answer["result"]
        return answer.get("error", {}).get("code")

    def test_start_reattach_and_stop_over_the_endpoint(self):
        self.assertEqual(self.call("state")["service"], "stopped")
        self.assertEqual(self.call("status", check=False), "service_stopped")
        self.call("start")
        state = self.call("state")
        self.assertEqual((state["service"], state["bridge"]), ("running", True))
        self.assertTrue(state["connections"]["web"]["running"])
        endpoint = json.loads(_endpoint(self.path).read_text())
        self.assertEqual(set(endpoint), {"port", "key"})

        # A second window shares the service. Starting again changes nothing.
        other = Manager(self.path, lan_port=0)
        self.addCleanup(other.close)
        self.call("start", manager=other)
        self.assertEqual(json.loads(_endpoint(self.path).read_text()), endpoint)
        self.assertEqual(self.call("sessions", manager=other), {"connected": True, "total": 0, "sessions": []})
        self.assertEqual(self.call("nonsense", check=False), "unknown_method")

        # Another service for this Bridge leaves at once, and the first keeps serving.
        _host(Namespace(socket=self.path), Event())
        self.assertEqual(self.call("state")["service"], "running")

        self.manager.close()
        self.assertEqual(self.call("state")["service"], "running")
        self.call("stop")
        self.assertFalse(_endpoint(self.path).exists())
        self.assertEqual(self.call("state", manager=other)["service"], "stopped")
        self.call("start")
        self.assertEqual(self.call("state")["service"], "running")

    def test_a_peer_without_the_key_is_refused_and_the_service_keeps_serving(self):
        self.call("start")
        port = json.loads(_endpoint(self.path).read_text())["port"]
        with socket.create_connection(("127.0.0.1", port), 2) as impostor:
            impostor.sendall(b"\0" * 32)
            impostor.settimeout(3)
            answer = impostor.recv(64)
            impostor.sendall(b"\0" * 32 + b'{"id": 1, "method": "stop"}\n')
            self.assertEqual(len(answer), 64)
            try:
                rest = impostor.recv(64)
            except ConnectionResetError:
                rest = b""
            self.assertEqual(rest, b"")
        self.assertEqual(self.call("state")["service"], "running")

    def test_an_endpoint_file_left_by_a_crash_reads_as_stopped_and_is_replaced(self):
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            stale = unused.getsockname()[1]
        endpoint = _endpoint(self.path)
        endpoint.parent.mkdir(parents=True, exist_ok=True)
        for body in (json.dumps({"port": stale, "key": "00" * 32}), "not json"):
            endpoint.write_text(body)
            self.assertEqual(self.call("state")["service"], "stopped")
        self.call("start")
        self.assertEqual(self.call("state")["service"], "running")
        self.assertNotEqual(json.loads(endpoint.read_text())["port"], stale)

    def test_the_codex_host_starts_with_the_service_and_is_found_by_its_lock(self):
        with patch.object(codex_desktop, "supported", return_value=True), \
                patch("deskhelm_cli.discovery.SUPPORTED", False), \
                patch.object(serve_control, "default_socket_path", return_value=self.path):
            self.manager.default = True
            self.assertEqual(self.call("state")["codex_host"], False)
            with patch.object(codex_desktop.subprocess, "Popen", wraps=codex_desktop.subprocess.Popen) as spawned:
                self.call("start")
                self.call("start")
                processes = [c for c in spawned.call_args_list if "deskhelm_codex_adapter.desktop_host" in c.args[0]]
                self.assertEqual(len(processes), 1)
            self.assertEqual(self.call("state")["codex_host"], True)
            for pid in host_processes(self.path):
                os.kill(pid, signal.SIGTERM)
            deadline = time.monotonic() + 5
            while codex_desktop.running() and time.monotonic() < deadline:
                time.sleep(0.05)
            self.assertEqual(self.call("state")["codex_host"], False)

    def test_absent_features_are_reported_and_refused_not_offered(self):
        for module in ("manager", "serve_manage", "serve_roots", "serve_relays"):
            self.enterContext(patch(f"deskhelm_cli.{module}.missing", return_value=_WINDOWS))
        self.assertEqual(self.call("state")["unsupported"], list(_WINDOWS))
        self.call("start")
        state = self.call("state")
        self.assertEqual(state["unsupported"], list(_WINDOWS))
        connections = state["connections"]
        self.assertEqual((connections["unsupported"], connections["relays"], connections["roots"]), (list(_WINDOWS), [], []))
        for method, params in (("relay_connect", {"name": ""}), ("relay_disable", {"name": ""}),
                               ("root_add", {"path": str(self.project)}), ("root_remove", {"name": "work", "key": "1:1"})):
            self.assertEqual(self.call(method, check=False, **params), "unsupported")
        self.assertEqual(self.call("status")["roots"], [])
        self.call("remote_pause")
        self.assertTrue(self.call("status")["paused"])
        self.call("remote_resume")
        self.assertFalse(self.call("status")["paused"])


class WindowsAddressTests(unittest.TestCase):
    def test_only_connected_wifi_and_ethernet_with_a_gateway_are_offered(self):
        adapters = [
            Adapter("Wi-Fi", "Intel(R) Wi-Fi 6 AX201", 71, True, True, ("192.168.1.5", "169.254.3.4")),
            Adapter("以太网", "Realtek PCIe GbE Family Controller", 6, True, True, ("10.1.2.3",)),
            Adapter("vEthernet (WSL)", "Hyper-V Virtual Ethernet Adapter", 6, True, False, ("172.20.0.1",)),
            Adapter("vEthernet (Default Switch)", "Hyper-V Virtual Ethernet Adapter #2", 6, True, True, ("172.21.0.1",)),
            Adapter("Ethernet 3", "TAP-Windows Adapter V9", 6, True, True, ("10.8.0.2",)),
            Adapter("VMware Network Adapter VMnet8", "VMware Virtual Ethernet Adapter", 6, True, False, ("192.168.80.1",)),
            Adapter("Work", "WireGuard Tunnel", 53, True, True, ("10.9.0.2",)),
            Adapter("Ethernet 2", "Intel(R) I219-V", 6, False, True, ("192.168.9.9",)),
            Adapter("Ethernet 4", "Intel(R) I225-V", 6, True, True, ("8.8.8.8",)),
            Adapter("Loopback", "Software Loopback Interface 1", 24, True, False, ("127.0.0.1",)),
        ]
        self.assertEqual(choose(adapters), {"192.168.1.5": "Wi-Fi", "10.1.2.3": "以太网"})
        self.assertEqual(choose([]), {})


if __name__ == "__main__":
    unittest.main()
