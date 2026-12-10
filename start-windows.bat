@echo off
rem Double-click to start the Student Planner. Needs Python 3.7+ only. Data: habits.db in this folder.
cd /d "%~dp0"
set HABIT_DB=%CD%\habits.db
where py >nul 2>nul && (py -3 -m habit_tracker web) || (python -m habit_tracker web)
if errorlevel 1 (
  echo.
  echo Could not start. Install Python 3 from https://www.python.org/downloads/ and tick "Add python.exe to PATH".
)
pause
