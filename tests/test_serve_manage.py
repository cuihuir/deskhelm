"""The desktop manager's structured interface to a real, isolated connection service (ADR 0077)."""

from __future__ import annotations

from argparse import Namespace
from contextlib import ExitStack, closing, redirect_stdout
import http.client
import io
import json
import os
from pathlib import Path
import socket
import ssl
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
import time
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlsplit

from deskhelm_cli import manager as manager_module
from deskhelm_cli.link import relay_launcher
from deskhelm_cli.manager import Manager
from deskhelm_cli.pair import PairingView
from deskhelm_cli.serve import _Console, _failure
from deskhelm_cli.serve_control import _address
from deskhelm_cli.serve_manage import MAX_CLIENTS, REQUEST_LIMIT, Management
from deskhelm_core.server import BridgeServer
from deskhelm_web.http import default_web_token_path
from deskhelm_web.lan import LanSurface
from deskhelm_web.preferences import save_web_port, web_port_path
from tests.test_serve_reopen import _Terminal

_ROUTES = {"192.168.77.2": "eth0", "10.77.0.2": "wlan0"}


class _Isolated(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.root), "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_STATE_HOME": str(self.root / "state"), "XDG_RUNTIME_DIR": str(self.root / "run"),
        }))
        self.path = self.root / "bridge.sock"
        self.project = self.root / "project"
        self.project.mkdir()
        save_web_port(web_port_path(self.path), 0)
        bridge = BridgeServer(self.path)
        bridge.start()
        self.addCleanup(bridge.close)


