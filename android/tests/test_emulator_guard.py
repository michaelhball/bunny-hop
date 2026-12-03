import os
import unittest
from unittest.mock import patch

from android.tests.scanner_smoke import adb


class EmulatorGuardTest(unittest.TestCase):
    def test_refuses_unsafe_hosts_and_targets_before_starting_a_process(self):
        for system, serial in [("darwin", "emulator-5554"), ("linux", ""), ("linux", "phone")]:
            with self.subTest(system=system, serial=serial), patch("sys.platform", system), \
                    patch.dict(os.environ, {"ANDROID_SERIAL": serial}), patch("subprocess.check_output") as spawn:
                with self.assertRaises(SystemExit):
                    adb("get-state")
                spawn.assert_not_called()

    def test_linux_uses_the_named_emulator(self):
        with patch("sys.platform", "linux"), patch.dict(os.environ, {"ANDROID_SERIAL": "emulator-5554"}), \
                patch("subprocess.check_output", return_value="device\n") as spawn:
            self.assertEqual(adb("get-state"), "device")
            spawn.assert_called_once_with(["adb", "-s", "emulator-5554", "get-state"], text=True, timeout=30)
