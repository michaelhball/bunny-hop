import unittest
from unittest.mock import Mock, patch

from mac.dictation import Dictation


class DictationTest(unittest.TestCase):
    def setUp(self):
        self.record, self.shortcut = Mock(), Mock()
        self.clock = Mock(return_value=100)
        self.mic = Dictation(self.record, self.shortcut, clock=self.clock)
        timers = patch("mac.dictation.Timer")
        timers.start()
        self.addCleanup(timers.stop)

    def test_intentional_finish_only_sends_once_and_requires_start(self):
        self.mic.command("1", "start-send")
        self.mic.command("1", "start-send")
        self.mic.command("1", "keep")
        self.mic.command("1", "finish")
        self.mic.command("1", "finish")
        self.assertEqual([c.args[0] for c in self.shortcut.call_args_list], ["prepareSend", "dictationSend"])
        self.record.assert_called_once_with("start")
        with self.assertRaises(ValueError):
            self.mic.command("1", "start-send")

    def test_timeout_cancel_and_reordered_requests_never_send(self):
        self.mic.command("1", "start-send")
        self.clock.return_value += self.mic.lease + 1
        self.mic._expire("1")
        self.record.assert_called_with("stop")
        self.mic.command("2", "stop")
        with self.assertRaises(ValueError):
            self.mic.command("2", "start-send")
        self.mic.command("3", "start")
        self.mic.command("1", "stop")
        self.assertEqual(self.mic.owner, "3")
        self.mic.command("3", "finish")
        self.shortcut.assert_called_once_with("prepareSend")

    def test_changed_focus_ends_plainly_and_reports_skip(self):
        self.mic.command("1", "start-send")
        self.shortcut.side_effect = ValueError("focus changed")
        with self.assertRaisesRegex(ValueError, "focus"):
            self.mic.command("1", "finish")
        self.record.assert_called_with("stop")
        self.assertIsNone(self.mic.owner)
