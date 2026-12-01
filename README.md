# Habit tracking backend

A command-line habit tracker for the portfolio in Object-Oriented and Functional Programming with Python (`DLBDSOOFPP01`). Habits are objects. Streak questions are pure functions. Check-offs live in a SQLite file.

## Run it

Python 3.9 or newer. The program itself uses the standard library.

```bash
python cli.py
```

That creates `habits.db` in the current directory and, the first time only, loads five example habits with 28 days of check-offs ending yesterday:

| Habit | Period | What the sample is doing |
| --- | --- | --- |
| Drink water | daily | Misses two separate days |
| Read 20 pages | daily | Misses three days in the second week, then every day |
| Code for 30 minutes | daily | Misses about every third day |
| Review finances | weekly | Skips the third week |
| Maintain exercise equipment | weekly | Once in every week |

You can point it at another file:

```bash
python cli.py /tmp/my-habits.db
```

The menu is:

1. Show habits
2. Add a habit
3. Check a habit off
4. Delete a habit
5. Analyse
6. Quit

Analyse can list daily or weekly habits, the longest streak in the whole set, and the current and longest streak of one habit. A week is an ISO week, Monday to Sunday. Checking a habit off twice on the same day still counts as one day. If you did it yesterday and not yet today, the current streak is still alive.

Deleting a habit deletes its check-offs. Deleting all of them does not bring the examples back.

## Tests

```bash
python -m pip install -r requirements.txt
pytest
```

