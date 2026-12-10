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
Check-offs after `now` are ignored, so a streak computed "as of" a past date
is the one the user actually had on that date.

**SQLite over JSON.** Two normalised tables, `habit` and `completion`, with a
unique, case-insensitive habit name and `ON DELETE CASCADE`. This avoids
rewriting a whole file on every check-off and keeps referential integrity.

**Service layer.** `HabitTracker` keeps the CLI free of SQL and the domain
classes free of persistence, so each part can be tested on its own.

**Standard library only.** `argparse` and `input()` instead of click or fire, so
installation is just a Python interpreter.
