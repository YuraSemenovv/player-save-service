from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

from player_saves.repository import SaveError, SaveRepository


class SaveRepositoryTests(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "game.sqlite"
        self.repo = SaveRepository(self.path)
        self.token = self.repo.create("player_one")["token"]

    def test_persistence_and_repeated_rewards(self):
        first = self.repo.apply_quest(self.token, "training", 0)
        second = self.repo.apply_quest(self.token, "training", first["revision"])
        self.assertEqual(second["inventory"], {"potion": 2})
        self.assertEqual(second, SaveRepository(self.path).load(self.token))

    def test_stale_revision_does_not_change_player(self):
        first = self.repo.apply_quest(self.token, "training", 0)
        with self.assertRaises(SaveError) as error:
            self.repo.apply_quest(self.token, "dungeon", 0)
        self.assertEqual(error.exception.code, "version_conflict")
        self.assertEqual(self.repo.load(self.token), first)

    def test_players_have_separate_saves(self):
        other = self.repo.create("player_two")["token"]
        self.repo.apply_quest(self.token, "dungeon", 0)
        self.assertEqual(self.repo.load(other)["inventory"], {})

    def test_unknown_key_cannot_load(self):
        with self.assertRaises(SaveError) as error:
            self.repo.load("unknown")
        self.assertEqual(error.exception.code, "unauthorized")
