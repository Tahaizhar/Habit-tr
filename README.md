# Student Planner: habits, routines, uni and work (version 3)

Author: Taha Izhar (matriculation no. 4250025)  
Course: Object Oriented and Functional Programming with Python (CSEBDSOOFPP01)

A command line habit tracking backend written in Python. Habits are modelled
with **object-oriented programming**, all analytics are written in the
**functional programming** style, and data is persisted in **SQLite**.
There are no third-party runtime dependencies: only the Python standard
library. `pytest` is needed to run the tests.

> **Version 3** makes it a full habit tracker you can put online: accounts
> with login, "3 times a week" goals, skip/rest days that keep a streak,
> calendar heatmaps and 30-day rates, levels, XP and badges, a focus timer
> that logs study time, and a phone-installable web app. See
> [Version 3](#version-3-online-and-best-in-class) and
> [DEPLOY-PYTHONANYWHERE.md](DEPLOY-PYTHONANYWHERE.md).
>
> **Version 2** added a student planner on top of the habit tracker: daily
> tasks, assignment and exam deadlines, routines, a class and work-shift
> timetable, a daily wellbeing check-in, study time per course, a budget,
> and a local web dashboard. See [Student planner](#student-planner-version-2).
> Everything from version 1 works exactly as before.

## Run it on your computer (3 steps)

1. Make sure Python 3.7 or later is installed. On macOS open Terminal and type
   `python3 --version`. If it is missing, install it from
   [python.org](https://www.python.org/downloads/) (on Windows tick *Add python.exe to PATH*).
2. Unzip this folder somewhere you keep it, e.g. `Documents/StudentPlanner`.
3. **macOS:** double-click `start-mac.command`. The very first time macOS may
   say it is from an unidentified developer: right-click the file, choose
   **Open**, then **Open** again. **Windows:** double-click `start-windows.bat`.

Your browser opens the dashboard at <http://127.0.0.1:8765>. There is
nothing to install and no internet connection is needed: the app uses only
the Python standard library. Keep the small Terminal window open while you
use the planner; close it (or press Ctrl+C in it) to stop. Bookmark the page
to come back quickly after starting it again.

* **Your data** is one file, `habits.db`, in the same folder. To back it up,
  copy that file. To move to another computer, copy the whole folder.
* **Example data:** a new planner starts with example habits, routines,
  classes, café shifts, deadlines and a budget so you can see how it works.
  Delete single items with ✕, or use *Habits & routines > Erase all data and
  start empty*.
* **Privacy:** the server only listens on your own computer and refuses
  requests from other websites, so nothing leaves your machine.
* If port 8765 is busy (e.g. you started it twice) the next free port is used;
  the Terminal window shows the address.

Prefer the terminal? From the folder:

```bash
python3 -m habit_tracker web        # dashboard
python3 -m habit_tracker today      # or any CLI command
pip install -e .                    # optional: adds the shorter `habit` command
```

## Contents

- [Features](#features)
- [Version 3: online and best-in-class](#version-3-online-and-best-in-class)
- [Student planner (version 2)](#student-planner-version-2)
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

## Version 3: online and best-in-class

What the leading habit apps do well, and where it is here:

| Idea (seen in) | Here |
|---|---|
| Flexible goals, "X times per week" (Strides, TickTick, Loop) | Habit *times per period*; the Today list shows `2/3` and a **+1** button. CLI: `create Gym -p weekly -t 3` |
| Skip / rest days that keep a streak (Streaks) | **skip** button next to a habit; CLI: `skip NAME [--at DATE] [--undo]` |
| Calendar heatmap and score history (Loop) | *Progress* tab: 16-week calendar per habit and 30-day completion rate |
| Gamification (Habitica) | Levels, XP and 10 badges, computed from your history (`rewards.py`) |
| Pomodoro focus timer (TickTick) | *Uni & study* tab: 15/25/50/90-minute timer that logs the session to the course |
| Time-of-day routines (Habitify, Fabulous) | Routines with morning/afternoon/evening, linked habits and routine streaks (v2) |
| Sync across devices, accounts | Online mode with sign-up and login; each account has a private database |
| App on the phone | Installable web app (Add to Home Screen) |
| Export your data (Loop) | *Download my data* (JSON); CLI `export` |
| Edit habits | ✎ in *Habits & routines*; CLI `edit NAME --rename/--target/-d` |

Run the online mode on your own computer to try it: `python3 -m habit_tracker web --accounts data`.
Hosting: `wsgi.py` is a standard WSGI entry point; step-by-step guide in
[DEPLOY-PYTHONANYWHERE.md](DEPLOY-PYTHONANYWHERE.md).
New modules: `accounts.py` (sign-up, login, sessions), `rewards.py` (XP, levels,
badges, calendars); `web.py` is now a WSGI app. Tests: `tests/test_online.py`.

## Student planner (version 2)

Built around a normal week of a student who also has a part-time job.
Open the dashboard with `habit web`, or use the CLI commands below. On a new
database the app loads example routines, tasks, deadlines, a timetable and
budget limits so there is something to click on; delete or change them freely.

Good to know:

* A routine step linked to a habit counts as done when that habit is done in
  its current period, even if you checked it off somewhere else. For a
  weekly habit that means the step stays ticked for the rest of the week.
  Habit check-offs are never deleted, so such a step cannot be unticked.
* You can plan any day (tasks, deadlines, shifts), but habits, routines,
  check-ins and study sessions can only be ticked for today or earlier.
* Classes and shifts that overlap are outlined in red, so you spot a shift
  that clashes with a lecture.

| Area | What you track | Dashboard tab | CLI |
|---|---|---|---|
| Daily tasks | One-off to-dos for a day, with category (university, work, personal, health, finance, social), priority, renaming, and overdue carry-over | Today | `task add/list/edit/done/undo/move/delete/carry` |
| Deadlines | Assignments and exams per course, with a countdown | Today, Uni & study | `task add --kind exam --course X --day DATE`, `deadlines` |
| Routines | Named checklists such as *Morning routine*, *Before work shift*, *Study block*, *Evening wind-down*. A step can be linked to a habit: ticking it checks off the habit and keeps its streak. A fully ticked routine counts as a run, and runs form a routine streak | Today, Habits & routines | `routine create/list/do/undo/add-step/remove-step/delete` |
| Timetable | Weekly classes, lectures, tutorials and work shifts, plus one-off slots (an extra shift, an exam). Shifts can carry an hourly rate. Overlaps are flagged | Week | `timetable add/list/day/week/delete` |
| Work | Shifts and hours per week and month, and expected pay | Week, Work & money | `timetable week`, `money summary` |
| Study time | Minutes per course, totalled per week | Uni & study | `study COURSE MINUTES` |
| Daily check-in | Sleep, water, mood, energy, exercise, proper meals and phone screen time, each with a target; 7-day averages and days on target | Check-in | `checkin --sleep 7.5 --water 6 --mood 4` |
| Money | Income (salary, allowance, scholarship) and expenses (food, rent, transport, uni, bills, shopping, fun, health) with monthly limits per category | Work & money | `money spend/earn/summary/limit/delete` |
| Habits | Everything from version 1, plus create, check off and delete from the dashboard | Habits & routines | as in version 1 |

`habit today` now also prints today's schedule, tasks, routine progress and
deadlines due this week. Every command accepts `--as-of DATE`, and day
arguments accept `today`, `tomorrow`, `yesterday`, `+N` or `YYYY-MM-DD`.

Examples:

```bash
habit task add "Buy groceries"
habit task add "Databases assignment 2" --kind assignment --course Databases --day 2026-12-14
habit routine create "Sunday review" --time evening --habit "Call family" -s "Plan next week's study blocks"
habit routine do "Morning routine"              # tick all remaining steps
habit timetable add "Café shift" -k shift --weekday fri --start 16:00 --end 22:00 --rate 13.5
habit timetable week
habit checkin --sleep 7 --water 8 --mood 4 --exercise 30
habit study OOFPP 50 -n "wrote streak tests"
habit money spend 12.50 food -n "pizza with friends"
habit money limit fun 80                       # 0 removes the limit
habit web --port 8765
```

New modules: `planner.py` (tasks and routines), `life.py` (timetable,
check-in, study, money; summaries are pure functions), `student_cli.py`
(CLI commands), `web.py` + `static/index.html` (dashboard, standard library
`http.server`, no extra dependencies). All new data lives in extra tables in
the same SQLite file. Tests: `tests/test_student_planner.py`.

## Installation

Requirements: Python 3.7 or later.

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
it ends yesterday and current streaks look realistic. Because the shift is by
days, the weekly habits can fall into different calendar weeks, so their
numbers may differ slightly from the table. To load the original dates
instead:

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
  including the four required ones.
- `tests/test_persistence_and_cli.py`: SQLite round trips, re-opening the
  database, cascade deletes, every CLI command and the interactive menu.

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
