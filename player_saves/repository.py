"""Store and update player saves as atomic SQLite transactions."""

from contextlib import closing, contextmanager
from hashlib import sha256
from pathlib import Path
import re
from secrets import token_urlsafe
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS players (
    id INTEGER PRIMARY KEY,
    handle TEXT UNIQUE NOT NULL,
    key_hash TEXT UNIQUE NOT NULL,
    xp INTEGER NOT NULL DEFAULT 0,
    coins INTEGER NOT NULL DEFAULT 0,
    revision INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS inventory (
    owner INTEGER NOT NULL REFERENCES players(id),
    item TEXT NOT NULL,
    quantity INTEGER NOT NULL CHECK(quantity > 0),
    PRIMARY KEY (owner, item)
);
"""

REWARDS = {"training": (50, 15, "potion"), "dungeon": (80, 30, "key")}


class SaveError(Exception):
    """Report an application error to a caller."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


class SaveRepository:
    def __init__(self, path: str | Path):
        self.path = Path(path)
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.executescript(SCHEMA)

    @contextmanager
    def transaction(self, *, write: bool = False):
        with closing(sqlite3.connect(self.path, timeout=5)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys = ON")
            with db:
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db

    @staticmethod
    def snapshot(db, player_id: int) -> dict:
        profile = dict(db.execute(
            "SELECT handle, xp, coins, revision FROM players WHERE id = ?",
            (player_id,),
        ).fetchone())
        profile["level"] = 1 + profile["xp"] // 100
        profile["inventory"] = dict(db.execute(
            "SELECT item, quantity FROM inventory WHERE owner = ? ORDER BY item",
            (player_id,),
        ).fetchall())
        return profile

    @staticmethod
    def player(db, token: str):
        if isinstance(token, str) and re.fullmatch(r"[A-Za-z0-9_-]{43}", token):
            row = db.execute(
                "SELECT id, revision FROM players WHERE key_hash = ?",
                (sha256(token.encode("ascii")).hexdigest(),),
            ).fetchone()
            if row:
                return row
        raise SaveError("unauthorized", "Ключ игрока недействителен.")

    def create(self, handle: str) -> dict:
        if not isinstance(handle, str) or not re.fullmatch(r"[a-z0-9_]{3,24}", handle):
            raise SaveError("invalid_handle", "Имя должно содержать 3–24 строчные латинские буквы, цифры или подчёркивания.")
        token = token_urlsafe(32)
        with self.transaction(write=True) as db:
            row = db.execute(
                """INSERT INTO players (handle, key_hash) VALUES (?, ?)
                   ON CONFLICT(handle) DO NOTHING""",
                (handle, sha256(token.encode("ascii")).hexdigest()),
            )
            if row.rowcount != 1:
                raise SaveError("handle_taken", "Это имя уже занято.")
            profile = self.snapshot(db, row.lastrowid)
        return {"token": token, "player": profile}

    def load(self, token: str) -> dict:
        with self.transaction() as db:
            return self.snapshot(db, self.player(db, token)["id"])

    def apply_quest(self, token: str, action: str, revision: int) -> dict:
        if not isinstance(action, str) or action not in REWARDS:
            raise SaveError("invalid_action", "Выбери доступное задание.")
        if type(revision) is not int or not 0 <= revision < 2**63 - 1:
            raise SaveError("invalid_revision", "Некорректная версия сохранения.")
        xp, coins, item = REWARDS[action]
        with self.transaction(write=True) as db:
            player = self.player(db, token)
            player_id = player["id"]
            if player["revision"] != revision:
                raise SaveError("version_conflict", "Сохранение изменилось. Загрузи актуальную версию.")
            db.execute(
                "UPDATE players SET xp = xp + ?, coins = coins + ?, revision = revision + 1 WHERE id = ?",
                (xp, coins, player_id),
            )
            db.execute(
                """INSERT INTO inventory (owner, item, quantity) VALUES (?, ?, 1)
                   ON CONFLICT(owner, item) DO UPDATE SET quantity = quantity + 1""",
                (player_id, item),
            )
            return self.snapshot(db, player_id)
