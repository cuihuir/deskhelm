from pathlib import Path
import unittest
from unittest.mock import Mock, patch
from uuid import UUID

from deskhelm_host.discovery import NativeSessions, UNAVAILABLE_GRACE


class NativePresenceTests(unittest.TestCase):
    def test_reconcile_preserves_leases_and_expires_an_unavailable_inventory(self):
        first, second = (str(UUID(int=n)) for n in (1, 2))
        source = Mock(return_value=[(first, "project"), (second, "project")])
        links = Mock(side_effect=lambda *args, **kwargs: Mock())
        collector = NativeSessions(Path("/unused"), {"claude": source}, links)
        with patch("deskhelm_host.discovery.monotonic", return_value=10) as clock:
            collector.refresh()
            self.assertEqual(len(collector.leases), 2)
            rows = {key.session_id: link for key, link in collector.leases.items()}
            collector.refresh()
            self.assertEqual(links.call_count, 2)
            source.return_value = [(first, "project")]
            collector.refresh()
            rows["native-" + second].close.assert_called_once_with()
            source.return_value = None
            clock.return_value += UNAVAILABLE_GRACE - 1
            collector.refresh()
            rows["native-" + first].close.assert_not_called()
            clock.return_value += 2
            collector.refresh()
            rows["native-" + first].close.assert_called_once_with()
            self.assertFalse(collector.leases)

    def test_unusable_metadata_never_opens_a_lease(self):
        uid = str(UUID(int=1))
        source = Mock(return_value=[("not-an-id", "p"), (uid, "/private/p"), (uid, "line\nbreak")])
        links = Mock()
        NativeSessions(Path("/unused"), {"grok": source}, links).refresh()
        links.assert_not_called()

    def test_terminal_and_vendor_thread_identities_have_separate_leases(self):
        uid = str(UUID(int=42))
        rows = [(uid, "project"), ("terminal-" + uid, "project"), ("terminal-invalid", "project")]
        links = Mock(side_effect=lambda *args, **kwargs: Mock())
        collector = NativeSessions(Path("/unused"), {"codex": lambda: rows}, links)
        collector.refresh()
        self.assertEqual({key.session_id for key in collector.leases}, {"terminal-" + uid, "native-" + uid})
        collector.refresh()
        self.assertEqual(links.call_count, 2)
