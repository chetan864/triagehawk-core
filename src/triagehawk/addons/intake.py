"""Run the intake add-ons over local files and write one requests file the core can triage.

    triagehawk intake --addons addons.json --slack slack-events.json --jira jira-export.json \
                      --confluence pages.json --sap tickets.json --out requests.jsonl
    triagehawk run requests.jsonl

Files only, never the network (REQ-004). A file is either an export (what the source's REST or
OData API returned to you) or recorded webhook deliveries:

    {"deliveries": [{"headers": {...}, "body": "<raw body as received>", "received_at": 1734500000}]}

Deliveries must pass the source's signature check (REQ-006, REQ-011) unless the add-on sets
"require_signature": false. SAP is read from exports only.
"""
from __future__ import annotations

import json
import os

from . import confluence, jira, sap, slack, verify
from . import log as addon_log
from .common import Stats
from .config import AddonError, SOURCES

MAX_FILE_BYTES = 20 * 1024 * 1024
MAX_ITEMS = 50_000
READERS = {"slack": slack.read, "jira": jira.read, "confluence": confluence.read, "sap": sap.read}


def _load(path: str):
    if not os.path.isfile(path):
        raise AddonError(f"file not found: {path}")
    if os.path.getsize(path) > MAX_FILE_BYTES:
        raise AddonError(f"{path} is larger than 20 MB; split it")
    with open(path, encoding="utf-8-sig") as f:
        text = f.read()
    try:
        return json.loads(text)
    except ValueError:
        rows = []
        for i, line in enumerate(text.splitlines(), 1):
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except ValueError:
                    raise AddonError(f"{path} line {i} is not valid JSON") from None
        return rows


def _delivery(source: str, d: dict, cfg: dict, stats: Stats, seen: set):
    """Check one recorded webhook delivery. Returns the parsed body, or None when dropped."""
    if not isinstance(d, dict):
        stats.drop("unreadable")
        return None
    headers, body = d.get("headers") or {}, d.get("body", "")
    if not isinstance(body, str):
        stats.drop("unreadable")       # the raw body is needed to check a signature
        return None
    if source == "sap":
        stats.drop("unsigned")
        return None
    secret = cfg.get("signing_secret" if source == "slack" else "webhook_secret", "")
    if secret:
        why = (verify.verify_slack(headers, body, secret, d.get("received_at"), cfg.get("max_age_seconds", 300))
               if source == "slack" else verify.verify_hub(headers, body, secret))
        if why:
            stats.drop(why)
            return None
    elif cfg.get("require_signature", True):
        stats.drop("unsigned")
        return None
    wid = verify.header(headers, "X-Atlassian-Webhook-Identifier")
    if wid:
        if f"wh:{wid}" in seen:
            stats.drop("duplicate")
            return None
        seen.add(f"wh:{wid}")
    try:
        return json.loads(body)
    except ValueError:
        stats.drop("unreadable")
        return None


def read_source(source: str, paths: list[str], cfg: dict, seen: set | None = None) -> tuple[list[dict], Stats]:
    stats = Stats(source)
    seen = set() if seen is None else seen
    block = cfg[source]
    if not block.get("enabled"):
        stats.files = len(paths)
        if paths:
            stats.drop("disabled", len(paths))
        return [], stats
    out: list[dict] = []
    for path in paths:
        data = _load(path)
        stats.files += 1
        if isinstance(data, dict) and isinstance(data.get("deliveries"), list):
            bodies = [_delivery(source, d, block, stats, seen) for d in data["deliveries"]]
            for body in bodies:
                if body is not None:
                    out += READERS[source](body, block, stats, seen)
        else:
            out += READERS[source](data, block, stats, seen)
        if len(out) > MAX_ITEMS:
            raise AddonError(f"more than {MAX_ITEMS} requests from {source}; split the export")
    return out, stats


def run(files: dict[str, list[str]], cfg: dict, log_path: str = "") -> tuple[list[dict], list[dict]]:
    """files maps a source name to its file paths. Returns (requests, per-source stats) and appends
    the stats to the add-ons log."""
    unknown = set(files) - set(SOURCES)
    if unknown:
        raise AddonError(f"unknown source(s): {', '.join(sorted(unknown))}")
    requests, all_stats, seen = [], [], set()
    for source in SOURCES:
        paths = files.get(source) or []
        if not paths and not cfg[source].get("enabled"):
            continue
        reqs, stats = read_source(source, paths, cfg, seen)
        requests += reqs
        all_stats.append(stats.to_dict())
        addon_log.append(log_path, stats.to_dict())
    return requests, all_stats


def write_jsonl(path: str, requests: list[dict]) -> None:
    os.makedirs(os.path.dirname(os.path.abspath(path)), exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        for r in requests:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")


def describe(stats: list[dict]) -> str:
    lines = []
    for s in stats:
        dropped = ", ".join(f"{k} {v}" for k, v in s["dropped"].items()) or "none"
        lines.append(f"{s['source']:<11} kept {s['kept']:>4}  dropped: {dropped}")
    return "\n".join(lines)
