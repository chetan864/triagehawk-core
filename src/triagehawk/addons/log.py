"""Append-only JSONL log of what the add-ons decided (REQ-019, REQ-026).

One JSON object per line, opened in append mode only. Only `triagehawk purge --logs` rewrites it,
to remove lines older than your retention period, when you ask. It holds counts, ids,
labels and reasons: never request text, names or emails. Keep it where your retention policy
says (the DPDP Rules ask Data Fiduciaries to keep access logs for a year). For a tamper-evident,
hash-chained log of every triage decision use TriageHawk Pro's  --audit.
"""
from __future__ import annotations

import json
import os
from datetime import datetime, timezone

FORBIDDEN = {"text", "customer", "email", "body", "problem"}


def append(path: str, record: dict) -> None:
    if not path:
        return
    bad = FORBIDDEN & set(record)
    if bad:
        raise ValueError(f"log record may not hold {', '.join(sorted(bad))}")
    rec = {"time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), **record}
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n")


def read(path: str) -> list[dict]:
    if not path or not os.path.isfile(path):
        return []
    with open(path, encoding="utf-8") as f:
        return [json.loads(line) for line in f if line.strip()]
