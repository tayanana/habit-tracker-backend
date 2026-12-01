"""A habit is one task with a daily or weekly period.

There is one class on purpose. Daily and weekly habits store the same
things; only the length of a period changes, and that calculation lives
with the analytics functions.
"""

from __future__ import annotations

from datetime import datetime

DAILY = "daily"
WEEKLY = "weekly"
VALID_PERIODS = frozenset({DAILY, WEEKLY})


def normalize_timestamp(moment: datetime) -> datetime:
    """Return a naive local time with the microseconds cleared.

    Streaks compare calendar days and ISO weeks, so sub-second noise
    would only make two equal check-offs look different after a reload.
    """
    if not isinstance(moment, datetime):
        raise TypeError("Expected a datetime.")
    if moment.tzinfo is not None:
        raise ValueError("Use local times without a timezone.")
    return moment.replace(microsecond=0)


class Habit:
    """One trackable task.

    ``id`` is None until the database assigns it. ``completions`` are the
    times the task was checked off. A streak is not stored here.
    """

    def __init__(
        self,
        habit_id: int | None,
        name: str,
        description: str,
        periodicity: str,
        created_at: datetime,
        completions: list[datetime] | None = None,
    ) -> None:
        if habit_id is not None and type(habit_id) is not int:
            raise TypeError("Habit id must be an integer.")
        if habit_id is not None and habit_id < 1:
            raise ValueError("Habit id must be a positive integer.")
        if not isinstance(name, str):
            raise TypeError("Habit name must be text.")
        cleaned_name = name.strip()
        if not cleaned_name:
            raise ValueError("Habit name cannot be blank.")
        if description is None:
            description = ""
        if not isinstance(description, str):
            raise TypeError("Description must be text.")
        if not isinstance(periodicity, str) or periodicity not in VALID_PERIODS:
            raise ValueError("Periodicity must be 'daily' or 'weekly'.")

        self.id = habit_id
        self.name = cleaned_name
        self.description = description.strip()
        self.periodicity = periodicity
        self.created_at = normalize_timestamp(created_at)
        self.completions: list[datetime] = []
        for moment in completions or []:
            self.completions.append(self.normalized_check_off_time(moment))
        self.completions.sort()

    def normalized_check_off_time(self, timestamp: datetime) -> datetime:
        """Return a valid check-off time, or raise if it is not allowed.

        This does not change the habit. Callers that also write to the
        database can validate first and save second.
        """
        moment = normalize_timestamp(timestamp)
        if moment < self.created_at:
            raise ValueError("Cannot record a completion before the habit was created.")
        return moment

    def check_off(self, timestamp: datetime) -> datetime:
        """Record one completion on this object.

        Two check-offs on the same day are both kept. Counting them as a
        single period is the analytics module's job.
        """
        moment = self.normalized_check_off_time(timestamp)
        self.completions.append(moment)
        self.completions.sort()
        return moment

    def __repr__(self) -> str:
        return (
            f"Habit(id={self.id!r}, name={self.name!r}, "
            f"periodicity={self.periodicity!r}, completions={len(self.completions)})"
        )
