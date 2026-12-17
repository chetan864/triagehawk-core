"""TriageHawk Pro plugs in here. If a package named `triagehawk_pro` is installed, it adds commands
through `register(subparsers)` and saves history through `record_history(...)`. Without it, the
Pro commands say they need Pro. The free core never checks a licence and never phones home."""
from __future__ import annotations

import importlib

PLANNED_PRO = {
    "history": "run history and trends by week, month and quarter",
    "license": "show or install your TriageHawk licence key",
    "inbox": "read requests straight from Gmail, Outlook or a LinkedIn export",
    "push": "send ranked features to Jira, Linear or GitHub issues",
    "track": "check whether shipped features moved their KPI, week after week",
}


PRO_NOW = {"history", "license"}   # in Pro today; the rest are planned
TRIAL_NOTE = "Start a free 14-day trial on the TriageHawk site."


def load_pro():
    try:
        return importlib.import_module("triagehawk_pro")
    except ImportError:
        return None
