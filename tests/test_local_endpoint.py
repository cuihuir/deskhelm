"""The loopback endpoint that Windows uses, exercised on any platform (ADR 0079)."""

from __future__ import annotations

import json
import os
from pathlib import Path
import socket
from tempfile import TemporaryDirectory
from threading import Thread, Timer
import unittest
from unittest.mock import patch

from deskhelm_client import BridgeClient
from deskhelm_core.server import BridgeServer
from deskhelm_host import BridgeLink
from deskhelm_host.bridge_process import bridge_protocol
from deskhelm_host.simulate import DemoSession
from deskhelm_protocol import SessionKey, local

KEY = SessionKey("simulate", "demo", "simulate")


class LoopbackEndpointTests(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "bridge.sock"
        self.enterContext(patch.object(local, "LOOPBACK", True))

    def serve(self):
        server = BridgeServer(self.path, tick_seconds=0.05, handshake_seconds=1)
        server.start()
        self.addCleanup(server.close)
        return server

    def test_a_prompt_reaches_a_session_and_a_second_bridge_is_refused(self):
        self.serve()
        with self.assertRaisesRegex(RuntimeError, "already serves"):
            BridgeServer(self.path).start()
        self.assertEqual(bridge_protocol(self.path), "v2")
        driver = DemoSession(step_seconds=0.01)
        link = BridgeLink(self.path, KEY, driver, client_id="host-demo")
        link.start()
        self.addCleanup(link.close)
        self.addCleanup(driver.close)
        self.assertTrue(link.opened.wait(3))
        driver.start(link.emit)
        client = BridgeClient(self.path, client_id="web")
        client.start()
        self.addCleanup(client.close)
        self.assertTrue(client.wait_ready(3))
        self.assertEqual(client.command("submit_prompt", KEY, {"text": "hello"}).code, "dispatched")

    def test_a_peer_without_the_key_gets_nothing(self):
        self.serve()
        endpoint = json.loads(self.path.read_text())
        self.path.write_text(json.dumps({**endpoint, "key": "00" * 32}))
        with self.assertRaises(OSError):
            local.connect_local(self.path, 1)
        # One that skips the check and goes on with a hello is dropped too.
        with socket.create_connection(("127.0.0.1", endpoint["port"]), 3) as peer:
            peer.sendall(b"x" * 32)
            peer.recv(64)
            peer.sendall(b"y" * 32 + b'{"type":"hello"}\n')
            try:
                self.assertEqual(peer.recv(1), b"")
            except ConnectionResetError:
                pass
        self.path.write_text(json.dumps(endpoint))
        self.assertEqual(bridge_protocol(self.path), "v2")

    def test_a_process_on_a_stale_port_never_sees_the_key(self):
        key, seen = b"k" * 32, []
        with socket.create_server(("127.0.0.1", 0)) as impostor:
            self.path.write_text(json.dumps({"port": impostor.getsockname()[1], "key": key.hex()}))

            def answer():
                peer, _ = impostor.accept()
                with peer:
                    seen.append(peer.recv(64))
                    peer.sendall(b"z" * 64)
                    seen.append(peer.recv(64))

            worker = Thread(target=answer)
            worker.start()
            with self.assertRaises(ConnectionError):
                local.connect_local(self.path, 2)
            worker.join(5)
        self.assertEqual((len(seen[0]), seen[1]), (32, b""))
        self.assertNotIn(key, seen[0])

    def test_a_service_outlasts_a_client_that_asks_whether_one_runs(self):
        path = self.path.with_suffix(".lock")
        asking = local.lock_file(path)
        Timer(0.2, os.close, (asking,)).start()
        held = local.lock_file(path, seconds=2)
        with self.assertRaises(BlockingIOError):
            local.lock_file(path, seconds=0.1)
        os.close(held)

    def test_missing_and_damaged_endpoint_files_are_connection_errors(self):
        self.assertEqual(bridge_protocol(self.path), "none")
        for text in ("", "[]", '{"port": 0, "key": ""}', '{"port": 1, "key": "zz"}'):
            self.path.write_text(text)
            with self.assertRaises(OSError):
                local.connect_local(self.path, 1)


if __name__ == "__main__":
    unittest.main()
