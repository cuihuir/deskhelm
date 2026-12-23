"""Host-side tests for the native operator's public link."""

from contextlib import closing
import hashlib
import http.client
import json
from pathlib import Path
import shutil
import socket
import ssl
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, PropertyMock, patch
from urllib.parse import parse_qs, urlsplit

from deskhelm_cli.link import SshTunnel
from deskhelm_web.lan import LanSurface, normalize_public_host, normalize_public_port

_RELAY = "8.8.8.8"  # Advertised only. Tests connect to localhost.
_PUBLIC_PORT = 8443


class TestPublicEndpoint(unittest.TestCase):
    def test_requires_canonical_public_ipv4_and_unprivileged_ports(self):
        self.assertEqual(normalize_public_host(_RELAY), _RELAY)
        for address in (
            "0.5.5.5", "10.1.2.3", "100.64.1.1", "127.0.0.1", "169.254.1.1", "172.31.1.1",
            "192.0.0.9", "192.0.2.4", "192.31.196.2", "192.52.193.8", "192.88.99.2", "192.168.1.1",
            "192.175.48.2", "198.18.0.1", "198.51.100.4", "203.0.113.5", "224.0.0.1", "240.0.0.1",
            "255.255.255.255", "008.8.8.8", "8.8.8.8 ", "2001:4860::1", "relay.example.org",
        ):
            with self.subTest(address=address), self.assertRaises(ValueError):
                normalize_public_host(address)
        for port in (True, -1, 0, 443, 1023, 65536):
            with self.subTest(port=port), self.assertRaises(ValueError):
                normalize_public_port(port)
        self.assertEqual(normalize_public_port(1024), 1024)
        self.assertEqual(normalize_public_port(65535), 65535)

    def test_lan_qr_still_uses_version_one_and_its_configured_address(self):
        web = LanSurface(Path("/unused/bridge.sock"), host="192.168.1.25", port=8767)
        with patch.object(LanSurface, "serving", new_callable=PropertyMock, return_value=True), \
                patch.object(web._credentials, "issue", return_value="sample"):
            self.assertEqual(web.issue_pairing(), "deskhelm://pair?v=1&host=192.168.1.25&port=8767&pin=&code=sample")


