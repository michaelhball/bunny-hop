import hashlib
import http.client
import json
import ssl
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from mac import companion, conversations
from mac.bunny_hop import Deck


class WirelessPairingTest(unittest.TestCase):
    def test_usb_pairing_without_a_network_route(self):
        with patch.object(companion.socket, "socket") as socket:
            socket.return_value.__enter__.return_value.connect.side_effect = OSError("No route")
            self.assertEqual(companion.address(), "127.0.0.1")

    def test_tls12_compatibility_offers_forward_secret_aead_only(self):
        with tempfile.TemporaryDirectory() as temp:
            ctx, _ = companion.identity(Path(temp))
            compatibility = [c for c in ctx.get_ciphers() if c["protocol"] == "TLSv1.2"]
            self.assertTrue(compatibility)
            self.assertTrue(all(c["aead"] and c["kea"] == "kx-ecdhe" for c in compatibility))

    def test_pair_replay_rotate_revoke_and_authenticate(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)
            ctx, pin = companion.identity(path)
            devices = companion.Devices(path / "phones")
            deck = Deck(None, "Terminal", None)
            with companion.LANServer(("127.0.0.1", 0), ctx, devices, deck) as server:
                thread = threading.Thread(target=server.serve_forever, daemon=True)
                thread.start()
                def send(method, route, auth):
                    tls = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
                    tls.check_hostname = False
                    tls.load_verify_locations(cafile=str(path / "identity.pem"))
                    conn = http.client.HTTPSConnection(*server.server_address, timeout=3, context=tls)
                    try:
                        conn.connect()
                        self.assertEqual(hashlib.sha256(conn.sock.getpeercert(binary_form=True)).hexdigest(), pin)
                        conn.request(method, route, headers={"Authorization": auth})
                        response = conn.getresponse()
                        return response.status, json.loads(response.read())
                    finally:
                        conn.close()
                try:
                    first = devices.issue()
                    invite = devices.issue()
                    self.assertEqual(send("POST", "/pair", "Pair " + first)[0], 401)
                    code, response = send("POST", "/pair", "Pair " + invite)
                    self.assertEqual(code, 200)
                    token = response["token"]
                    self.assertNotIn(token, (path / "phones").read_text())
                    self.assertEqual(send("POST", "/pair", "Pair " + invite)[0], 401)
                    with patch.object(deck, "state", return_value={"windows": []}):
                        self.assertEqual(send("GET", "/state", "Bearer " + token)[0], 200)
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
