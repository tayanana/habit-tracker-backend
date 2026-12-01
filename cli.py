#!/usr/bin/env python3
"""Command-line habit tracker.

The menu only reads and prints. HabitController is the one place that
is allowed to build a Habit, talk to the database, and call analytics.
"""

from __future__ import annotations

import sqlite3
import sys
from datetime import datetime
from typing import Callable, TextIO

from analytics import all_habits, current_streak, habits_with_period, longest_overall, longest_streak
from database import DatabaseManager
from fixtures import setup_fixtures
from habit import Habit

InputFn = Callable[[str], str]
OutputFn = Callable[[str], None]

MAIN_MENU = """\
1  Show habits
2  Add a habit
3  Check a habit off
4  Delete a habit
5  Analyse
6  Quit"""

ANALYSE_MENU = """\
1  All habits
2  Daily habits
3  Weekly habits
4  Longest streak overall
5  Streaks for one habit
6  Back"""


class HabitController:
    """Carry a menu choice through to the database and the streak functions."""

    def __init__(self, database: DatabaseManager) -> None:
        self.database = database

    def habits(self) -> list[Habit]:
        return all_habits(self.database.list_habits())

    def habits_of(self, periodicity: str) -> list[Habit]:
        return habits_with_period(self.database.list_habits(), periodicity)

    def add_habit(self, name: str, periodicity: str, description: str = "", created_at: datetime | None = None) -> Habit:
        created = created_at or datetime.now().replace(microsecond=0)
        habit = Habit(None, name, description, periodicity, created, [])
        return self.database.save_habit(habit)

    def check_off(self, habit_id: int, when: datetime | None = None) -> Habit:
        habit = self._require(habit_id)
        moment = habit.normalized_check_off_time(when or datetime.now())
        if habit.id is None:
            raise ValueError(f"No habit with id {habit_id}.")
        self.database.add_completion(habit.id, moment)
        stored = self.database.get_habit(habit.id)
        if stored is None:
            raise sqlite3.DatabaseError("The check-off was saved but the habit could not be reloaded.")
        return stored

    def get_habit(self, habit_id: int) -> Habit:
        return self._require(habit_id)

    def delete_habit(self, habit_id: int) -> None:
        self._require(habit_id)
        if not self.database.delete_habit(habit_id):
            raise ValueError(f"No habit with id {habit_id}.")

    def streaks_for(self, habit_id: int, now: datetime | None = None) -> tuple[int, int]:
        habit = self._require(habit_id)
        moment = now or datetime.now()
        return current_streak(habit, moment), longest_streak(habit)

    def longest_of_all(self) -> tuple[str, int]:
        return longest_overall(self.habits())

    def _require(self, habit_id: int) -> Habit:
        habit = self.database.get_habit(habit_id)
        if habit is None:
            raise ValueError(f"No habit with id {habit_id}.")
        return habit


def run_menu(
    controller: HabitController,
    input_fn: InputFn = input,
    output_fn: OutputFn = print,
) -> None:
    """Loop until the user quits or the input stream ends."""
    output_fn("Habit tracker. Pick a number.")
    while True:
        output_fn("")
        output_fn(MAIN_MENU)
        try:
            choice = input_fn("> ").strip()
        except EOFError:
            output_fn("Goodbye.")
            return
        try:
            if choice == "1":
                _show(controller, output_fn)
            elif choice == "2":
                _add(controller, input_fn, output_fn)
            elif choice == "3":
                _check_off(controller, input_fn, output_fn)
            elif choice == "4":
                _delete(controller, input_fn, output_fn)
            elif choice == "5":
                if not _analyse(controller, input_fn, output_fn):
                    output_fn("Goodbye.")
                    return
            elif choice == "6":
                output_fn("Goodbye.")
                return
            else:
                output_fn("Choose a number from 1 to 6.")
        except EOFError:
            output_fn("Goodbye.")
            return
        except (ValueError, sqlite3.Error) as exc:
            output_fn(str(exc))


