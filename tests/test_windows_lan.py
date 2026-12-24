"""Exercise native Android HTTPS with a temporary profile and simulated host."""
from contextlib import closing
from hashlib import sha256
from http.client import HTTPSConnection
import json
import os
from pathlib import Path
import ssl
import sys
from tempfile import TemporaryDirectory
import time
import unittest
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "bridge"))

from deskhelm_core.server import BridgeServer
from deskhelm_host.link import BridgeLink
from deskhelm_host.simulate import DemoSession
from deskhelm_protocol import SessionKey
from deskhelm_protocol.local import LocalEndpoint
from deskhelm_web.lan import LanSurface


@unittest.skipUnless(os.environ.get("DESKHELM_TEST_LAN_HOST"), "set DESKHELM_TEST_LAN_HOST to this PC's LAN IPv4")
class WindowsLanTest(unittest.TestCase):
    def start_listener(self):
        self.web = LanSurface(self.endpoint, host=os.environ["DESKHELM_TEST_LAN_HOST"], port=0, state_dir=self.root)
        self.web.start()
        self.addCleanup(self.web.close)
        offer = parse_qs(urlsplit(self.web.issue_pairing()).query)
        self.assertEqual(offer["v"], ["1"])
        self.host, self.port = offer["host"][0], int(offer["port"][0])
        self.pin = offer["pin"][0]
        self.tls = ssl.create_default_context(cafile=str(next(self.root.glob("*/identity.pem"))))
        return offer["code"][0]

    def request(self, path, *, body=None, status=200):
        with closing(HTTPSConnection(self.host, self.port, context=self.tls, timeout=4)) as connection:
            connection.connect()
            self.assertEqual(sha256(connection.sock.getpeercert(binary_form=True)).hexdigest(), self.pin)
            if body is None:
                connection.request("GET", path, headers=self.headers)
            else:
                connection.request("POST", path, json.dumps(body), self.headers)
            response = connection.getresponse()
            self.assertEqual(response.status, status)
            return json.load(response)

    def wait_for(self, predicate):
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            snapshot = self.request("/api/snapshot")
            if predicate(snapshot):
                return snapshot
            time.sleep(0.05)
        self.fail("Timed out waiting for the expected operator state")

    def test_pair_control_restart_and_revoke(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.endpoint = LocalEndpoint()
        bridge = BridgeServer(self.endpoint)
        bridge.start()
        self.addCleanup(bridge.close)
        key = SessionKey("simulate", "demo", "simulate")
        driver = DemoSession(step_seconds=0.05)
        link = BridgeLink(self.endpoint, key, driver, client_id="lan-test")
        link.start()
        self.addCleanup(link.close)
        self.assertTrue(link.opened.wait(5))
        driver.start(link.emit)
        self.addCleanup(driver.close)
        self.headers = {"Content-Type": "application/json"}
        code = self.start_listener()
        pin = self.pin
        self.request("/api/snapshot", status=401)
        device = self.request("/api/pair", body={"code": code}, status=201)
        self.request("/api/pair", body={"code": code}, status=403)
        with self.assertRaisesRegex(RuntimeError, "already running"):
            LanSurface(self.endpoint, host=self.host, port=0, state_dir=self.root).start()
        if os.name == "nt":
            import ntsecuritycon
            import win32api
            import win32security as security

            token = security.OpenProcessToken(win32api.GetCurrentProcess(), ntsecuritycon.TOKEN_QUERY)
            user, _ = security.GetTokenInformation(token, security.TokenUser)
            for path in self.root.glob("*/*"):
                info = security.GetFileSecurity(str(path), security.DACL_SECURITY_INFORMATION)
                acl = info.GetSecurityDescriptorDacl()
                self.assertEqual(acl.GetAceCount(), 1)
                self.assertEqual(acl.GetAce(0)[2], user)
        self.headers["Authorization"] = "Bearer " + device["token"]
        self.wait_for(lambda s: s["sessions"] and s["sessions"][0]["activity"] == "idle")
        self.request("/api/control", body=dict(key.to_dict(), kind="submit_prompt", text="approve from Android"))
        snapshot = self.wait_for(lambda s: s["sessions"][0]["approvals"])
        ticket = snapshot["sessions"][0]["approvals"][0]
        self.request("/api/control", body=dict(key.to_dict(), kind="approve", approval_id=ticket["approval_id"]))
        self.wait_for(lambda s: "模拟会话的回复" in json.dumps(s["transcripts"], ensure_ascii=False))

        self.web.close()
        self.start_listener()
        self.assertEqual(self.pin, pin)
        self.assertEqual(self.web.list_devices(), [device["device_id"]])
        self.request("/api/snapshot")
        with closing(HTTPSConnection(self.host, self.port, context=self.tls, timeout=4)) as connection:
            connection.request("GET", "/api/events", headers=self.headers)
            stream = connection.getresponse()
            self.assertEqual(stream.readline(), b"event: snapshot\n")
            self.assertTrue(self.web.revoke(device["device_id"]))
            stream.read()  # Must end promptly, even when the event stream is idle.
        self.request("/api/snapshot", status=401)
        self.web.close()
        self.start_listener()
        self.assertEqual(self.web.list_devices(), [])
        self.request("/api/snapshot", status=401)


if __name__ == "__main__":
    unittest.main()
