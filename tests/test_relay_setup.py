from contextlib import redirect_stderr
import io
import os
from pathlib import Path
import shlex
import socket
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from deskhelm_cli import main, relay_setup as setup
from deskhelm_web.lan import LanSurface


class RelaySetupTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        self.enterContext(patch.dict(os.environ, XDG_CONFIG_HOME=directory.name))
        self.enterContext(redirect_stderr(io.StringIO()))
        self.launcher = setup.relay_launcher()
        self.args = ['relay', 'setup', 'user@8.8.8.8']

    def test_invalid_inputs_and_existing_launcher_stop_before_management_ssh(self):
        with patch.object(setup, '_install') as install:
            for flags in [['--port', '22'], ['--ssh-port', '28768'], ['--name', '../old']]:
                self.assertEqual(main(self.args + flags), 1)
            self.launcher.parent.mkdir(parents=True)
            self.launcher.write_text('old')
            self.assertEqual(main(self.args), 1)
            self.assertEqual(self.launcher.read_text(), 'old')
            install.assert_not_called()

    def test_retry_after_closed_route_preserves_keys_and_rejects_changed_host(self):
        args = self.args + ['--name', 'east']
        launcher = setup.named_launcher('east')
        known = launcher.parent / 'known_hosts'
        key = launcher.parent / 'workstation'
        with patch.object(setup, '_install', return_value='ssh-ed25519 first') as install, \
                patch.object(setup, '_check', side_effect=[TimeoutError(), None]) as check:
            self.assertEqual(main(args), 1)
            self.assertFalse(launcher.exists())
            original = key.read_bytes()
            self.assertEqual(main(args), 0)
            self.assertFalse(self.launcher.exists())
            self.assertEqual(launcher.stat().st_mode & 0o777, 0o700)
            self.assertEqual(key.read_bytes(), original)
            install.return_value = 'ssh-ed25519 changed'
            self.assertEqual(main(args), 1)
            self.assertEqual(known.read_text(), '[8.8.8.8]:28767 ssh-ed25519 first\n')
            self.assertEqual(check.call_count, 2)
            with patch('os.execv') as execute:
                main(['relay', '--name', 'east'])
                execute.assert_called_once_with(launcher, [str(launcher)])

    def test_management_ssh_sends_only_restricted_public_configuration(self):
        run = subprocess.run
        calls = []

        def intercept(command, **kwargs):
            if command[0] != 'ssh':
                return run(command, **kwargs)
            calls.append(command)
            return subprocess.CompletedProcess(command, 0, 'ssh-ed25519 ' + 'A' * 68)

        with patch.object(subprocess, 'run', side_effect=intercept), patch.object(setup, '_check'):
            self.assertEqual(main(self.args), 0)
        self.assertEqual(len(calls), 2)
        for call in calls:
            self.assertIn('StrictHostKeyChecking=yes', call)
            self.assertNotIn('PRIVATE KEY', call[-1])
        args = shlex.split(calls[0][-1])
        self.assertEqual(args[:4], ['sudo', '--', '/bin/bash', '-c'])
        self.assertIn('MaxSessions 0', args[-3])
        self.assertIn('permitlisten="0.0.0.0:28768"', args[-2])
        self.assertIn('ProtectSystem=strict', args[-1])
        subprocess.run(['bash', '-n', '-c', args[4]], check=True)

    def test_probe_checks_real_tls_and_refuses_wrong_pin(self):
        web = LanSurface(self.root / 'bridge.sock', host='8.8.8.8', port=28768, public=True, state_dir=self.root)
        web.start()
        self.addCleanup(web.close)
        connect = socket.create_connection
        with patch.object(socket, 'create_connection', side_effect=lambda *a, **kw: connect((web.host, web.port), 3)):
            setup._probe(web, self.root)
            with patch.object(web, '_pin', '0' * 64), self.assertRaises(RuntimeError):
                setup._probe(web, self.root)
