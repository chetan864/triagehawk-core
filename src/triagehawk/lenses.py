"""Two lenses big engineering teams use to decide what to do with a request. Both only suggest;
neither changes the rank or the P1/P2/P3 label.

Toil (Google SRE book, "Eliminating Toil"): work that is manual, repetitive, automatable,
tactical, has no enduring value, and grows with the service. The more of the six a request
shows, the stronger the case to automate it away instead of doing it again by hand.

One-way or two-way door (Amazon, Jeff Bezos's 2016 letter to shareholders): most decisions
can be undone, so make them fast with a small group; a few can't (deleting data, prices,
contracts, legal or security commitments) and deserve a slow, careful decision.

Words are matched on the request's cleaned text, the same way the rest of TriageHawk works:
no AI is called and nothing leaves this machine."""
from __future__ import annotations

import re

TRAITS = ("manual", "repetitive", "automatable", "tactical", "no enduring value", "grows with use")

_W = {
    "manual": r"manual(ly)?|by hand|copy[- ]?(and[- ]?)?paste|hand[- ]?edit|i have to (go|open|log ?in|check|fix|run)|we have to (go|open|check|fix|run)|spreadsheet",
    "repetitive": r"every (day|morning|night|week|month|time|release|run)|each (day|week|month|time|run|release)|daily|weekly|monthly|again and again|keeps? (happening|coming|breaking)|over and over|repeated(ly)?|recurring|again",
    "tactical": r"urgent|asap|broke(n)?|down|outage|failed|failing|fails|stuck|blocked|fire ?fight|on[- ]?call|page[sd]?|incident",
    "no enduring value": r"re-?run|restart|re-?start|reset|re-?try|retry|clear (the )?cache|re-?upload|re-?send|re-?trigger|kick (it|off)|same (thing|fix|steps)",
    "grows with use": r"for each (customer|user|client|branch|store|team|table|tenant)|per (customer|user|client|branch|store|team|table|tenant)|as we (grow|scale|add)|more and more|every new (customer|user|client|branch|store|team|table)",
}
_RX = {k: re.compile(r"\b(" + v + r")\b", re.I) for k, v in _W.items()}

ONE_WAY = re.compile(
    r"\b(delete|deleting|deletion|drop (the )?(table|database|column)|purge|erase|wipe|irreversible|can'?t be undone|"
    r"permanent(ly)?|migrat(e|ion)|decommission|shut ?down|sunset|price|pricing|contract|terms|legal|"
    r"regulat(or|ion|ory)|compliance|audit|gdpr|dpdp|hipaa|rbi|sebi|security|breach|public (api|release|launch)|"
    r"send to (all|every) (customers|users)|switch (vendor|provider|bank))\b", re.I)


def toil(text: str, lane: str, route: str, group_size: int = 1) -> dict:
    found = [k for k, rx in _RX.items() if rx.search(text or "")]
    if lane == "routine" or route in ("automate", "ai"):
        found.append("automatable")
    if group_size > 1 and "repetitive" not in found:
        found.append("repetitive")          # several customers sent the same ask
    found = [t for t in TRAITS if t in found]
    n = len(found)
    verdict = "toil" if n >= 4 else "some toil" if n >= 2 else "not toil"
    return {"score": n, "of": len(TRAITS), "traits": found, "verdict": verdict}


def door(text: str, kind: str = "", severity: int = 1, expert: bool = False) -> dict:
    hits = sorted({m.group(0).lower() for m in ONE_WAY.finditer(text or "")})
    one = bool(hits) or kind in ("compliance", "security") or severity >= 5 or expert
    why = (", ".join(hits[:3]) if hits else
           ("its type" if kind in ("compliance", "security") or expert else
            "it is safety, legal or security grade" if severity >= 5 else "nothing hard to undo found"))
    return {"door": "one-way" if one else "two-way", "why": why,
            "advice": ("Hard to undo: decide carefully, with a second reviewer and a written reason."
                       if one else "Can be undone: decide fast, with a small group, and adjust later.")}


def apply(t) -> None:
    """Fill t.toil and t.door and add one reason line each."""
    t.toil = toil(t.text, t.lane, t.route, t.group_size)
    t.door = door(t.text, t.kind, t.severity, t.expert)
    if t.toil["verdict"] != "not toil":
        t.reasons.append(f"{t.toil['verdict']}: {t.toil['score']} of 6 signs ({', '.join(t.toil['traits'])}); "
                         "suggest automating it away")
    t.reasons.append(f"{t.door['door']} door ({t.door['why']})")
