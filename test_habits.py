"""Tests for habit rules, SQLite constraints, and the streak functions."""

from __future__ import annotations

import ast
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path

import pytest

import analytics
from analytics import current_streak, habits_with_period, longest_overall, longest_streak
from cli import HabitController, run_menu
from database import DatabaseManager
from fixtures import (
    DRINK_WATER,
    MAINTAIN_EQUIPMENT,
    READ_PAGES,
    REVIEW_FINANCES,
    build_fixture_habits,
    setup_fixtures,
    window_bounds,
)
from habit import Habit

AS_OF = datetime(2026, 11, 2, 9, 0)
CREATED = datetime(2026, 10, 1, 7, 0)


@pytest.fixture
def db():
    manager = DatabaseManager(":memory:")
    manager.setup()
    try:
        yield manager
    finally:
        manager.close()


def scripted(answers: list[str]):
    pending = iter(answers)

    def _input(prompt: str = "") -> str:
        try:
            return next(pending)
        except StopIteration as exc:
            raise EOFError from exc

    return _input


def test_blank_name_is_rejected() -> None:
    with pytest.raises(ValueError, match="blank"):
        Habit(None, "   ", "", "daily", CREATED, [])


def test_bad_periodicity_is_rejected() -> None:
    with pytest.raises(ValueError, match="daily"):
        Habit(None, "Stretch", "", "Daily", CREATED, [])
    with pytest.raises(ValueError, match="daily"):
        Habit(None, "Stretch", "", "yearly", CREATED, [])


def test_completion_before_creation_is_rejected() -> None:
    habit = Habit(None, "Stretch", "", "daily", CREATED, [])
    with pytest.raises(ValueError, match="before the habit was created"):
        habit.check_off(datetime(2026, 9, 30, 9, 0))
    with pytest.raises(ValueError, match="before the habit was created"):
        Habit(None, "Stretch", "", "daily", CREATED, [datetime(2026, 9, 30, 9, 0)])


def test_timezone_is_rejected() -> None:
    aware = datetime(2026, 10, 5, 9, 0, tzinfo=datetime.now().astimezone().tzinfo)
    with pytest.raises(ValueError, match="timezone"):
        Habit(None, "Stretch", "", "daily", aware, [])


def test_same_day_duplicates_count_once() -> None:
    habit = Habit(
        1,
        "Stretch",
        "",
        "daily",
        CREATED,
        [datetime(2026, 10, 5, 8, 0), datetime(2026, 10, 5, 21, 30)],
    )
    assert longest_streak(habit) == 1
    assert current_streak(habit, datetime(2026, 10, 5, 22, 0)) == 1


def test_missed_day_resets_a_daily_streak() -> None:
    habit = Habit(
        1,
        "Stretch",
        "",
        "daily",
        CREATED,
        [
            datetime(2026, 10, 5, 8, 0),
            datetime(2026, 10, 6, 8, 0),
            datetime(2026, 10, 8, 8, 0),
        ],
    )
    assert longest_streak(habit) == 2


def test_three_consecutive_days_are_a_streak_of_three() -> None:
    habit = Habit(
        1,
        "Stretch",
        "",
        "daily",
        CREATED,
        [
            datetime(2026, 10, 5, 8, 0),
            datetime(2026, 10, 6, 8, 0),
            datetime(2026, 10, 7, 8, 0),
        ],
    )
    assert longest_streak(habit) == 3


def test_missed_week_resets_a_weekly_streak() -> None:
    habit = Habit(
        1,
        "Gym",
        "",
        "weekly",
        CREATED,
        [datetime(2026, 10, 5, 9, 0), datetime(2026, 10, 19, 9, 0)],
    )
    assert longest_streak(habit) == 1


def test_monday_and_the_sunday_thirteen_days_later_are_one_streak() -> None:
    """Consecutive ISO weeks, not a rolling seven-day gap."""
    habit = Habit(
        1,
        "Gym",
        "",
        "weekly",
        CREATED,
        [datetime(2026, 10, 5, 9, 0), datetime(2026, 10, 18, 9, 0)],
    )
    assert longest_streak(habit) == 2


def test_sunday_and_the_next_monday_continue_the_streak() -> None:
    habit = Habit(
        1,
        "Gym",
        "",
        "weekly",
        CREATED,
        [datetime(2026, 11, 1, 9, 0), datetime(2026, 11, 2, 9, 0)],
    )
    assert longest_streak(habit) == 2


def test_streak_crosses_from_december_into_january() -> None:
    habit = Habit(
        1,
        "Plan",
        "",
        "weekly",
        datetime(2026, 12, 1, 7, 0),
        [datetime(2026, 12, 28, 9, 0), datetime(2027, 1, 4, 9, 0)],
    )
    assert longest_streak(habit) == 2


def test_empty_history_has_a_zero_streak() -> None:
    habit = Habit(1, "Stretch", "", "daily", CREATED, [])
    assert longest_streak(habit) == 0
    assert current_streak(habit, datetime(2026, 10, 5, 9, 0)) == 0


