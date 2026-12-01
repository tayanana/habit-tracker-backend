"""Five example habits and four weeks of check-offs.

The window is the 28 days ending yesterday, so today stays an open
period and a current streak can still be alive. The examples are
inserted once. A row in ``meta`` records that, which means deleting
every habit does not bring the sample data back.

For an ``as_of`` that falls on a Monday the 28 days are exactly four
ISO weeks:

* Drink water misses two separate days, so its longest run is the
  longest in the set and its current run is only the tail after the
  second miss.
* Read 20 pages misses three days in the second week, then is done
  every day after that.
* Code for 30 minutes misses about every third day.
* Review finances skips the third week.
* Maintain exercise equipment is checked once in every week.
"""

from __future__ import annotations

import sqlite3
from datetime import date, datetime, timedelta

from database import DatabaseManager
from habit import Habit

FIXTURES_LOADED = "fixtures_loaded"
WINDOW_DAYS = 28

DRINK_WATER = "Drink water"
READ_PAGES = "Read 20 pages"
CODE_DAILY = "Code for 30 minutes"
REVIEW_FINANCES = "Review finances"
MAINTAIN_EQUIPMENT = "Maintain exercise equipment"

# Positions inside the 28-day window, counting from 0.
WATER_MISSES = frozenset({2, 25})
READING_MISSES = frozenset({8, 9, 10})


def window_bounds(as_of: datetime) -> tuple[date, date]:
    """Return the first and last day of the sample, ending yesterday."""
    if as_of.tzinfo is not None:
        raise ValueError("Use local times without a timezone.")
    end = as_of.date() - timedelta(days=1)
    start = end - timedelta(days=WINDOW_DAYS - 1)
    return start, end


def build_fixture_habits(as_of: datetime) -> list[Habit]:
    """Build the five habits in memory. Nothing is written yet."""
    start, end = window_bounds(as_of)
    created = datetime(start.year, start.month, start.day, 7, 0)
    days = [start + timedelta(days=offset) for offset in range(WINDOW_DAYS)]
    if days[0] != start or days[-1] != end:
        raise RuntimeError("The sample window was not 28 days.")

    def stamp(day: date, hour: int) -> datetime:
        return datetime(day.year, day.month, day.day, hour, 0)

    def daily(misses: set[int], hour: int) -> list[datetime]:
        return [stamp(day, hour) for index, day in enumerate(days) if index not in misses]

    code_misses = {index for index in range(WINDOW_DAYS) if index % 3 == 2}
    weeks = _iso_weeks(days)

    def weekly(skip: set[int], hour: int) -> list[datetime]:
        chosen: list[datetime] = []
        for index, (_key, monday) in enumerate(weeks):
            if index in skip:
                continue
            day = monday if monday >= start else start
            if day > end:
                continue
            chosen.append(stamp(day, hour))
        return chosen

    return [
        Habit(None, DRINK_WATER, "Have a glass of water.", "daily", created, daily(set(WATER_MISSES), 8)),
        Habit(None, READ_PAGES, "Read at least 20 pages.", "daily", created, daily(set(READING_MISSES), 20)),
        Habit(None, CODE_DAILY, "Spend 30 minutes coding.", "daily", created, daily(code_misses, 18)),
        Habit(
            None,
            REVIEW_FINANCES,
            "Look over the week's spending.",
            "weekly",
            created,
            weekly({2}, 10),
        ),
        Habit(
            None,
            MAINTAIN_EQUIPMENT,
            "Check the exercise equipment.",
            "weekly",
            created,
            weekly(set(), 11),
        ),
    ]


def setup_fixtures(db: DatabaseManager, as_of: datetime | None = None) -> list[Habit]:
    """Insert the examples the first time this database is used.

    ``setup()`` has to have been called already. Later calls return the
    habits that are already stored and do not insert another copy.
    """
    if db.get_meta(FIXTURES_LOADED) == "1":
        return db.list_habits()
    habits = build_fixture_habits(as_of or datetime.now())
    try:
        saved = [db.save_habit(habit, commit=False) for habit in habits]
        db.set_meta(FIXTURES_LOADED, "1", commit=False)
        db.commit()
    except sqlite3.Error:
        db.rollback()
        raise
    return saved


def _iso_weeks(days: list[date]) -> list[tuple[tuple[int, int], date]]:
    found: list[tuple[tuple[int, int], date]] = []
    for day in days:
        iso = day.isocalendar()
        key = (iso[0], iso[1])
        if found and found[-1][0] == key:
            continue
        monday = date.fromisocalendar(iso[0], iso[1], 1)
        found.append((key, monday))
    return found
