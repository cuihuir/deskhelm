from __future__ import annotations

import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
from uuid import UUID

from deskhelm_claude_adapter import discovery


FIRST_ID = "809c3218-cd47-4065-8d68-005ebfd1e50e"
SECOND_ID = "f3b274b3-86d0-4a66-b00c-99e7ccbebd1d"
SUPPORTED_HELP = "Usage: claude agents [options]\\n  --json    Print active sessions\\n"


@unittest.skipUnless(sys.platform == "linux", "native Claude discovery uses Linux procfs")
class ClaudeDiscoveryTests(unittest.TestCase):
    def test_competing_writer_matches_uuid_not_workdir_or_inventory_kind(self) -> None:
        own_pid = 2**31 - 1
        own = {"kind": "interactive", "sessionId": FIRST_ID, "pid": own_pid, "cwd": str(Path.cwd())}
        other = {**own, "sessionId": SECOND_ID, "pid": os.getpid()}
        rows = [own, other]
        with patch.object(discovery, "_inventory", return_value=(sys.executable, rows)):
            self.assertFalse(discovery._competing_writer(UUID(FIRST_ID), sys.executable, own_pid))
            other["sessionId"] = FIRST_ID
            self.assertTrue(discovery._competing_writer(UUID(FIRST_ID), sys.executable, own_pid))
            rows.insert(0, {"sessionId": "malformed"})
            self.assertTrue(discovery._competing_writer(UUID(FIRST_ID), sys.executable, own_pid))
            other["pid"] = own_pid - 1  # Dead or stale registry row.
            self.assertIsNone(discovery._competing_writer(UUID(FIRST_ID), sys.executable, own_pid))
            rows.pop(0)
            self.assertFalse(discovery._competing_writer(UUID(FIRST_ID), sys.executable, own_pid))

    def test_writer_check_backs_off_during_unavailable_inventory(self) -> None:
        guard = discovery.WriterConflict("claude")
        with (patch.object(discovery, "_competing_writer", side_effect=[None, True]) as list_writers,
              patch.object(discovery.time, "monotonic", return_value=10.0) as clock):
            self.assertFalse(guard.check(UUID(FIRST_ID), 123))
            self.assertFalse(guard.check(UUID(FIRST_ID), 123))
            self.assertEqual(list_writers.call_count, 1)
            clock.return_value = 20.0
            self.assertTrue(guard.check(UUID(FIRST_ID), 123))
            self.assertTrue(guard.check(UUID(FIRST_ID), 123))
            self.assertEqual(list_writers.call_count, 2)

    def test_reports_only_confirmed_uuid_and_project_basename(self) -> None:
        # Synthetic rows matching the Claude Code 2.1.312 active-list shape.
        first = {
            "kind": "interactive", "pid": 101, "sessionId": FIRST_ID,
            "cwd": "/local/private/work/project/", "name": "A private prompt", "status": "idle",
        }
        second = {**first, "pid": 102, "sessionId": SECOND_ID}
        rows = [
            {**first, "pid": 100},
            first,
            {**first, "pid": 105},
            second,
            {**first, "kind": "background", "pid": 103},
            {**first, "pid": True},
            {**first, "sessionId": "not-a-uuid"},
            {**first, "cwd": "relative/project"},
            None,
        ]
        with (
            patch.object(discovery.shutil, "which", return_value=sys.executable),
            patch.object(discovery, "_supports_inventory", return_value=True),
            patch.object(discovery, "_active_list", return_value=rows),
            patch.object(discovery, "_is_native_terminal", side_effect=lambda pid, _: pid in {101, 102}) as tty,
        ):
            self.assertEqual(discovery.discover(), [(FIRST_ID, "project"), (SECOND_ID, "project")])
        self.assertEqual([call.args[0] for call in tty.call_args_list], [100, 101, 102])

    def test_distinguishes_empty_inventory_from_unavailable(self) -> None:
        self.assertEqual(self._discover_with_script("printf '[]'\n"), [])
        self.assertIsNone(self._discover_with_script("printf '[]'\nexit 3\n"))
        self.assertIsNone(self._discover_with_script("printf '{'\n"))
        self.assertIsNone(self._discover_with_script("printf '{}'\n"))
        with patch.object(discovery.shutil, "which", return_value=None):
            self.assertIsNone(discovery.discover())

    def test_checks_capabilities_once_and_never_lists_on_unsupported_cli(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "claude"
            self._write_fake_cli(binary, "printf '[]'\n", help_text="Usage: claude [options]")
            with (
                patch.object(discovery.shutil, "which", return_value=str(binary)),
                patch.object(discovery, "_read_cli", wraps=discovery._read_cli) as run,
            ):
                self.assertIsNone(discovery.discover())
                self.assertEqual([call.args[2] for call in run.call_args_list], ["--help"])

                self._write_fake_cli(binary, "printf '[]'\n")
                self.assertEqual(discovery.discover(), [])
                self.assertEqual(discovery.discover(), [])
                self.assertEqual(
                    [call.args[2] for call in run.call_args_list],
                    ["--help", "--help", "--json", "--json"],
                )

    def test_bounds_output_and_time(self) -> None:
        with patch.object(discovery, "_MAX_OUTPUT_BYTES", 2):
            self.assertEqual(self._discover_with_script("printf '[]'\n"), [])
            self.assertIsNone(self._discover_with_script("printf '[] '\n"))
        with patch.object(discovery, "_LIST_TIMEOUT", 0.1):
            self.assertIsNone(self._discover_with_script("sleep 3\nprintf '[]'\n"))

    def _discover_with_script(self, body: str) -> list[tuple[str, str]] | None:
        with tempfile.TemporaryDirectory() as directory:
            binary = Path(directory) / "claude"
            self._write_fake_cli(binary, body)
            with patch.object(discovery.shutil, "which", return_value=str(binary)):
                return discovery.discover()

    def _write_fake_cli(self, binary: Path, body: str, *, help_text: str = SUPPORTED_HELP) -> None:
        binary.write_text(
            f"#!/bin/sh\nif [ \"$*\" = 'agents --help' ]; then printf '{help_text}'; exit; fi\n"
            "[ \"$*\" = 'agents --json' ] || exit 1\n" + body,
            encoding="utf-8",
        )
        binary.chmod(0o700)