def test_open_period_keeps_the_current_streak_alive() -> None:
    habit = Habit(
        1,
        "Water",
        "",
        "daily",
        CREATED,
        [datetime(2026, 10, 5, 8, 0), datetime(2026, 10, 6, 8, 0)],
    )
    assert current_streak(habit, datetime(2026, 10, 7, 8, 0)) == 2
    assert current_streak(habit, datetime(2026, 10, 6, 18, 0)) == 2


def test_a_gap_before_yesterday_breaks_the_current_streak() -> None:
    habit = Habit(
        1,
        "Water",
        "",
        "daily",
        CREATED,
        [datetime(2026, 10, 5, 8, 0), datetime(2026, 10, 6, 8, 0)],
    )
    assert current_streak(habit, datetime(2026, 10, 8, 8, 0)) == 0


def test_weekly_open_week_keeps_the_streak() -> None:
    habit = Habit(
        1,
        "Gym",
        "",
        "weekly",
        CREATED,
        [datetime(2026, 10, 5, 9, 0), datetime(2026, 10, 12, 9, 0)],
    )
    assert current_streak(habit, datetime(2026, 10, 19, 8, 0)) == 2
    assert current_streak(habit, datetime(2026, 10, 26, 8, 0)) == 0


def test_completions_before_creation_are_ignored_by_streaks() -> None:
    habit = Habit(1, "Stretch", "", "daily", datetime(2026, 10, 6, 7, 0), [])
    habit.completions.append(datetime(2026, 10, 5, 9, 0))
    habit.completions.append(datetime(2026, 10, 6, 9, 0))
    habit.completions.append(datetime(2026, 10, 7, 9, 0))
    assert longest_streak(habit) == 2


def test_fixtures_match_the_four_week_story(db: DatabaseManager) -> None:
    setup_fixtures(db, AS_OF)
    setup_fixtures(db, AS_OF)
    habits = db.list_habits()
    assert len(habits) == 5
    by_name = {habit.name: habit for habit in habits}

    start, end = window_bounds(AS_OF)
    assert start == date(2026, 10, 5)
    assert end == date(2026, 11, 1)
    window = {start + timedelta(days=offset) for offset in range(28)}

    water = by_name[DRINK_WATER]
    reading = by_name[READ_PAGES]
    assert window - {moment.date() for moment in water.completions} == {
        date(2026, 10, 7),
        date(2026, 10, 30),
    }
    assert window - {moment.date() for moment in reading.completions} == {
        date(2026, 10, 13),
        date(2026, 10, 14),
        date(2026, 10, 15),
    }
    assert all(moment.date() != AS_OF.date() for habit in habits for moment in habit.completions)
    assert len(habits_with_period(habits, "daily")) == 3
    assert len(habits_with_period(habits, "weekly")) == 2

    assert longest_streak(water) == 22
    assert current_streak(water, AS_OF) == 2
    assert longest_streak(reading) == 17
    assert current_streak(reading, AS_OF) == 17
    assert longest_streak(by_name["Code for 30 minutes"]) == 2
    assert longest_streak(by_name[REVIEW_FINANCES]) == 2
    assert current_streak(by_name[REVIEW_FINANCES], AS_OF) == 1
    assert longest_streak(by_name[MAINTAIN_EQUIPMENT]) == 4
    assert current_streak(by_name[MAINTAIN_EQUIPMENT], AS_OF) == 4
    assert longest_overall(habits) == (DRINK_WATER, 22)


def test_fixtures_do_not_return_after_everything_is_deleted(db: DatabaseManager) -> None:
    setup_fixtures(db, AS_OF)
    for habit in db.list_habits():
        assert habit.id is not None
        db.delete_habit(habit.id)
    setup_fixtures(db, AS_OF)
    assert db.list_habits() == []


def test_delete_removes_completions(db: DatabaseManager) -> None:
    stored = db.save_habit(build_fixture_habits(AS_OF)[0])
    assert stored.id is not None
    assert stored.completions
    assert db.delete_habit(stored.id)
    assert db.get_habit(stored.id) is None
    remaining = db.connect().execute("SELECT COUNT(*) AS n FROM completions").fetchone()
    assert remaining is not None
    assert remaining["n"] == 0


def test_orphan_completion_is_rejected(db: DatabaseManager) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        db.connect().execute(
            "INSERT INTO completions (habit_id, completed_at) VALUES (?, ?)",
            (999, "2026-10-05T09:00:00"),
        )
    db.rollback()


def test_yearly_period_is_rejected_by_the_table(db: DatabaseManager) -> None:
    with pytest.raises(sqlite3.IntegrityError):
        db.connect().execute(
            "INSERT INTO habits (name, description, periodicity, created_at) VALUES (?, ?, ?, ?)",
            ("X", "", "yearly", "2026-10-05T07:00:00"),
        )
    db.rollback()


def test_foreign_keys_are_enabled(db: DatabaseManager) -> None:
    row = db.connect().execute("PRAGMA foreign_keys").fetchone()
    assert row is not None
    assert row[0] == 1


