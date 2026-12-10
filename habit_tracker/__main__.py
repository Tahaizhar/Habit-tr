"""Allow ``python -m habit_tracker``."""

import sys

from .cli import main

sys.exit(main())
