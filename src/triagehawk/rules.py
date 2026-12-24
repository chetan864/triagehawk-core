"""Lego block 2, rules: the offline knowledge TriageHawk sorts with.

Everything here can be changed with a rules.json file (see `triagehawk rules`): your file is
merged on top of these defaults, so you only write what you want to change.
"""
from __future__ import annotations

import copy
import json
import os
import re

DEFAULT_RULES: dict = {
    # Which Hawk a request is about. Phrases are matched as whole words, case ignored.
    "products": {
        "AnswerHawk": ["model upgrade", "switch model", "switching model", "new model", "same answers",
                       "chatbot", "assistant answers", "llm answers", "golden answers", "golden set",
                       "answer drift", "audit log", "gateway", "shadow mode", "answerhawk"],
        "TokenHawk": ["token", "tokens", "api cost", "llm cost", "openai bill", "ai bill", "ai spend",
                      "spend per", "cost per call", "usage limit", "budget alert", "tokenhawk"],
        "PipeHawk": ["airflow", "dbt", "dag", "dags", "pipeline failed", "pipeline failure", "job failed",
                     "task failed", "failed run", "on-call", "oncall", "pipeline", "pipelines", "pipehawk"],
        "ParityHawk": ["migration", "migrating", "legacy etl", "informatica", "datastage", "ssis",
                       "ab initio", "row count", "row counts", "reconcile", "reconciliation",
                       "outputs match", "old vs new", "parityhawk"],
    },
    # A product never matches when one of these words is there ("reconciliation" in a GST ask is not ParityHawk).
    "product_exclude": {"ParityHawk": ["gstr", "gstr-2b", "gstr 2b", "gstr2b", "gst", "gstin",
                                       "purchase register", "input tax credit", "itc"]},
    # Mail that asks for nothing: auto-replies, thank-yous, forwards, listing or sales offers.
    "not_a_request": ["thank you for reaching out", "thanks for reaching out", "passed your message",
                      "passed on your message", "will get back to you", "out of office", "auto-reply",
                      "automatic reply", "would you like to list", "list it in our", "list your tool",
                      "our directory", "forwarding your request", "forwarded your request",
                      "i have forwarded", "we have received your", "unsubscribe"],
    # What kind of problem it is, and the number that proves it is solved.
    # Checked in this order; the first kind with the most hits wins.
    "kinds": {
        "compliance": {"label": "Compliance or audit need",
                       "phrases": ["audit", "auditor", "regulator", "rbi", "sebi", "sox", "gdpr", "compliance",
                                   "evidence", "sign-off", "signoff", "model risk", "prove", "proof"],
                       "kpi": "Hours to produce audit evidence, and open audit findings",
                       "impact": 4, "effort": 3},
        "bug": {"label": "Something is broken",
                "phrases": ["error", "crash", "crashes", "crashed", "is down", "went down", "outage", "broken", "bug", "fails", "failing", "doesn't work",
                            "does not work", "not working", "wrong result", "wrong results", "exception",
                            "failed", "failure", "failures",
                            "stack trace", "false alarm", "false alarms", "hangs", "hanging", "freezes", "frozen", "data loss",
                            "lost data", "lost our data", "lost my data", "data is missing", "data went missing", "login fails"],
                "kpi": "Failed or wrong runs per week, target 0",
                "impact": 4, "effort": 3},
        "performance": {"label": "Too slow",
                        "phrases": ["slow", "slower", "takes hours", "takes too long", "timeout", "timeouts",
                                    "timed out", "latency", "speed up", "faster"],
                        "kpi": "Run time in minutes (95th percentile)",
                        "impact": 3, "effort": 3},
        "cost": {"label": "Costs too much",
                 "phrases": ["cost", "costs", "expensive", "bill", "spend", "overspend", "save money", "cheaper"],
                 "kpi": "Monthly spend in dollars",
                 "impact": 3, "effort": 3},
        "integration": {"label": "Needs to work with another tool",
                        "phrases": ["integrate", "integration", "connect to", "connector", "plugin", "jira",
                                    "slack", "microsoft teams", "ms teams", "snowflake", "databricks", "bigquery", "webhook", "api for"],
                        "kpi": "Customers using the integration each week",
                        "impact": 3, "effort": 8},
        "how_to": {"label": "Question about using it",
                   "phrases": ["how do i", "how to", "how can i", "where is", "where do i", "can i", "is there a way",
                               "documentation", "docs", "install", "setup", "set up", "licence key", "license key",
                               "invoice", "receipt", "reset", "password", "download", "resend"],
                   "kpi": "Hours until the customer has an answer",
                   "impact": 1, "effort": 1},
        "feature": {"label": "New feature asked for",
                    "phrases": ["would be great", "would love", "feature", "please add", "could you add",
                                "can you add", "wish", "support for", "add support", "idea", "it would help"],
                    "kpi": "Customers asking for it, then weekly use after release",
                    "impact": 2, "effort": 8},
    },
    "default_kind": {"label": "Unclear ask", "kpi": "Customers affected", "impact": 1, "effort": 3},
    # Routine work: same answer every time, so a script or an AI can do it.
    "routine": {
        # deterministic steps a script can do
        "automate": ["licence key", "license key", "invoice", "receipt", "resend", "reset", "password",
                     "download link", "refund", "update my email", "change my email", "cancel my", "upgrade my plan"],
        # questions the docs already answer, so an AI can draft the reply for a person to check
        "ai": ["how do i", "how to", "how can i", "where is", "where do i", "is there a way", "documentation",
               "docs", "install", "setup", "set up", "an example", "what does"],
    },
    # Creative work: needs a person to think. "users" means talk to users before building.
    "creative": {
        "users": ["not sure", "idea", "maybe", "wondering", "rethink", "new way", "different way",
                  "doesn't fit", "does not fit", "our workflow", "custom"],
    },
    # Words that raise impact (+1 each, at most +4)
    "urgency": ["urgent", "asap", "blocked", "blocking", "outage", "down", "production", "prod",
                "deadline", "losing", "churn", "cancel", "escalate", "escalation", "customers complaining",
                "every day", "daily", "regulator"],
    # Words that shrink effort one step (8 -> 3 -> 1)
    "small": ["small", "just", "simple", "quick", "only need", "tiny", "minor"],
    # Customer value tiers (raise impact)
    "tiers": {"free": 0, "trial": 0, "pro": 1, "team": 1, "business": 1, "enterprise": 2, "bank": 2},
    # Two requests are "the same ask" when their word overlap is at least this
    "same_ask": 0.45,
    # Priority labels by score (score = impact / effort * 10). P1 also needs this much impact,
    # so a quick but small chore is never a P1.
    "labels": {"P1": 20, "P2": 8, "P1_min_impact": 4},
    # What the products are called in reports ("Hawk"; the research pack says "Area")
    "area_label": "Hawk",
    # Your goals or initiatives (Jira Product Discovery users score ideas against these).
    # A request that matches a goal's phrases gets +weight impact (at most +3 from goals).
    # Example: [{"name": "Win bank customers", "phrases": ["bank", "audit"], "weight": 2}]
    "goals": [],
    # Words that say many people are hit, not one ("one user or all users?")
    "reach": ["all users", "all our users", "every user", "every customer", "all customers", "everyone",
              "whole team", "entire team", "all teams", "company-wide", "company wide", "all our clients",
              "every client", "every project", "all projects", "every lab"],
    # Requests older than this many days, asked once and P3, are listed as archive candidates
    "stale_days": 90,
}

