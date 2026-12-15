"""Exercise the real connection manager on an isolated Bridge and loopback Web."""

from __future__ import annotations

from contextlib import closing, redirect_stdout
import http.client
import io
import json
import os
from pathlib import Path
import pty
import re
import select
import signal
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from unittest.mock import Mock, patch
from urllib.parse import urlencode

from deskhelm_cli.serve_control import _address, _local, _message
from deskhelm_cli.serve_roots import RootMenu
from deskhelm_core.server import BridgeServer
from deskhelm_web.http import default_web_token_path
from deskhelm_web.preferences import web_port_path


class _Terminal:
    def __init__(self, path: Path, *arguments: str):
        self.master, slave = pty.openpty()
        try:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "deskhelm_cli", "serve", "--socket", str(path), *arguments],
                stdin=slave, stdout=slave, stderr=slave,
            )
        finally:
            os.close(slave)
        self.buffer = b""

    def until(self, text: str) -> bytes:
        end = time.monotonic() + 8
        while text.encode() not in self.buffer:
            if time.monotonic() >= end:
                # Never include the captured Web login URL in test reports.
                raise AssertionError(f"missing console text: {text}")
            if select.select([self.master], [], [], .1)[0]:
                self.buffer += os.read(self.master, 16384)
        data, _, self.buffer = self.buffer.partition(text.encode())
        return data

    def enter(self, command: str) -> bytes:
        os.write(self.master, (command + "\n").encode())
        return self.until("> ")

    def stop(self) -> int:
        os.write(self.master, b"q\n")
        return self.process.wait(timeout=8)

    def close(self) -> None:
        if self.master >= 0:
            os.close(self.master)
            self.master = -1
        if self.process.poll() is None:
            self.process.terminate()
            self.process.wait(timeout=3)


class ReopenTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.root), "XDG_CONFIG_HOME": str(self.root / "config"),
            "XDG_STATE_HOME": str(self.root / "state"), "XDG_RUNTIME_DIR": str(self.root / "run"),
        }))
        self.path = self.root / "bridge.sock"
        self.project = self.root / "project"
        (self.project / "子目录").mkdir(parents=True)
        self.options = ("--web-port", "0", "--no-lan", "--no-relay")
        self.bridge = BridgeServer(self.path)
        self.bridge.start()
        self.addCleanup(self.bridge.close)
        self.addCleanup(self._stop_if_running)

    def _stop_if_running(self):
        with socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as peer:
            peer.settimeout(5)
            try:
                peer.connect(_address(self.path))
            except ConnectionRefusedError:
                return
            if _local(peer):
                peer.sendall(_message(""))
                if peer.recv(131072).startswith(b"screen "):
                    peer.sendall(_message("q"))
                    peer.recv(131072)

    def terminal(self, *arguments: str) -> _Terminal:
        terminal = _Terminal(self.path, *arguments)
        self.addCleanup(terminal.close)
        return terminal

    def port(self, terminal: _Terminal) -> int:
        data = terminal.until("> ")
        self.assertTrue("连接管理".encode() in data)
        match = re.search(rb"http://127[.]0[.]0[.]1:(\d+)/", data)
        self.assertIsNotNone(match)
        return int(match[1])

    def catalog(self, port: int, **query):
        token = default_web_token_path().read_text().strip()
        with closing(http.client.HTTPConnection("127.0.0.1", port, timeout=3)) as client:
            route = "/api/launch/catalog" + (("?" + urlencode(query)) if query else "")
            client.request("GET", route, headers={"Authorization": f"Bearer {token}"})
            response = client.getresponse()
            return response.status, json.loads(response.read())

    def test_concurrent_starts_share_a_single_web_listener(self):
        terminals = [self.terminal(*self.options) for _ in range(2)]
        ports = [self.port(terminal) for terminal in terminals]
        self.assertEqual(ports[0], ports[1])
        last = self.terminal()
        self.assertEqual(self.port(last), ports[0])
        self.assertEqual([terminal.process.wait(timeout=3) for terminal in terminals], [0, 0])
        self.assertEqual(last.stop(), 0)

    def test_takeover_close_detach_and_return_keep_one_listener_until_explicit_quit(self):
        original = self.terminal(*self.options)
        port = self.port(original)
        epoch = self.catalog(port)[1]["epoch"]
        other = self.terminal("--no-relay", "--no-lan", "--web-port", "1")
        other.until("未改动配置")
        self.assertEqual(other.process.wait(timeout=3), 1)
        self.assertIsNone(original.process.poll())
        second = self.terminal()
        self.assertEqual(self.port(second), port)
        original.until("另一个终端")
        self.assertEqual(original.process.wait(timeout=3), 0)
        os.close(second.master)
        second.master = -1
        second.process.wait(timeout=3)
        self.assertEqual(self.catalog(port)[1]["epoch"], epoch)
        third = self.terminal(*self.options)
        self.assertEqual(self.port(third), port)
        os.write(third.master, b"0\n")
        third.until("服务仍在运行")
        self.assertEqual(third.process.wait(timeout=3), 0)
        fourth = self.terminal()
        self.assertEqual(self.port(fourth), port)
        fourth.process.send_signal(signal.SIGINT)
        self.assertEqual(fourth.process.wait(timeout=3), 0)
        final = self.terminal()
        self.assertEqual(self.port(final), port)
        self.assertEqual(self.catalog(port)[1]["epoch"], epoch)
        self.assertEqual(final.stop(), 0)
        with socket.socket() as check:
            self.assertNotEqual(check.connect_ex(("127.0.0.1", port)), 0)
        with socket.socket(socket.AF_UNIX) as check:
            check.connect(str(self.path))

    def test_menu_roots_require_confirmation_persist_across_quit_and_revoke_live(self):
        terminal = self.terminal(*self.options)
        port = self.port(terminal)
        self.assertEqual(self.catalog(port)[1]["projects"], [])
        terminal.enter("7")
        self.assertIn("确认授权".encode(), terminal.enter("1"))
        self.assertEqual(self.catalog(port)[1]["projects"], [])
        terminal.enter("1")
        before = self.catalog(port)[1]
        self.assertEqual([p["id"] for p in before["projects"]], ["work"])
        _, listing = self.catalog(port, epoch=before["epoch"], directory="work", page=0)
        self.assertEqual(listing["projects"][0]["label"], "子目录")
        self.assertEqual(web_port_path(self.path).with_name("serve-roots.json").stat().st_mode & 0o777, 0o600)
        self.assertEqual(terminal.stop(), 0)
        explicit = self.terminal(*self.options, "--launch-project", f"only={self.project}")
        self.assertEqual(self.catalog(self.port(explicit))[1]["projects"], [{"id": "only", "label": "only"}])
        self.assertEqual(explicit.stop(), 0)
        reopened = self.terminal(*self.options)
        port = self.port(reopened)
        catalog = self.catalog(port)[1]
        self.assertEqual(catalog["projects"], before["projects"])
        reopened.enter("7")
        reopened.enter("10")
        self.assertEqual(self.catalog(port)[1]["projects"], before["projects"])
        reopened.enter("1")
        self.assertEqual(self.catalog(port)[1]["projects"], [])
        self.assertEqual(self.catalog(port, epoch=catalog["epoch"], directory="work", page=0)[0], 409)
        self.assertEqual(reopened.stop(), 0)

    def test_picker_skips_links_fences_replaced_directories_and_is_scoped_to_bridge(self):
        (self.root / "alias").symlink_to(self.project)
        apply = Mock()
        menu = RootMenu(self.path, [], [], apply)
        with redirect_stdout(io.StringIO()):
            menu.finished("2")
            self.assertNotIn(self.root / "alias", menu.entries)
            menu.finished(str(menu.entries.index(self.project) + 10))
            menu.finished("1")
            menu.finished("0")
            apply.assert_not_called()
            menu.finished("1")
            menu.finished("1")
        self.assertEqual(apply.call_args.args[0]["work"].path, self.project)
        self.assertFalse(RootMenu(self.root / "other.sock", [], [], apply).roots)
        self.project.rename(self.root / "moved")
        self.project.mkdir()
        restored = RootMenu(self.path, [], [], apply)
        self.assertFalse(restored.roots)
        self.assertIn("失效", restored.notice)

    def test_reopen_discards_unfinished_permission_changes(self):
        terminal = self.terminal(*self.options)
        port = self.port(terminal)
        terminal.enter("7")
        terminal.enter("1")
        replacement = self.terminal()
        self.assertEqual(self.port(replacement), port)
        replacement.enter("1")
        self.assertEqual(self.catalog(port)[1]["projects"], [])
        self.assertFalse(web_port_path(self.path).with_name("serve-roots.json").exists())
        self.assertEqual(replacement.stop(), 0)

    def test_untrusted_control_peer_rejected(self):
        peer, other = socket.socketpair()
        with peer, other:
            with patch("deskhelm_cli.serve_control.os.getuid", return_value=os.getuid() + 1):
                self.assertFalse(_local(peer))


if __name__ == "__main__":
    unittest.main()