class ManagerTests(_Isolated):
    def setUp(self):
        super().setUp()
        self.manager = Manager(self.path, lan_port=0)
        self.addCleanup(self.manager.close)
        self.addCleanup(self.call, "stop", check=False)

    def call(self, method, *, check=True, manager=None, **params):
        answer = json.loads((manager or self.manager).handle({"id": 7, "method": method, "params": params}))
        self.assertEqual(answer["id"], 7)
        if check:
            self.assertNotIn("error", answer)
            return answer["result"]
        return answer.get("error", {}).get("code")

    def start(self, addresses=None, **params):
        with patch("deskhelm_cli.pair._lan_addresses", return_value=addresses or {}):
            return self.call("start", **params)

    def test_start_status_directories_and_stop_need_no_terminal(self):
        state = self.call("state")
        self.assertEqual((state["service"], state["bridge"], state["connections"]), ("stopped", True, None))
        self.assertEqual(self.call("root_add", check=False, path=str(self.project)), "service_stopped")
        self.start()
        state = self.call("state")
        self.assertEqual((state["service"], state["bridge"], state["discovery"]), ("running", True, None))
        connections = state["connections"]
        self.assertTrue(connections["web"]["running"])
        self.assertFalse(connections["lan"]["running"])
        self.assertIn("局域网", connections["lan"]["message"])
        self.assertNotIn(default_web_token_path().read_text().strip(), json.dumps(state))
        self.assertEqual(self.call("sessions"), {"connected": True, "total": 0, "sessions": []})

        (self.root / "alias").symlink_to(self.project)
        self.assertEqual(self.call("root_add", check=False, path=str(self.root / "alias")), "failed")
        self.assertEqual(self.call("root_add", check=False, path="project"), "failed")
        self.call("root_add", path=str(self.project))
        self.assertEqual(self.call("root_add", check=False, path=str(self.project)), "failed")
        [root] = self.call("status")["roots"]
        self.assertEqual((root["name"], root["path"]), ("work", str(self.project)))
        saved = web_port_path(self.path).with_name("serve-roots.json")
        self.assertEqual(saved.stat().st_mode & 0o777, 0o600)
        self.assertEqual(self.call("root_remove", check=False, name="work", key="1:1"), "stale")
        self.call("root_remove", name="work", key=root["key"])
        self.assertEqual(self.call("status")["roots"], [])

        # Closing the manager leaves the service running; stop ends it.
        self.manager.close()
        self.assertEqual(self.call("state")["service"], "running")
        self.call("stop")
        self.assertEqual(self.call("state")["service"], "stopped")
        self.start()
        self.assertEqual(self.call("state")["service"], "running")

    def test_several_lan_addresses_are_returned_for_a_choice_and_nothing_starts(self):
        with patch("deskhelm_cli.pair._lan_addresses", return_value=_ROUTES):
            for params in ({}, {"host": "192.168.1.1"}):
                answer = json.loads(self.manager.handle({"id": 1, "method": "start", "params": params}))
                self.assertEqual(answer["error"]["code"], "choose_lan")
                self.assertEqual(answer["error"]["addresses"][1], {"address": "10.77.0.2", "interface": "wlan0"})
                self.assertEqual(self.call("state")["service"], "stopped")
            args = []
            with patch.object(manager_module, "_open", side_effect=lambda options, choose: args.append(
                    (options.no_lan, choose(self.path))) or (Mock(), None)), \
                    patch.object(self.manager, "_status", return_value={"bridge": True}):
                self.call("start", host="10.77.0.2")
                self.manager.service = None
                web_port_path(self.path).with_name("lan-host").write_text("10.77.0.2\n")
                self.call("start")
            self.manager.service = None
            self.assertEqual(args, [(False, ("10.77.0.2", True)), (False, ("10.77.0.2", False))])
            web_port_path(self.path).with_name("lan-host").unlink()
            self.call("start", skip_lan=True)
            self.assertIn("跳过", self.call("status")["lan"]["message"])

    def test_terminal_menu_and_manager_share_the_service_without_taking_over(self):
        self.start()
        terminal = _Terminal(self.path)
        self.addCleanup(terminal.close)
        terminal.until("> ")
        terminal.enter("7")
        self.assertIn("确认授权".encode(), terminal.enter("1"))
        # A confirmation made on the old list must not remove the new grant.
        self.call("root_add", path=str(self.project))
        self.assertIn("已授权".encode(), terminal.until("> "))
        terminal.enter("0")
        self.assertEqual([root["path"] for root in self.call("status")["roots"]], [str(self.project)])
        self.assertIsNone(terminal.process.poll())
        [root] = self.call("status")["roots"]
        self.call("root_remove", name="work", key=root["key"])
        self.assertIn("未授权".encode(), terminal.until("> "))
        self.assertEqual(terminal.stop(), 0)
        self.assertEqual(self.call("state")["service"], "stopped")

    def test_stop_from_the_manager_closes_the_terminal_menu_cleanly(self):
        self.start()
        terminal = _Terminal(self.path)
        self.addCleanup(terminal.close)
        terminal.until("> ")
        self.call("stop")
        terminal.until("已停止连接服务")
        self.assertEqual(terminal.process.wait(timeout=5), 0)

    def test_one_time_sign_in_works_once_and_is_not_the_token(self):
        self.start()
        url = urlsplit(self.call("web_sign_in")["url"])
        token = default_web_token_path().read_text().strip()
        self.assertNotIn(token, url.query)

        def visit():
            with closing(http.client.HTTPConnection("127.0.0.1", url.port, timeout=3)) as client:
                client.request("GET", f"/?{url.query}")
                response = client.getresponse()
                return response.status, response.getheader("Set-Cookie", "")

        status, cookie = visit()
        self.assertEqual(status, 303)
        self.assertIn(token, cookie)
        self.assertEqual(visit()[0], 401)

    def test_malformed_oversized_and_unknown_requests_leave_the_service_running(self):
        self.start()
        for data in (b"{", b"[]", b"[1,2,3,4]", b'{"a":1,"b":2,"c":3,"d":4}' + b" " * REQUEST_LIMIT):
            with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as peer:
                peer.settimeout(5)
                peer.connect(_address(self.path))
                peer.send(data)
                self.assertEqual(peer.recv(1024), b"")
        self.assertEqual(self.call("unlisted", check=False), "unknown_method")
        self.assertEqual(self.call("root_add", check=False), "invalid_request")
        self.assertEqual(self.call("relay_connect", check=False, name="../other"), "failed")
        self.assertEqual(self.call("root_add", check=False, path="x" * REQUEST_LIMIT), "too_large")
        others = [Manager(self.path, lan_port=0) for _ in range(MAX_CLIENTS)]
        for other in others:
            self.addCleanup(other.close)
        for other in others[:-1]:
            self.call("status", manager=other)
        self.assertEqual(self.call("status", check=False, manager=others[-1]), "busy")
        others[0].close()
        others[-1].close()
        self.call("status", manager=others[-1])

    def test_an_old_or_silent_service_is_reported_and_never_replaced(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as listener:
            listener.bind(_address(self.path))
            listener.listen(4)
            listener.settimeout(5)

            def refuse():
                for _ in range(2):
                    peer, _ = listener.accept()
                    peer.recv(1024)
                    peer.close()

            worker = Thread(target=refuse)
            worker.start()
            state = self.call("state")
            worker.join()
            self.assertEqual(state["service"], "failed")
            self.assertIn("旧版本", state["message"])

    def test_process_speaks_json_lines_and_ends_with_its_input(self):
        requests = b'{"id":1,"method":"state"}\n{"id":2,"method":"status"}\n'
        result = subprocess.run([sys.executable, "-m", "deskhelm_cli", "_manager", "--socket", str(self.path)],
                                input=requests, capture_output=True, timeout=15)
        answers = [json.loads(line) for line in result.stdout.splitlines()]
        self.assertEqual((result.returncode, result.stderr), (0, b""))
        self.assertEqual(answers[0]["result"]["service"], "stopped")
        self.assertEqual(answers[1]["error"]["code"], "service_stopped")

    def test_login_startup_is_offered_only_for_the_default_bridge(self):
        self.assertEqual(self.call("autostart"), {"autostart": "other_bridge"})
        self.assertEqual(self.call("autostart", check=False, enabled=True), "invalid_request")
        self.manager.default = True
        with patch("deskhelm_cli.startup._systemctl", side_effect=["enabled", "disabled", RuntimeError("no bus")]):
            self.assertEqual([self.call("autostart")["autostart"] for _ in range(3)], ["on", "off", "unavailable"])
        with patch("deskhelm_cli.startup._configure") as configure, \
                patch("deskhelm_cli.startup._systemctl", return_value="enabled"):
            self.assertEqual(self.call("autostart", enabled=True), {"autostart": "on"})
            configure.assert_called_once_with(True)


@unittest.skipUnless(shutil.which("openssl") and ssl.HAS_TLSv1_3, "OpenSSL with TLS 1.3 is required")
class PairingTests(_Isolated):
    """The real console and listeners. Only the LAN address and SSH are substituted."""

    def setUp(self):
        super().setUp()
        for name, host in (("", "8.8.8.8"), ("east", "9.9.9.9")):
            script = relay_launcher().parent / name / "connect"
            script.parent.mkdir(parents=True, exist_ok=True)
            script.write_text(f"#!/bin/sh\nexec {sys.executable} -m deskhelm_cli link --relay {host} --port 8443 "
                              "--ssh-port 2222 --identity id --known-hosts hosts\n")
            script.chmod(0o700)
        self.enterContext(patch("deskhelm_cli.pair.normalize_lan_host", side_effect=str))
        self.enterContext(patch("deskhelm_web.lan.normalize_lan_host", side_effect=str))
        self.tunnels = []
        self.enterContext(patch("deskhelm_cli.serve_relays.SshTunnel", side_effect=self._tunnel))
        self.console = _Console()
        services = self.enterContext(ExitStack())
        self.console.start(Namespace(socket=self.path, host="127.0.0.1", no_lan=False, no_relay=False, web_port=0,
                                     lan_port=0, launch_project=[], launch_root=[]), services)
        self.management = Management(self.console, self.path, _failure)
        self.client, self.peer = self._pair()
        self.addCleanup(self.management.close)

    def _pair(self):
        client, peer = socket.socketpair(type=socket.SOCK_SEQPACKET)
        self.addCleanup(client.close)
        client.settimeout(5)
        return client, peer

    def _tunnel(self, *_):
        self.tunnels.append(Mock(connected=True))
        self.tunnels[-1].connect.return_value = True
        return self.tunnels[-1]

    def call(self, method, *, peer=None, **params):
        client, server = peer or (self.client, self.peer)
        self.management.serve(server, {"id": 1, "method": method, "params": params})
        answer = json.loads(client.recv(131072))
        return answer.get("result", answer.get("error"))

    def relay(self, name):
        return next(view for view in self.call("status")["relays"] if view["name"] == name)

    def test_gateways_connect_and_disable_with_the_saved_choice(self):
        self.assertTrue(self.console.relays.forwards[""].ready.wait(2))
        self.assertEqual(self.relay("")["state"], "connected")
        self.assertEqual((self.relay("east")["state"], self.relay("east")["enabled"]), ("disabled", False))
        self.call("relay_connect", name="east")
        self.assertTrue(self.console.relays.forwards["east"].ready.wait(2))
        self.assertEqual(self.relay("east")["address"], "9.9.9.9:8443")
        self.call("relay_disable", name="")
        self.tunnels[0].close.assert_called_once()
        self.assertEqual(self.relay("")["state"], "disabled")
        saved = web_port_path(self.path).with_name("serve-relays.json")
        self.assertEqual(json.loads(saved.read_text()), {"": False, "east": True})
        self.assertEqual(self.call("pair_issue", target="relay", name="")["code"], "unavailable")
        with patch("deskhelm_cli.serve_relays.saved_relay", side_effect=RuntimeError("invalid launcher")):
            self.assertEqual(self.call("relay_connect", name="")["state"], "error")
        self.assertEqual(self.call("relay_connect", name="")["enabled"], True)
        # A gateway waiting to reconnect can be tried again at once.
        forward = self.console.relays.forwards["east"]
        self.tunnels[1].connect.return_value = False
        self.tunnels[1].connected = False
        deadline = time.monotonic() + 3
        while forward.ready.is_set() and time.monotonic() < deadline:
            time.sleep(.02)
        self.assertEqual(self.relay("east")["state"], "connecting")
        self.call("relay_connect", name="east")
        self.assertIsNot(self.console.relays.forwards["east"], forward)

    def test_pausing_closes_remote_listeners_and_keeps_pairings_and_choices(self):
        relays = self.console.relays
        self.assertTrue(relays.forwards[""].ready.wait(2))
        lan = self.console.lan
        _, device = lan._credentials.enroll(parse_qs(urlsplit(self.call("pair_issue", target="lan")["uri"]).query)["code"][0])
        self.call("pair_issue", target="lan")
        # A phone's open stream ends too, not only new connections.
        phone = socket.create_connection((lan.host, lan.port), timeout=5)
        self.addCleanup(phone.close)
        with redirect_stdout(io.StringIO()):
            self.console._switch("lan")

        self.assertEqual(self.call("remote_pause"), {})
        self.assertEqual(self.call("remote_pause"), {})
        self.assertEqual(phone.recv(1), b"")
        with self.assertRaises(OSError):
            socket.create_connection((lan.host, lan.port), timeout=1)
        self.tunnels[0].close.assert_called_once()
        self.assertEqual((self.console.page, self.console.qr), ("web", None))
        status = self.call("status")
        self.assertTrue(status["paused"] and status["web"]["running"])
        self.assertEqual((status["lan"]["running"], status["lan"]["message"]), (False, "已暂停"))
        self.assertEqual([(view["state"], view["enabled"]) for view in status["relays"]],
                         [("paused", True), ("disabled", False)])
        self.assertNotEqual(self.call("pair_status"), {"state": "pending"})
        self.assertEqual(self.call("pair_issue", target="lan")["code"], "unavailable")
        self.assertIn("暂停", self.call("relay_connect", name="east")["message"])
        self.assertFalse(self.relay("east")["enabled"])

        # A restarted service stays paused until the user resumes.
        with ExitStack() as services:
            again = _Console()
            again.start(Namespace(**vars(self.console.args) | {"web_port": 0}), services)
            self.assertEqual((again.paused, again.lan, again.relays.forwards), (True, None, {}))

        with redirect_stdout(io.StringIO()) as output:
            self.console._show()
            self.assertIn("恢复远程访问", output.getvalue())
            self.console._command("8")
        self.assertTrue(relays.forwards[""].ready.wait(2))
        self.assertNotIn("east", relays.forwards)
        status = self.call("status")
        self.assertFalse(status["paused"])
        self.assertEqual(status["lan"]["devices"], [device])
        self.assertFalse(self.console.pause_path.exists())

    def test_a_pause_that_cannot_be_saved_still_disconnects_and_says_so(self):
        with patch("deskhelm_cli.serve.save_preference", side_effect=OSError("disk full")):
            self.assertIn("未能保存", self.call("remote_pause")["message"])
        self.assertTrue(self.call("status")["paused"])
        self.assertIsNone(self.console.lan)
        self.call("remote_resume")
        self.assertIsNotNone(self.console.lan)

    def test_pairing_expiry_use_replacement_and_departure_end_only_that_code(self):
        lan = self.console.lan
        offer = self.call("pair_issue", target="lan")
        self.assertEqual(offer["expires_in"], 120)
        self.assertAlmostEqual(offer["expires_at"] / 1000, time.time() + 120, delta=5)
        code = parse_qs(urlsplit(offer["uri"]).query)["code"][0]
        self.assertEqual(self.call("pair_status"), {"state": "pending"})
        self.assertNotIn(code, json.dumps(self.call("status")))
        _, device = lan._credentials.enroll(code)
        self.assertEqual(self.call("pair_status"), {"state": "used"})
        self.assertEqual(self.call("status")["lan"]["devices"], [device])

        self.call("pair_issue", target="lan")
        with patch("deskhelm_cli.pair._display"), redirect_stdout(io.StringIO()):
            view = PairingView(lan, "局域网")
            # The terminal's newer code ends this one; leaving here keeps the terminal's.
            self.assertEqual(self.call("pair_status"), {"state": "inactive"})
            self.call("pair_clear")
            self.assertEqual(lan.pairing_status(), "pending")
            newer = self.call("pair_issue", target="lan")
            view.update()
            self.assertEqual(view.overlay, "已失效")
            view.close()
        self.assertEqual(self.call("pair_status"), {"state": "pending"})
        self.client.close()
        self.management.serve(self.peer, None)
        self.assertIsNone(lan._credentials.enroll(parse_qs(urlsplit(newer["uri"]).query)["code"][0]))

        other = self._pair()
        self.assertEqual(self.call("device_revoke", peer=other, target="lan", device_id=device), {"revoked": True})
        self.assertEqual(self.call("device_revoke", peer=other, target="lan", device_id=device), {"revoked": False})
        self.assertIsInstance(lan, LanSurface)


if __name__ == "__main__":
    unittest.main()