KINDS_ORDER = ["compliance", "bug", "performance", "cost", "integration", "how_to", "feature"]


def kind_order(rules: dict) -> list[str]:
    """The order kinds are checked in: the pack's order, then the defaults, then your own kinds."""
    first = [k for k in rules.get("kinds_order", KINDS_ORDER) if k in rules["kinds"]]
    return first + [k for k in KINDS_ORDER if k in rules["kinds"] and k not in first] + \
        [k for k in rules["kinds"] if k not in first and k not in KINDS_ORDER]


def expert_kinds(rules: dict) -> set[str]:
    """Kinds where a qualified person decides (safety, regulated work)."""
    return {k for k, v in rules["kinds"].items() if isinstance(v, dict) and v.get("expert")}


class RulesError(Exception):
    pass


# Settings that are read from rules.json but have no default above.
_EXTRA = {"pack", "region", "kinds_order", "version", "minutes", "savings", "notes", "name"}


def _names(over: dict, path: str) -> None:
    """A typing mistake must not pass as if it worked. A name unlike any of ours may belong to an add-on, so it gets a note."""
    import difflib
    import sys
    known = set(DEFAULT_RULES) | _EXTRA
    for k, v in over.items():
        if k in DEFAULT_RULES:
            want = DEFAULT_RULES[k]
            kind = dict if isinstance(want, dict) else list if isinstance(want, list) else str if isinstance(want, str) else (int, float)
            if not isinstance(v, kind) or isinstance(v, bool):
                what = {dict: "named settings in { }", list: "a list", str: "text"}.get(kind, "a number")
                raise RulesError(f"{path}: {k} must be {what}")
        elif k not in known and not k.startswith("_"):
            near = difflib.get_close_matches(k, sorted(known | set(DEFAULT_RULES["labels"])), 1, 0.6)
            if near:
                raise RulesError(f"{path}: unknown setting {k} (did you mean {near[0]}?)")
            print(f"triagehawk: note: {path}: unknown setting {k} was ignored", file=sys.stderr)


