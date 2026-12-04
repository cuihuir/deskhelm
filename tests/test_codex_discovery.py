from __future__ import annotations

import os
from pathlib import Path
import pty
from tempfile import TemporaryDirectory
import tty
import unittest
from unittest.mock import patch
from uuid import UUID

from deskhelm_codex_adapter import discovery


class CodexDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        root = Path(self.enterContext(TemporaryDirectory()))
        self.proc = root / "proc"
        self.project = root / "terminal-project"
        self.project.mkdir()
        self.boot_id = self.proc / "sys/kernel/random/boot_id"
        self.boot_id.parent.mkdir(parents=True)
        self.boot_id.write_text(f"{UUID(int=1)}\n")

    def test_live_tuis_are_seen_with_flags_prompts_and_no_vendor_metadata(self) -> None:
        self._process(1, (b"--yolo",))
        self._process(2, (b"--future-option", b"future value", b"private initial prompt"))
        self._process(3, (b"resume", b"--last", b"private follow-up"))
        self._process(4, (b"fork", b"--last"))
        self._process(5, (b"--", b"exec"))
        self._process(6, (b"--profile", b"review"))
        self._process(7, (b"agents",))
        self._process(8, (), executable="codex-aarch64-unknown-linux-musl")
        self._process(9, (b"--image", b"image-one.png", b"image-two.png", b"prompt"))

        rows = discovery._discover(self.proc)
        self.assertEqual([label for _, label in rows], [self.project.name] * 9)
        self.assertEqual(len({identity for identity, _ in rows}), 9)
        self.assertTrue(all(str(UUID(identity.removeprefix("terminal-"))) == identity[9:] for identity, _ in rows))
        self.assertEqual(discovery._discover(self.proc), rows)

    def test_distinct_terminals_in_the_same_directory_keep_independent_identities(self) -> None:
        first = self._process(1, ())
        second = self._process(2, ())
        two_rows = discovery._discover(self.proc)

        # A native session can load, change or close while the terminal lives.
        (first / "cmdline").write_bytes(b"codex\0resume\0--last\0")
        self.assertEqual(discovery._discover(self.proc), two_rows)
        second.rename(self.proc / "closed")
        remaining = discovery._discover(self.proc)
        self.assertEqual(len(remaining), 1)
        self.assertIn(remaining[0], two_rows)
        self.boot_id.write_text(f"{UUID(int=2)}\n")
        self.assertNotEqual(discovery._discover(self.proc), remaining)

    def test_cli_directory_changes_only_the_project_label(self) -> None:
        effective = self.project.parent / "selected-project"
        effective.mkdir()
        process = self._process(1, ())
        [(identity, label)] = discovery._discover(self.proc)
        self.assertEqual(label, self.project.name)
        for arguments in (
            b"-C\0../selected-project", b"-C../selected-project", b"-C=../selected-project",
            b"--cd=../selected-project", b"--cd\0../selected-project", b"prompt\0--cd\0../selected-project",
        ):
            with self.subTest(arguments=arguments):
                (process / "cmdline").write_bytes(b"codex\0" + arguments + b"\0")
                self.assertEqual(discovery._discover(self.proc), [(identity, effective.name)])
        (process / "cmdline").write_bytes(b"codex\0--\0--cd=../selected-project\0")
        self.assertEqual(discovery._discover(self.proc), [(identity, self.project.name)])

    def test_noninteractive_children_services_and_managed_tuis_are_excluded(self) -> None:
        self._process(1, (b"-c", b"name=example", b"exec", b"private prompt"))
        self._process(2, (b"app-server",))
        self._process(3, (b"review",))
        self._process(4, (b"login",))
        self._process(5, (b"--remote", b"unix:///private/deskhelm/codex-0123456789ab-tui.sock"))
        self._process(6, (b"--remote=unix:///private/deskhelm/codex-0123456789abcdef-tui.sock",))
        self._process(7, (), executable="agent-executable")
        # A vendor tty can have a non-native launcher. A child under a Codex
        # ancestor can have its very own raw PTY and still be agent-launched.
        self._process(8, (), executable="node")
        self._process(9, (b"--yolo",), parent=8, group=8, foreground_group=8)
        self._process(10, (), executable="sh", parent=2)
        self._process(11, (b"--yolo",), parent=10)
        # A manually launched remote TUI may use the same socket basename.
        self._process(12, (b"--remote=unix:///another/service/codex-0123456789abcdef-tui.sock",))
        with patch.object(discovery, "runtime_directory", return_value=Path("/private/deskhelm")):
            self.assertEqual([label for _, label in discovery._discover(self.proc)], [self.project.name] * 2)

    def test_terminal_emulator_is_a_boundary_for_a_manually_opened_tui(self) -> None:
        self._process(5, (b"app-server",), no_terminal=True)
        self._process(2, (), executable="tmux", no_terminal=True, parent=5)
        self._process(3, (), executable="bash", parent=2)
        self._process(4, (b"--yolo",), parent=3)
        self.assertEqual([label for _, label in discovery._discover(self.proc)], [self.project.name])

    def test_requires_foreground_live_process_with_matching_raw_tty(self) -> None:
        self._process(1, (), raw=False)
        self._process(2, (), foreground_group=100)
        self._process(3, (), state="T")
        self._process(4, (), state="Z")
        self._process(5, (), no_terminal=True)
        self._process(6, (), redirected=True)
        self.assertEqual(discovery._discover(self.proc), [])

    def test_reused_pid_has_a_different_identity(self) -> None:
        process = self._process(1, ())
        before = discovery._discover(self.proc)
        metadata = process / "stat"
        metadata.write_text(metadata.read_text().rsplit(maxsplit=1)[0] + " 999\n")
        after = discovery._discover(self.proc)
        self.assertEqual(len(before), len(after))
        self.assertNotEqual(before, after)

    def test_bounded_unavailable_scan(self) -> None:
        self._process(1, ())
        with patch.object(discovery, "_MAX_PROCESSES", 1):
            self.assertIsNone(discovery._discover(self.proc))
        self.boot_id.unlink()
        self.assertIsNone(discovery._discover(self.proc))

    def _process(
        self, pid: int, arguments: tuple[bytes, ...], *, executable: str = "codex", parent: int = 1,
        group: int | None = None, foreground_group: int | None = None, state: str = "S",
        raw: bool = True, no_terminal: bool = False, redirected: bool = False,
    ) -> Path:
        master, slave = pty.openpty()
        self.addCleanup(os.close, master)
        self.addCleanup(os.close, slave)
        if raw:
            tty.setraw(slave)
        process = self.proc / str(pid)
        (process / "fd").mkdir(parents=True)
        (process / "exe").symlink_to(f"/usr/bin/{executable}")
        (process / "cwd").symlink_to(self.project)
        (process / "fd/0").symlink_to(os.ttyname(slave))
        (process / "fd/1").symlink_to("/dev/null" if redirected else os.ttyname(slave))
        device = 0 if no_terminal else os.fstat(slave).st_rdev
        group = pid if group is None else group
        foreground_group = group if foreground_group is None else foreground_group
        # Include a literal closing parenthesis in comm to exercise proc stat parsing.
        (process / "stat").write_text(
            f"{pid} ({executable}) detail) {state} {parent} {group} {pid} {device} {foreground_group} "
            + "0 " * 13 + f"{pid + 100}\n"
        )
        (process / "cmdline").write_bytes(b"\0".join((os.fsencode(executable), *arguments, b"")))
        return process


if __name__ == "__main__":
    unittest.main()
