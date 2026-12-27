import json
import os
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Event
import time
import unittest
from unittest.mock import patch

from deskhelm_claude_adapter import status_line
from deskhelm_claude_adapter.status_line import StatusLine, display_text, status_command, usage_fields


class StatusLineTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(TemporaryDirectory()))
        self.managed = self.root / "managed.json"
        self.enterContext(patch.object(status_line, "_MANAGED_SETTINGS", self.managed))
        self.enterContext(patch.object(status_line, "_MIN_INTERVAL_SECONDS", 0.01))
        self.enterContext(patch.dict(os.environ, CLAUDE_CONFIG_DIR=str(self.root)))

    def configure(self, command, path=None, **settings):
        path = path or self.root / "settings.json"
        path.write_text(json.dumps({"statusLine": {"type": "command", "command": command}, **settings}))

    def start(self):
        published = Event()
        status = StatusLine(self.root, "2.1.312 (Claude Code)")
        self.addCleanup(status.close)
        status.start(published.set)
        return status, published

    def test_command_follows_user_and_managed_settings(self):
        self.assertIsNone(status_command())
        self.configure("user")
        self.assertEqual(status_command(), "user")
        self.configure("user", disableAllHooks=True)
        self.assertIsNone(status_command())
        self.configure("user")
        self.managed.write_text(json.dumps({"allowManagedHooksOnly": True}))
        self.assertIsNone(status_command())
        self.configure("managed", self.managed)
        self.assertEqual(status_command(), "managed")
        self.managed.write_text(json.dumps({"disableAllHooks": True}))
        self.assertIsNone(status_command())
        (self.root / "settings.json").write_text("not json")
        self.managed.unlink()
        self.assertIsNone(status_command())

    def test_output_is_plain_and_bounded(self):
        self.assertEqual(display_text("\x1b[1;32mWeekly 11%\x1b[0m\t(1d)\n\n"
                                      "\x1b]8;;https://example.com\x07链接\x1b]8;;\x07\x07\n三\n四"),
                         "Weekly 11% (1d)\n链接\n三")
        self.assertEqual(len(display_text("x" * 5000)), 512)

    def test_usage_has_the_native_field_names(self):
        fields = usage_fields({"model": "claude-opus-5-5", "context": {"tokens": 50, "window": 200, "percent": 25},
                               "limits": [{"kind": "seven_day", "percentUsed": 11, "resetsAt": "1970-01-02T00:00:00Z"},
                                          {"kind": "other", "percentUsed": 1}]})
        self.assertEqual(fields["rate_limits"], {"seven_day": {"used_percentage": 11, "resets_at": 86400}})
        self.assertEqual(fields["context_window"]["remaining_percentage"], 75)
        self.assertEqual(usage_fields({}), {})

    def test_line_is_published_on_change_and_forgotten_with_its_session(self):
        self.configure("cat")
        status, published = self.start()
        self.assertFalse(published.wait(0.1))
        status.select("first")
        self.assertTrue(published.wait(3))
        self.assertIn('"session_id": "first"', status.text)
        self.assertIn('"version": "2.1.312"', status.text)
        published.clear()
        status.refresh()
        self.assertFalse(published.wait(0.2))
        status.refresh(rate_limits={"seven_day": {"used_percentage": 12}})
        self.assertTrue(published.wait(3))
        self.assertIn('"used_percentage": 12', status.text)
        published.clear()
        status.select(None)
        self.assertEqual(status.text, "")
        status.refresh()
        self.assertFalse(published.wait(0.2))

    def test_failure_clears_the_line_and_a_hung_command_is_killed(self):
        self.configure("echo ready")
        status, published = self.start()
        status.select("one")
        self.assertTrue(published.wait(3))
        published.clear()
        self.configure("echo hidden; exit 1")
        status.refresh()
        self.assertTrue(published.wait(3))
        self.assertEqual(status.text, "")
        with patch.object(status_line, "_TIMEOUT_SECONDS", 0.2):
            started = time.monotonic()
            self.assertEqual(status_line._run("sleep 30 & sleep 30", self.root, {}), "")
            self.assertLess(time.monotonic() - started, 3)


if __name__ == "__main__":
    unittest.main()
