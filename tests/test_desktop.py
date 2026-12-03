from pathlib import Path
from tempfile import TemporaryDirectory
from threading import Thread
import unittest

from player_saves.desktop import ClientError, SaveClient
from player_saves.server import SaveServer


class DesktopClientTests(unittest.TestCase):
    def test_two_clients_resolve_revision_conflict(self):
        with TemporaryDirectory() as directory:
            with SaveServer(Path(directory) / "game.sqlite", port=0) as server:
                worker = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.02})
                worker.start()
                try:
                    first = SaveClient(server.server_port)
                    second = SaveClient(server.server_port)
                    registration = first.register("desktop_demo")
                    token = registration["token"]
                    stale = second.load(token)
                    training = first.quest(token, "training", registration["player"]["revision"])
                    with self.assertRaises(ClientError) as conflict:
                        second.quest(token, "dungeon", stale["revision"])
                    self.assertEqual(conflict.exception.code, "version_conflict")
                    self.assertEqual(second.load(token), training)
                    updated = second.quest(token, "dungeon", training["revision"])
                    self.assertEqual(first.load(token), updated)
                    self.assertEqual(updated["revision"], 2)
                    self.assertEqual(updated["inventory"], {"key": 1, "potion": 1})
                finally:
                    server.shutdown()
                    worker.join()
