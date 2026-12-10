"""Tests for the SQLite repository, the tracker service and the CLI."""

import io
import json
from datetime import datetime

import pytest

from habit_tracker import analytics as a
from habit_tracker.cli import build_parser, main, run
from habit_tracker.db import HabitRepository
from habit_tracker.tracker import HabitNotFoundError, HabitTracker

from .conftest import AFTER_FIXTURE


def test_round_trip_preserves_everything(seeded_tracker, habits):
    loaded = {h.name: h for h in seeded_tracker.habits()}
    for original in habits:
        stored = loaded[original.name]
        assert stored.periodicity is original.periodicity
        assert stored.created_at == original.created_at
        assert stored.completions == original.completions
        assert a.longest_streak(stored) == a.longest_streak(original)


def test_data_survives_reopening(tmp_path):
    path = str(tmp_path / "h.db")
    with HabitRepository(path) as repo:
        HabitTracker(repo).create("Floss", "daily", created_at=datetime(2025, 1, 1))
        HabitTracker(repo).check_off("floss", at=datetime(2025, 1, 1, 22), note="done")
    with HabitRepository(path) as repo:
        habit = HabitTracker(repo).get("Floss")
        assert len(habit.completions) == 1 and habit.completions[0].note == "done"


def test_duplicate_names_rejected(repository):
    tracker = HabitTracker(repository)
    tracker.create("Floss", "daily")
    with pytest.raises(ValueError):
        tracker.create("floss", "weekly")


def test_delete_cascades_completions(seeded_tracker):
    seeded_tracker.delete("Brush teeth")
    assert "Brush teeth" not in a.habit_names(seeded_tracker.habits())
    count = seeded_tracker.repository.connection.execute("SELECT COUNT(*) FROM completion c "
                                                          "LEFT JOIN habit h ON h.id = c.habit_id "
                                                          "WHERE h.id IS NULL").fetchone()[0]
    assert count == 0
    with pytest.raises(HabitNotFoundError):
        seeded_tracker.delete("Brush teeth")


def cli(tracker, *argv, answers=()):
    """Run a CLI command against ``tracker`` and return its output."""
    out = io.StringIO()
    answers = iter(answers)
    args = build_parser().parse_args(["--as-of", AFTER_FIXTURE.isoformat(sep=" "), *argv])
    code = run(args, tracker, out=out, ask=lambda _prompt: next(answers))
    return code, out.getvalue()


def test_cli_create_and_check(repository):
    tracker = HabitTracker(repository)
    cli(tracker, "create", "Journal", "-p", "daily", "-d", "Write one page")
    code, out = cli(tracker, "check", "Journal", "-n", "good day")
    assert code == 0 and "Current streak: 1 day" in out
    _, out = cli(tracker, "check", "journal")
    assert "already done" in out


def test_cli_list_and_filter(seeded_tracker):
    _, out = cli(seeded_tracker, "list", "-p", "weekly")
    assert "Workout" in out and "Meditate" not in out


def test_cli_longest(seeded_tracker):
    _, out = cli(seeded_tracker, "longest")
    assert "'Read 20 pages' with 12 days" in out
    _, out = cli(seeded_tracker, "longest", "Workout")
    assert "4 weeks" in out


def test_cli_analysis_commands_run(seeded_tracker):
    for argv in (["show", "Meditate"], ["struggle"], ["momentum"], ["today"], ["heatmap", "Workout"],
                 ["weekdays", "Workout"], ["history", "Call family"]):
        code, out = cli(seeded_tracker, *argv)
        assert code == 0 and out.strip()


def test_cli_delete_needs_confirmation(seeded_tracker):
    code, _ = cli(seeded_tracker, "delete", "Workout", answers=["n"])
    assert code == 1 and seeded_tracker.get("Workout")
    cli(seeded_tracker, "delete", "Workout", "--yes")
    with pytest.raises(HabitNotFoundError):
        seeded_tracker.get("Workout")


def test_cli_export_json(seeded_tracker, tmp_path):
    target = tmp_path / "out.json"
    cli(seeded_tracker, "export", str(target))
    data = json.loads(target.read_text())
    assert len(data) == 5 and data[0]["completions"]


def test_cli_export_csv(seeded_tracker, tmp_path):
    target = tmp_path / "out.csv"
    cli(seeded_tracker, "export", str(target))
    assert target.read_text().splitlines()[0] == "habit,periodicity,completed_at,note"


def test_interactive_menu(seeded_tracker):
    _, out = cli(seeded_tracker, "menu", answers=["7", "3", "1", "menu note", "0"])
    assert "Longest streak of all habits" in out
    assert "Checked off 'Brush teeth'" in out
    assert "Bye" in out


def test_main_seeds_new_database(tmp_path, capsys):
    path = str(tmp_path / "fresh.db")
    assert main(["--db", path, "list"]) == 0
    out = capsys.readouterr().out
    assert "Loaded 5 predefined habit(s)" in out and "Brush teeth" in out
    assert main(["--db", path, "check", "Nope"]) == 2


def test_cli_rejects_check_off_in_the_future(seeded_tracker):
    with pytest.raises(ValueError, match="future"):
        cli(seeded_tracker, "check", "Meditate", "--at", "2030-01-01")
    assert all(c.completed_at <= AFTER_FIXTURE for c in seeded_tracker.get("Meditate").completions)


def test_cli_delete_unknown_habit_fails_before_asking(seeded_tracker):
    with pytest.raises(HabitNotFoundError):
        cli(seeded_tracker, "delete", "Nope", answers=[])  # no answer needed: it never asks


@pytest.mark.parametrize("argv", [["history", "Workout", "--limit", "0"], ["struggle", "--days", "-3"],
                                  ["heatmap", "Workout", "--weeks", "x"]])
def test_cli_rejects_non_positive_numbers(argv):
    with pytest.raises(SystemExit):
        build_parser().parse_args(argv)


def test_interactive_menu_survives_end_of_input(seeded_tracker):
    def ask(prompt):
        if prompt.startswith("Choose"):
            return "4"  # "Show habit details", then input ends while picking a habit
        raise EOFError

    out = io.StringIO()
    run(build_parser().parse_args(["menu"]), seeded_tracker, out=out, ask=ask)
    assert "Bye" in out.getvalue()


def test_main_reports_file_errors_without_traceback(tmp_path, capsys):
    assert main(["--db", str(tmp_path / "missing" / "h.db"), "list"]) == 2
    assert "Error:" in capsys.readouterr().err
    db = str(tmp_path / "h.db")
    assert main(["--db", db, "export", str(tmp_path / "missing" / "out.json")]) == 2
    assert "Error:" in capsys.readouterr().err


def test_main_seeds_relative_to_as_of(tmp_path, capsys):
    path = str(tmp_path / "past.db")
    assert main(["--db", path, "--as-of", "2025-03-10", "longest"]) == 0
    assert "'Read 20 pages' with 12 days" in capsys.readouterr().out
    with HabitRepository(path) as repo:
        last = max(c.completed_at for h in repo.all() for c in h.completions)
    assert last.date().isoformat() == "2025-03-09"


def test_momentum_with_no_habits(repository):
    out = io.StringIO()
    run(build_parser().parse_args(["momentum"]), HabitTracker(repository), out=out)
    assert "No habits yet." in out.getvalue()
