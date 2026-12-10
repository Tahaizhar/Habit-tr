#!/bin/bash
# Double-click this file in Finder to start the Student Planner.
# Needs only Python 3.7+ (no install step, no internet). Your data is saved in habits.db in this folder.
cd "$(dirname "$0")" || exit 1
if ! command -v python3 >/dev/null 2>&1 || ! python3 -c 'import sys; sys.exit(sys.version_info < (3, 7))' 2>/dev/null; then
  echo "Python 3.7 or newer is needed. Install it from https://www.python.org/downloads/ and double-click this file again."
  read -r -p "Press Enter to close." _
  exit 1
fi
export HABIT_DB="$PWD/habits.db"
python3 -m habit_tracker web || read -r -p "The planner stopped with an error (see above). Press Enter to close." _
