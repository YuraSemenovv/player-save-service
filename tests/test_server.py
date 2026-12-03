from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPConnection
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from player_saves.server import SaveServer


class SaveServerTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        server = SaveServer(Path(directory.name) / "game.sqlite", port=0)
        self.addCleanup(server.server_close)
        self.port = server.server_port
        worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
        worker.start()
        self.addCleanup(worker.join)
        self.addCleanup(server.shutdown)

    def request(self, method, path, body=None, token=None):
        headers = {}
        if body is not None:
            headers["Content-Type"] = "application/json"
            if not isinstance(body, bytes):
                body = json.dumps(body).encode("utf-8")
        if token is not None:
            headers["Authorization"] = f"Bearer {token}"
        client = HTTPConnection("127.0.0.1", self.port, timeout=3)
        try:
            client.request(method, path, body, headers)
            response = client.getresponse()
            self.assertEqual(response.getheader("Content-Type"), "application/json; charset=utf-8")
            return response.status, json.loads(response.read())
        finally:
            client.close()

    def register(self):
        status, result = self.request("POST", "/v1/players", {"handle": "player_one"})
        self.assertEqual(status, 201)
        return result

    def test_create_save_and_load_from_another_connection(self):
        self.assertEqual(self.request("GET", "/health"), (200, {"status": "ok"}))
        registration = self.register()
        token = registration["token"]
        self.assertEqual(registration["player"]["revision"], 0)
        status, updated = self.request(
            "POST", "/v1/player/quests", {"action": "training", "revision": 0}, token
        )
        self.assertEqual(status, 200)
        self.assertEqual(updated["revision"], 1)
        self.assertEqual(updated["inventory"], {"potion": 1})
        self.assertEqual(self.request("GET", "/v1/player", token=token), (200, updated))

    def test_conflicting_revisions_accept_one_write(self):
        token = self.register()["token"]

        def award():
            return self.request(
                "POST", "/v1/player/quests", {"action": "training", "revision": 0}, token
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(award)
            second = pool.submit(award)
            statuses = sorted((first.result(), second.result()), key=lambda pair: pair[0])
        self.assertEqual([status for status, _ in statuses], [200, 409])
        self.assertEqual(statuses[1][1]["code"], "version_conflict")
        self.assertEqual(self.request("GET", "/v1/player", token=token)[1]["inventory"], {"potion": 1})

    def test_bad_json_unknown_route_and_unauthorized(self):
        self.assertEqual(self.request("POST", "/v1/players", b"{")[0], 400)
        self.assertEqual(self.request("GET", "/missing")[0], 404)
        self.assertEqual(self.request("GET", "/v1/player")[0], 401)
        self.assertEqual(self.request("POST", "/v1/players", b" " * 4097)[0], 413)

    def test_duplicate_handle_and_invalid_revision(self):
        token = self.register()["token"]
        self.assertEqual(self.request("POST", "/v1/players", {"handle": "player_one"})[0], 409)
        status, result = self.request(
            "POST", "/v1/player/quests", {"action": "training", "revision": True}, token
        )
        self.assertEqual((status, result["code"]), (400, "invalid_revision"))
