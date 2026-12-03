"""Verify the shipped Android USB path against the companion on a disposable emulator."""
import shlex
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


def present_invite(port, fingerprint, invite):
    # This address cannot route to the test Mac. USB must use the forwarded port.
    query = urlencode(dict(host="192.0.2.1", port=port, fp=fingerprint, invite=invite))
    link = shlex.quote("bunnyhop://pair?" + query)
    adb("shell", "am start -a android.intent.action.VIEW -n dev.bunnyhop/.DeckActivity -d " + link)
    tap("USB")


def run():
    assert adb("shell", "getprop", "ro.kernel.qemu") == "1", "Use a disposable emulator."
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp)
        context, fingerprint = companion.identity(directory)
        devices = companion.Devices(directory / "phones")
        deck = Mock()
        deck.state.return_value = {"notice": "", "windows": []}
        with companion.LANServer(("127.0.0.1", 0), context, devices, deck) as server:
            server.RequestHandlerClass = PairingHandler
            port = server.server_port
            endpoint = "tcp:" + str(port)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            adb("reverse", "--no-rebind", endpoint, endpoint)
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
                tap("Connection details")
                wait_for_text("USB\n" + cipher)
                tap("OK")

                adb("shell", "am", "force-stop", "dev.bunnyhop")
                adb("reverse", "--remove", endpoint)
                adb("shell", "am", "start", "-n", "dev.bunnyhop/.DeckActivity")
                wait_for_text("Mac offline · check the connection and the Mac companion.")
                adb("reverse", "--no-rebind", endpoint, endpoint)
                wait_for_text("Connected to Mac")
                print(f"USB paired with {version} / {cipher}, rejected a different certificate, and reconnected.")
            finally:
                if endpoint in adb("reverse", "--list").split():
                    adb("reverse", "--remove", endpoint)
                server.shutdown()
                thread.join()


if __name__ == "__main__":
    run()
