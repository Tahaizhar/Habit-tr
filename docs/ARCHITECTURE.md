# Architecture

## Components

```mermaid
classDiagram
    class Periodicity {
        <<enumeration>>
        DAILY
        WEEKLY
        MONTHLY
        +parse(text) Periodicity
        +period_index(moment) int
        +period_start(index) date
        +period_end(index) date
        +label(index) str
    }
    class Completion {
        +completed_at: datetime
        +note: str
    }
    class Habit {
        +id: int
        +name: str
        +description: str
        +periodicity: Periodicity
        +created_at: datetime
        +completions: List~Completion~
        +check_off(at, note) Completion
        +completed_periods() frozenset
        +is_completed_in_period(moment) bool
    }
    class HabitRepository {
        +add(habit)
        +add_completion(habit, completion)
        +delete(name) bool
        +get(name) Habit
        +all() List~Habit~
    }
    class HabitTracker {
        +create(name, periodicity, description)
        +check_off(name, at, note)
        +delete(name)
        +habits() List~Habit~
    }
    class analytics {
        <<module, pure functions>>
        all_habits()
        habits_by_periodicity()
        longest_streak()
        longest_streak_overall()
        current_streak()
        struggle_report()
        momentum_score()
        at_risk()
        heatmap()
    }
    class CLI {
        <<argparse + input menu>>
    }
    Habit "1" *-- "many" Completion
    Habit --> Periodicity
    HabitRepository ..> Habit : loads / stores
    HabitTracker --> HabitRepository
    CLI --> HabitTracker
    CLI ..> analytics
    analytics ..> Habit : reads only
```

## Check-off flow

```mermaid
sequenceDiagram
    actor User
    participant CLI
    participant Tracker as HabitTracker
    participant Repo as HabitRepository
    participant Habit
    participant A as analytics
    User->>CLI: habit check "Meditate" -n "calm"
    CLI->>Tracker: check_off("Meditate", now, "calm")
    Tracker->>Repo: get("Meditate")
    Repo-->>Tracker: Habit (with completions)
    Tracker->>Habit: check_off(now, "calm")
    Habit-->>Tracker: Completion
    Tracker->>Repo: add_completion(habit, completion)
    CLI->>A: current_streak(habit, now), milestones(streak)
    CLI-->>User: "Checked off 'Meditate'. Current streak: 6 days."
```

## Key decisions

**Period index.** Each periodicity maps a date to an integer: the day ordinal
for daily, the ISO week number counted from 0001-01-01 for weekly, and
`year * 12 + month` for monthly. Consecutive periods differ by exactly one.
Streaks are then runs of consecutive integers in the set of completed period
indices, which is the same for every periodicity. Adding a new periodicity
only means adding a mapping.

**Pure analytics with an explicit `now`.** No analytics function reads the
clock. The CLI passes `now` in (or `--as-of`), so the tests are deterministic
and the fixture data can be analysed "as of" any date.

**Streak semantics.** A period counts as completed if there is at least one
check-off in it. The current period is never counted as missed while it is
still running, and a streak stays alive until the end of the period after its
last completion. That is what makes the "streak at risk" alert possible.

**SQLite over JSON.** Two normalised tables, `habit` and `completion`, with a
unique, case-insensitive habit name and `ON DELETE CASCADE`. This avoids
rewriting a whole file on every check-off and keeps referential integrity.

**Service layer.** `HabitTracker` keeps the CLI free of SQL and the domain
classes free of persistence, so each part can be tested on its own.

**Standard library only.** `argparse` and `input()` instead of click or fire, so
installation is just a Python interpreter.

## Version 2: student planner

```mermaid
classDiagram
    class Task { +title +day +category +kind +priority +course +done_at +complete() +reopen() +is_overdue() }
    class Routine { +name +time_of_day +steps +runs +streak(today) +longest_streak() }
    class RoutineStep { +label +habit }
    class Planner { +add_task() +deadlines() +carry_over() +create_routine() +tick_step() +complete_routine() }
    class Event { +title +kind +weekday/on +start +end +hourly_rate +occurs_on() +hours +pay }
    class Life { +add_event() +agenda() +check_in() +log_study() +add_money() +money_summary() }
    class WebSession { +state(day) +act(payload) }
    Routine "1" *-- "many" RoutineStep
    RoutineStep ..> Habit : optional link
    Planner --> HabitTracker : checks off linked habits
    Planner --> PlannerRepository
    Life --> LifeRepository
    WebSession --> Planner
    WebSession --> Life
    WebSession --> HabitTracker
```

* `PlannerRepository` and `LifeRepository` share the habit tracker's SQLite
  connection and add their own tables (`task`, `routine`, `routine_step`,
  `routine_step_log`, `routine_run`, `event`, `checkin`, `study_session`,
  `money`, `budget_limit`), created on first use, so a version 1 database
  upgrades itself.
* Summaries (`agenda`, `work_summary`, `checkin_summary`, `study_by_course`,
  `money_summary`) are pure functions in `life.py`, in the same functional
  style as `analytics.py`.
* `web.py` is a standard-library `http.server` app bound to 127.0.0.1. Each
  request opens its own connection; the page calls `GET /api/state` and
  `POST /api/action`.

## Version 3: online mode

* `web.App` is a WSGI application. Local mode (`habit web`) serves it with
  `wsgiref` on 127.0.0.1 with one database file and no login. Online mode
  (`wsgi.py`) gives it a data folder: `accounts.Accounts` keeps users and
  sessions in `accounts.db` and every user gets `users/<id>.db` with the same
  schema as the single-user app, so the domain code is shared unchanged.
* The browser sends its local time (`X-Client-Time`), so "today" follows the
  user's time zone on a server in another one.
* `Habit.target` (check-offs per period) and `Habit.skips` (skipped periods)
  extend `completed_periods()`; every analytic builds on that one method, so
  streaks, rates and momentum respect goals and rest days automatically.
* `rewards.py` derives XP, levels, badges and calendar cells from the data
  with pure functions; nothing extra is stored.