def _merge(base: dict, over: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in over.items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _merge(out[k], v)
        else:
            out[k] = v
    return out


def _check(rules: dict) -> dict:
    for name, phrases in rules.get("products", {}).items():
        if not isinstance(phrases, list) or not all(isinstance(p, str) for p in phrases):
            raise RulesError(f"products.{name} must be a list of phrases")
    for name, kind in rules.get("kinds", {}).items():
        if not isinstance(kind, dict) or not isinstance(kind.get("phrases", []), list):
            raise RulesError(f"kinds.{name} must have a list of phrases")
        for key in ("impact", "effort"):
            if not isinstance(kind.get(key, 1), (int, float)):
                raise RulesError(f"kinds.{name}.{key} must be a number")
    if not 0 < float(rules.get("same_ask", 0.45)) <= 1:
        raise RulesError("same_ask must be between 0 and 1")
    goals = rules.get("goals", [])
    if not isinstance(goals, list):
        raise RulesError("goals must be a list")
    for i, g in enumerate(goals):
        if not isinstance(g, dict) or not str(g.get("name", "")).strip():
            raise RulesError(f"goals[{i}] needs a name")
        if not isinstance(g.get("phrases", []), list) or not all(isinstance(p, str) for p in g.get("phrases", [])):
            raise RulesError(f"goals[{i}].phrases must be a list of phrases")
        if not isinstance(g.get("weight", 1), (int, float)) or not 0 <= g.get("weight", 1) <= 3:
            raise RulesError(f"goals[{i}].weight must be a number from 0 to 3")
    return rules


def with_pack(base: dict, name: str | None) -> dict:
    """Put a pack on top of `base`. A pack's products replace the defaults; the rest is merged."""
    if not name:
        return base
    from .packs import PACKS
    pack = PACKS.get(str(name).lower())
    if pack is None:
        raise RulesError(f"unknown pack {name!r}; packs: {', '.join(sorted(PACKS))}")
    out = _merge(base, {k: v for k, v in pack.items() if k != "products"})
    out["products"] = copy.deepcopy(pack["products"])
    out["pack"] = str(name).lower()
    return out


def with_region(rules: dict, region=None) -> dict:
    """Set the region (from the command line, else rules.json's "region", else GLOBAL) and add its
    regulators' names to the compliance kind, so "our DPDP audit" is a compliance need."""
    from . import regions
    try:
        r, why = regions.resolve(region if region else rules.get("region"))
    except regions.RegionError as e:
        raise RulesError(str(e)) from None
    rules["region"], rules["region_why"] = r.code, why
    comp = rules.get("kinds", {}).get("compliance")
    if isinstance(comp, dict):
        have = comp.setdefault("phrases", [])
        have += [p for p in regions.regulation(r) if p not in have]
    return rules


def load(path: str | None = None, pack: str | None = None, region: str | None = None) -> dict:
    """Defaults, then a pack (if any), then your rules.json merged on top, then the region.
    A rules.json may name its pack as "pack": "research" and its region as "region": "IN"."""
    if not path:
        return _check(with_region(with_pack(copy.deepcopy(DEFAULT_RULES), pack), region))
    if not os.path.isfile(path):
        raise RulesError(f"rules file not found: {path}")
    try:
        with open(path, encoding="utf-8-sig") as f:
            over = json.load(f)
    except (ValueError, RecursionError) as e:
        raise RulesError(f"rules file is not valid JSON: {e}") from None
    if not isinstance(over, dict):
        raise RulesError("rules file must hold a JSON object")
    _names(over, os.path.basename(path))
    base = with_pack(copy.deepcopy(DEFAULT_RULES), pack or over.get("pack"))
    if "products" in over and base.get("pack"):
        base["products"] = {}  # your own products replace the pack's, as the pack's replace the Hawks
    return _check(with_region(_merge(base, over), region))


_CACHE: dict[str, re.Pattern] = {}


def phrase_rx(phrase: str) -> re.Pattern:
    rx = _CACHE.get(phrase)
    if rx is None:
        rx = re.compile(r"(?<![\w])" + re.escape(phrase.lower()).replace(r"\ ", r"\s+") + r"(?![\w])")
        _CACHE[phrase] = rx
    return rx


def hits(folded_text: str, phrases) -> list[str]:
    return [p for p in phrases if phrase_rx(p).search(folded_text)]
