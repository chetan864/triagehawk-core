"""Lego block 10, alerts: tell the team when a new ask reaches the top of the list.

    triagehawk run requests.csv --alert https://hooks.slack.com/services/...   # Slack
    triagehawk run requests.csv --alert ${TEAMS_WEBHOOK} --alert-top 5          # Teams, top 5

Every run compares its top asks with the run before (the triage.json already in the report
folder, or the file given with --since). An ask is new at the top when no ask in the last
run's top list was about the same thing (same area and kind, and the same words, as the
same-ask grouping judges it). What changed is written to alerts.json and printed; with
--alert it is also posted to Slack, Microsoft Teams or any webhook that takes JSON.

What an alert says, by default: the rank, priority, area, kind of problem, how many customers
ask and the request ids. Never the request text, so a chat channel cannot leak what customers
wrote. --alert-text adds each ask's one-line problem, with personal data masked; requests
with a security flag never have their text sent. The address must use https unless it is on
this machine. A failed alert never changes the run's exit code.
"""
from __future__ import annotations

import ipaddress
import json
import os
import urllib.error
import urllib.parse
import urllib.request

from . import guard
from .triage import _words, similar


class AlertError(Exception):
    pass


def top_asks(rows: list[dict], n: int) -> list[dict]:
    """The first n different asks (repeat asks merged), leaving out held and not-a-request rows.
    `rows` are request dicts as triage.json holds them, in rank order."""
    out, seen, groups = [], set(), set()
    for r in sorted(rows, key=lambda x: x.get("rank", 0)):
        if r.get("route") in ("review", "skip") or r.get("id") in seen or (r.get("group") and r.get("group") in groups):
            continue
        seen.update([r.get("id"), *r.get("same_as", [])])
        if r.get("group"):
            groups.add(r.get("group"))
        out.append(r)
        if len(out) >= n:
            break
    return out


def _same(a: dict, b: dict) -> bool:
    if a.get("product") != b.get("product") or a.get("kind") != b.get("kind"):
        return False
    wa, wb = _words(a.get("problem", "")), _words(b.get("problem", ""))
    return bool(wa and wb and similar(wa, wb, 0.45))


def load_previous(path: str | None) -> dict | None:
    if not path or not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError):
        return None
    if not isinstance(d, dict) or d.get("tool") != "triagehawk" or not isinstance(d.get("requests"), list):
        return None
    return d


def compare(items, previous: dict | None, n: int = 3, since: str = "") -> dict:
    """What is new in the top n since the previous run (None: this is the first run)."""
    rows = [t.to_dict() for t in items]
    now = top_asks(rows, n)
    if previous is None:
        return {"top": n, "compared_with": "", "first_run": True, "new": [], "left": [],
                "sentence": "First run here: nothing to compare with yet."}
    before = top_asks([r for r in previous["requests"] if isinstance(r, dict)], n)
    new = [r for r in now if not any(_same(r, b) for b in before)]
    left = [b for b in before if not any(_same(b, r) for r in now)]

    def brief(r: dict) -> dict:
        return {"rank": r.get("rank"), "label": r.get("label"), "score": r.get("score"),
                "area": r.get("product"), "kind": r.get("kind_label") or r.get("kind"),
                "customers": r.get("demand", 1), "ids": [r.get("id"), *r.get("same_as", [])][:10],
                "problem": r.get("problem", ""), "flagged": bool(r.get("security"))}

    newb = [brief(r) for r in new]
    if newb:
        sentence = (f"{len(newb)} new ask(s) in the top {n} since the last run"
                    f" ({previous.get('created', '') or 'earlier'}): " +
                    "; ".join(f"#{b['rank']} {b['label']} {b['area']} ({b['kind']})" for b in newb) + ".")
    else:
        sentence = f"No new ask in the top {n} since the last run."
    return {"top": n, "compared_with": since or previous.get("input", ""), "previous_created": previous.get("created", ""),
            "first_run": False, "new": newb, "left": [brief(b) for b in left], "sentence": sentence}


# ---------------------------------------------------------------- sending

def _loopback(url: str) -> bool:
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def check_url(url: str) -> str:
    """The address an alert may go to; raises AlertError for anything but https (or http to this machine)."""
    from .providers import _env
    u = _env(str(url or "")).strip()
    if not u:
        raise AlertError("the alert address is empty (is the environment variable set?)")
    if u.startswith("https://") or (u.startswith("http://") and _loopback(u)):
        return u
    raise AlertError("alert address must use https:// (plain http only to this machine)")


def kind_of(url: str, kind: str | None = None) -> str:
    if kind:
        k = str(kind).lower()
        if k not in ("slack", "teams", "json"):
            raise AlertError("--alert-kind must be slack, teams or json")
        return k
    host = (urllib.parse.urlparse(url).hostname or "").lower()
    if host.endswith("slack.com"):
        return "slack"
    if host.endswith(("webhook.office.com", "logic.azure.com", "powerplatform.com", "powerautomate.com")):
        return "teams"
    return "json"


def facts(change: dict, summary: dict, input_name: str, with_text: bool = False, region=None) -> dict:
    """The only things an alert says. Text only with --alert-text, masked, never for flagged rows."""
    new = []
    for b in change["new"]:
        x = {k: b[k] for k in ("rank", "label", "score", "area", "kind", "customers", "ids")}
        if with_text and not b["flagged"]:
            line = guard.mask_pii(guard.clean(b["problem"])[0], region)[0]
            if not guard.scan_input(line):
                x["problem"] = line[:200]
        new.append(x)
    return {"tool": "TriageHawk", "input": input_name, "top": change["top"], "requests": summary["requests"],
            "p1": summary["labels"]["P1"], "held": summary["routes"].get("review", 0), "new": new}


def message(f: dict) -> str:
    if not f["new"]:
        return (f"TriageHawk: no new ask in the top {f['top']} for {f['input']} "
                f"({f['requests']} requests, {f['p1']} P1).")
    lines = [f"🦅 TriageHawk: {len(f['new'])} new ask(s) in the top {f['top']} for {f['input']} "
             f"({f['requests']} requests, {f['p1']} P1, {f['held']} held for a person)."]
    for x in f["new"]:
        lines.append(f"#{x['rank']} {x['label']} (score {x['score']}) · {x['area']} · {x['kind']} · "
                     f"{x['customers']} customer(s) · requests {' '.join(map(str, x['ids']))}"
                     + (f"\n   {x['problem']}" if x.get("problem") else ""))
    return "\n".join(lines)


def payload(kind: str, f: dict) -> dict:
    text = message(f)
    if kind == "slack":
        return {"text": text}
    if kind == "teams":
        return {"type": "message", "attachments": [{
            "contentType": "application/vnd.microsoft.card.adaptive",
            "content": {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
                        "version": "1.4", "body": [{"type": "TextBlock", "text": text, "wrap": True}]}}]}
    return dict(f, text=text)


def send(url: str, f: dict, kind: str | None = None, timeout: float = 10) -> str:
    u = check_url(url)
    k = kind_of(u, kind)
    data = json.dumps(payload(k, f)).encode("utf-8")
    req = urllib.request.Request(u, data=data, method="POST", headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            r.read(2000)
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise AlertError(f"alert not sent: {e}")
    return k


def host_of(url: str) -> str:
    try:
        return urllib.parse.urlparse(check_url(url)).hostname or "?"
    except AlertError:
        return "?"
