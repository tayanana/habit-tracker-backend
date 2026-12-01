"""Streak questions, as pure functions.

Nothing in this module opens a database or imports the Habit class.
Pass in objects that have ``name``, ``periodicity``, ``created_at`` and
``completions``. The same arguments always give the same result.

A week is an ISO week, Monday to Sunday, not a rolling seven days.
Monday of one week and Sunday of the next are consecutive periods even
though thirteen days passed. Sunday and the next Monday are consecutive
too, even though only one day passed. Week 53 and week 1 of the next
year are consecutive because the second Monday is seven days later.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta
from functools import reduce
from typing import Any, Iterable

PeriodKey = tuple[Any, ...]


def all_habits(habits: Iterable[Any]) -> list[Any]:
    """Return the habits sorted by name. Does not read the database."""
    return sorted(habits, key=lambda habit: habit.name.casefold())


def habits_with_period(habits: Iterable[Any], period: str) -> list[Any]:
    """Keep habits of one periodicity, using ``filter``."""
    if period not in ("daily", "weekly"):
        raise ValueError("Periodicity must be 'daily' or 'weekly'.")
    selected = filter(lambda habit: habit.periodicity == period, habits)
    return sorted(selected, key=lambda habit: habit.name.casefold())


def longest_streak(habit: Any) -> int:
    """Longest run of consecutive periods. No completions means 0.

    The open period is not special here. Two check-offs in one period
    count once. Completions from before the habit existed are ignored.
    """
    keys = _period_keys(habit)
    if not keys:
        return 0

    def step(state: tuple[int, int, PeriodKey], nxt: PeriodKey) -> tuple[int, int, PeriodKey]:
        run, best, previous = state
        if _is_next(habit.periodicity, previous, nxt):
            run += 1
        else:
            run = 1
        return run, max(best, run), nxt

    _run, best, _previous = reduce(step, keys[1:], (1, 1, keys[0]))
    return best


def current_streak(habit: Any, current_time: datetime) -> int:
    """Streak still going at ``current_time``.

    If the habit was done in the previous period and not yet in this
    one, the streak stays alive, because this day or ISO week has not
    ended. If the last completion is older than that, the streak is 0.
    ``current_time`` is an argument so the result does not depend on
    the clock inside this function.
    """
    open_key = _period_key(habit.periodicity, current_time)
    keys = [key for key in _period_keys(habit) if key <= open_key]
    if not keys:
        return 0
    previous = _shift(habit.periodicity, open_key, -1)
    if keys[-1] != open_key and keys[-1] != previous:
        return 0
    return _run_from_end(habit.periodicity, keys)


def longest_overall(habits: Iterable[Any]) -> tuple[str, int]:
    """Map ``longest_streak`` over the habits and keep the maximum.

    The name is returned with the length, because a bare number is a
    poor line to print. Ties keep the earlier habit.
    """
    habit_list = list(habits)
    if not habit_list:
        return ("", 0)

    def better(best: tuple[str, int], item: tuple[str, int]) -> tuple[str, int]:
        return item if item[1] > best[1] else best

    scored = map(lambda habit: (habit.name, longest_streak(habit)), habit_list)
    return reduce(better, scored)


def _period_keys(habit: Any) -> list[PeriodKey]:
    created = _as_local(habit.created_at)
    keys = {
        _period_key(habit.periodicity, moment)
        for moment in habit.completions
        if _as_local(moment) >= created
    }
    return sorted(keys)


def _period_key(periodicity: str, moment: datetime) -> PeriodKey:
    local = _as_local(moment)
    if periodicity == "daily":
        return (local.date(),)
    if periodicity == "weekly":
        iso = local.date().isocalendar()
        return (iso[0], iso[1])
    raise ValueError("Periodicity must be 'daily' or 'weekly'.")


def _shift(periodicity: str, key: PeriodKey, steps: int) -> PeriodKey:
    if periodicity == "daily":
        return (key[0] + timedelta(days=steps),)
    monday = date.fromisocalendar(key[0], key[1], 1) + timedelta(days=7 * steps)
    iso = monday.isocalendar()
    return (iso[0], iso[1])


def _is_next(periodicity: str, earlier: PeriodKey, later: PeriodKey) -> bool:
    return later == _shift(periodicity, earlier, 1)


def _run_from_end(periodicity: str, keys: list[PeriodKey]) -> int:
    run = 1
    index = len(keys) - 1
    while index > 0 and _is_next(periodicity, keys[index - 1], keys[index]):
        run += 1
        index -= 1
    return run


def _as_local(moment: datetime) -> datetime:
    if not isinstance(moment, datetime):
        raise TypeError("Expected a datetime.")
    if moment.tzinfo is not None:
        raise ValueError("Use local times without a timezone.")
    return moment.replace(microsecond=0)
