"""Exercise the actual QR scanner entry point on a disposable Android emulator."""
import os
import re
import subprocess
import sys
import time
from xml.etree import ElementTree


def adb(*args):
    serial = os.environ.get("ANDROID_SERIAL", "")
    if sys.platform != "linux" or not re.fullmatch(r"emulator-\d+", serial):
        raise SystemExit("Run Android UI tests on Linux with ANDROID_SERIAL set to a disposable emulator.")
    return subprocess.check_output(["adb", "-s", serial, *args], text=True, timeout=30).strip()


def wait_for_text(label):
    for _ in range(12):
        adb("shell", "uiautomator", "dump", "/data/local/tmp/bunny-hop-ui.xml")
        tree = ElementTree.fromstring(adb("shell", "cat", "/data/local/tmp/bunny-hop-ui.xml"))
        for node in tree.iter("node"):
            if node.get("text", "").casefold() == label.casefold():
                return node
        time.sleep(.2)
    raise AssertionError(f"Missing screen control: {label}")


def tap(label):
    left, top, right, bottom = map(int, re.findall(r"\d+", wait_for_text(label).get("bounds")))
    adb("shell", "input", "tap", str((left + right) // 2), str((top + bottom) // 2))


if __name__ == "__main__":
    assert adb("shell", "getprop", "ro.kernel.qemu") == "1", "Use a disposable emulator."
    adb("install", "-r", sys.argv[1])
    adb("shell", "pm", "clear", "dev.bunnyhop")
    adb("shell", "pm", "grant", "dev.bunnyhop", "android.permission.CAMERA")
    adb("shell", "am", "start", "-n", "dev.bunnyhop/.DeckActivity")
    tap("Pair Mac")
    tap("Scan Mac QR code")
    wait_for_text("Scan the QR code in the bunny hop Mac menu")
    assert adb("shell", "pidof", "dev.bunnyhop"), "Scanner process exited."
    adb("shell", "input", "keyevent", "KEYCODE_BACK")
    wait_for_text("Pair Mac")
    print("Scanner opened, displayed the preview prompt, and returned to the deck.")
