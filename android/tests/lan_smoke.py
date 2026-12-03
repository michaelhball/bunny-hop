"""Exercise certificate-pinned local-network pairing on the Linux CI emulator."""
import shlex
import re
import tempfile
import threading
from pathlib import Path
from unittest.mock import Mock
from urllib.parse import urlencode

from android.tests.scanner_smoke import adb, tap, wait_for_text
from mac import companion


class PairingHandler(companion.LANHandler):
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


def run():
    assert adb("shell", "getprop", "ro.kernel.qemu") == "1", "Use a disposable emulator."
    # Pin logical width so the test exercises both sides of the responsive
    # layout independently of the runner's default virtual device profile.
    adb("shell", "wm", "density", "320")
    adb("shell", "wm", "size", "800x1600")
    adb("shell", "wm", "user-rotation", "lock", "0")
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        context, fingerprint = companion.identity(directory)
        devices = companion.Devices(directory / "phones")
        deck = Mock()
        windows = [dict(target=f"$0:@{i}", name=name, detail=f"work · window {i}", active=i == 0)
                   for i, name in enumerate(["First", "Second"])]
        deck.state.return_value = {"notice": "", "windows": windows}
        deck.action_lock = threading.Lock()
        def rename(target, name, source):
            assert target == "$0:@1" and source is None
            windows[1]["name"] = name
        deck.rename_window.side_effect = rename
        apps = [{"id": "com.brave.Browser", "name": "Brave Browser", "running": True}]
        deck.mac_target.side_effect = lambda path, listing: {"items": list(apps)}
        deck.mac_apps.call.return_value = {"png": ""}
        with EmulatorLANServer(("127.0.0.1", 0), context, devices, deck) as server:
            server.RequestHandlerClass = PairingHandler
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
                version, cipher = server.negotiated
                assert version == "TLSv1.3", version
                tap("Setup")
                tap("Connection details", scroll=True)
                wait_for_text("Local network\n" + cipher)
                tap("OK")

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
                tap("Second, work · window 1", hold=True)
                adb("shell", "input", "text", "Research")
                tap("Save")
                wait_for_text("Research, work · window 1")
                deck.rename_window.assert_called_once_with("$0:@1", "Research", None)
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

                tap("Work", hold=True)
                tap("Rename page")
                adb("shell", "input", "text", "Studio")
                tap("Save")
                wait_for_text("Studio")
                tap("Add a page")
                adb("shell", "input", "text", "Tiny")
                tap("Save")
                tap("Tiny", hold=True)
                tap("Delete page")
                tap("Delete")
                tap("tmux")
                adb("shell", "am", "force-stop", "dev.bunnyhop")
                adb("shell", "am", "start", "-n", "dev.bunnyhop/.DeckActivity")
                wait_for_text("Connected to Mac")
                wait_for_text("Notes, Mac app")
                devices.revoke()
                wait_for_text("Disconnected by Mac. Pair again to reconnect.")
                wait_for_text("Pair Mac")
                print(f"Verified the deck, app picker refresh, window and page edits, and disconnect over {version} / {cipher}.")
            finally:
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    run()
