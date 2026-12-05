"""Photograph the real Android UI with sample destinations on a disposable Linux CI emulator."""
import json
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import Mock

from android.tests.lan_smoke import APK, EmulatorLANServer, install_saved_layout, present_invite
from android.tests.scanner_smoke import DECK, PACKAGE, adb, tap, wait_for_text
from mac import companion

SESSION = "42-100/$0"
APP_NAMES = {"com.apple.Safari": "Safari", "com.apple.Notes": "Notes",
             "com.apple.finder": "Finder", "com.apple.Terminal": "Terminal"}
DESTINATIONS = [
    ("API server", "zsh", None), ("Mobile client", "claude", "busy"),
    ("Design review", "claude", "waiting"), ("Release notes", "claude", "idle"),
    ("Build logs", "tail", None), ("Documentation", "nvim", None),
    ("Local preview", "node", None), ("Test suite", "pytest", None),
]


def windows():
    rows = []
    for index, (name, command, status) in enumerate(DESTINATIONS):
        target = f"$0:@{index}"
        row = dict(target=target, pinRoute=f"/tmux/42-100/{target}", name=name,
                   detail=f"studio  ·  window {index}  ·  {command}", active=index == 0)
        if status:
            row["claudeStatus"] = status
        rows.append(row)
    return rows


def capture(folder, name, visible):
    wait_for_text(visible)
    time.sleep(0.5)  # Let the real window transition finish before taking the framebuffer.
    dest = Path("android/app/build/play-screenshots") / folder
    dest.mkdir(parents=True, exist_ok=True)
    remote = "/data/local/tmp/bunnyhop-listing.png"
    adb("shell", "screencap", "-p", remote)
    adb("pull", remote, str(dest / (name + ".png")))


def run():
    assert adb("shell", "getprop", "ro.kernel.qemu") == "1"
    adb("install", "-r", APK)
    adb("shell", "settings", "put", "global", "sysui_demo_allowed", "1")
    for command in ["enter", "clock --es hhmm 0941", "battery --es level 100 --es plugged false",
                    "network --es wifi show --es level 4", "notifications --es visible false"]:
        adb("shell", "am broadcast -a com.android.systemui.demo -e command " + command)
    rows = windows()
    app_pins = [dict(label=label, kind="Mac app", route="/apps/" + app) for app, label in APP_NAMES.items()]
    window_pins = [dict(label=row["name"], kind="tmux window", route=row["pinRoute"]) for row in rows[1:5]]
    pages = [dict(title="Studio", pins=app_pins + window_pins),
             dict(title="Terminals", liveTmux=True, tmuxSession=SESSION, pins=[]),
             dict(title="Personal", pins=app_pins[:2])]
    deck = Mock()
    deck.action_lock = threading.Lock()
    deck.state.return_value = dict(windows=rows, pinWindows=rows, sessionKey=SESSION, dictationControl=True, notice="")
    deck.mac_target.return_value = {"items": [dict(id=app, name=name, running=True) for app, name in APP_NAMES.items()]}
    icons = json.loads(Path("mac-icons.json").read_text())
    deck.mac_apps.call.side_effect = lambda request: icons[request["app"]]
    with tempfile.TemporaryDirectory() as temp:
        root = Path(temp)
        ctx, fingerprint = companion.identity(root)
        devices = companion.Devices(root / "phones")
        with EmulatorLANServer(("127.0.0.1", 0), ctx, devices, deck) as server:
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                # The framebuffer and logical density change on-device, so Android reflows
                # the controls for each size. A screenshot is never enlarged into a tablet.
                for folder, density, rotation in [("phone", "420", "0"), ("tablet-7", "280", "0"),
                                                  ("tablet-10", "208", "1")]:
                    adb("shell", "pm", "clear", PACKAGE)
                    adb("shell", "wm", "size", "1080x1920")
                    adb("shell", "wm", "density", density)
                    adb("shell", "wm", "user-rotation", "lock", rotation)
                    adb("shell", "am", "start", "-n", DECK)
                    capture(folder, "05-pair", "Pair your Mac")
                    install_saved_layout(dict(deckPages=pages, currentPage=0, layoutVersion=3))
                    present_invite(server.server_port, fingerprint, devices.issue())
                    wait_for_text("Connected to Mac")
                    capture(folder, "01-studio", "Mobile client, tmux window, Claude Working")
                    tap("Terminals")
                    capture(folder, "02-live-tmux", "API server, studio  ·  window 0  ·  zsh")
                    tap("Add a button", scroll=True)
                    tap("Mac app or window")
                    capture(folder, "03-choose-app", "Safari")
                    adb("shell", "input", "keyevent", "KEYCODE_BACK")
                    tap("Settings")
                    capture(folder, "04-dictation", "Press Return after dictation")
                    devices.revoke()
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    run()
