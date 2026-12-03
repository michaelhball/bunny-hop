import http.client
import json
import threading
import unittest
from unittest.mock import patch

from mac import bunny_hop as bridge


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.server = bridge.ThreadingHTTPServer(("127.0.0.1", 0), bridge.Handler)
        self.server.authorization = b"Bearer test"
        self.server.deck = bridge.Deck(None, "Terminal", None)
        thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        thread.start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def send(self, method, route, token="test"):
        with self.connection() as conn:
            conn.request(method, route, headers={"Authorization": "Bearer " + token})
            resp = conn.getresponse()
            return resp.status, json.loads(resp.read())

    def connection(self):
        from contextlib import closing
        return closing(http.client.HTTPConnection(*self.server.server_address, timeout=3))

    @patch.object(bridge, "run")
    def test_pairing_required_before_actions(self, run):
        self.assertEqual(self.send("POST", "/mic", "wrong")[0], 401)
        self.assertEqual(self.send("POST", "/window/invalid")[0], 400)
        run.assert_not_called()

    def test_tap_during_slow_refresh(self):
        reading, release = threading.Event(), threading.Event()

        def slow_state(*args):
            reading.set()
            release.wait(3)
            return {"windows": [], "notice": ""}

        with patch.object(self.server.deck, "state", slow_state), patch.object(bridge, "run") as run:
            thread = threading.Thread(target=self.send, args=("GET", "/state"))
            thread.start()
            try:
                self.assertTrue(reading.wait(2))
                self.assertEqual(self.send("POST", "/mic")[0], 200)
                run.assert_called_once_with("open", "-g", "superwhisper://record")
            finally:
                release.set()
                thread.join()

    def test_multiple_clients_require_a_selection(self):
        with self.assertRaisesRegex(ValueError, "client"):
            self.server.deck.choose_client({"/dev/tty1": "$1:@1", "/dev/tty2": "$2:@2"})
