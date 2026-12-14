from __future__ import annotations

import contextlib
import errno
import io
import os
from pathlib import Path
import pty
import select
import subprocess
import sys
import tempfile
from threading import Event
import time
import unittest
from unittest import mock

TESTS = Path(__file__).resolve().parent
if str(TESTS) not in sys.path:
    sys.path.insert(0, str(TESTS))

from deskhelm_cli import main  # noqa: E402
from deskhelm_client import BridgeClient  # noqa: E402
from deskhelm_core.server import BridgeServer  # noqa: E402
from deskhelm_host import BridgeLink  # noqa: E402
from deskhelm_protocol import FactKind, SessionKey  # noqa: E402
from deskhelm_web.preferences import DEFAULT_PORT, load_web_port, web_port_path  # noqa: E402
from helpers.v2 import FakeDriver  # noqa: E402

KEY = SessionKey("settings-test", "session-1", "nondefault-bridge")


class Terminal:
    def __init__(self, command: str, *arguments: str) -> None:
        self.master, slave = pty.openpty()
        try:
            self.process = subprocess.Popen(
                [sys.executable, "-m", "deskhelm_cli", command, *arguments],
                stdin=slave, stdout=slave, stderr=slave,
            )
        except BaseException:
            os.close(self.master)
            raise
        finally:
            os.close(slave)
        self.buffer = b""

    def read_until(self, text: str) -> None:
        expected = text.encode()
        deadline = time.monotonic() + 5
        while expected not in self.buffer:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.master], [], [], remaining)[0]:
                raise AssertionError(f"{text!r} missing from terminal: {self.buffer.decode(errors='replace')}")
            try:
                self.buffer += os.read(self.master, 4096)
            except OSError as error:
                if error.errno != errno.EIO:
                    raise
                raise AssertionError(f"terminal exited before showing {text!r}") from error
        _, _, self.buffer = self.buffer.partition(expected)

    def send(self, text: str) -> None:
        os.write(self.master, text.encode())

    def close(self) -> None:
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait(timeout=2)
        os.close(self.master)


class SettingsTests(unittest.TestCase):
    def setUp(self) -> None:
        self.directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.socket = self.directory / "test.sock"
        codex_home = self.directory / "codex-home"
        codex_home.mkdir()
        self.vendor_config = codex_home / "config.toml"
        self.vendor_config.write_text('model = "vendor-settings"\n')
        self.enterContext(mock.patch.dict(os.environ, {
            "XDG_CONFIG_HOME": str(self.directory / "config"), "CODEX_HOME": str(codex_home),
        }))

    def terminal(self, command: str, socket: Path | None = None) -> Terminal:
        terminal = Terminal(command, "--socket", str(socket or self.socket))
        self.addCleanup(terminal.close)
        return terminal

    def test_save_discard_reopen_and_web_precedence(self) -> None:
        terminal = self.terminal("settings")
        terminal.read_until(f"Bridge {str(self.socket)!r}")
        terminal.read_until(f"网页端口　{DEFAULT_PORT}")
        terminal.send("e\n70000\n")
        terminal.read_until("请输入 0 到 65535 的整数。")
        terminal.send("e\n9234\ns\n")
        terminal.read_until("已保存。")
        terminal.send("e\n9235\nq\n")
        terminal.read_until("待保存 9235")
        terminal.read_until("已放弃未保存的修改。")
        self.assertEqual(terminal.process.wait(timeout=5), 0)

        reopened = self.terminal("settings")
        reopened.read_until("网页端口　9234")
        reopened.send("q\n")
        self.assertEqual(reopened.process.wait(timeout=5), 0)
        self.assertEqual(load_web_port(web_port_path(self.socket)), 9234)
        self.assertEqual(load_web_port(web_port_path(self.directory / "other.sock")), DEFAULT_PORT)
        self.assertEqual(web_port_path(self.socket).stat().st_mode & 0o777, 0o600)

        with mock.patch("deskhelm_web.__main__.WebSurface") as surface, \
                mock.patch("deskhelm_web.__main__.load_web_token", return_value="fixture-token"), \
                contextlib.redirect_stderr(io.StringIO()):
            surface.return_value.serving = False
            self.assertEqual(main(["web", "--socket", str(self.socket)]), 0)
            surface.assert_called_with(self.socket, host="127.0.0.1", port=9234, access_token="fixture-token",
                                       launch_projects=[], launch_roots=[])
            roots = [f"code={self.directory}", f"vendor={self.vendor_config.parent}"]
            self.assertEqual(main(["web", "--socket", str(self.socket), "--port", "0",
                                   "--launch-root", roots[0], "--launch-root", roots[1]]), 0)
            surface.assert_called_with(self.socket, host="127.0.0.1", port=0, access_token="fixture-token",
                                       launch_projects=[], launch_roots=roots)

    def test_open_and_close_both_surfaces_without_affecting_the_pending_turn(self) -> None:
        bridge = BridgeServer(self.socket, tick_seconds=0.05)
        bridge.start()
        self.addCleanup(bridge.close)
        driver = FakeDriver()
        link = BridgeLink(self.socket, KEY, driver, client_id="settings-host")
        link.start()
        self.addCleanup(link.close)
        self.assertTrue(link.opened.wait(3))
        driver.start(link.emit)

        changed = Event()
        client = BridgeClient(self.socket, client_id="settings-observer", on_console=lambda _: changed.set())
        client.start()
        self.addCleanup(client.close)
        self.assertTrue(client.wait_ready(3))
        driver.emit(FactKind.TURN_STARTED, {"turn_ref": "working"})
        driver.emit(FactKind.REQUEST_OPENED, {
            "provider_ref": "pending", "kind": "approval", "summary": "fixture approval",
            "expires_at": int(time.time() * 1000) + 60_000, "answerable": True,
        })
        deadline = time.monotonic() + 3
        while not client.console().approvals(KEY):
            self.assertTrue(changed.wait(max(0, deadline - time.monotonic())))
            changed.clear()
        before = client.console().sessions[KEY]

        dashboard = self.terminal("dashboard")
        dashboard.read_until("fixture approval")
        dashboard.send("q")
        self.assertEqual(dashboard.process.wait(timeout=5), 0)
        settings = self.terminal("settings")
        settings.read_until(f"Bridge {str(self.socket)!r}")
        self.assertFalse(web_port_path(self.socket).exists())
        settings.send("e\n9234\ns\n")
        settings.read_until("已保存。")
        settings.send("q\n")
        self.assertEqual(settings.process.wait(timeout=5), 0)

        client.close()
        reconnected = BridgeClient(self.socket, client_id="settings-after")
        reconnected.start()
        self.addCleanup(reconnected.close)
        self.assertTrue(reconnected.wait_ready(3))
        self.assertEqual(reconnected.console().sessions[KEY], before)
        self.assertTrue(driver.performed.empty())
        self.assertEqual(self.vendor_config.read_text(), 'model = "vendor-settings"\n')
        self.assertEqual(load_web_port(web_port_path(self.socket)), 9234)
