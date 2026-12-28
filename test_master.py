import json
import threading
import unittest
from http.client import HTTPConnection

from master import Master, PATH, Registry, TTL

IP = "192.168.10.5"
GAME = dict(bind=IP, name="Żółta baza", players=1, port=42069, token="a" * 32)


class CatalogTests(unittest.TestCase):
    def test_heartbeat_expiry_and_restart(self):
        now = 0
        registry = Registry(lambda: now)
        self.assertEqual(registry.update(IP, GAME), 200)
        now += 15
        self.assertEqual(registry.update(IP, dict(GAME, players=2)), 200)
        now = TTL
        games = registry.list_games(IP)
        self.assertEqual(len(games), 1)
        self.assertEqual(games[0]["players"], 2)
        self.assertNotIn("token", games[0])
        now += 15
        self.assertEqual(registry.list_games(IP), [])
        self.assertEqual(registry.update(IP, GAME), 200)
        self.assertEqual(registry.update(IP, GAME, withdraw=True), 200)
        self.assertEqual(registry.list_games(IP), [])

    def test_ownership_and_multiple_worlds(self):
        registry = Registry()
        self.assertEqual(registry.update(IP, GAME), 200)
        other = dict(GAME, token="b" * 32)
        self.assertEqual(registry.update(IP, other), 409)
        self.assertEqual(registry.update(IP, other, withdraw=True), 409)
        self.assertEqual(registry.update(IP, dict(other, port=42070)), 200)
        self.assertEqual(registry.update(IP, dict(GAME, bind="192.168.10.99")), 422)
        self.assertEqual(registry.update("127.0.0.1", dict(GAME, bind="8.8.8.8")), 422)
        self.assertEqual(registry.update(IP, dict(other, bind="0.0.0.0", port=42071)), 200)
        self.assertEqual([g["address"] for g in registry.list_games(IP)], [IP] * 3)

    def test_bad_entries(self):
        registry = Registry()
        for change in ({"port": 0}, {"players": -1}, {"port": True}, {"name": "a\nb"},
                       {"players": 3.14}, {"name": ""}, {"name": "a" * 49}, {"token": ""}):
            with self.assertRaises(ValueError):
                registry.update(IP, dict(GAME, **change))
        self.assertEqual(registry.list_games(IP), [])

    def test_http(self):
        with Master(("127.0.0.1", 0)) as master:
            threading.Thread(target=master.serve_forever, daemon=True).start()
            conn = HTTPConnection("127.0.0.1", master.server_port, timeout=3)
            headers = {"Content-Type": "application/json"}
            try:
                for body, expected in [(b"{", 400), (b"x" * 1025, 413),
                                       (json.dumps(dict(GAME, bind="127.0.0.1")), 200)]:
                    conn.request("POST", PATH, body, headers)
                    response = conn.getresponse()
                    response.read()
                    self.assertEqual(response.status, expected)
                conn.request("GET", PATH)
                games = json.loads(conn.getresponse().read())["games"]
                self.assertEqual(games[0]["name"], GAME["name"])
                self.assertEqual(master.registry.list_games(IP), [])
            finally:
                conn.close()
                master.shutdown()


if __name__ == "__main__":
    unittest.main()
