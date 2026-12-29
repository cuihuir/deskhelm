"""Shared operator entry point. No network outside localhost or real SSH credentials."""

from argparse import Namespace
from contextlib import ExitStack, redirect_stdout
import io
import json
import os
from pathlib import Path
import pty
import select
import shlex
import shutil
import socket
import ssl
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, PropertyMock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

from deskhelm_cli.link import relay_launcher, saved_relay
from deskhelm_cli.pair import PAIR_CONTROLS, _OCTANTS, _choose_host, _display, _lan_addresses, _qr_rows, menu, start_lan
from deskhelm_cli.serve import _Console, _PAIR_CONTROLS
from deskhelm_core.server import BridgeServer
from deskhelm_web.lan import LanSurface, PAIR_CODE_LIFETIME_SECONDS
from deskhelm_web.preferences import web_port_path


class ServeTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_STATE_HOME": str(self.root / "state"),
            "XDG_RUNTIME_DIR": str(self.root / "run"),
        }))
        self.socket = self.root / "bridge.sock"
        self.projects = self.root / "projects"
        (self.projects / "子目录").mkdir(parents=True)
        self.args = Namespace(socket=self.socket, host=None, no_lan=False, no_relay=False,
                              web_port=0, lan_port=0, launch_project=[f"one={self.root}"],
                              launch_root=[f"work={self.projects}"])

    def _launcher(self, name="", host="8.8.8.8"):
        script = relay_launcher().parent / name / "connect"
        script.parent.mkdir(parents=True, exist_ok=True)
        script.write_text(
            '#!/bin/sh\nset -eu\ncd "$XDG_CONFIG_HOME"\n'
            f'exec {shlex.quote(sys.executable)} -m deskhelm_cli link --relay {host} --port 8443 '
            '--ssh-port 2222 --identity "test identity" --known-hosts test-hosts '
            '--launch-root ignored=/ --socket /ignored.sock\n'
        )
        script.chmod(0o700)
        return script

    def test_saved_launcher_resolves_relative_paths_without_forwarding_its_grants(self):
        self.assertIsNone(saved_relay())
        script = self._launcher()
        config = saved_relay()
        self.assertEqual((config.port, config.ssh_port), (8443, 2222))
        self.assertEqual(config.identity, str(self.root / "config" / "test identity"))
        self.assertEqual(config.known_hosts, str(self.root / "config" / "test-hosts"))
        script.chmod(0o722)
        with self.assertRaisesRegex(RuntimeError, "权限"):
            saved_relay()
        script.chmod(0o700)
        script.write_text("#!/bin/sh\nexit 0\n")
        with self.assertRaisesRegex(RuntimeError, "deskhelm link"):
            saved_relay()

    def test_multiple_routes_choose_once_per_bridge_and_reprompt_if_the_address_disappears(self):
        routes = [
            {"dst": "default", "dev": "eth0", "prefsrc": "10.0.0.1"},
            {"dst": "default", "dev": "wlan0", "prefsrc": "192.168.1.2"},
            {"dst": "192.168.1.0/24", "dev": "wlan0", "prefsrc": "192.168.1.2"},
            {"dst": "10.2.0.0/24", "dev": "other", "prefsrc": "10.2.0.1"},
            {"dst": "default", "dev": "vpn", "prefsrc": "198.18.0.1"},
        ]
        path = web_port_path(self.socket).with_name("lan-host")
        with patch("deskhelm_cli.pair.subprocess.check_output", return_value=json.dumps(routes)) as table, \
                patch("deskhelm_cli.pair.LanSurface") as lan, redirect_stdout(io.StringIO()):
            self.assertEqual(_lan_addresses(), {"10.0.0.1": "eth0", "192.168.1.2": "wlan0"})
            with patch("builtins.input", side_effect=["", "9", "2"]):
                start_lan(self.socket, None, 8767, [], [])
            self.assertEqual(lan.call_args.kwargs["host"], "192.168.1.2")
            self.assertEqual(path.stat().st_mode & 0o777, 0o600)
            with patch("builtins.input", side_effect=AssertionError):
                start_lan(self.socket, None, 8767, [], [])
                self.assertEqual(_choose_host(self.socket), ("192.168.1.2", False))
            self.assertEqual(lan.call_args.kwargs["host"], "192.168.1.2")
            table.return_value = json.dumps(routes[:1])
            with patch("builtins.input", return_value="0"):
                self.assertIsNone(start_lan(self.socket, None, 8767, [], []))
            with patch("builtins.input", return_value="1"):
                # serve selects the address in the terminal before starting the listener owner.
                host, remember = _choose_host(self.socket)
                start_lan(self.socket, host, 8767, [], [], remember=remember)
            self.assertEqual(path.read_text().strip(), "10.0.0.1")
            self.assertFalse(web_port_path(self.root / "other.sock").with_name("lan-host").exists())

    def test_inaccessible_lan_and_invalid_relay_leave_web_available(self):
        self._launcher()
        console = _Console()
        with ExitStack() as stack, patch("deskhelm_cli.pair._lan_addresses", return_value={}), \
                patch("deskhelm_cli.serve_relays.saved_relay", side_effect=RuntimeError("invalid launcher")):
            console.start(self.args, stack)
            self.assertIn("--host", console.status["lan"])
            self.assertEqual(console.relays.state(""), "invalid launcher")
            self.assertTrue(console.web.serving)
        self.assertFalse(console.web.serving)

    def test_busy_web_port_preserves_other_listeners_and_skips_disabled_launcher(self):
        self._launcher()
        with socket.socket() as occupied, ExitStack() as stack, \
                patch("deskhelm_cli.serve_relays.saved_relay") as load, patch("deskhelm_cli.serve.start_lan") as lan:
            occupied.bind(("127.0.0.1", 0))
            occupied.listen()
            self.args.web_port = occupied.getsockname()[1]
            self.args.no_relay = True
            console = _Console()
            console.start(self.args, stack)
            self.assertIsNone(console.web)
            self.assertIn("占用", str(console.status["web"]))
            self.assertIs(console.lan, lan.return_value)
            load.assert_not_called()
        lan.return_value.close.assert_called_once()

    @unittest.skipUnless(shutil.which("openssl") and ssl.HAS_TLSv1_3, "OpenSSL with TLS 1.3 is required")
    def test_three_real_listeners_share_only_supplied_grants_and_clear_codes_on_switch_and_disconnect(self):
        self._launcher()
        bridge = BridgeServer(self.socket)
        bridge.start()
        self.addCleanup(bridge.close)
        self.args.host = "127.0.0.1"
        console = _Console()
        # Substitute the LAN adapter and the external SSH forward only.
        tunnel = Mock(connected=True)
        tunnel.connect.return_value = True
        with patch("deskhelm_cli.pair.normalize_lan_host", side_effect=str), \
                patch("deskhelm_web.lan.normalize_lan_host", side_effect=str), \
                patch("deskhelm_cli.serve_relays.SshTunnel", return_value=tunnel), \
                patch("deskhelm_cli.pair._display"), redirect_stdout(io.StringIO()), ExitStack() as stack:
            console.start(self.args, stack)
            forward = console.relays.forwards[""]
            self.assertTrue(forward.ready.wait(2))
            public = forward.web
            listeners = (console.web, console.lan, public)
            epochs = set()
            for listener in listeners:
                self.assertTrue(listener.client.wait_ready(3))
                catalog = listener._launch.catalog()
                self.assertEqual(catalog["codex_full_access"], any(v["id"] == "codex" for v in catalog["vendors"]))
                self.assertEqual([item["id"] for item in catalog["projects"]], ["one", "work"])
                epochs.add(catalog["epoch"])
                status, page = listener._launch.browse(urlencode(
                    {"epoch": catalog["epoch"], "directory": "work", "page": 0}))
                self.assertEqual(status, 200)
                self.assertEqual([item["label"] for item in page["projects"]], ["子目录"])
            self.assertEqual(len(epochs), 3)
            console._apply_roots({})
            for listener in listeners:
                updated = listener._launch.catalog()
                self.assertNotIn(updated["epoch"], epochs)
                self.assertFalse(updated["projects"])
                self.assertTrue(listener.serving)
            console._command("2")
            lan_code = parse_qs(urlsplit(console.qr.uri).query)["code"][0]
            for command in ("3", "10", "1"):
                console._command(command)
            self.assertIsNone(console.lan._credentials.enroll(lan_code))
            relay_code = parse_qs(urlsplit(console.qr.uri).query)["code"][0]
            tunnel.connect.return_value = False
            tunnel.connected = False
            deadline = time.monotonic() + 2
            while str(forward.status) == "正在连接" and time.monotonic() < deadline:
                time.sleep(0.02)
            self.assertFalse(forward.ready.is_set())
            self.assertIsNone(public._credentials.enroll(relay_code))
            self.assertTrue(console.web.serving and console.lan.serving)
        tunnel.close.assert_called_once()
        self.assertFalse(any(listener.serving for listener in listeners))

    @unittest.skipUnless(shutil.which("openssl") and ssl.HAS_TLSv1_3, "OpenSSL with TLS 1.3 is required")
    def test_gateways_are_enabled_one_by_one_and_the_choice_is_kept(self):
        self._launcher()
        self._launcher("east", "9.9.9.9")
        (relay_launcher().parent / "bad name").mkdir()
        self.args.no_lan = True
        self.args.launch_project = self.args.launch_root = []
        tunnels = []

        def tunnel(*_):
            tunnels.append(Mock(connected=True))
            tunnels[-1].connect.return_value = True
            return tunnels[-1]

        def run(skip=False):
            self.args.no_relay = skip
            console = _Console()
            console.start(self.args, stack)
            return console

        def enter(console, *commands):
            with redirect_stdout(io.StringIO()) as output:
                for command in commands:
                    console._command(command)
            return output.getvalue()

        with patch("deskhelm_cli.serve_relays.SshTunnel", side_effect=tunnel), patch("deskhelm_cli.pair._display"):
            with ExitStack() as stack:
                console = run()
                # As before this menu, only the default gateway connects by itself.
                self.assertEqual(list(console.relays.forwards), [""])
                default = console.relays.forwards[""]
                self.assertTrue(default.ready.wait(2))
                self.assertIn("已停用", enter(console, "3"))
                enter(console, "11", "1")
                east = console.relays.forwards["east"]
                self.assertTrue(east.ready.wait(2) and default.ready.is_set())
                enter(console, "1")
                self.assertIn("host=9.9.9.9", console.qr.uri)
                enter(console, "3", "10", "2")
                self.assertFalse(default.web.serving)
                self.assertTrue(east.web.serving and east.ready.is_set())
                tunnels[0].close.assert_called_once()
                self.assertTrue(console.in_submenu)
                enter(console, "0", "0")
                self.assertFalse(console.in_submenu)
                self.assertIn("east 已连接", console.relays.summary())
            self.assertFalse(east.web.serving)
            path = web_port_path(self.socket).with_name("serve-relays.json")
            self.assertEqual((json.loads(path.read_text()), path.stat().st_mode & 0o777), ({"": False, "east": True}, 0o600))
            with ExitStack() as stack:
                self.assertEqual(list(run().relays.forwards), ["east"])
            with ExitStack() as stack:
                skipped = run(skip=True)
                self.assertFalse(skipped.relays.forwards)
                self.assertIn("本次已跳过", skipped.relays.summary())
            path.write_text("[]")
            with ExitStack() as stack:
                # An unreadable choice never opens a public gateway.
                self.assertFalse(run().relays.forwards)

    def test_numbered_menu_and_two_digit_device_selection_need_no_typed_ids(self):
        console = _Console()
        console.lan = Mock(pairing_address=("192.168.1.2", 8767))
        console.lan.pairing_status.return_value = "pending"
        console.lan.issue_pairing.side_effect = ["first", "second", "third", "fourth"]
        devices = [f"test-device-{n}" for n in range(1, 17)]
        console.lan.list_devices.return_value = list(devices)
        with patch("deskhelm_cli.pair._display"), redirect_stdout(io.StringIO()) as output:
            console._command("2")
            self.assertEqual(console.qr.uri, "first")
            console._command("6")
            console._command("4")
            self.assertIn("second", output.getvalue())
            console._command("5")
            console._command("016")
            self.assertIsNone(console.devices.selected)
            console._command("16")
            console._command("0")
            console.lan.revoke.assert_not_called()
            console._command("5")
            console._command("10")
            console.lan.list_devices.return_value = list(reversed(devices))
            console.lan.revoke.assert_not_called()
            console._command("1")
            console.lan.revoke.assert_called_once_with(devices[9])
            console._command("0")
            console._command("1")
            self.assertEqual(console.page, "web")
            self.assertIsNone(console.qr)

    def test_connection_menus_have_one_choice_per_line_and_quit_last(self):
        self.assertEqual(_PAIR_CONTROLS.splitlines(), [
            "  1  Web 总览", "  2  局域网配对", "  3  公网网关", "  4  配对链接",
            "  5  管理设备", "  6  刷新二维码", "  q  退出",
        ])
        self.assertEqual(len(PAIR_CONTROLS.splitlines()), 4)
        self.assertEqual(menu("确认取消配对", back="返回").splitlines(),
                         ["  1  确认取消配对", "  0  返回", "  q  退出"])

    def test_kitty_packs_all_modules_and_quiet_zone_in_a_quarter_of_the_area(self):
        width = 49
        data = bytes(((n * 11 + n // 17) % 7) & 1 for n in range(width * width))
        self.assertEqual(len(set(_OCTANTS)), 256)
        with patch("deskhelm_cli.pair._qr_data", return_value=(width, data)):
            small = _qr_rows("fixture")
            large = _qr_rows("fixture", compact=False)
            self.assertEqual((len(large[0]), len(large)), (57, 29))
            self.assertEqual((len(small[0]), len(small)), (29, 15))
            for y in range(len(small) * 4):
                for x in range(len(small[0]) * 2):
                    bits = _OCTANTS.index(small[y // 4][x // 2])
                    pixel = bits >> (2 * (y % 4) + x % 2) & 1
                    expected = data[(y - 4) * width + x - 4] if 4 <= x < 53 and 4 <= y < 53 else 0
                    self.assertEqual(pixel, expected)
            with patch.dict(os.environ, {"TERM": "xterm-kitty"}), \
                    patch("shutil.get_terminal_size", return_value=os.terminal_size((80, 24))), \
                    redirect_stdout(io.StringIO()) as output:
                _display("fixture", "192.168.0.1", 8767, controls=_PAIR_CONTROLS)
                self.assertNotIn("放大", output.getvalue())
                self.assertEqual(len(output.getvalue().splitlines()), 23)

    def test_expiry_overlays_the_original_qr_once_and_hides_the_link_until_refresh(self):
        console = _Console()
        console.lan = LanSurface(self.socket, host="192.168.1.2", port=8767)
        credentials = console.lan._credentials
        credentials._enabled = True
        with patch.object(LanSurface, "serving", new_callable=PropertyMock, return_value=True), \
                patch("deskhelm_web.lan_credentials.time") as clock, \
                patch("deskhelm_cli.pair._qr_data", return_value=(49, bytes(49 * 49))), \
                patch.dict(os.environ, {"TERM": "xterm-kitty"}), \
                patch("shutil.get_terminal_size", return_value=os.terminal_size((80, 24))), \
                redirect_stdout(io.StringIO()) as output:
            clock.monotonic.return_value = 10
            console._command("2")
            original = console.qr.uri
            code = parse_qs(urlsplit(original).query)["code"][0]
            clock.monotonic.return_value = 10 + PAIR_CODE_LIFETIME_SECONDS - 0.01
            console.qr.update()
            self.assertNotIn("已过期", output.getvalue())
            clock.monotonic.return_value = 10 + PAIR_CODE_LIFETIME_SECONDS
            console.qr.update()
            console.qr.update()
            expired = output.getvalue().split("\033[2J")[-1].splitlines()
            self.assertIn("已过期", expired[8])
            self.assertIn("38;2;255;255;255;48;2;80;80;80m", expired[8])
            self.assertEqual(output.getvalue().count("已过期"), 1)
            self.assertEqual(expired[-8:-1], _PAIR_CONTROLS.splitlines())
            self.assertIsNone(credentials.enroll(code))
            console._command("4")
            self.assertNotIn("deskhelm://", output.getvalue())
            self.assertEqual(console.qr.uri, original)
            console._command("6")
            self.assertNotEqual(console.qr.uri, original)
            self.assertEqual(console.lan.pairing_status(), "pending")

    def test_foreground_command_uses_existing_bridge_and_quits_without_stopping_it(self):
        bridge = BridgeServer(self.socket)
        bridge.start()
        self.addCleanup(bridge.close)
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        try:
            process = subprocess.Popen(
                [sys.executable, "-m", "deskhelm_cli", "--socket", str(self.socket),
                 "--no-lan", "--web-port", "0", "--launch-root", f"work={self.projects}"],
                stdin=slave, stdout=slave, stderr=slave)
        finally:
            os.close(slave)
        try:
            deadline = time.monotonic() + 5
            output = b""
            while b"> " not in output and time.monotonic() < deadline:
                if select.select([master], [], [], 0.1)[0]:
                    output += os.read(master, 4096)
            self.assertTrue(b"http://127.0.0.1:" in output and "尚未配置".encode() in output)
            for label in ("1  Web 总览", "2  局域网配对", "3  公网网关", "q  退出"):
                self.assertTrue(label.encode() in output)
            os.write(master, b"q\n")
            self.assertEqual(process.wait(timeout=5), 0)
        finally:
            if process.poll() is None:
                process.kill()
                process.wait()
        with socket.socket(socket.AF_UNIX) as client:
            client.connect(str(self.socket))


if __name__ == "__main__":
    unittest.main()
