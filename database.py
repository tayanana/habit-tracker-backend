"""SQLite storage for habits and their check-offs.

One connection stays open for the whole run. SQLite does not enforce
foreign keys unless this connection asks for them, so that pragma is
the first thing we send.
"""

from __future__ import annotations

import sqlite3
from datetime import datetime
from pathlib import Path

from habit import Habit, normalize_timestamp

SCHEMA = """
CREATE TABLE IF NOT EXISTS habits (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    description TEXT NOT NULL DEFAULT '',
    periodicity TEXT NOT NULL CHECK (periodicity IN ('daily', 'weekly')),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS completions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    habit_id INTEGER NOT NULL,
    completed_at TEXT NOT NULL,
    FOREIGN KEY (habit_id) REFERENCES habits (id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS meta (
    key TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_completions_habit
    ON completions (habit_id, completed_at);
"""

DROP_SCHEMA = """
DROP TABLE IF EXISTS completions;
DROP TABLE IF EXISTS habits;
DROP TABLE IF EXISTS meta;
"""


def format_timestamp(moment: datetime) -> str:
    """Store a naive local time as ISO-8601 text, to the second."""
    return normalize_timestamp(moment).isoformat(timespec="seconds")


def parse_timestamp(value: str) -> datetime:
    """Read a timestamp written by :func:`format_timestamp`."""
    return normalize_timestamp(datetime.fromisoformat(value))


class DatabaseManager:
    """Own the connection to one SQLite file, including ``:memory:``."""

    def __init__(self, db_path: str | Path = "habits.db") -> None:
        self.db_path = str(db_path)
        self._connection: sqlite3.Connection | None = None

    def connect(self) -> sqlite3.Connection:
        """Open the file if needed and turn foreign keys on."""
        if self._connection is None:
            connection = sqlite3.connect(self.db_path)
            connection.row_factory = sqlite3.Row
            connection.execute("PRAGMA foreign_keys = ON")
            self._connection = connection
        return self._connection

    def commit(self) -> None:
        self.connect().commit()

    def rollback(self) -> None:
        if self._connection is not None:
            self._connection.rollback()

    def close(self) -> None:
        """Commit, then close.

        ``close()`` on its own would throw away an open transaction, so
        the commit happens first.
        """
        connection = self._connection
        if connection is None:
            return
        try:
            connection.commit()
        finally:
            connection.close()
            self._connection = None

    def setup(self) -> None:
        """Create the tables if they are not there yet."""
        connection = self.connect()
        connection.executescript(SCHEMA)
        connection.commit()

    def teardown(self) -> None:
        """Drop the tables. The connection stays open so setup can run again."""
        connection = self.connect()
        connection.executescript(DROP_SCHEMA)
        connection.commit()

    def __enter__(self) -> DatabaseManager:
        self.setup()
        return self

    def __exit__(self, exc_type: type[BaseException] | None, exc: BaseException | None, tb: object) -> None:
        if exc_type is not None:
            self.rollback()
        self.close()

    def get_meta(self, key: str) -> str | None:
        row = self.connect().execute("SELECT value FROM meta WHERE key = ?", (key,)).fetchone()
        if row is None:
            return None
        return str(row["value"])

    def set_meta(self, key: str, value: str, *, commit: bool = True) -> None:
        self.connect().execute(
            "INSERT INTO meta (key, value) VALUES (?, ?) "
            "ON CONFLICT(key) DO UPDATE SET value = excluded.value",
            (key, value),
        )
        if commit:
            self.commit()

    def save_habit(self, habit: Habit, *, commit: bool = True) -> Habit:
        """Insert a new habit and any completions it already carries."""
        if habit.id is not None:
            raise ValueError("This habit is already saved.")
        connection = self.connect()
        try:
            cursor = connection.execute(
                "INSERT INTO habits (name, description, periodicity, created_at) "
                "VALUES (?, ?, ?, ?)",
                (habit.name, habit.description, habit.periodicity, format_timestamp(habit.created_at)),
            )
            new_id = cursor.lastrowid
            if new_id is None:
                raise sqlite3.DatabaseError("SQLite did not return a habit id.")
            connection.executemany(
                "INSERT INTO completions (habit_id, completed_at) VALUES (?, ?)",
                [(new_id, format_timestamp(moment)) for moment in habit.completions],
            )
            if commit:
                connection.commit()
        except sqlite3.Error:
            connection.rollback()
            raise
        habit.id = int(new_id)
        stored = self.get_habit(int(new_id))
        if stored is None:
            raise sqlite3.DatabaseError("Saved a habit and could not read it back.")
        return stored

    def add_completion(self, habit_id: int, when: datetime, *, commit: bool = True) -> None:
        """Insert one check-off. The habit must already exist."""
        if self.get_habit(habit_id) is None:
            raise ValueError(f"No habit with id {habit_id}.")
        connection = self.connect()
        try:
            connection.execute(
                "INSERT INTO completions (habit_id, completed_at) VALUES (?, ?)",
                (habit_id, format_timestamp(when)),
            )
            if commit:
                connection.commit()
        except sqlite3.Error:
            connection.rollback()
            raise

    def delete_habit(self, habit_id: int) -> bool:
        """Delete a habit. Completions go with it because of the foreign key."""
        cursor = self.connect().execute("DELETE FROM habits WHERE id = ?", (habit_id,))
        self.commit()
        return cursor.rowcount > 0

    def get_habit(self, habit_id: int) -> Habit | None:
        row = self.connect().execute("SELECT * FROM habits WHERE id = ?", (habit_id,)).fetchone()
        if row is None:
            return None
        return self._habit_from_row(row, self._completions_for([habit_id]).get(habit_id, []))

    def list_habits(self) -> list[Habit]:
        rows = self.connect().execute("SELECT * FROM habits ORDER BY id").fetchall()
        grouped = self._completions_for([int(row["id"]) for row in rows])
        return [self._habit_from_row(row, grouped.get(int(row["id"]), [])) for row in rows]

    def _completions_for(self, habit_ids: list[int]) -> dict[int, list[datetime]]:
        grouped: dict[int, list[datetime]] = {habit_id: [] for habit_id in habit_ids}
        if not habit_ids:
            return grouped
        placeholders = ", ".join("?" for _ in habit_ids)
        rows = self.connect().execute(
            f"SELECT habit_id, completed_at FROM completions "
            f"WHERE habit_id IN ({placeholders}) ORDER BY completed_at",
            habit_ids,
        ).fetchall()
        for row in rows:
            grouped.setdefault(int(row["habit_id"]), []).append(parse_timestamp(row["completed_at"]))
        return grouped

    @staticmethod
    def _habit_from_row(row: sqlite3.Row, completions: list[datetime]) -> Habit:
        return Habit(
            int(row["id"]),
            str(row["name"]),
            str(row["description"]),
            str(row["periodicity"]),
            parse_timestamp(str(row["created_at"])),
            completions,
        )
