from __future__ import annotations

from contextlib import redirect_stderr
import io
import os
from pathlib import Path
import pty
import shutil
import socket
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from uuid import UUID

from deskhelm_claude_adapter import discovery, live_launch
from deskhelm_claude_adapter.live_transport import live_marker_address
from deskhelm_cli import main as deskhelm_main, shell


class ClaudeLiveLaunchTests(unittest.TestCase):
    def test_known_interactive_arguments_and_native_passthrough(self):
        for args in (
            [], ["--model", "sonnet"], ["--continue", "--strict-mcp-config"],
            ["--resume"], ["-r", "saved conversation", "--fork-session"],
            ["--plugin-dir", "/local/plugin", "--plugin-dir=/another/plugin"],
            ["--permission-mode=plan"], ["--dangerously-skip-permissions"],
        ):
            with self.subTest(args=args):
                self.assertIsNotNone(live_launch._interactive_options(args))
        for args in (
            ["-p", "initial prompt"], ["--print", "initial prompt"], ["--bare"],
            ["--safe-mode"], ["--restricted"], ["--version"], ["--bg"], ["--init-only"],
            ["--output-format", "stream-json"], ["agents", "--json"],
            ["--model", "sonnet", "initial prompt"], ["--model"], ["--model=sonnet", "--help"],
            ["--resume", "a", "-p"], ["--", "--continue"],
        ):
            with self.subTest(args=args):
                self.assertIsNone(live_launch._interactive_options(args))

    def test_shell_preflight_keeps_unknown_arguments_out_of_launcher_argv(self):
        for data, expected in (
            (b"--model\0sonnet\0", 0), (b"--resume\0saved\0--fork-session\0", 0),
            (b"--print\0multiline\ntext\0", 1), (b"--resume\0saved\0initial prompt\0", 1),
            (b"--model\0", 1), (b"-r", 1), (b"x" * 16384 + b"\0", 1),
        ):
            with self.subTest(data=data[:80]), patch.object(live_launch.sys, "stdin") as stdin:
                stdin.buffer = io.BytesIO(data)
                self.assertEqual(live_launch.launch(["--check-stdin"]), expected)

    def test_service_unavailable_and_automation_exec_original_vendor(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(live_launch.shutil, "which", return_value="/bin/claude"),
            patch.object(live_launch, "_foreground", return_value=True) as foreground,
            patch("deskhelm_cli.discovery._request", return_value=False) as discovery_probe,
            patch.object(live_launch, "bridge_protocol", return_value="none") as bridge_probe,
            patch.object(live_launch, "_launch_with_mod") as integrated,
            patch.object(live_launch.os, "execv", side_effect=SystemExit) as vendor,
        ):
            for args in ([], ["--bare"], ["--safe-mode"], ["--print", "a prompt"]):
                with self.assertRaises(SystemExit):
                    live_launch.launch(args)
                vendor.assert_called_with("/bin/claude", ["claude", *args])
            self.assertEqual(discovery_probe.call_count, 1)
            bridge_probe.assert_not_called()
            discovery_probe.return_value = True
            with self.assertRaises(SystemExit):
                live_launch.launch(["--continue"])
            bridge_probe.assert_called_once()
            with patch.dict(os.environ, {"CLAUDE_CODE_CHILD_SESSION": "1"}):
                with self.assertRaises(SystemExit):
                    live_launch.launch([])
            self.assertEqual(discovery_probe.call_count, 2)
            foreground.return_value = False
            with self.assertRaises(SystemExit):
                live_launch.launch([])
            self.assertEqual(discovery_probe.call_count, 2)
            integrated.assert_not_called()

    def test_future_and_unlabelled_versions_allow_vendor_capability_proof(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(live_launch.shutil, "which", return_value="/bin/claude"),
            patch.object(live_launch, "_foreground", return_value=True),
            patch("deskhelm_cli.discovery._request", return_value=True),
            patch.object(live_launch, "bridge_protocol", return_value="v2"),
            patch.object(live_launch, "_read_cli") as version_command,
            patch.object(live_launch, "_launch_with_mod", side_effect=SystemExit) as integrated,
            patch.object(live_launch.os, "execv") as vendor,
        ):
            for output, expected in ((b"3.0.0 (Claude Code)\n", "3.0.0 (Claude Code)"), (b"", "unknown")):
                version_command.return_value = output
                with self.assertRaises(SystemExit):
                    live_launch.launch([])
                self.assertEqual(integrated.call_args.args[-1], expected)
            version_command.side_effect = subprocess.SubprocessError("missing version")
            with self.assertRaises(SystemExit):
                live_launch.launch([])
            self.assertEqual(integrated.call_args.args[-1], "unknown")
            vendor.assert_not_called()

    def test_explicit_terminal_launch_ensures_the_bridge_without_shell_integration(self):
        with (
            TemporaryDirectory() as temporary,
            patch.dict(os.environ, {"XDG_RUNTIME_DIR": temporary}, clear=True),
            patch.object(live_launch.shutil, "which", return_value="/bin/claude"),
            patch.object(live_launch, "_foreground", return_value=True),
            patch.object(live_launch, "_runtime_version", return_value="Claude test version"),
            patch.object(live_launch, "ensure_bridge") as ensure,
            patch.object(live_launch, "_launch_with_mod", side_effect=SystemExit(23)) as integrated,
            patch("deskhelm_cli.discovery._request") as discovery_probe,
            patch("deskhelm_host.__main__.agent_main") as headless,
        ):
            with self.assertRaises(SystemExit) as raised:
                deskhelm_main(["agent", "claude"])
            self.assertEqual(raised.exception.code, 23)
            runtime = Path(temporary) / "deskhelm"
            ensure.assert_called_once_with(runtime / "bridge.sock")
            integrated.assert_called_once_with("/bin/claude", ["claude"], runtime / "bridge.sock",
                                               runtime, "Claude test version")
            discovery_probe.assert_not_called()
            headless.assert_not_called()

    def test_explicit_terminal_failure_reports_error_without_starting_another_writer(self):
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(live_launch.shutil, "which", return_value="/bin/claude"),
            patch.object(live_launch, "_foreground", return_value=True),
            patch.object(live_launch, "_runtime_version", return_value="unknown"),
            patch.object(live_launch, "ensure_bridge") as ensure,
            patch.object(live_launch, "_launch_with_mod") as integrated,
            patch.object(live_launch.os, "execv") as unbound_vendor,
            patch("deskhelm_host.__main__.agent_main") as headless,
        ):
            with patch.dict(os.environ, {"CLAUDE_CODE_SAFE_MODE": "1"}), redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(deskhelm_main(["agent", "claude"]), 1)
                self.assertIn("environment does not allow the Claude terminal integration", stderr.getvalue())
            ensure.assert_not_called()
            ensure.side_effect = RuntimeError("the Bridge did not start")
            with redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(deskhelm_main(["agent", "claude"]), 1)
                self.assertIn("the Bridge did not start", stderr.getvalue())
            integrated.assert_not_called()
            ensure.side_effect = None
            integrated.side_effect = OSError("cannot stage the mod")
            with redirect_stderr(io.StringIO()) as stderr:
                self.assertEqual(deskhelm_main(["agent", "claude"]), 1)
                self.assertIn("cannot stage the mod", stderr.getvalue())
            unbound_vendor.assert_not_called()
            headless.assert_not_called()

    def test_noninteractive_launch_and_explicit_handoff_keep_the_host_route(self):
        with (
            patch.object(live_launch, "_foreground", return_value=False) as foreground,
            patch.object(live_launch, "ensure_bridge") as ensure,
            patch("deskhelm_host.__main__.agent_main", return_value=6) as headless,
        ):
            self.assertEqual(deskhelm_main(["agent", "claude"]), 6)
            headless.assert_called_once_with(["claude"])
            foreground.return_value = True
            for args in (
                ["claude", "resume", str(UUID(int=42))],
                ["claude", "--socket", "/tmp/isolated.sock", "--session-id", "launch-receipt"],
                ["grok"],
            ):
                with self.subTest(args=args):
                    self.assertEqual(deskhelm_main(["agent", *args]), 6)
                    headless.assert_called_with(args)
            foreground.assert_called_once()
            ensure.assert_not_called()

    def test_native_uuid_flags_refuse_a_reserved_session_before_starting_another_vendor(self):
        native_id = UUID("91a2b3c4-d5e6-4f78-8123-0123456789ab")
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(live_launch.shutil, "which", return_value="/bin/claude"),
            patch.object(live_launch, "_foreground", return_value=True),
            patch("deskhelm_claude_adapter.command.native_session_reserved", return_value=True) as reserved,
            patch("deskhelm_cli.discovery._request", return_value=False) as discovery_probe,
            patch.object(live_launch.os, "execv", side_effect=SystemExit) as vendor,
        ):
            for args in (
                ["--resume", str(native_id).upper()], [f"-r={native_id}"],
                ["--session-id", str(native_id)], [f"--session-id={native_id}"],
            ):
                with self.subTest(args=args), redirect_stderr(io.StringIO()) as stderr:
                    reserved.reset_mock()
                    self.assertEqual(deskhelm_main(["_shell-claude", *args]), 1)
                    self.assertIn("already open in DeskHelm", stderr.getvalue())
                    reserved.assert_called_once_with(native_id)
            discovery_probe.assert_not_called()
            vendor.assert_not_called()
            reserved.reset_mock()
            for args in (
                ["--resume"], ["-r", "old chat"], ["--resume", native_id.hex],
                ["--resume", str(native_id), "--fork-session"],
                ["--resume", str(native_id), "--continue"],
            ):
                with self.subTest(args=args):
                    with self.assertRaises(SystemExit):
                        deskhelm_main(["_shell-claude", *args])
                    vendor.assert_called_with("/bin/claude", ["claude", *args])
            reserved.assert_not_called()

    def test_launch_preserves_native_argv_and_scopes_only_the_staged_mod(self):
        with (
            TemporaryDirectory() as temporary,
            patch.dict(os.environ, {
                "CLAUDE_CODE_PLUGIN_DIRS": "/user/first:/user/second",
                "CLAUDE_CONFIG_DIR": "/user/claude", "PATH": "/user/bin", "ANTHROPIC_API_KEY": "fixture",
                "XDG_RUNTIME_DIR": temporary,
            }, clear=True),
            patch.object(live_launch, "process_start_time", return_value=42),
            patch.object(live_launch.subprocess, "Popen") as spawn,
            patch.object(live_launch.os, "execve") as vendor,
        ):
            runtime = Path(temporary) / "deskhelm"
            runtime.mkdir(mode=0o700)
            bridge = runtime / "bridge.sock"
            argv = ["claude", "--model", "sonnet", "--plugin-dir", "/user/cli"]

            def check_vendor(executable, passed, env):
                self.assertEqual(executable, "/bin/claude")
                path = Path(env["DESKHELM_CLAUDE_LIVE_SOCKET"])
                self.assertTrue(path.is_socket())
                self.assertEqual(path.stat().st_mode & 0o777, 0o600)
                self.assertEqual(path.parent.stat().st_mode & 0o777, 0o700)
                self.assertEqual(env["CLAUDE_CODE_PLUGIN_DIRS"], "/user/first:/user/second")
                self.assertEqual(passed, [argv[0], "--plugin-dir", str(path.parent / "mod"), *argv[1:]])
                source = (path.parent / "mod/hooks/register.js").read_text()
                self.assertIn(str(path.parent / "r.sock"), source)
                self.assertNotIn(env["DESKHELM_CLAUDE_LIVE_TOKEN"], source)
                self.assertTrue((path.parent / "mod" / ".claude-plugin" / "plugin.json").is_file())
                self.assertTrue((path.parent / "mod" / "hooks" / "register.js").is_file())
                self.assertEqual(spawn.call_args.kwargs["env"], {
                    "DESKHELM_CLAUDE_LIVE_TOKEN": env["DESKHELM_CLAUDE_LIVE_TOKEN"],
                    "CLAUDE_CONFIG_DIR": "/user/claude", "PATH": "/user/bin",
                    "XDG_RUNTIME_DIR": temporary,
                })
                self.assertEqual(spawn.call_args.args[0][-2:], ["--claude-executable", "/bin/claude"])
                self.assertNotIn(env["DESKHELM_CLAUDE_LIVE_TOKEN"], spawn.call_args.args[0])
                raise OSError("launcher fallback")

            vendor.side_effect = check_vendor
            with self.assertRaises(OSError):
                live_launch._launch_with_mod("/bin/claude", argv, bridge, runtime, "unknown")
            self.assertEqual(list(runtime.iterdir()), [])

    def test_bash_and_zsh_keep_an_existing_alias_or_function(self):
        with TemporaryDirectory() as temp:
            init = Path(temp) / "init"
            init.write_text(shell._FUNCTION)
            env = {**os.environ, "DESKHELM_TEST_INIT": str(init)}
            for program, flags in (("bash", ["--noprofile", "--norc"]), ("zsh", ["-f"])):
                executable = shutil.which(program)
                if executable is None:
                    continue
                for setup, check in (
                    ("", "typeset -f claude >/dev/null"),
                    ("alias claude=false;", "! typeset -f claude >/dev/null && alias claude"),
                    ("function claude { return 74; };", "claude; [[ $? == 74 ]]"),
                ):
                    with self.subTest(shell=program, setup=setup):
                        result = subprocess.run([
                            executable, *flags, "-ic", f'{setup} . "$DESKHELM_TEST_INIT"; {check}',
                        ], env=env, capture_output=True, text=True, timeout=5)
                        self.assertEqual(result.returncode, 0, result.stderr)

    def test_shell_reaches_uuid_guard_when_only_the_bridge_is_running(self):
        with TemporaryDirectory(prefix="dcl-") as temporary, socket.socket(socket.AF_UNIX) as bridge:
            directory = Path(temporary)
            runtime = directory / "deskhelm"
            runtime.mkdir(mode=0o700)
            bridge_path = runtime / "bridge.sock"
            bridge.bind(str(bridge_path))
            init = directory / "init"
            init.write_text(shell._FUNCTION)
            vendor = directory / "claude"
            vendor.write_text("#!/bin/sh\nexit 37\n")
            vendor.chmod(0o700)
            binary = directory / "bin"
            binary.mkdir()
            deskhelm = binary / "deskhelm"
            deskhelm.write_text(f"#!{sys.executable}\n"
                                "import sys\n"
                                "from deskhelm_cli import main\n"
                                "if sys.argv[1:] == ['_shell-claude', '--check-uuid-stdin']:\n"
                                "    raise SystemExit(main())\n"
                                "raise SystemExit(73)\n")
            deskhelm.chmod(0o700)
            env = {"PATH": os.pathsep.join((str(binary), temporary, os.defpath)), "HOME": temporary,
                   "XDG_RUNTIME_DIR": temporary, "DESKHELM_TEST_INIT": str(init), "TERM": "dumb"}

            def run(executable, flags, checks):
                master, terminal = pty.openpty()
                try:
                    result = subprocess.run([executable, *flags, "-ic", '. "$DESKHELM_TEST_INIT"; ' + checks],
                                            env=env, stdin=terminal, stdout=terminal, stderr=subprocess.PIPE,
                                            text=True, timeout=5)
                    self.assertEqual(result.returncode, 0, result.stderr)
                finally:
                    os.close(terminal)
                    os.close(master)

            available = [(exe, flags) for name, flags in (("bash", ["--noprofile", "--norc"]), ("zsh", ["-f"]))
                         if (exe := shutil.which(name)) is not None]
            native_id = str(UUID(int=42))
            for executable, flags in available:
                with self.subTest(executable=executable):
                    run(executable, flags, f"claude --resume {native_id}; [[ $? == 73 ]] && "
                        f"{{ claude --session-id={native_id}; [[ $? == 73 ]]; }} && "
                        "{ claude --resume; [[ $? == 37 ]]; } && { claude; [[ $? == 37 ]]; }")
            bridge_path.unlink()
            for executable, flags in available:
                with self.subTest(executable=executable, bridge=False):
                    run(executable, flags, f"claude --resume {native_id}; [[ $? == 37 ]]")


@unittest.skipUnless(os.name == "posix" and Path("/proc/self/stat").is_file(), "Linux process lease")
class ClaudeLiveDiscoveryTests(unittest.TestCase):
    def test_suppression_requires_matching_uuid_pid_start_and_a_live_marker(self):
        native = UUID(int=42)
        pid = os.getpid()
        started = live_launch.process_start_time(pid)
        rows = [{"kind": "interactive", "pid": pid, "sessionId": str(native), "cwd": "/tmp/same-dir"}]
        observed = [(str(native), "same-dir", {"mode": "foreground", "title": "", "status": "unknown"})]
        with (
            patch.object(discovery, "_inventory", return_value=("/bin/claude", rows)),
            patch.object(discovery, "_is_native_terminal", return_value=True),
        ):
            self.assertEqual(discovery.discover(), observed)
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as marker:
                marker.bind(live_marker_address(native, pid, started + 1))
                self.assertEqual(discovery.discover(), observed)
            with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as marker:
                marker.bind(live_marker_address(native, pid, started))
                self.assertEqual(discovery.discover(), [])
            self.assertEqual(discovery.discover(), observed)
