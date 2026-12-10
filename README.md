# Habit Tracker (OOFPP portfolio project)

Author: Taha Izhar (matriculation no. 4250025)  
Course: Object Oriented and Functional Programming with Python (CSEBDSOOFPP01)

A command line habit tracking backend written in Python. Habits are modelled
with **object-oriented programming**, all analytics are written in the
**functional programming** style, and data is persisted in **SQLite**.
There are no third-party runtime dependencies: only the Python standard
library. `pytest` is needed to run the tests.

## Contents

- [Features](#features)
- [Installation](#installation)
- [Quick start](#quick-start)
- [Creating habits and completing tasks](#creating-habits-and-completing-tasks)
- [Analysing habits](#analysing-habits)
- [Interactive menu](#interactive-menu)
- [Predefined habits and example data](#predefined-habits-and-example-data)
- [Running the tests](#running-the-tests)
- [Project structure](#project-structure)
- [Design](#design)

## Features

Required by the brief:

- Daily and weekly habits (plus monthly), each with a task description.
- Every habit stores its creation time and the date and time of every check-off.
- Five predefined habits (three daily, two weekly) with four weeks of example data.
- Persistence between sessions in an SQLite database file.
- Functional analytics module: list all habits, list habits by periodicity,
  longest streak of all habits, longest streak of a given habit.
- CLI to create, delete, check off and analyse habits.
- A unit test suite (pytest) for the habit logic, analytics, persistence and CLI.

Extras that make this tracker different:

| Feature | Command | What it does |
|---|---|---|
| Streak-at-risk alerts | `today` | Shows what is done, what is left, and which running streaks break at the end of the current period, with the deadline. |
| Struggle report | `struggle --days 30` | Answers "which habits did I struggle with most last month?" by ranking habits by completion rate and missed periods. |
| Momentum score | `momentum` | A 0 to 100 score that weights recent periods more than old ones, so a comeback is rewarded quickly and a slump shows up early. |
| Calendar heatmap | `heatmap NAME` | A GitHub style text calendar of the last weeks, right in the terminal. |
| Best weekday | `weekdays NAME` | A bar chart of check-offs per weekday, to see when a habit actually happens. |
| Notes on check-offs | `check NAME -n "ran 5 km"` | Attach a short note to any completion. |
| Milestones | `check`, `show` | Badges at 3, 7, 14, 30, 50, 100 and 365 periods in a row. |
| Monthly habits | `-p monthly` | A third periodicity, for things like "pay rent". |
| Time travel | `--as-of DATE` | Run any command as if it were another date, e.g. to explore the fixture data. |
| Back-dating | `check NAME --at "2025-01-10 08:00"` | Log a completion you forgot to record. |
| Export | `export habits.json` / `export habits.csv` | Export everything to JSON or CSV. |

## Installation

Requirements: Python 3.8 or later (tested with 3.8 and 3.13).

```bash
git clone https://github.com/Tahaizhar/Habit-tr.git
cd Habit-tr

# optional but recommended: a virtual environment
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate

pip install -r requirements.txt  # only installs pytest, for the tests
pip install -e .                 # optional: adds the `habit` command
```

Without `pip install -e .` you can run everything with `python -m habit_tracker`
from the project folder. The examples below use `habit`; replace it with
`python -m habit_tracker` if you did not install the package.

## Quick start

```bash
habit list        # first run creates habits.db and loads the 5 predefined habits
habit today       # what is done, what is still to do, streaks at risk
habit show "Read 20 pages"
habit --help      # all commands
habit <command> --help
```

The database file is `habits.db` in the current folder. Use another file with
`--db path/to/file.db` or by setting the `HABIT_DB` environment variable.
Habit names are case insensitive, and names with spaces need quotes.

## Creating habits and completing tasks

Create a habit with a name, a periodicity (`daily`, `weekly`, `monthly`, or
`d`/`w`/`m`) and an optional task description:

```bash
habit create "Drink water" --periodicity daily --description "Drink 2 litres of water"
habit create "Clean flat" -p weekly -d "Vacuum and mop all rooms"
habit create "Pay rent" -p monthly
```

**Complete (check off) a task** at any point during its period:

```bash
habit check "Drink water"
habit check "Clean flat" --note "kitchen too"
habit check "Drink water" --at "2025-03-01 20:15"   # back-date a forgotten check-off
```

A check-off can't be dated before the habit was created or in the future.

A daily habit's period is the calendar day, a weekly habit's period is the ISO
week from Monday to Sunday, and a monthly habit's period is the calendar
month. Checking off once in a period is enough; extra check-offs in the same
period are recorded but don't extend the streak. If a period ends without a
check-off, the habit is **broken** and the streak restarts from zero.

A streak is still "alive" during the period after the last completion, because
you still have time to extend it. `habit today` lists these streaks at risk.

Other management commands:

```bash
habit list                    # all habits with current and best streak
habit list -p weekly          # only weekly habits
habit history "Drink water"   # every check-off with its period and note
habit delete "Pay rent"       # asks for confirmation; add --yes to skip
```

## Analysing habits

```bash
habit list                    # all currently tracked habits
habit list -p daily           # all habits with the same periodicity
habit longest                 # longest streak of all habits + leaderboard
habit longest "Meditate"      # longest streak of one habit
habit struggle --days 30      # which habits did I struggle with most?
habit momentum                # recency weighted consistency per habit
habit show "Meditate"         # every statistic for one habit + heatmap
habit heatmap "Workout" --weeks 12
habit weekdays "Workout"
habit export habits.csv
```

Example output of `habit --as-of 2025-02-03 longest` on the fixture data:

```
Longest streak of all habits: 'Read 20 pages' with 12 days.

Habit          Period  Longest streak
-------------  ------  --------------
Read 20 pages  daily   12
Brush teeth    daily   10
Meditate       daily   6
Workout        weekly  4
Call family    weekly  2
```

Example heatmap (`█` checked off that day, `░` period completed on another day,
`·` missed):

```
    J
Mon █ █ █ █
Tue █ █ █ █
Wed █ █ █ █
Thu █ · █ █
Fri █ █ █ █
Sat █ █ █ █
Sun █ █ · █
```

## Interactive menu

Run without a command (or with `menu`) for a numbered menu built on `input()`:

```bash
habit
```

```
==== Habit Tracker ====
 1  List habits            7  Longest streaks
 2  Create a habit         8  Struggle report
 3  Check off a habit      9  Momentum scores
 4  Show habit details    10  Today's status
 5  Delete a habit        11  List habits by periodicity
 6  Heatmap                0  Quit
```

Habits can be picked by number or by name.

## Predefined habits and example data

`habit_tracker/fixtures.py` defines five habits with four weeks of tracking
data (Monday 2025-01-06 to Sunday 2025-02-02). The tests use this data as a
fixture with known answers:

| Habit | Periodicity | Missed | Longest streak |
|---|---|---|---|
| Brush teeth | daily | 2 days | 10 days |
| Read 20 pages | daily | 3 days | 12 days |
| Meditate | daily | 6 days | 6 days |
| Workout | weekly | none | 4 weeks |
| Call family | weekly | 1 week | 2 weeks |

A new database is filled with this data automatically, shifted in time so that
it ends yesterday and current streaks look realistic. Daily habits move by
days and weekly habits by whole weeks, so the numbers in the table stay the
same whatever day you start on (this is tested for all seven weekdays). With
`--as-of DATE` the data ends the day before that date. To load the original
dates instead:

```bash
habit --db fixture.db seed --fixed
habit --db fixture.db --as-of 2025-02-03 list
```

## Running the tests

```bash
pip install -r requirements.txt
python -m pytest            # or: python -m pytest -v
```

The tests use an in-memory SQLite database and temporary files, so they never
touch your `habits.db`. They cover:

- `tests/test_habit.py`: periods (day, ISO week, month boundaries), check-offs,
  validation.
- `tests/test_analytics.py`: every analytics function against the fixture,
  including the four required ones, and the shifted demo data.
- `tests/test_persistence_and_cli.py`: SQLite round trips, re-opening the
  database, cascade deletes, every CLI command, the interactive menu, and
  clean error messages for bad input (unknown habits, future dates, missing
  folders, end of input).

## Project structure

```
habit_tracker/
  periodicity.py   Periodicity enum: daily/weekly/monthly and period arithmetic
  habit.py         Habit and Completion classes (OOP core)
  db.py            HabitRepository: SQLite persistence
  tracker.py       HabitTracker: application service used by the CLI
  analytics.py     Pure functional analytics
  fixtures.py      5 predefined habits with 4 weeks of example data
  cli.py           argparse commands and the interactive menu
  __main__.py      enables `python -m habit_tracker`
tests/             pytest suite
docs/ARCHITECTURE.md  design notes and UML diagrams
```

## Design

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the class diagram, the
check-off sequence diagram and the reasoning behind the design. In short:

- **OOP**: `Habit` owns its completions and knows how to check itself off and
  which periods it completed. `Periodicity` turns any date into an integer
  period index, so consecutive periods are consecutive integers.
- **Functional analytics**: every function in `analytics.py` is pure, takes
  habits and an explicit `now`, and uses `map`, `filter`, `reduce` and
  comprehensions. Streaks are runs of consecutive period indices, computed
  with a single `reduce`.
- **Persistence**: `HabitRepository` maps habits to two SQLite tables
  (`habit`, `completion`) with a foreign key and `ON DELETE CASCADE`.
- **CLI**: `argparse` subcommands for scripting plus an `input()` menu for
  interactive use. Both call the same `Commands` class.
