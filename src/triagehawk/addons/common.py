"""Shared pieces for the source add-ons: counting what was kept or dropped, and the request record
each add-on writes (the same columns TriageHawk's core reads from a JSONL file)."""
from __future__ import annotations

import re
from collections import Counter
from datetime import datetime, timezone

REASONS = ("disabled", "denied", "not_allowed", "bot", "duplicate", "bad_signature", "stale", "unsigned",
           "empty", "needs_export", "not_a_message", "unreadable")

_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")


class Stats:
    def __init__(self, source: str):
        self.source, self.kept, self.dropped, self.files = source, 0, Counter(), 0

    def drop(self, reason: str, n: int = 1):
        self.dropped[reason] += n

    def to_dict(self) -> dict:
        return {"event": "intake", "source": self.source, "files": self.files, "kept": self.kept,
                "dropped": dict(sorted(self.dropped.items()))}


def epoch_date(value) -> str:
    try:
        return datetime.fromtimestamp(float(value), timezone.utc).strftime("%Y-%m-%d")
    except (TypeError, ValueError, OverflowError, OSError):
        return ""


def iso_date(value) -> str:
    s = str(value or "")
    m = re.match(r"/Date\((\d+)", s)          # OData v2: /Date(1734500000000)/
    if m:
        return epoch_date(int(m.group(1)) / 1000)
    m = re.match(r"(\d{4}-\d{2}-\d{2})", s)
    return m.group(1) if m else ""


def no_email(value: str) -> str:
    """Names only: an email address is never copied into a customer field (REQ-018)."""
    v, n = _EMAIL.subn("", str(value or ""))
    if n:
        v = re.sub(r"[<(\[]\s*[>)\]]", "", v)
    return re.sub(r"\s+", " ", v).strip(" ,;")


def record(source: str, ref: str, text: str, customer: str = "", date: str = "", source_priority: str = "") -> dict:
    rec = {"id": f"{source}:{ref}"[:80], "source": source, "text": text.strip(), "customer": no_email(customer)[:120],
           "date": date}
    if source_priority:
        rec["source_priority"] = str(source_priority)[:40]
    return rec