@unittest.skipUnless(shutil.which("openssl") and ssl.HAS_TLSv1_3, "OpenSSL with TLS 1.3 is required")
class TestPublicSurface(unittest.TestCase):
    def _start(self, root, port):
        web = LanSurface(root / "bridge.sock", host=_RELAY, port=port, state_dir=root, public=True)
        web.start()
        self.addCleanup(web.close)
        query = parse_qs(urlsplit(web.issue_pairing()).query)
        return web, {key: values[0] for key, values in query.items()}

    def _request(self, web, context, method, path, *, body=None, headers=None):
        host, port = web.pairing_address
        with socket.create_connection((web.host, web.port), timeout=3) as raw:
            with context.wrap_socket(raw, server_hostname=host) as tls:
                pin = hashlib.sha256(tls.getpeercert(binary_form=True)).hexdigest()
                self.assertEqual(tls.version(), "TLSv1.3")
                with closing(http.client.HTTPConnection(host, port)) as connection:
                    connection.sock = tls
                    connection.request(method, path, body=body, headers=headers or {})
                    response = connection.getresponse()
                    return response.status, json.loads(response.read()), pin

    def test_public_qr_pins_a_loopback_service_with_isolated_device_credentials(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            web, offer = self._start(root, _PUBLIC_PORT)
            identity, = root.glob("*/identity.pem")
            context = ssl.create_default_context(cafile=str(identity))
            self.assertEqual(set(offer), {"v", "host", "port", "pin", "code"})
            self.assertEqual((offer["v"], offer["host"], offer["port"]), ("2", _RELAY, str(_PUBLIC_PORT)))
            self.assertEqual(web.host, "127.0.0.1")
            self.assertNotEqual(web.port, _PUBLIC_PORT)

            body = json.dumps({"code": offer["code"]})
            headers = {"Content-Type": "application/json"}
            localhost = {**headers, "Host": f"127.0.0.1:{web.port}"}
            browser = {**headers, "Origin": f"https://{_RELAY}:{_PUBLIC_PORT}"}
            self.assertEqual(self._request(web, context, "POST", "/api/pair", body=body, headers=localhost)[0], 403)
            self.assertEqual(self._request(web, context, "POST", "/api/pair", body=body, headers=browser)[0], 403)
            status, device, pin = self._request(web, context, "POST", "/api/pair", body=body, headers=headers)
            self.assertEqual(status, 201)
            self.assertEqual(pin, offer["pin"])
            self.assertEqual(self._request(web, context, "POST", "/api/pair", body=body, headers=headers)[0], 403)
            self.assertEqual(web.list_devices(), [device["device_id"]])
            auth = {"Authorization": f"Bearer {device['token']}"}
            self.assertEqual(self._request(web, context, "GET", "/api/ping", headers=auth)[0], 200)

            abandoned_code = parse_qs(urlsplit(web.issue_pairing()).query)["code"][0]
            web.clear_pairing()
            self.assertEqual(self._request(web, context, "POST", "/api/pair",
                                           body=json.dumps({"code": abandoned_code}), headers=headers)[0], 403)
            context.maximum_version = ssl.TLSVersion.TLSv1_2
            with self.assertRaises(ssl.SSLError):
                self._request(web, context, "GET", "/api/ping", headers=auth)
            context.maximum_version = ssl.TLSVersion.MAXIMUM_SUPPORTED

            other, other_offer = self._start(root, _PUBLIC_PORT + 1)
            other_identity, = (path for path in root.glob("*/identity.pem") if path != identity)
            other_context = ssl.create_default_context(cafile=str(other_identity))
            self.assertNotEqual(other_offer["pin"], pin)
            self.assertEqual(other.list_devices(), [])
            self.assertEqual(self._request(other, other_context, "GET", "/api/ping", headers=auth)[0], 401)

            web.close()
            restarted, restarted_offer = self._start(root, _PUBLIC_PORT)
            self.assertEqual(restarted_offer["pin"], pin)
            self.assertEqual(self._request(restarted, context, "GET", "/api/ping", headers=auth)[0], 200)
            image_url = "/api/image?key=codex%1Fsession%1Fproject&size=thumb&ref=" + "a" * 64
            self.assertEqual(self._request(restarted, context, "GET", image_url, headers=auth)[0], 404)
            self.assertTrue(restarted.revoke(device["device_id"]))
            self.assertEqual(self._request(restarted, context, "GET", image_url, headers=auth)[0], 401)
            self.assertEqual(self._request(restarted, context, "GET", "/api/ping", headers=auth)[0], 401)


class TestSshTunnel(unittest.TestCase):
    def test_requires_remote_bind_ack_and_terminates_owned_master(self):
        with TemporaryDirectory() as directory, socket.socket(socket.AF_UNIX) as control:
            identity, known_hosts = (Path(directory) / name for name in ("identity", "known hosts"))
            identity.touch()
            known_hosts.touch()
            with self.assertRaises(ValueError):
                SshTunnel(_RELAY, _PUBLIC_PORT, _PUBLIC_PORT, 5000, identity, known_hosts)
            tunnel = SshTunnel(_RELAY, 2222, _PUBLIC_PORT, 5000, identity, known_hosts)
            self.addCleanup(tunnel.close)
            master = Mock(poll=Mock(return_value=None))

            def start_master(*args, **kwargs):
                control.bind(str(tunnel._control))
                self.assertFalse(tunnel.connected)
                return master

            with patch("deskhelm_cli.link.subprocess.Popen", side_effect=start_master) as start, \
                    patch("deskhelm_cli.link.subprocess.run", return_value=subprocess.CompletedProcess([], 1)) as forward:
                self.assertFalse(tunnel.connect())
                self.assertFalse(tunnel.connected)
            command, = start.call_args.args
            self.assertIn("-M", command)
            self.assertIn("StrictHostKeyChecking=yes", command)
            self.assertIn("IdentityAgent=none", command)
            self.assertIn("deskhelm-relay@" + _RELAY, command)
            self.assertTrue(start.call_args.kwargs["start_new_session"])
            command, = forward.call_args.args
            self.assertEqual(command[-6:], ["-O", "forward", "-R", "0.0.0.0:8443:127.0.0.1:5000", "--",
                                            "deskhelm-relay@" + _RELAY])
            master.terminate.assert_called_once()
            self.assertFalse(tunnel._control.exists())


if __name__ == "__main__":
    unittest.main()
