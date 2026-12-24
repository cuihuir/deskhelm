from __future__ import annotations

import http.client
import json
import os
from pathlib import Path
import shutil
import socket
import ssl
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import Mock, patch
from urllib.parse import parse_qs, urlencode, urlsplit

from deskhelm_core.server import BridgeServer
from deskhelm_protocol import SessionKey
from deskhelm_web import WebSurface
from deskhelm_web.lan import LanSurface
from deskhelm_web.launch import NativeLaunch


class NativeLaunchTests(unittest.TestCase):
    def test_full_access_available_for_codex_and_claude_in_granted_directories(self):
        with TemporaryDirectory() as directory, patch("deskhelm_web.launch.shutil.which", return_value="/bin/kitty"), \
                patch("deskhelm_web.launch.subprocess.Popen", return_value=Mock(poll=Mock(return_value=None))) as spawn:
            path = Path(directory) / "bridge.sock"
            projects = [f"demo={directory}"]
            launch = NativeLaunch(path, [], Event())
            self.assertFalse(launch.catalog()["codex_full_access"])
            command = {"epoch": launch.catalog()["epoch"], "command_id": "test-launch", "project_id": "demo",
                       "agent_id": "codex", "access": "full"}
            self.assertEqual(launch.submit("web", command, connected=True)[0], 403)
            launch = NativeLaunch(path, projects, Event())
            self.assertTrue(launch.catalog()["codex_full_access"])
            command["epoch"] = launch.catalog()["epoch"]
            self.assertEqual(launch.submit("web", {**command, "project_id": "other"}, connected=True)[0], 403)
            for change in ({"agent_id": "grok"}, {"access": True}, {"access": "--yolo"}):
                self.assertEqual(launch.submit("web", {**command, **change}, connected=True)[0], 400)
            spawn.assert_not_called()
            for _ in range(2):
                self.assertEqual(launch.submit("web", command, connected=True)[0], 202)
            del command["access"]
            self.assertEqual(launch.submit("web", command, connected=True)[0], 409)
            spawn.assert_called_once()
            self.assertEqual(spawn.call_args.args[0][-2:], ["--yolo", "--prepare-empty-thread"])
            self.assertTrue(launch.catalog()["claude_full_access"])
            command.update(agent_id="claude", command_id="launch-claude", access="full")
            self.assertEqual(launch.submit("web", command, connected=True)[0], 202)
            self.assertEqual(spawn.call_args.args[0][-1], "--claude-full-access")
            del command["access"]
            self.assertEqual(launch.submit("web", command, connected=True)[0], 409)

    def test_codex_receipt_uses_first_ready_binding_and_survives_a_thread_switch(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            launch = NativeLaunch(root / "bridge.sock", [f"demo={root}"], Event())

            def start(*args, cwd, **kwargs):
                self.assertTrue(root.samefile(cwd))
                return Mock(poll=Mock(return_value=None))

            with patch("deskhelm_web.launch.shutil.which", side_effect=lambda name, **_: f"/bin/{name}"), \
                    patch("deskhelm_web.launch.subprocess.Popen", side_effect=start) as spawn:
                epoch = launch.catalog()["epoch"]
                command = {"epoch": epoch, "command_id": "test-launch", "project_id": "demo", "agent_id": "codex"}
                self.assertEqual(launch.submit("device-1", command, connected=True)[0], 202)
                self.assertEqual(launch.submit("device-1", command, connected=False)[0], 202)
                spawn.assert_called_once()
                argv = spawn.call_args.args[0]
                launch_id = argv[argv.index("--session-id") + 1]
                self.assertEqual(argv[argv.index("--socket") + 1], str(root / "bridge.sock"))
                self.assertEqual(argv[argv.index("--codex-sandbox") + 1], "read-only")
                self.assertNotIn("--yolo", argv)
                query = urlencode({"epoch": epoch, "command_id": "test-launch"})
                first = SessionKey("codex", f"{launch_id}-{'1' * 32}", "demo")
                second = SessionKey("codex", f"{launch_id}-{'2' * 32}", "demo")
                other = SessionKey("codex", f"{launch_id}-{'3' * 32}", "other-project")
                unrelated = SessionKey("codex", "unrelated", "demo")
                ready = {"lifecycle": "active", "activity": "idle", "opened_at": 1}
                starting = {**ready, "activity": "starting"}
                launch.observe({unrelated: ready, other: ready, first: starting})
                self.assertEqual(launch.read("device-1", query)[0], 202)
                launch.observe({first: ready})
                launch.observe({second: ready})
                self.assertEqual(launch.read("device-1", query), (200, {
                    "command_id": "test-launch", "status": "opened", "code": "session_opened", "session": first.to_dict(),
                }))
                self.assertEqual(launch.read("device-2", query)[0], 404)
                self.assertEqual(launch.submit("device-1", {**command, "agent_id": "grok"}, connected=True)[0], 409)

    def test_root_change_fences_old_submissions_but_preserves_the_accepted_launch_receipt(self):
        with TemporaryDirectory() as path:
            stopped = Event()
            launch = NativeLaunch(Path(path) / "bridge.sock", (), stopped, roots=[f"work={path}"])
            epoch = launch.catalog()["epoch"]
            command = {"epoch": epoch, "command_id": "already-started", "project_id": "work", "agent_id": "grok"}
            with patch("deskhelm_web.launch.shutil.which", return_value="/bin/kitty"), \
                    patch("deskhelm_web.launch.subprocess.Popen", return_value=Mock(poll=Mock(return_value=None))) as spawn:
                self.assertEqual(launch.submit("web", command, connected=True)[0], 202)
                launch.replace_roots({})
                self.assertEqual(launch.submit("web", command, connected=True)[0], 409)
                current = launch.catalog()["epoch"]
                self.assertEqual(launch.submit("web", dict(command, epoch=current), connected=True)[0], 403)
                argv = spawn.call_args.args[0]
                key = SessionKey("grok", argv[argv.index("--session-id") + 1], "work")
                launch.observe({key: {"lifecycle": "active", "activity": "idle", "opened_at": 1}})
                query = urlencode({"epoch": epoch, "command_id": command["command_id"]})
                self.assertEqual(launch.read("web", query)[1]["session"], key.to_dict())
                self.assertEqual(launch.read("web", query.replace(epoch, current))[0], 409)
                spawn.assert_called_once()

    def test_unconfirmed_launch_is_retained_without_publishing_a_new_process(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            launch = NativeLaunch(root / "bridge.sock", [f"demo={root}"], Event())
            restarted = NativeLaunch(root / "bridge.sock", [f"demo={root}"], Event())
            with patch("deskhelm_web.launch.shutil.which", return_value="/bin/kitty"), \
                    patch("deskhelm_web.launch.time.monotonic", return_value=10) as clock, \
                    patch("deskhelm_web.launch.subprocess.Popen", return_value=Mock(poll=Mock(return_value=None))) as spawn:
                command = {"epoch": launch.catalog()["epoch"], "command_id": "test-launch", "project_id": "demo", "agent_id": "grok"}
                self.assertEqual(launch.submit("device-1", command, connected=True)[0], 202)
                clock.return_value = 100
                self.assertEqual(launch.submit("device-1", command, connected=True)[1]["status"], "unknown")
                self.assertEqual(launch.submit("device-2", command, connected=True)[1]["error"], "launch_busy")
                self.assertEqual(restarted.submit("device-1", command, connected=True)[1]["error"], "launch_epoch_changed")
                spawn.assert_called_once()

    def test_launch_catalog_and_requests_require_local_opt_in(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            launch = NativeLaunch(root / "bridge.sock", [], Event())
            self.assertFalse(launch.catalog()["enabled"])
            command = {"epoch": launch.catalog()["epoch"], "command_id": "test-launch", "project_id": "demo", "agent_id": "grok"}
            self.assertEqual(launch.submit("device-1", command, connected=True)[1]["error"], "launch_disabled")
            for directive in ("project=relative", f"project={root / 'missing'}", f"bad id={root}", f"-o={root}"):
                with self.subTest(directive=directive), self.assertRaises(ValueError):
                    NativeLaunch(root / "bridge.sock", [directive], Event())
            with self.assertRaises(ValueError):
                NativeLaunch(root / "bridge.sock", [f"a={root}"], Event(), roots=[f"a={root}"])

    def test_browsing_is_paged_and_only_enters_real_directories_in_explicit_roots(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            projects = root / "projects"
            projects.mkdir()
            for index in range(35):
                (projects / f"work {index:02}").mkdir()
            (projects / "file").touch()
            (projects / "escape").symlink_to(root)
            (projects / "work 00" / "测试").mkdir()
            launch = NativeLaunch(root / "bridge.sock", [f"one={root}"], Event(),
                                  roots=[f"work={projects}", f"other={projects / 'work 01'}"])
            catalog = launch.catalog()
            self.assertEqual([item.get("browse", False) for item in catalog["projects"]], [False, True, True])

            def browse(name, page=0, epoch=catalog["epoch"]):
                return launch.browse(urlencode({"epoch": epoch, "directory": name, "page": page}))

            for invalid in ("one", "..", "work/..", str(root), "work 00"):
                self.assertEqual(browse(invalid)[0], 403)
            self.assertEqual(browse("work", epoch="old")[0], 409)
            self.assertEqual(browse("work", -1)[0], 400)
            self.assertEqual(launch.browse("page=0&directory=work&directory=other")[0], 400)
            first, last = browse("work")[1], browse("work", 1)[1]
            self.assertTrue(first["more"])
            self.assertFalse(last["more"])
            self.assertEqual([item["label"] for item in first["projects"] + last["projects"]],
                             [f"work {index:02}" for index in range(35)])
            self.assertNotIn(str(root), json.dumps(first))
            self.assertEqual(browse("other")[1]["projects"], [])
            child = first["projects"][0]["id"]
            grandchild, = browse(child)[1]["projects"]
            self.assertEqual(grandchild["label"], "测试")
            # Even if the same final inode can be reached through a replacement
            # symlink, the selected ancestor no longer matches.
            (projects / "work 00").rename(root / "moved")
            (projects / "work 00").symlink_to(root / "moved")
            self.assertEqual(browse(grandchild["id"])[0], 409)
            with patch("deskhelm_web.launch.shutil.which", return_value="/bin/kitty"), \
                    patch("deskhelm_web.launch.subprocess.Popen") as spawn:
                command = {"epoch": catalog["epoch"], "command_id": "nested-test",
                           "project_id": grandchild["id"], "agent_id": "claude"}
                self.assertEqual(launch.submit("web", command, connected=True)[1]["status"], "failed")
                spawn.assert_not_called()


@unittest.skipUnless(shutil.which("openssl") and ssl.HAS_TLSv1_3, "OpenSSL with TLS 1.3 is required")
class PairedLaunchTests(unittest.TestCase):
    def _request(self, web, context, method, path, *, value=None, headers=None):
        advertised, port = web.pairing_address
        with socket.create_connection((web.host, web.port), timeout=3) as raw:
            with context.wrap_socket(raw, server_hostname=advertised) as tls:
                connection = http.client.HTTPConnection(advertised, port)
                connection.sock = tls
                try:
                    headers = headers or {}
                    if value is not None:
                        headers = {**headers, "Content-Type": "application/json"}
                    connection.request(method, path, body=json.dumps(value) if value is not None else None, headers=headers)
                    response = connection.getresponse()
                    return response.status, json.loads(response.read())
                finally:
                    connection.close()

    def test_paired_launch_opens_a_real_host_on_the_selected_bridge(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = Path(directory.name)
        project = root / "local project"
        project.mkdir()
        bin_dir = root / "bin"
        bin_dir.mkdir()
        kitty = bin_dir / "kitty"
        # Headless stand-in for Kitty. It starts the real host with the original
        # argv and cwd and leaves the vendor's native transport in place.
        kitty.write_text('#!/bin/sh\n[ "$1" = "--session=none" ] && [ "$2" = "--hold" ] || exit 1\nshift 2\nexec "$@"\n')
        claude = bin_dir / "claude"
        claude.write_text('''#!/usr/bin/env python3
import json, os, sys
if sys.argv[1:] == ['--version']:
    print('Claude Test')
    sys.exit(0)
assert os.getcwd().endswith('/local project')
line = json.loads(sys.stdin.readline())
assert line['request'] == {'subtype': 'initialize'}
assert '--permission-mode' in sys.argv and sys.argv[sys.argv.index('--permission-mode') + 1] == 'default'
print(json.dumps({'type': 'control_response', 'response': {
    'subtype': 'success', 'request_id': line['request_id'],
}}), flush=True)
for line in sys.stdin:
    raise AssertionError('Launch should not send a prompt')
''')
        for executable in (kitty, claude):
            executable.chmod(0o700)
        socket_path = root / "selected.sock"
        bridge = BridgeServer(socket_path, tick_seconds=0.05)
        bridge.start()
        self.addCleanup(bridge.close)
        with patch.dict(os.environ, {"PATH": f"{bin_dir}:/usr/bin:/bin"}):
            web = LanSurface(socket_path, host="1.1.1.1", port=41321, public=True,
                             state_dir=root, launch_projects=[f"work={project}"], launch_roots=[f"repo={root}"])
        web.start()
        self.addCleanup(web.close)
        self.assertTrue(web.client.wait_ready(3))
        identity, = root.glob("*/identity.pem")
        context = ssl.create_default_context(cafile=str(identity))

        def enroll():
            code = parse_qs(urlsplit(web.issue_pairing()).query)["code"][0]
            status, device = self._request(web, context, "POST", "/api/pair", value={"code": code})
            self.assertEqual(status, 201)
            return device["device_id"], {"Authorization": f"Bearer {device['token']}"}

        device_id, auth = enroll()
        _, second_auth = enroll()
        self.assertEqual(self._request(web, context, "GET", "/api/launch/catalog")[0], 401)
        browser = {**auth, "Origin": "https://1.1.1.1:41321"}
        self.assertEqual(self._request(web, context, "GET", "/api/launch/catalog", headers=browser)[0], 403)
        status, catalog = self._request(web, context, "GET", "/api/launch/catalog", headers=auth)
        self.assertEqual(status, 200)
        self.assertEqual(catalog["projects"], [{"id": "work", "label": "work"},
                                               {"id": "repo", "label": "repo", "browse": True}])
        self.assertNotIn(str(project), json.dumps(catalog))
        self.assertIn({"id": "claude", "label": "Claude Code"}, catalog["vendors"])
        path = f"/api/launch/catalog?epoch={catalog['epoch']}&directory=repo&page=0"
        self.assertEqual(self._request(web, context, "GET", path)[0], 401)
        status, choices = self._request(web, context, "GET", path, headers=auth)
        self.assertEqual(status, 200)
        selected = next(item["id"] for item in choices["projects"] if item["label"] == project.name)
        command = {"epoch": catalog["epoch"], "command_id": "launch-one", "project_id": selected, "agent_id": "claude"}
        status, response = self._request(web, context, "POST", "/api/launch", value={**command, "cwd": "/tmp"}, headers=auth)
        self.assertEqual((status, response["error"]), (400, "invalid_launch_request"))
        status, response = self._request(web, context, "POST", "/api/launch", value={**command, "project_id": "other"}, headers=auth)
        self.assertEqual((status, response["error"]), (403, "launch_not_allowed"))
        status, response = self._request(web, context, "POST", "/api/launch", value=command, headers=auth)
        self.assertEqual((status, response["status"]), (202, "pending"))
        terminal, = web._launch._terminals.values()

        def stop_host():
            if terminal.poll() is None:
                terminal.terminate()
                terminal.wait(timeout=5)

        self.addCleanup(stop_host)
        query = "/api/launch?" + urlencode({name: command[name] for name in ("epoch", "command_id")})
        self.assertEqual(self._request(web, context, "GET", query, headers=second_auth)[0], 404)
        deadline = time.monotonic() + 5
        while status == 202 and time.monotonic() < deadline:
            status, response = self._request(web, context, "GET", query, headers=auth)
            if status == 202:
                time.sleep(0.05)
        self.assertEqual((status, response["status"]), (200, "opened"))
        session = response["session"]
        self.assertEqual((session["agent_id"], session["project_id"]), ("claude", project.name))
        self.assertRegex(session["session_id"], r"^mobile-[0-9a-f]+-[0-9a-f]{32}$")
        self.assertEqual(self._request(web, context, "POST", "/api/launch", value=command, headers=auth), (status, response))
        _, snapshot = self._request(web, context, "GET", "/api/snapshot", headers=auth)
        self.assertIsNone(snapshot["focus"])
        self.assertEqual([item["session_id"] for item in snapshot["sessions"]], [session["session_id"]])
        self.assertEqual(snapshot["transcripts"], {})
        self.assertTrue(web.revoke(device_id))
        self.assertEqual(self._request(web, context, "GET", query, headers=auth)[0], 401)
        self.assertEqual(self._request(web, context, "POST", "/api/launch", value=command, headers=auth)[0], 401)
        web.close()
        self.assertIsNone(terminal.poll())

    def test_browser_launch_requires_authentication_and_explicit_grants(self):
        with TemporaryDirectory() as directory:
            socket_path = Path(directory) / "bridge.sock"
            token = "web-launch-test-token-0123456789"
            web = WebSurface(socket_path, host="127.0.0.1", port=0, access_token=token)
            web.start()
            try:
                connection = http.client.HTTPConnection(web.host, web.port, timeout=3)
                try:
                    connection.request("GET", "/api/launch/catalog")
                    self.assertEqual(connection.getresponse().status, 401)
                    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
                    connection.request("GET", "/api/launch/catalog", headers=headers)
                    catalog = json.loads(connection.getresponse().read())
                    self.assertFalse(catalog["enabled"])
                    command = json.dumps({"epoch": catalog["epoch"], "command_id": "browser-test",
                                          "project_id": "demo", "agent_id": "codex"})
                    connection.request("POST", "/api/launch", command, {**headers, "Origin": "https://example.org"})
                    self.assertEqual(json.loads(connection.getresponse().read())["error"], "origin_not_allowed")
                    connection.request("POST", "/api/launch", command, headers)
                    self.assertEqual(json.loads(connection.getresponse().read())["error"], "launch_disabled")
                finally:
                    connection.close()
            finally:
                web.close()
