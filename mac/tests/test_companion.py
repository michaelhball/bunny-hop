import hashlib
import base64
import http.client
import json
import ssl
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import Mock, patch

from mac import companion, conversations
from mac.bunny_hop import Deck


class LocalPeerServer(companion.LANServer):
    def verify_request(self, request, address):
        return address[0] == "127.0.0.1"


class WirelessPairingTest(unittest.TestCase):
    def test_advertises_active_physical_networks_with_vpn_present(self):
        snapshot = """utun4: flags=8051<UP,POINTOPOINT,RUNNING,MULTICAST>
    inet 10.77.0.1 --> 10.77.0.1 netmask 0xffffffff
lo0: flags=8049<UP,LOOPBACK,RUNNING,MULTICAST>
    inet 127.0.0.1 netmask 0xff000000
en0: flags=8863<UP,BROADCAST,RUNNING,SIMPLEX,MULTICAST>
    inet 192.168.10.3 netmask 0xffffff00 broadcast 192.168.10.255
en5: flags=8863<UP,BROADCAST,RUNNING,SIMPLEX,MULTICAST>
    inet 10.5.0.8 netmask 0xffffff00 broadcast 10.5.0.255
en6: flags=8823<UP,BROADCAST,SIMPLEX,MULTICAST>
    inet 10.6.0.8 netmask 0xffffff00 broadcast 10.6.0.255
en7: flags=8863<UP,BROADCAST,RUNNING,SIMPLEX,MULTICAST>
    inet 10.7.0.8 netmask 0xffffff00 broadcast 10.7.0.255
    status: inactive"""
        interfaces = companion.lan_interfaces(snapshot)
        self.assertEqual({ip: entry[0] for ip, entry in interfaces.items()}, {"192.168.10.3": "en0", "10.5.0.8": "en5"})
        with patch.object(companion, "current_interfaces", return_value=interfaces), \
             companion.LANServer(("127.0.0.1", 0), None, None, None) as server:
            request = Mock()
            request.getsockname.return_value = ("192.168.10.3", 47832)
            self.assertTrue(server.verify_request(request, ("192.168.10.70", 50000)))
            self.assertFalse(server.verify_request(request, ("203.0.113.8", 50000)))
            self.assertFalse(server.verify_request(request, ("10.77.0.2", 50000)))
            request.getsockname.return_value = ("10.77.0.1", 47832)
            self.assertFalse(server.verify_request(request, ("192.168.10.70", 50000)))

    def test_no_physical_network_cannot_issue_invite(self):
        devices = companion.Devices(Path("unused-test-devices"))
        with patch.object(companion.subprocess, "run") as proc:
            proc.return_value.stdout = "lo0: flags=8049<UP,LOOPBACK,RUNNING>\n    inet 127.0.0.1 netmask 0xff000000"
            with self.assertRaisesRegex(ValueError, "Wi-Fi or Ethernet"):
                companion.pairing_networks(devices, "example")
            self.assertFalse(devices.invite)

    def test_production_listener_refuses_loopback_forwarding(self):
        with companion.LANServer(("127.0.0.1", 0), None, None, None) as server:
            self.assertFalse(server.verify_request(None, ("127.0.0.1", 1234)))
            self.assertFalse(server.verify_request(None, ("127.0.0.2", 1234)))

    def test_one_phone_survives_upgrade_and_disconnect_revokes_it(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp, "phones")
            old = [hashlib.sha256(token).hexdigest() for token in (b"phone-a", b"phone-b")]
            path.write_text(json.dumps(old))
            devices = companion.Devices(path)
            self.assertEqual(devices.phone, "Android phone")
            self.assertFalse(devices.accepts(b"unknown", "Other"))
            self.assertTrue(devices.accepts(b"phone-b", "Moto"))
            self.assertFalse(devices.accepts(b"phone-a"))
            self.assertEqual(companion.Devices(path).phone, "Moto")
            with self.assertRaisesRegex(ValueError, "Disconnect"):
                devices.issue()
            devices.revoke()
            self.assertEqual(devices.phone, "")
            self.assertFalse(devices.accepts(b"phone-b"))
            invitation = devices.issue()
            self.assertIsNotNone(devices.redeem(invitation.encode(), "Pixel"))
            self.assertEqual(devices.phone, "Pixel")

    def test_tls12_compatibility_offers_forward_secret_aead_only(self):
        with tempfile.TemporaryDirectory() as temp:
            ctx, _ = companion.identity(Path(temp))
            compatibility = [c for c in ctx.get_ciphers() if c["protocol"] == "TLSv1.2"]
            self.assertTrue(compatibility)
            self.assertTrue(all(c["aead"] and c["kea"] == "kx-ecdhe" for c in compatibility))

    def test_only_recent_authenticated_contact_marks_a_paired_phone_online(self):
        with tempfile.TemporaryDirectory() as temp, patch.object(companion.time, "monotonic", return_value=100) as clock:
            path = Path(temp, "phones")
            devices = companion.Devices(path)
            token = devices.redeem(devices.issue().encode(), "QA phone")
            self.assertEqual(devices.status(), {"phone": "QA phone", "connected": True})
            self.assertFalse(companion.Devices(path).status()["connected"])
            clock.return_value += companion.CONTACT_TIMEOUT
            self.assertFalse(devices.accepts(b"wrong"))
            self.assertEqual(devices.status(), {"phone": "QA phone", "connected": False})
            self.assertTrue(devices.accepts(token.encode()))
            self.assertTrue(devices.status()["connected"])
            devices.revoke()
            self.assertEqual(devices.status(), {"phone": "", "connected": False})

    def test_pair_replay_rotate_revoke_and_authenticate(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            ctx, pin = companion.identity(path)
            devices = companion.Devices(path / "phones")
            deck = Deck(None, "Terminal", None)
            with LocalPeerServer(("127.0.0.1", 0), ctx, devices, deck) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                def send(method, route, auth, headers=None):
                    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                    tls.check_hostname = False
                    tls.load_verify_locations(cafile=str(path / "identity.pem"))
                    conn = http.client.HTTPSConnection(*server.server_address, timeout=3, context=tls)
                    try:
                        conn.connect()
                        self.assertEqual(hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest(), pin)
                        conn.request(method, route, headers={"Authorization": auth, **(headers or {})})
                        response = conn.getresponse()
                        return response.status, json.loads(response.read())
                    finally:
                        conn.close()
                try:
                    first = devices.issue()
                    invite = devices.issue()
                    self.assertEqual(send("POST", "/pair", "Pair " + first)[0], 401)
                    self.assertEqual(send("POST", "/pair", "Pair " + invite, {"Content-Length": "1"})[0], 400)
                    code, response = send("POST", "/pair", "Pair " + invite)
                    self.assertEqual(code, 200)
                    token = response["token"]
                    self.assertNotIn(token, (path / "phones").read_text())
                    self.assertEqual(send("POST", "/pair", "Pair " + invite)[0], 401)
                    with patch.object(deck, "state", return_value={"windows": []}):
                        self.assertEqual(send("GET", "/state", "Bearer " + token)[0], 200)
                        name = "Bunny’s QA 🐇"
                        encoded = base64.urlsafe_b64encode(name.encode()).decode().rstrip("=")
                        self.assertEqual(send("GET", "/state", "Bearer " + token,
                                              {"X-Bunny-Hop-Device-Name": encoded, "X-Bunny-Hop-Model": "Model"})[0], 200)
                        self.assertEqual(devices.phone, name)
                        self.assertTrue(companion.Devices(path / "phones").accepts(token.encode()))
                        devices.revoke()
                        self.assertEqual(send("GET", "/state", "Bearer " + token)[0], 401)
                finally:
                    server.shutdown()
                    thread.join()

    def test_only_existing_chat_links(self):
        key = "12345678-1234-1234-1234-123456789abc"
        self.assertEqual(conversations.chat_target("https://claude.ai/chat/" + key), {"app": "claude", "id": key})
        self.assertEqual(conversations.chat_target("codex://threads/" + key)["app"], "codex")
        for value in ("https://other.invalid/chat/" + key, "claude://claude.ai/new?q=test",
                      "https://claude.ai/chat/" + key + "?q=hello"):
            with self.assertRaises(ValueError): conversations.chat_target(value)