def test_teardown_clears_the_tables(db: DatabaseManager) -> None:
    db.save_habit(Habit(None, "Stretch", "", "daily", CREATED, []))
    db.teardown()
    db.setup()
    assert db.list_habits() == []


def test_rows_survive_closing_the_file(tmp_path: Path) -> None:
    path = tmp_path / "habits.db"
    with DatabaseManager(path) as manager:
        manager.save_habit(Habit(None, "Stretch", "legs", "weekly", CREATED, [datetime(2026, 10, 5, 9, 0)]))
    with DatabaseManager(path) as manager:
        habits = manager.list_habits()
        assert len(habits) == 1
        assert habits[0].name == "Stretch"
        assert habits[0].completions == [datetime(2026, 10, 5, 9, 0)]


def test_controller_check_off_stores_both_times_but_one_day(db: DatabaseManager) -> None:
    controller = HabitController(db)
    habit = controller.add_habit("Stretch", "daily", "", CREATED)
    assert habit.id is not None
    controller.check_off(habit.id, datetime(2026, 10, 5, 8, 15, 40))
    stored = controller.check_off(habit.id, datetime(2026, 10, 5, 21, 0))
    assert len(stored.completions) == 2
    assert longest_streak(stored) == 1
    with pytest.raises(ValueError, match="before the habit was created"):
        controller.check_off(habit.id, datetime(2026, 9, 1, 9, 0))
    reloaded = db.get_habit(habit.id)
    assert reloaded is not None
    assert len(reloaded.completions) == 2


def test_unknown_habit_is_a_clear_error(db: DatabaseManager) -> None:
    controller = HabitController(db)
    with pytest.raises(ValueError, match="No habit with id 4"):
        controller.check_off(4, datetime(2026, 10, 5, 9, 0))


def test_analytics_module_stays_free_of_the_database() -> None:
    source = Path(analytics.__file__).read_text(encoding="utf-8")
    tree = ast.parse(source)
    banned = {"sqlite3", "habit", "database", "pandas", "fixtures", "cli"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names = {alias.name.split(".")[0] for alias in node.names}
            assert names.isdisjoint(banned)
        if isinstance(node, ast.ImportFrom) and node.module is not None:
            assert node.module.split(".")[0] not in banned
    assert "map(" in source
    assert "filter(" in source
    assert "reduce(" in source


def test_bad_period_filter_is_rejected() -> None:
    with pytest.raises(ValueError, match="daily"):
        habits_with_period([], "yearly")


def test_menu_adds_a_habit_and_can_leave_it_in_place(db: DatabaseManager) -> None:
    controller = HabitController(db)
    lines: list[str] = []
    run_menu(
        controller,
        input_fn=scripted(["2", "Dust shelves", "Weekly", "", "9", "6"]),
        output_fn=lines.append,
    )
    habits = db.list_habits()
    assert len(habits) == 1
    assert habits[0].name == "Dust shelves"
    assert habits[0].periodicity == "weekly"
    assert habits[0].description == ""
    assert "Goodbye." in lines
    assert any("Choose a number from 1 to 6." in line for line in lines)


def test_menu_delete_asks_before_removing(db: DatabaseManager) -> None:
    controller = HabitController(db)
    habit = controller.add_habit("Temp", "daily", "", CREATED)
    assert habit.id is not None
    lines: list[str] = []
    run_menu(
        controller,
        input_fn=scripted(["4", str(habit.id), "no", "4", str(habit.id), "yes", "6"]),
        output_fn=lines.append,
    )
    assert "Cancelled." in lines
    assert db.list_habits() == []


def test_menu_check_off_and_longest_streak(db: DatabaseManager) -> None:
    setup_fixtures(db, AS_OF)
    controller = HabitController(db)
    stretch = controller.add_habit("Stretch", "daily", "", datetime(2026, 10, 1, 7, 0))
    assert stretch.id is not None
    # Check off through the controller so the menu test does not depend on today's date.
    controller.check_off(stretch.id, datetime(2026, 10, 5, 8, 0))
    lines: list[str] = []
    run_menu(
        controller,
        input_fn=scripted(["3", str(stretch.id), "5", "4", "6", "6"]),
        output_fn=lines.append,
    )
    assert any(line.startswith("Checked off Stretch.") for line in lines)
    assert any(line == "Longest streak overall: Drink water, 22 days." for line in lines)

def test_menu_filters_daily_and_weekly_habits(db: DatabaseManager) -> None:
    setup_fixtures(db, AS_OF)
    controller = HabitController(db)

    daily_lines: list[str] = []
    run_menu(
        controller,
        input_fn=scripted(["5", "2", "6", "6"]),
        output_fn=daily_lines.append,
    )
    assert any("Drink water (daily)" in line for line in daily_lines)
    assert not any("(weekly)" in line for line in daily_lines)

    weekly_lines: list[str] = []
    run_menu(
        controller,
        input_fn=scripted(["5", "3", "6", "6"]),
        output_fn=weekly_lines.append,
    )
    assert any("Review finances (weekly)" in line for line in weekly_lines)
    assert not any("(daily)" in line for line in weekly_lines)