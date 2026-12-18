"""Enterprise add-ons for TriageHawk. Each is a lego block that plugs into the core without
changing its rules, and each is off unless the add-ons config switches it on.

    slack, jira, confluence, sap   intake from local exports or recorded webhook deliveries,
                                   with allow and deny lists and signature checks
    ai_priority                    opt-in AI-set priority: suggest (default) or apply, bounded
    log                            append-only JSONL of what the add-ons decided, no request text
"""
from .config import AddonError, load, parse, status  # noqa: F401
