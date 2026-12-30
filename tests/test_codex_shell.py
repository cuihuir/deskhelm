from contextlib import redirect_stdout
import io
import os
from pathlib import Path
import shutil
import subprocess
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import UUID

from deskhelm_cli import discovery, shell


class CodexShellTests(unittest.TestCase):
    def test_enable_once_preserves_existing_startup_file(self):
        with TemporaryDirectory() as temp, patch.dict(os.environ, {"ZDOTDIR": temp, "HOME": temp}), redirect_stdout(io.StringIO()):
            rc = Path(temp) / ".zshrc"
            rc.write_bytes(b"export EXISTING=yes")
            rc.chmod(0o640)
            self.assertEqual(shell.initialize(["--install", "zsh"]), 0)
            once = rc.read_bytes()
            self.assertEqual(once, b"export EXISTING=yes\n" + shell._INIT_LINE.encode() + b"\n")
            self.assertEqual(shell.initialize(["--install", "zsh"]), 0)
            self.assertEqual(rc.read_bytes(), once)
            self.assertEqual(rc.stat().st_mode & 0o777, 0o640)

    def test_a_fresh_account_joins_before_its_next_login(self):
        """~/.local/bin did not exist at login, so it is not on PATH yet."""
        for program, name in (("bash", ".bashrc"), ("zsh", ".zshrc")):
            executable = shutil.which(program)
            if executable is None:
                continue
            with self.subTest(shell=program), TemporaryDirectory() as temp:
                command = Path(temp) / ".local/bin/deskhelm"
                command.parent.mkdir(parents=True)
                body = Path(temp) / "body"
                body.write_text(shell._FUNCTION)
                command.write_text(f'#!/bin/sh\ncat "{body}"\n')
                command.chmod(0o755)
                env = {"HOME": temp, "ZDOTDIR": temp, "PATH": "/usr/bin:/bin", "TERM": "dumb"}
                with patch.dict(os.environ, env, clear=True), redirect_stdout(io.StringIO()):
                    self.assertEqual(shell.initialize(["--install", program]), 0)
                self.assertTrue((Path(temp) / name).is_file())
                result = subprocess.run([executable, "-ic", "typeset -f codex >/dev/null && command -v deskhelm"],
                                        env=env, capture_output=True, text=True, timeout=10)
                self.assertEqual((result.returncode, result.stdout.strip()), (0, str(command)), result.stderr)

    def test_a_terminal_starts_the_services_unless_the_user_stopped_them(self):
        with TemporaryDirectory() as temp, patch.object(discovery, "runtime_directory", return_value=Path(temp)):
            with patch.object(discovery, "manage", return_value=0) as start:
                self.assertTrue(discovery.ready())
                start.assert_called_once_with(quiet=True)
                (Path(temp) / "discovery.off").touch()
                self.assertFalse(discovery.ready())
                start.assert_called_once()
            with redirect_stdout(io.StringIO()):
                (Path(temp) / "discovery.off").unlink()
                self.assertEqual(discovery.manage(stop=True), 0)
            self.assertTrue((Path(temp) / "discovery.off").exists())
            with patch.object(discovery, "ensure_bridge"), patch.object(discovery, "bridge_protocol", return_value="v2"), \
                    patch.object(discovery, "_request", return_value=True):
                self.assertEqual(discovery.manage(quiet=True), 0)
                self.assertTrue(discovery.ready())

    def test_hook_in_bash_and_zsh(self):
        with TemporaryDirectory() as temp:
            root = Path(temp)
            init = root / "init"
            init.write_text(shell._FUNCTION)
            vendor = root / "codex"
            vendor.write_text('#!/bin/sh\nprintf "%s\\n" "vendor:$*"\nexit 17\n')
            vendor.chmod(0o755)
            for program, flags in (("bash", ["--noprofile", "--norc"]), ("zsh", ["-f"])):
                executable = shutil.which(program)
                if executable is None:
                    continue
                env = {**os.environ, "PATH": temp + os.pathsep + os.environ["PATH"],
                       "INIT": str(init), "XDG_RUNTIME_DIR": temp}

                def run(script):
                    return subprocess.run([executable, *flags, "-ic", script], capture_output=True,
                                          env=env, text=True, timeout=5)

                with self.subTest(shell=program):
                    result = run('. "$INIT"; typeset -f codex >/dev/null || exit 2; codex --version')
                    self.assertEqual((result.returncode, result.stdout.strip()), (17, "vendor:--version"))
                    result = run('function codex { echo existing; }; . "$INIT"; codex')
                    self.assertEqual((result.returncode, result.stdout.strip()), (0, "existing"))
                    result = run('alias codex=false; . "$INIT"; ! typeset -f codex >/dev/null && alias codex')
                    self.assertEqual(result.returncode, 0, result.stderr)
                    self.assertIn("false", result.stdout)

    def test_only_interactive_native_launches_join_a_live_service(self):
        tid = str(UUID(int=42))
        with (patch.object(shell.shutil, "which", return_value="/bin/codex"),
              patch.object(shell.sys.stdin, "isatty", return_value=True),
              patch.object(shell.sys.stdout, "isatty", return_value=True),
              patch.object(shell, "ready", return_value=True) as service,
              patch("deskhelm_codex_adapter.host.run_codex_host", return_value=3) as host,
              patch.object(shell.os, "execv", side_effect=SystemExit) as vendor):
            self.assertEqual(shell.launch([]), 3)
            self.assertTrue(host.call_args.kwargs["native_launch"])
            self.assertFalse(host.call_args.kwargs["start_bridge"])
            self.assertFalse(host.call_args.kwargs["yolo"])
            for option in ("--yolo", "--dangerously-bypass-approvals-and-sandbox"):
                self.assertEqual(shell.launch([option]), 3)
                self.assertTrue(host.call_args.kwargs["yolo"])
                self.assertEqual(host.call_args.kwargs["native_args"], (option,))
            launches = (
                (["-m", "gpt-6-luna"], False, "gpt-6-luna", False),
                (["-m", "resume"], False, "resume", False),
                (["--yolo", "--model=example"], False, "example", True),
                (["--model", "example", "--yolo"], False, "example", True),
                (["resume"], True, None, False),
                (["resume", tid], True, None, False),
                (["resume", "a saved session", "--model", "example"], True, "example", False),
                (["-mexample", "resume", "--last"], True, "example", False),
                (["resume", "--all", "--last", "-m=example"], True, "example", False),
            )
            for args, resume, model, yolo in launches:
                with self.subTest(args=args):
                    self.assertEqual(shell.launch(args), 3)
                    options = host.call_args.kwargs
                    self.assertEqual(options["native_args"], tuple(args))
                    self.assertEqual((options["native_resume"], options["native_model"], options["yolo"]),
                                     (resume, model, yolo))
            for args in (["exec", "hello"], ["--version"], ["-m"], ["--model", "-m"],
                         ["-m", "example", "initial prompt"], ["-m", "example", "exec"],
                         ["resume", tid, "initial prompt"], ["resume", "--yolo"], ["resume", "--help"],
                         ["resume", "--last", "prompt"], ["-m", "example", "--model", "other"],
                         ["--", "--yolo"]):
                with self.assertRaises(SystemExit):
                    shell.launch(args)
                vendor.assert_called_with("/bin/codex", ["codex", *args])
            self.assertEqual(service.call_count, 3 + len(launches))
            service.return_value = False
            with self.assertRaises(SystemExit):
                shell.launch(["--yolo"])
            vendor.assert_called_with("/bin/codex", ["codex", "--yolo"])
            with self.assertRaises(SystemExit):
                shell.launch([])
            self.assertEqual(host.call_count, 3 + len(launches))

    def test_shell_preflight_keeps_prompt_arguments_out_of_host_argv(self):
        for data, status in (
            (b"-m\0example\0resume\0a saved session\0", 0),
            (b"resume\0thread\0prompt\nwith whitespace\0", 1),
            (b"--model\0", 1), (b"--version", 1), (b"x" * 16384 + b"\0", 1),
        ):
            with self.subTest(status=status), patch.object(shell.sys, "stdin") as stdin:
                stdin.buffer = io.BytesIO(data)
                self.assertEqual(shell.launch(["--check-stdin"]), status)
