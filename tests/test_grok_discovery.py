from __future__ import annotations

from datetime import datetime, timezone
import json
import os
from pathlib import Path
import pty
import select
import signal
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from deskhelm_acp_adapter import discovery


_FIRST_ID = "3e7aa890-3f04-49db-940e-da6757cdae03"
_SECOND_ID = "d89a8c8a-1806-4203-97e7-b612adf18aee"


def _row(session: str = _FIRST_ID, **changes: object) -> dict[str, object]:
    return {
        "session_id": session,
        "pid": 101,
        "pid_start": 987,
        "cwd": "/private/path/same-project",
        "opened_at": datetime.now(timezone.utc).isoformat(),
        **changes,
    }


@unittest.skipUnless(sys.platform == "linux", "requires the Linux proc filesystem")
class GrokDiscoveryTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = self.enterContext(TemporaryDirectory())
        self.registry = Path(folder) / "active_sessions.json"
        self.enterContext(patch.dict(os.environ, {"GROK_HOME": folder}))

    def test_distinguishes_two_open_sessions_with_the_same_project(self) -> None:
        self.registry.write_text(json.dumps([_row(), _row(_SECOND_ID, pid=102), _row()]))
        with patch.object(discovery, "_is_live_tui", return_value=True) as live:
            self.assertEqual(
                discovery.discover(),
                [(_FIRST_ID, "same-project"), (_SECOND_ID, "same-project")],
            )
        self.assertEqual([call.args for call in live.call_args_list], [(101, 987), (102, 987)])

    def test_rejects_invalid_rows_and_an_entry_from_a_previous_boot(self) -> None:
        rows = [
            _row("anonymous"),
            _row(cwd="relative"),
            _row(pid=True),
            _row(pid_start=None),
            _row(opened_at="2000-01-01T00:00:00Z"),
            _row(opened_at="broken"),
        ]
        self.registry.write_text(json.dumps(rows))
        with patch.object(discovery, "_is_live_tui", return_value=True) as live:
            self.assertEqual(discovery.discover(), [])
            live.assert_not_called()

    def test_unavailable_registry_is_distinct_from_an_empty_registry(self) -> None:
        self.assertIsNone(discovery.discover())
        for payload in ("{", "{}", " " * (discovery._MAX_REGISTRY_BYTES + 1)):
            with self.subTest(size=len(payload)):
                self.registry.write_text(payload)
                self.assertIsNone(discovery.discover())
        self.registry.write_text("[]")
        self.assertEqual(discovery.discover(), [])

    def test_checks_process_liveness_start_token_and_terminal_streams(self) -> None:
        for redirected in (False, True):
            with self.subTest(redirected=redirected):
                pid, terminal = pty.fork()
                if not pid:
                    if redirected:
                        os.dup2(os.open(os.devnull, os.O_RDONLY), 0)
                    os.write(1, b"ready")
                    signal.pause()
                    os._exit(0)
                try:
                    self.assertTrue(select.select([terminal], [], [], 3)[0])
                    self.assertEqual(os.read(terminal, 5), b"ready")
                    fields = Path(f"/proc/{pid}/stat").read_bytes().rsplit(b")", 1)[1].split()
                    start = int(fields[19])
                    self.registry.write_text(json.dumps([_row(pid=pid, pid_start=start)]))
                    expected = [] if redirected else [(_FIRST_ID, "same-project")]
                    self.assertEqual(discovery.discover(), expected)
                    self.assertFalse(discovery._is_live_tui(pid, start + 1))
                finally:
                    os.kill(pid, signal.SIGKILL)
                    os.waitpid(pid, 0)
                    os.close(terminal)
                self.assertEqual(discovery.discover(), [])
