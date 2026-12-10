"""WSGI entry point for hosting the Student Planner online (e.g. PythonAnywhere).

On PythonAnywhere, the WSGI configuration file only needs:

    import sys
    sys.path.insert(0, "/home/YOURNAME/StudentPlanner")
    from wsgi import application

Settings (environment variables, all optional):

* ``PLANNER_DATA``: folder for accounts and user data (default: ``data/`` next to this file)
* ``PLANNER_HOSTS``: comma-separated host names the app answers to, e.g. ``yourname.pythonanywhere.com``
"""

import os
from pathlib import Path

from habit_tracker.web import App

HERE = Path(__file__).resolve().parent
application = App(
    data_dir=os.environ.get("PLANNER_DATA", str(HERE / "data")),
    allowed_hosts=[h.strip() for h in os.environ.get("PLANNER_HOSTS", "").split(",") if h.strip()],
)
