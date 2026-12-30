"""Exercise login choices without touching the workstation's systemd user manager."""

from contextlib import redirect_stderr, redirect_stdout
import io
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import call, patch

from deskhelm_cli import main, shell, startup


class StartupTests(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(TemporaryDirectory()))
        self.enterContext(patch.dict(os.environ, {
            "HOME": str(self.home), "XDG_CONFIG_HOME": str(self.home / "config"),
            "XDG_RUNTIME_DIR": str(self.home / "run"), "ZDOTDIR": str(self.home),
        }))
        launcher = self.home / ".local/bin/deskhelm"
        launcher.parent.mkdir(parents=True)
        launcher.touch(mode=0o700)
        self.path = self.home / "config/systemd/user/deskhelm.service"
        self.stdout = self.enterContext(redirect_stdout(io.StringIO()))
        self.stderr = self.enterContext(redirect_stderr(io.StringIO()))
        self.control = self.enterContext(patch.object(startup, "_systemctl", return_value=""))
        self.start = self.enterContext(patch.object(startup.discovery, "manage", return_value=0))

    def interactive(self, *choices):
        self.enterContext(patch.object(sys.stdin, "isatty", return_value=True))
        self.enterContext(patch.object(sys.stdout, "isatty", return_value=True))
        return self.enterContext(patch("builtins.input", side_effect=choices))

    def test_no_implicit_startup_or_prompt_in_scripts_or_shell_evaluation(self):
        self.assertEqual(main(["init"]), 0)
        self.assertEqual(main(["shell-init", "--install", "bash"]), 0)
        self.stdout.seek(0)
        self.stdout.truncate()
        question = self.interactive()
        self.assertEqual(main(["shell-init"]), 0)
        self.assertEqual(self.stdout.getvalue(), shell._FUNCTION + "\n")
        question.assert_not_called()
        self.control.assert_not_called()
        self.start.assert_not_called()
        self.assertFalse(self.path.exists())

    def test_interactive_install_offers_optional_login_and_keeps_shell_file_idempotent(self):
        self.interactive("9", "", "1")
        argv = ["shell-init", "--install", "zsh"]
        self.assertEqual(main(argv), 0)
        self.control.assert_not_called()
        self.assertFalse(self.path.exists())
        self.assertEqual(main(argv), 0)
        self.assertEqual((self.home / ".zshrc").read_text(), shell._INSTALLED_LINE + "\n")
        unit = self.path.read_text()
        self.assertIn("ExecStart=%h/.local/bin/deskhelm --background\n", unit)
        self.assertIn("WantedBy=default.target", unit)
        self.assertIn("RemainAfterExit=yes", unit)
        self.control.assert_called_with("enable", "--now", self.path.name)
        self.start.assert_called_once_with(quiet=True)

    def test_repeat_enable_and_disable_do_not_replace_unit_or_stop_sessions(self):
        self.assertEqual(main(["init", "--autostart"]), 0)
        original = self.path.stat()
        self.control.return_value = str(self.path)
        self.assertEqual(main(["init", "--autostart"]), 0)
        self.assertEqual(main(["init", "--no-autostart"]), 0)
        self.assertEqual(self.path.stat().st_ino, original.st_ino)
        self.assertEqual(self.path.stat().st_mtime_ns, original.st_mtime_ns)
        changes = [item for item in self.control.call_args_list if item.args[0] != "show"]
        self.assertEqual(changes, [call("enable", "--now", self.path.name)] * 2 +
                         [call("disable", self.path.name)])
        self.assertEqual(self.start.call_args_list, [call(quiet=True)] * 2)

    def test_refuses_foreign_units_and_links_even_on_disable(self):
        self.path.parent.mkdir(parents=True)
        self.path.write_text("user configuration")
        self.assertEqual(main(["init", "--autostart"]), 1)
        self.assertEqual(self.path.read_text(), "user configuration")
        self.path.unlink()
        other = self.home / "other"
        other.write_text(startup._UNIT)
        self.path.symlink_to(other)
        self.assertEqual(main(["init", "--no-autostart"]), 1)
        self.control.assert_not_called()
        self.path.unlink()
        self.control.return_value = str(other)
        self.assertEqual(main(["init", "--autostart"]), 1)
        self.assertFalse(self.path.exists())
        self.start.assert_not_called()

    def test_unavailable_systemd_reports_manual_fallback_and_no_false_success(self):
        for failure in (FileNotFoundError("systemctl"), subprocess.TimeoutExpired("systemctl", 20)):
            self.control.side_effect = failure
            self.assertEqual(main(["init", "--autostart"]), 1)
            self.assertFalse(self.path.exists())
        self.assertIn("deskhelm 手动启动", self.stderr.getvalue())
        self.assertNotIn("已启用", self.stdout.getvalue())
        self.start.assert_not_called()

    def test_failed_discovery_never_takes_over_existing_menu(self):
        self.interactive()
        self.start.return_value = 1
        with patch("deskhelm_cli.serve_control._open") as attach:
            self.assertEqual(main([]), 1)
            attach.assert_not_called()


if __name__ == "__main__":
    unittest.main()
