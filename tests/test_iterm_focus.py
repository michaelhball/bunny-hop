import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from mac.iterm_focus import ItermFocus


class FocusWorkerTest(unittest.TestCase):
    def test_warm_worker_stale_target_and_restart(self):
        # Exercise the actual pipe protocol on Linux CI with a stand-in for JXA.
        with tempfile.TemporaryDirectory() as folder:
            interpreter = Path(folder, "osascript")
            interpreter.write_text("""#!/usr/bin/env python3
import json
import sys
for line in sys.stdin:
    target, window, tab = json.loads(line)
    response = {"error": "Tab closed"} if target == "closed" else {"tty": "/dev/test"}
    print(json.dumps(response), flush=True)
""")
            interpreter.chmod(0o700)
            with patch.dict(os.environ, PATH=folder + os.pathsep + os.environ["PATH"]):
                focus = ItermFocus("test-script")
                try:
                    self.assertEqual(focus.select("first", {}), "/dev/test")
                    original = focus.process
                    with self.assertRaisesRegex(ValueError, "Tab closed"):
                        focus.select("closed", {})
                    self.assertIs(focus.process, original)
                    original.kill()
                    original.wait(timeout=2)
                    self.assertEqual(focus.select("next", {}), "/dev/test")
                    self.assertIsNot(focus.process, original)
                finally:
                    focus.close()
