"""Exercise certificate-pinned local-network pairing on the Linux CI emulator."""
import shlex
import re
import json
import tempfile
import threading
import time
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlencode
from xml.etree import ElementTree

from android.tests.scanner_smoke import adb, expect_rotation, save_text, tap, wait_for_text
from mac import companion


class PairingHandler(companion.LANHandler):
    def reply(self, status, value):
        super().reply(status, value)
        if self.path == "/state" and status == 200:
            # The HTTP server creates one handler per accepted TLS socket.
            if getattr(self, "served_state", False):
                self.server.reused_state_socket.set()
            self.served_state = True

    def do_GET(self):
        if self.path == "/state" and getattr(self.server, "unavailable", False):
            return self.reply(503, {"error": "Test Mac unavailable"})
        return super().do_GET()

    def do_POST(self):
        if self.path == "/pair":
            self.server.negotiated = self.connection.version(), self.connection.cipher()[0]
        super().do_POST()

class EmulatorLANServer(companion.LANServer):
    def verify_request(self, request, address):
        # The Android emulator routes 10.0.2.2 to the host's loopback interface.
        return address[0] == "127.0.0.1"


def present_invite(port, fingerprint, invite):
    query = urlencode(dict(host="10.0.2.2", port=port, fp=fingerprint, invite=invite))
    link = shlex.quote("bunnyhop://pair?" + query)
    adb("shell", "am start -a android.intent.action.VIEW -n dev.bunnyhop/.DeckActivity -d " + link)
    tap("Pair")

APK = "android/app/build/outputs/apk/debug/app-debug.apk"


def screenshot(name):
    dest = Path("android/app/build/smoke-screens")
    dest.mkdir(parents=True, exist_ok=True)
    remote = "/data/local/tmp/bunny-hop-preview.png"
    adb("shell", "screencap", "-p", remote)
    adb("pull", remote, str(dest / (name + ".png")))


def keyboard_frame():
    for _ in range(10):
        display = adb("shell", "dumpsys", "window", "displays")
        def frame(kind):
            for line in display.splitlines():
                if f"type={kind} " in line and "visible=true" in line:
                    match = re.search(r"frame=\[(\d+),(\d+)\]\[(\d+),(\d+)\]", line)
                    if match:
                        return list(map(int, match.groups()))
        ime, nav = frame("ime"), frame("navigationBars")
        if ime:
            left, top, right, bottom = ime
            if nav and top < nav[1] < bottom:
                bottom = nav[1]
            return left, top, right, bottom
        time.sleep(.2)
    raise AssertionError("The soft keyboard did not open")


def tap_keyboard_done():
    # Tap the lower right action key on the emulator's AOSP keyboard.
    left, top, right, bottom = keyboard_frame()
    x = left + (right - left) * 0.94
    y = bottom - (bottom - top) * 0.12
    adb("shell", "input", "tap", str(round(x)), str(round(y)))


def verify_legacy_upgrade():
    # Seed only the previous release's on-device layout in this disposable
    # debug install. The next normal activity launch must migrate it once.
    adb("shell", "am", "force-stop", "dev.bunnyhop")
    root = ElementTree.Element("map")
    def pref(key, obj):
        ElementTree.SubElement(root, "string", name=key).text = json.dumps(obj)
    pin = dict(label="Vara AI", kind="Brave Browser window", route="/apps/com.brave.Browser/window")
    pref("deckPages", [dict(title="Saved work", pins=[pin]), dict(title="Personal", pins=[])])
    pref("tmuxPins", [dict(label="Slack", kind="Mac app", route="/apps/com.tinyspeck.slackmacgap")])
    ElementTree.SubElement(root, "int", name="currentPage", value="1")
    xml = shlex.quote(ElementTree.tostring(root, encoding="unicode"))
    write = "mkdir -p shared_prefs && printf %s " + xml + " > shared_prefs/DeckActivity.xml"
    adb("shell", "run-as dev.bunnyhop sh -c " + shlex.quote(write))
    adb("install", "-r", APK)
    adb("shell", "am", "start", "-n", "dev.bunnyhop/.DeckActivity")
    assert wait_for_text("Saved work").get("selected") == "true"
    wait_for_text("Vara AI, Brave Browser window")
    tap("tmux")
    wait_for_text("Slack, Mac app")
    adb("shell", "pm", "clear", "dev.bunnyhop")


