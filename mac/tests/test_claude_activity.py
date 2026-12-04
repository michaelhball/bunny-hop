import json
import subprocess
import unittest
from unittest.mock import patch

from mac import claude_activity as activity


class ClaudeActivityTest(unittest.TestCase):
    @patch.object(activity.shutil, "which", return_value="/example/claude")
    @patch.object(activity.subprocess, "check_output")
    def test_only_live_foreground_interactive_sessions_contribute_status(self, run, which):
        sessions = [{"pid": i, "kind": "interactive", "status": state, "name": "private"}
                    for i, state in enumerate(["busy", "waiting", "idle", "busy", "waiting", "unknown"], 1)]
        sessions += [{"kind": "background", "pid": 7, "status": "busy"}, {"kind": "interactive", "pid": "x"}]
        run.side_effect = [json.dumps(sessions), "1 0 ttys1 1 1 S+\n2 0 ttys2 2 2 S+\n3 0 ttys3 3 3 S+\n"
                                                 "4 0 ttys4 4 9 S\n5 0 ttys5 5 5 T\n"]
        self.assertEqual(activity.terminal_activity(), {"/dev/ttys1": "busy", "/dev/ttys2": "waiting",
                                                       "/dev/ttys3": "idle"})
        self.assertEqual(run.call_args_list[0].args[0], ["/example/claude", "agents", "--json"])
        self.assertEqual(run.call_args_list[1].args[0][2], "1,2,3,4,5")

    @patch.object(activity.shutil, "which", return_value="/example/claude")
    @patch.object(activity.subprocess, "check_output")
    def test_idle_prompt_wins_over_busy_subagent_even_in_same_foreground_job(self, run, which):
        rows = [{"pid": 70, "kind": "interactive", "status": "idle"},
                {"pid": 71, "kind": "interactive", "status": "busy"},
                {"pid": 72, "kind": "background", "status": "busy"}]
        run.side_effect = [json.dumps(rows), "71 70 ttys9 70 70 S+\n70 1 ttys9 70 70 S+\n"]
        self.assertEqual(activity.terminal_activity(), {"/dev/ttys9": "idle"})

    @patch.object(activity, "registry_stamp", return_value=())
    @patch.object(activity, "Thread")
    @patch.object(activity.time, "monotonic", return_value=100)
    @patch.object(activity, "terminal_activity", return_value={"/dev/a": "busy"})
    def test_cached_reads_never_wait_and_recycled_terminals_get_a_new_identity(self, read, clock, worker, stamp):
        cache = activity.ClaudeActivity()
        panes = {"/dev/a": ("41-100", "%1")}
        def finish():
            args = worker.call_args.kwargs
            args["target"](*args["args"])
        self.assertEqual(cache.snapshot(panes), {})
        self.assertEqual(cache.snapshot(panes), {})
        self.assertEqual(worker.call_count, 1)
        read.assert_not_called()
        finish()
        self.assertEqual(cache.snapshot(panes), {("41-100", "%1"): "busy"})
        clock.return_value += 2
        self.assertEqual(cache.snapshot(panes), {("41-100", "%1"): "busy"})
        self.assertEqual(worker.call_count, 1)
        clock.return_value += 2
        stamp.return_value = ("changed",)
        cache.snapshot(panes)
        read.return_value = {"/dev/a": "waiting"}
        finish()
        self.assertEqual(cache.snapshot(panes), {("41-100", "%1"): "waiting"})
        clock.return_value += 2
        other = {"/dev/a": ("42-101", "%1")}
        self.assertNotIn(other["/dev/a"], cache.snapshot(other))
        read.side_effect = subprocess.TimeoutExpired("claude", 4)
        finish()
        self.assertEqual(cache.snapshot(other), {})
        clock.return_value += 45
        cache.snapshot(other)
        self.assertEqual(worker.call_count, 4)
