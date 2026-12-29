"""Gateway invitations and the tunnel process, with a synthetic tunnel program (ADR 0080)."""

from __future__ import annotations

import base64
from dataclasses import replace
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import Mock, patch

from deskhelm_cli import relay_invite
from deskhelm_cli.relay_invite import Invitation, NativeTunnel, parse
from deskhelm_cli.relay_setup import _seed
from deskhelm_cli.serve_relays import RelayMenu

INVITATION = Invitation("8.8.8.8", 28767, 28769, bytes(range(32)), bytes(range(32, 64)), "home")


class InviteTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {"HOME": str(self.root), "XDG_CONFIG_HOME": str(self.root / "config")}))

    def tool(self, body: str) -> None:
        path = self.root / "tunnel"
        path.write_text(f"#!{sys.executable}\nimport json, sys, time\nconfig = json.loads(sys.stdin.readline())\n{body}\n")
        path.chmod(0o700)
        self.enterContext(patch.dict(os.environ, {"DESKHELM_TUNNEL": str(path)}))

    def test_text_survives_wrapping_and_damage_is_refused_without_an_echo(self):
        text = INVITATION.encode()
        self.assertEqual(parse(f"  {text[:40]}\r\n{text[40:]}\n"), INVITATION)
        self.assertEqual(parse(f"检查证书和认证…\n把下面整段粘贴：\n\n{text}\n（请勿公开）"), INVITATION)
        self.assertNotIn(str(INVITATION.seed), repr(INVITATION))
        with patch.object(relay_invite, "normalize_public_host"):
            private = replace(INVITATION, relay="192.168.1.2").encode()
        for bad in ("", "hello", text[:-8], text.replace(":1:", ":2:"), text + "A" * 1024, private,
                    relay_invite.PREFIX + relay_invite._text(b"[1,2,3,4,5,6]")):
            with self.assertRaises(ValueError) as caught:
                parse(bad)
            if bad:
                self.assertNotIn(bad, str(caught.exception))

    def test_saved_invitations_are_private_and_one_per_public_address(self):
        self.assertEqual(relay_invite.store(INVITATION), "home")
        path = relay_invite.saved()["home"]
        self.assertEqual(path.stat().st_mode & 0o777, 0o600)
        renewed = Invitation("8.8.8.8", 28767, 28769, bytes(32), INVITATION.host_key, "other")
        self.assertEqual(relay_invite.store(renewed), "home")
        self.assertEqual(relay_invite.load(path).seed, bytes(32))
        self.assertEqual(relay_invite.store(Invitation("8.8.4.4", 28767, 28769, bytes(32), bytes(32), "home")), "home-2")
        relay_invite.remove("home")
        self.assertEqual(list(relay_invite.saved()), ["home-2"])

    def test_the_tunnel_gets_its_key_on_stdin_and_ends_with_it(self):
        self.tool("open(sys.argv[0] + '.seen', 'w').write(json.dumps([config['local_port'], sys.argv[1:]]))\n"
                  "print('ready', flush=True); sys.stdin.read(); open(sys.argv[0] + '.ended', 'w')")
        tunnel = NativeTunnel(INVITATION, 5000)
        self.assertTrue(tunnel.connect())
        self.assertTrue(tunnel.connected)
        tunnel.close()
        self.assertFalse(tunnel.connected)
        self.assertEqual(json.loads((self.root / "tunnel.seen").read_text()), [5000, []])
        self.assertTrue((self.root / "tunnel.ended").exists())

    def test_a_refusal_is_explained_and_a_stop_does_not_wait(self):
        self.tool("print('host_key', flush=True); sys.exit(1)")
        tunnel = NativeTunnel(INVITATION, 5000)
        self.assertFalse(tunnel.connect())
        self.assertIn("身份不匹配", str(tunnel.reason))
        self.tool("sys.stdin.read()")
        stop, began = Event(), time.monotonic()
        with patch.object(relay_invite, "_OPEN_SECONDS", 0.3):
            self.assertFalse(tunnel.connect(stop))
        self.assertLess(time.monotonic() - began, 3)
        stop.set()
        self.assertFalse(tunnel.connect(stop))

    def test_a_pasted_gateway_connects_is_remembered_and_can_be_removed(self):
        self.tool("print('ready', flush=True); sys.stdin.read()")
        with patch("deskhelm_cli.serve_relays.missing", return_value=()):
            menu = RelayMenu(self.root / "bridge.sock", skip=False, create=lambda host, port: Mock(port=5000), failure=str)
            self.addCleanup(menu.close)
            with self.assertRaises(ValueError):
                menu.add("nonsense")
            self.assertEqual(menu.add(INVITATION.encode()), "home")
            self.assertTrue(menu.forwards["home"].ready.wait(5))
            self.assertEqual((menu.state("home"), menu.addresses["home"]), ("已连接", "8.8.8.8:28769"))
            menu.close()
            again = RelayMenu(self.root / "bridge.sock", skip=False, create=lambda host, port: Mock(port=5000), failure=str)
            self.addCleanup(again.close)
            again.start()
            self.assertTrue(again.forwards["home"].ready.wait(5))
            again.remove("home")
            self.assertEqual((again.forwards, again.launchers, relay_invite.saved()), ({}, {}, {}))

    @unittest.skipUnless(shutil.which("ssh-keygen"), "ssh-keygen is required")
    def test_the_seed_of_a_new_key_is_read_exactly(self):
        key = self.root / "key"
        subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key], check=True)
        # The same seed as PKCS#8 has to give the same public key.
        der = bytes.fromhex("302e020100300506032b657004220420") + _seed(key)
        public = subprocess.run(["openssl", "pkey", "-inform", "DER", "-pubout", "-outform", "DER"],
                                input=der, stdout=subprocess.PIPE, check=True).stdout[-32:]
        self.assertEqual(base64.b64decode(key.with_suffix(".pub").read_text().split()[1])[-32:], public)


if __name__ == "__main__":
    unittest.main()
