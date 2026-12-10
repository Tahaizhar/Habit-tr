# Habit Tracker (Student Planner)

Author: Taha Izhar (matriculation no. 4250025)  
Course: Object Oriented and Functional Programming with Python (CSEBDSOOFPP01)

A habit tracker written in Python. Habits are modelled with **object-oriented
programming**, the analytics are written in the **functional programming**
style, and data is stored in **SQLite**. You can use it from the command line
or from a local web dashboard. It uses only the Python standard library;
`pytest` is needed only to run the tests.

![Dashboard](docs/dashboard-today.png)

## 1. Requirements

Python 3.7 or later. Check with `python3 --version` (Windows: `python --version`).
If it is missing, install it from [python.org](https://www.python.org/downloads/);
on Windows tick *Add python.exe to PATH*.

## 2. Installation

```bash
git clone https://github.com/Tahaizhar/Habit-tr.git
cd Habit-tr
pip install -r requirements.txt   # installs pytest, for the tests only
pip install -e .                  # optional: adds the short `habit` command
```

Without `pip install -e .`, write `python3 -m habit_tracker` wherever this
manual writes `habit`.

## 3. Starting the app

**Web dashboard (easiest)**

- macOS: double-click `start-mac.command`. The first time, macOS may block it:
  right-click it, choose **Open**, then **Open** again.
- Windows: double-click `start-windows.bat`.
- Or from a terminal: `habit web`

The dashboard opens in your browser at <http://127.0.0.1:8765>. Keep the
terminal window open while you use it, and close it (or press Ctrl+C) to stop.
It only runs on your own computer.

**Command line**

```bash
habit today      # what is done, what is left, which streaks are at risk
habit            # interactive numbered menu
habit --help     # all commands; `habit <command> --help` for details
```

Your data is saved in `habits.db` in the current folder. Use another file with
`--db FILE`. A new database starts with five example habits (see section 6).

## 4. Managing habits

A habit has a name, a periodicity (`daily`, `weekly` or `monthly`) and a task
description. Names with spaces need quotes.

```bash
habit create "Drink water" -p daily -d "Drink 2 litres of water"
habit create "Gym" -p weekly -t 3          # goal: 3 times per week
habit check "Drink water"                  # check off the task now
habit check "Drink water" --at "2026-12-09 20:00"   # log a forgotten check-off (not before the habit was created)
habit skip "Gym"                           # rest period that keeps the streak
habit edit "Gym" --rename "Workout"
habit history "Drink water"                # every check-off
habit delete "Drink water"                 # asks for confirmation
```

**How streaks work:** a daily habit's period is one day, a weekly habit's is
Monday to Sunday, and a monthly habit's is the calendar month. Checking off
once per period continues the streak. If a period ends without a check-off,
the habit is broken and the streak starts again from zero.

## 5. Analysing habits

```bash
habit list                    # all tracked habits with current and best streak
habit list -p daily           # all habits with the same periodicity
habit longest                 # longest streak of all habits
habit longest "Meditate"      # longest streak of one habit
habit struggle --days 30      # habits you struggled with most last month
habit show "Meditate"         # all statistics for one habit
habit heatmap "Workout"       # calendar of check-offs
habit export habits.csv       # export to CSV or JSON
```

The dashboard shows the same information in the *Today*, *Habits & routines*
and *Progress* tabs.

## 6. Example data

`habit_tracker/fixtures.py` defines five habits with four weeks of data
(6 Jan to 2 Feb 2025): Brush teeth, Read 20 pages and Meditate (daily),
Workout and Call family (weekly). The tests use it to check known results.
To explore it on its original dates:

```bash
habit --db example.db seed --fixed
habit --db example.db --as-of 2025-02-03 longest
```

## 7. Running the tests

```bash
python3 -m pytest
```

The tests use temporary databases and never touch your `habits.db`.

## 8. Project structure

```
habit_tracker/
  habit.py, periodicity.py   Habit class and period logic (OOP core)
  analytics.py               pure functional analytics
  db.py                      SQLite persistence
  tracker.py                 application service used by CLI and web
  cli.py, student_cli.py     command line interface and menu
  web.py, static/            local web dashboard
  planner.py, life.py        tasks, routines, timetable, check-in, budget
  rewards.py, accounts.py    levels and badges; optional online accounts
  fixtures.py                5 predefined habits with example data
tests/                       pytest suite
docs/ARCHITECTURE.md         design and UML diagrams
wsgi.py, DEPLOY-PYTHONANYWHERE.md   optional: host the app online
```

See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for the design decisions.