def main(argv: list[str] | None = None, output: TextIO | None = None) -> None:
    """Open the database, load the examples once, and start the menu."""
    args = list(sys.argv[1:] if argv is None else argv)
    if len(args) > 1:
        print("Usage: python cli.py [database-file]", file=sys.stderr)
        raise SystemExit(2)
    path = args[0] if args else "habits.db"

    def sink(message: str) -> None:
        print(message, file=output)

    database = DatabaseManager(path)
    try:
        database.setup()
        setup_fixtures(database)
        try:
            run_menu(HabitController(database), output_fn=sink)
        except KeyboardInterrupt:
            sink("")
            sink("Goodbye.")
    except sqlite3.Error as exc:
        print(f"Database error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc
    finally:
        database.close()


def _show(controller: HabitController, output_fn: OutputFn) -> list[Habit]:
    habits = controller.habits()
    if not habits:
        output_fn("No habits yet.")
        return habits
    for habit in habits:
        output_fn(_habit_line(habit))
    return habits


def _add(controller: HabitController, input_fn: InputFn, output_fn: OutputFn) -> None:
    while True:
        name = input_fn("Task name: ").strip()
        if name:
            break
        output_fn("The name cannot be blank.")
    while True:
        periodicity = input_fn("Periodicity (daily or weekly): ").strip().lower()
        if periodicity in ("daily", "weekly"):
            break
        output_fn("Periodicity must be daily or weekly.")
    description = input_fn("Description (optional): ").strip()
    habit = controller.add_habit(name, periodicity, description)
    output_fn(f"Saved habit {habit.id}: {habit.name} ({habit.periodicity}).")


def _check_off(controller: HabitController, input_fn: InputFn, output_fn: OutputFn) -> None:
    if not _show(controller, output_fn):
        return
    habit_id = _ask_id(input_fn)
    moment = datetime.now()
    habit = controller.check_off(habit_id, moment)
    current, longest = controller.streaks_for(habit_id, moment)
    output_fn(
        f"Checked off {habit.name}. "
        f"Current streak: {_spell(current, habit.periodicity)}. "
        f"Longest streak: {_spell(longest, habit.periodicity)}."
    )


def _delete(controller: HabitController, input_fn: InputFn, output_fn: OutputFn) -> None:
    if not _show(controller, output_fn):
        return
    habit_id = _ask_id(input_fn)
    habit = controller.get_habit(habit_id)
    confirm = input_fn(f"Delete {habit.name} and its check-offs? Type yes: ").strip().lower()
    if confirm != "yes":
        output_fn("Cancelled.")
        return
    controller.delete_habit(habit_id)
    output_fn(f"Deleted {habit.name}.")


def _analyse(controller: HabitController, input_fn: InputFn, output_fn: OutputFn) -> bool:
    """Return False when the input stream ends, so the main loop can quit."""
    while True:
        output_fn("")
        output_fn(ANALYSE_MENU)
        try:
            choice = input_fn("> ").strip()
        except EOFError:
            return False
        try:
            if choice == "1":
                _show(controller, output_fn)
            elif choice == "2":
                _show_some(controller.habits_of("daily"), output_fn, "No daily habits.")
            elif choice == "3":
                _show_some(controller.habits_of("weekly"), output_fn, "No weekly habits.")
            elif choice == "4":
                _show_longest(controller, output_fn)
            elif choice == "5":
                if not _show(controller, output_fn):
                    continue
                habit_id = _ask_id(input_fn)
                _show_one_streak(controller, habit_id, output_fn)
            elif choice == "6":
                return True
            else:
                output_fn("Choose a number from 1 to 6.")
        except (ValueError, sqlite3.Error) as exc:
            output_fn(str(exc))


def _show_some(habits: list[Habit], output_fn: OutputFn, empty: str) -> None:
    if not habits:
        output_fn(empty)
        return
    for habit in habits:
        output_fn(_habit_line(habit))


def _show_longest(controller: HabitController, output_fn: OutputFn) -> None:
    habits = controller.habits()
    if not habits:
        output_fn("No habits yet.")
        return
    name, length = controller.longest_of_all()
    winner = next(habit for habit in habits if habit.name == name)
    output_fn(f"Longest streak overall: {name}, {_spell(length, winner.periodicity)}.")


def _show_one_streak(controller: HabitController, habit_id: int, output_fn: OutputFn) -> None:
    habit = controller.get_habit(habit_id)
    current, longest = controller.streaks_for(habit_id)
    output_fn(f"{habit.name} ({habit.periodicity})")
    if habit.description:
        output_fn(habit.description)
    output_fn(f"Current streak: {_spell(current, habit.periodicity)}.")
    output_fn(f"Longest streak: {_spell(longest, habit.periodicity)}.")


def _ask_id(input_fn: InputFn) -> int:
    raw = input_fn("Habit id: ").strip()
    if not raw.isdigit():
        raise ValueError("Enter the habit id as a whole number.")
    return int(raw)


def _habit_line(habit: Habit) -> str:
    started = habit.created_at.date().isoformat()
    check_offs = len(habit.completions)
    noun = "check-off" if check_offs == 1 else "check-offs"
    return f"[{habit.id}] {habit.name} ({habit.periodicity}), {check_offs} {noun}, started {started}"


def _spell(count: int, periodicity: str) -> str:
    word = "day" if periodicity == "daily" else "week"
    if count == 1:
        return f"1 {word}"
    return f"{count} {word}s"


if __name__ == "__main__":
    main()
