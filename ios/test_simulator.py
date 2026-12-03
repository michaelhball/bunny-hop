#!/usr/bin/env python3
"""Build and test on a disposable, unpaired iPhone simulator with a temporary TLS companion."""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
from urllib.parse import urlencode
from uuid import UUID

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from mac import companion

WORK = ("11111111-1111-4111-8111-111111111111", "741-900/$0", "$0:@1", "Work")
PERSONAL = ("22222222-2222-4222-8222-222222222222", "741-900/$1", "$1:@2", "Personal")
TARGET = "/tmux/741-900/" + PERSONAL[2]
COMPLETE = "Fixture hop then dictate complete."


class FixtureDeck:
    def __init__(self):
        self.lock = threading.Lock()
        self.action_lock = threading.Lock()
        self.actions = []
        self.selections = set()

    def discover_tabs(self):
        return {"tabs": [
            {"id": tab, "name": label, "location": "Fixture", "sessionName": label,
             "sessionKey": session, "tmux": True}
            for tab, session, _, label in (WORK, PERSONAL)
        ]}

    def state(self, source, session):
        selected = next((item for item in (WORK, PERSONAL) if (source, session) == item[:2]), None)
        with self.lock:
            self.selections.add((source, session))
            done = self.actions == [(TARGET, *PERSONAL[:2]), ("/mic", None, None)]
        if selected is None and (source, session) not in ((None, "auto"), (None, None)):
            raise ValueError("Unexpected session headers in fixture.")
        return {
            "windows": ([{"target": selected[2], "pinRoute": "/tmux/741-900/" + selected[2],
                          "name": selected[3] + " window", "detail": "Fixture window", "active": True}]
                        if selected else []),
            "pinWindows": [{"pinRoute": TARGET, "name": "Other window", "claudeStatus": "waiting"}],
            "sessionKey": selected[1] if selected else None,
            "notice": COMPLETE if done else "",
        }

    def action(self, path, source, session):
        with self.lock:
            self.actions.append((path, source, session))
            if self.actions != [(TARGET, *PERSONAL[:2]), ("/mic", None, None)][:len(self.actions)]:
                raise ValueError("Unexpected action order or source headers in the simulator fixture.")


class LocalHandler(companion.LANHandler):
    """Keep the live protocol and restrict the fixture to synthetic, non-operating-system actions."""
    def do_GET(self):
        if self.path not in {"/state", "/tabs"}:
            self.close_connection = True
            return self.reply(404, {"error": "Unsupported fixture route."})
        return super().do_GET()

    def do_POST(self):
        if self.path not in {"/pair", TARGET, "/mic"}:
            self.close_connection = True
            return self.reply(404, {"error": "Unsupported fixture route."})
        if self.path == "/pair":
            self.server.pair_attempts.append(bool(
                self.headers.get("X-Bunny-Hop-Model") == "iPhone"
                and self.headers.get("X-Bunny-Hop-Device-Name") and self.model()
            ))
        return super().do_POST()


class LocalServer(companion.LANServer):
    def __init__(self, address, context, devices, deck):
        super().__init__(address, context, devices, deck)
        self.RequestHandlerClass = LocalHandler
        self.pair_attempts = []

    def verify_request(self, request, address):
        return address[0] == self.server_address[0]


def run(device, derived, skip_build):
    args = ["xcodebuild", "-project", str(ROOT / "ios/BunnyHop.xcodeproj"), "-scheme", "BunnyHop",
            "-destination", f"platform=iOS Simulator,id={device}", "-derivedDataPath", str(derived),
            "-parallel-testing-enabled", "NO", "-quiet"]
    if not skip_build:
        subprocess.run(args + ["build-for-testing"], check=True)
    subprocess.run(["xcrun", "simctl", "bootstatus", device, "-b"], check=True)
    addresses = companion.current_addresses()
    if not addresses:
        raise RuntimeError("The simulator fixture needs one active local Ethernet or Wi-Fi IPv4 address.")
    address = min(addresses, key=lambda ip: (addresses[ip] != "en0", addresses[ip], ip))
    with tempfile.TemporaryDirectory(prefix="bunny-hop-iphone-") as directory:
        root = Path(directory)
        ctx, fingerprint = companion.identity(root)
        devices, deck = companion.Devices(root / "phones.json"), FixtureDeck()
        with LocalServer((address, 0), ctx, devices, deck) as server:
            worker = threading.Thread(target=server.serve_forever, daemon=True)
            worker.start()
            try:
                invite = "bunnyhop://pair?" + urlencode({"host": address, "port": server.server_port,
                                                        "fp": fingerprint, "invite": devices.issue()})
                env = dict(os.environ, TEST_RUNNER_BUNNYHOP_FIXTURE_INVITE=invite)
                subprocess.run(args + ["test-without-building"], env=env, check=True)
            finally:
                server.shutdown()
                worker.join()
            if server.pair_attempts != [True, True] or not devices.phone:
                raise RuntimeError("Expected one successful iPhone pairing and one expired-invite rejection after checking the wrong certificate.")
            if deck.actions != [(TARGET, *PERSONAL[:2]), ("/mic", None, None)]:
                raise RuntimeError("The simulator did not send the expected authenticated hop and microphone commands.")
            if not {WORK[:2], PERSONAL[:2]} <= deck.selections:
                raise RuntimeError("The simulator did not verify both page and pin session headers.")
    print("Verified pinned TLS, iPhone pairing, simulator Keychain restore, independent sessions, and ordered hop/dictate.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--device", required=True, type=UUID, help="UDID of a disposable, unpaired iPhone simulator")
    parser.add_argument("--derived-data", type=Path, default=ROOT / "build/ios-simulator")
    parser.add_argument("--skip-build", action="store_true", help="use an existing build-for-testing from this checkout")
    options = parser.parse_args()
    run(str(options.device).upper(), options.derived_data.resolve(), options.skip_build)