def run():
    assert adb("shell", "getprop", "ro.kernel.qemu") == "1", "Use a disposable emulator."
    # Pin logical width so the test exercises both sides of the responsive
    # layout independently of the runner's default virtual device profile.
    adb("shell", "wm", "density", "320")
    adb("shell", "wm", "size", "800x1600")
    adb("shell", "wm", "user-rotation", "lock", "0")
    adb("shell", "settings", "put", "secure", "show_ime_with_hard_keyboard", "1")
    verify_legacy_upgrade()
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        context, fingerprint = companion.identity(directory)
        devices = companion.Devices(directory / "phones")
        deck = Mock()
        windows = [dict(target=f"$0:@{i}", pinRoute=f"/tmux/42-100/$0:@{i}", name=name, detail=f"work · window {i}", active=i == 0)
                   for i, name in enumerate(["First", "Second"])]
        deck.state.return_value = {"notice": "", "windows": windows}
        deck.action_lock = threading.Lock()
        def rename(target, name, source, expected_server=None):
            assert (target, source, expected_server) == ("$0:@1", None, "42-100")
            if name == "Research" and windows[1]["name"] == "Second" and deck.rename_window.call_count == 1:
                raise ValueError("Window temporarily unavailable. Try again.")
            windows[1]["name"] = name
            return name
        deck.rename_window.side_effect = rename
        apps = [{"id": "com.brave.Browser", "name": "Brave Browser", "running": True}]
        deck.mac_target.side_effect = lambda path, listing: {"items": list(apps)}
        deck.mac_apps.call.return_value = {"png": ""}
        with EmulatorLANServer(("127.0.0.1", 0), context, devices, deck) as server:
            server.RequestHandlerClass = PairingHandler
            server.reused_state_socket = threading.Event()
            port = server.server_port
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            try:
                invite = devices.issue()
                wrong_pin = ("1" if fingerprint[0] == "0" else "0") + fingerprint[1:]
                present_invite(port, wrong_pin, invite)
                wait_for_text("Pairing failed")
                tap("OK")
                assert not devices.hashes

                present_invite(port, fingerprint, invite)
                wait_for_text("Connected to Mac")
                assert len(devices.hashes) == 1
                assert server.reused_state_socket.wait(12), "Authenticated polls opened separate TLS connections"
                version, cipher = server.negotiated
                assert version == "TLSv1.3", version
                tap("Setup")
                tap("Connection details", scroll=True)
                wait_for_text("Mac address: 10.0.2.2\n" + cipher)
                tap("Change address…")
                wait_for_text("10.0.2.2", editable=True)
                tap("Save")
                wait_for_text("Connected to Mac")
                wait_for_text("+  Add your first page")
                tap("Add a page")
                tap("Live tmux windows")
                wait_for_text("tmux", editable=True)
                tap("Save")

                def verify_columns(count):
                    for _ in range(4):
                        first, second = [list(map(int, re.findall(r"\d+", wait_for_text(label).get("bounds"))))[:2]
                                         for label in ("First, work · window 0", "Second, work · window 1")]
                        if count == 2 and first[1] == second[1] and first[0] < second[0]: return
                        if count == 1 and first[0] == second[0] and first[1] < second[1]: return
                    raise AssertionError(f"Expected {count} columns, got tile positions {first} and {second}")
                verify_columns(2)
                adb("shell", "wm", "size", "640x1280")
                verify_columns(1)
                adb("shell", "wm", "size", "800x1600")
                verify_columns(2)
                adb("shell", "wm", "density", "480")
                verify_columns(1)
                adb("shell", "wm", "density", "320")
                verify_columns(2)
                windows[0]["claudeStatus"] = "busy"
                windows[1]["claudeStatus"] = "waiting"
                wait_for_text("First, work · window 0, Claude Working")
                wait_for_text("Second, work · window 1, Claude Needs input")
                screenshot("claude-window-status")
                windows[0].pop("claudeStatus")
                windows[1]["claudeStatus"] = "idle"
                wait_for_text("Second, work · window 1, Claude Ready")
                windows[1].pop("claudeStatus")
                tap("Second, work · window 1", hold=True)
                wait_for_text("Second", editable=True)
                screenshot("rename-tmux-window")
                save_text("Second", "Research")
                wait_for_text("Window temporarily unavailable. Try again.")
                wait_for_text("Research", editable=True)
                tap_keyboard_done()
                wait_for_text("Research, work · window 1")
                assert deck.rename_window.call_count == 2
                deck.rename_window.assert_called_with("$0:@1", "Research", None, "42-100")
                deck.action.assert_not_called()

                tap("Add a button")
                tap("Mac app or window")
                wait_for_text("Brave Browser")
                apps[:] = [{"id": "org.example.notes", "name": "Notes", "running": True}]
                tap("Refresh")
                tap("Notes")
                tap("Pin whole app")
                wait_for_text("Notes, Mac app")
                closed = "This app is closed. Open it on your Mac to use this button."
                deck.action.side_effect = ValueError(closed)
                tap("Notes, Mac app")
                wait_for_text(closed)
                # The shortcut remains available and another action can follow.
                deck.action.side_effect = None
                tap("First, work · window 0")
                wait_for_text("Notes, Mac app")
                assert any(call.args[0] == "/apps/org.example.notes" for call in deck.action.call_args_list)

                tap("Add a page")
                tap("Blank page")
                save_text("", "Work")
                tap("Add a button")
                tap("tmux window")
                tap("Research · work · window 1")
                tap("Research, tmux window")
                tap("Research, tmux window", hold=True)
                tap("Rename tmux window")
                save_text("Research", "Analysis")
                wait_for_text("Analysis, tmux window")
                deck.rename_window.assert_called_with("$0:@1", "Analysis", None, "42-100")
                windows[1]["claudeStatus"] = "waiting"
                wait_for_text("Analysis, tmux window, Claude Needs input")
                windows[1].pop("claudeStatus")
                tap("Work", hold=True)
                tap("Rename page")
                wait_for_text("Work", editable=True)
                adb("shell", "input", "keyevent", "KEYCODE_DEL")
                tap("Save")
                wait_for_text("Enter a value to save.")
                adb("shell", "input", "text", "Stu")
                def draft_width():
                    field = wait_for_text("Stu", editable=True)
                    left, _, right, _ = map(int, re.findall(r"\d+", field.get("bounds")))
                    return right - left
                portrait_width = draft_width()
                try:
                    adb("shell", "wm", "user-rotation", "lock", "1")
                    expect_rotation("Stu", "1")
                    assert draft_width() > portrait_width, "The editor did not adapt to the landscape window"
                    adb("shell", "input", "text", "dio")
                    wait_for_text("Studio", editable=True)
                    screenshot("rename-page-landscape")
                    keyboard_top = keyboard_frame()[1]
                    for action in ("Save", "Cancel"):
                        bounds = wait_for_text(action).get("bounds")
                        _, top, _, bottom = map(int, re.findall(r"\d+", bounds))
                        # The emulator runs at 320 dpi. All 48 dp of the touch target must be visible.
                        assert bottom - top >= 96 and bottom <= keyboard_top, (action, bounds, keyboard_top)
                    adb("shell", "input", "keyevent", "KEYCODE_ENTER")
                    assert wait_for_text("Studio").get("selected") == "true"
                finally:
                    adb("shell", "wm", "user-rotation", "lock", "0")
                expect_rotation("Studio", "0")
                tap("Studio", hold=True)
                tap("Show live tmux windows")
                wait_for_text("First, work · window 0")
                # Both iTerm clients are attached to a session that was renamed after launch.
                source_id = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb"
                tabs = [dict(id="aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa", tmux=True, name="tmux new -s old",
                             sessionName="QA work", location="Window 1 · Tab 1"),
                        dict(id=source_id, tmux=True, name="tmux attach", sessionName="QA work", location="Window 2 · Tab 3")]
                deck.discover_tabs.return_value = {"tabs": tabs}
                deck.state.side_effect = lambda selected=None: ({"windows": [], "needsTmuxClient": True,
                    "notice": "Multiple tmux clients are attached."} if not selected else {"windows": windows, "notice": ""})
                tap("Choose tmux client")
                automatic = "Automatic (single tmux client)"
                assert wait_for_text(automatic).get("checked") == "true"
                wait_for_text("QA work · Window 1 · Tab 1")
                screenshot("tmux-client-picker")
                tap("QA work · Window 2 · Tab 3")
                wait_for_text("First, work · window 0")
                deck.state.assert_any_call(source_id)

                tap("Add a button")
                tap("iTerm tab")
                tap("tmux attach · Window 2 · Tab 3")
                wait_for_text("tmux attach, iTerm tab")

                # Older companions supply a tab title and location without a session name.
                # Reordering the list must keep the selection on the same client ID.
                for tab in tabs:
                    del tab["sessionName"]
                tabs.reverse()
                tap("Setup")
                tap("Choose tmux tab")
                assert wait_for_text("Window 2 · Tab 3").get("checked") == "true"
                wait_for_text("Window 1 · Tab 1")
                tap(automatic)
                tap("Choose tmux client")
                assert wait_for_text(automatic).get("checked") == "true"
                tap("Window 2 · Tab 3")
                wait_for_text("First, work · window 0")
                server.unavailable = True
                wait_for_text("Retry")
                tap("Retry")
                server.unavailable = False
                wait_for_text("Connected to Mac")
                assert any(call.args[0] == "/tmux/42-100/$0:@1" for call in deck.action.call_args_list)
                tap("Add a page")
                tap("Blank page")
                save_text("", "Tiny")
                tap("Tiny", hold=True)
                tap("Delete page")
                tap("Delete")
                tap("tmux")
                wait_for_text("Notes, Mac app")
                adb("install", "-r", APK)
                adb("shell", "am", "start", "-n", "dev.bunnyhop/.DeckActivity")
                wait_for_text("Connected to Mac")
                wait_for_text("Notes, Mac app")
                tap("Studio")
                wait_for_text("Analysis, tmux window")
                wait_for_text("First, work · window 0")
                devices.revoke()
                wait_for_text("Disconnected by Mac. Pair again to reconnect.")
                wait_for_text("Pair Mac")
                print(f"Verified the deck, app picker refresh, window and page edits, and disconnect over {version} / {cipher}.")
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    run()
