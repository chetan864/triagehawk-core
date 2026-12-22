"""Lego block 8, discovery: what the data says that no single request says.

  * roadmap     - one row per different ask, per Hawk: how many customers, their value,
                  the expected KPI to track, and the priority. This is the feature list.
  * hidden      - words and phrases that keep coming back in requests the rules could not
                  place. A cluster here is either a missing rule or a product nobody built yet.
  * savings     - routine requests that a script or an AI can take, turned into hours saved
                  (minutes per request is your own number; the default is an estimate).
  * trend       - requests per week, when the file has dates.

All offline. Request text is data: it only ever gets counted, never followed.
"""
from __future__ import annotations

import re
from collections import Counter
from datetime import date, datetime, timedelta

from . import guard
from .packs import KPI_LIBRARY
from .rules import hits
from .triage import _STOP, group_key

# Minutes a person spends on one request today, by route. Your own numbers go in
# rules.json as "minutes": {...}. These defaults are estimates, not measurements.
DEFAULT_MINUTES = {"automate": 10, "ai": 15}
GENERIC = {"need", "want", "like", "help", "work", "make", "using", "use", "time", "one", "would", "could",
           "please", "able", "issue", "problem", "thing", "things", "something", "everyone", "every", "know",
           "great", "love", "think", "see", "look", "new", "add", "now", "still", "again", "keep", "lot", "much",
           "many", "way", "our", "you", "hawk", "how", "what", "why", "when", "day", "days", "week", "weeks",
           "month", "months", "year", "quarter", "tool", "tools", "looking", "anything", "any", "plans", "small"}


def roadmap(items) -> list[dict]:
    """One row per different ask (same-ask groups merged), engineers' and users' work only."""
    rows, seen = [], set()
    members: dict[str, list] = {}
    for o in items:
        members.setdefault(group_key(o), []).append(o)
    for t in items:
        if t.id in seen or t.route in ("automate", "ai", "review", "skip"):
            continue
        group = [t] + [o for o in members.get(group_key(t), []) if o is not t]
        seen.update(o.id for o in group)
        customers = sorted({(o.customer or o.id) for o in group}, key=str.lower)
        paying = {(o.customer or o.id).lower() for o in group if o.paying}
        rows.append({
            "hawk": t.product, "ask": t.problem, "kind": t.kind_label, "kpi": t.kpi,
            "baselines": [o.baseline for o in group if o.baseline][:3],
            "customers": customers, "demand": len({c.lower() for c in customers}),
            "requests": [o.id for o in group], "label": t.label, "score": t.score,
            "route": t.route, "effort": t.effort, "impact": t.impact,
            "paying": len(paying), "severity": max(o.severity for o in group),
            "reach": "many" if any(o.reach == "many" for o in group) else "some",
            "votes": sum(o.votes for o in group), "goals": sorted({g for o in group for g in o.goals}),
            "at_risk": sum(1 for o in group if o.at_risk), "expert": any(o.expert for o in group),
            "decision": next((o.decision for o in group if o.decision), ""),
        })
    rows.sort(key=lambda r: (-r["score"], -r["demand"]))
    return rows


def _terms(text: str) -> list[str]:
    words = [w for w in re.findall(r"[a-z0-9][a-z0-9\-]+", guard.fold(text))
             if w not in _STOP and w not in GENERIC and len(w) > 2 and not w.isdigit()]
    return words + [f"{a} {b}" for a, b in zip(words, words[1:])]


def hidden(items, rules: dict, min_count: int = 2, top: int = 8) -> list[dict]:
    """Terms that repeat across requests the rules could not place (no Hawk or no problem type).
    Known product phrases are left out, so what is left is demand nobody is serving yet."""
    unclear = [t for t in items if (t.product == "Unsure" or t.kind == "other") and t.route not in ("review", "skip")]
    known = {p.lower() for ps in rules["products"].values() for p in ps}
    counts: Counter = Counter()
    where: dict[str, set] = {}
    for t in unclear:
        for term in set(_terms(t.text)):
            if term in known:
                continue
            counts[term] += 1
            where.setdefault(term, set()).add(t.id)
    by_id = {t.id: t for t in unclear}
    out: list[dict] = []
    # most requests first; on a tie a phrase before a single word, longer before shorter
    for term, n in sorted(counts.items(), key=lambda kv: (-kv[1], " " not in kv[0], -len(kv[0]), kv[0])):
        if n < min_count:
            break
        ids = where[term]
        same = next((o for o in out if set(o["requests"]) == ids), None)
        if same:  # same requests as a term already listed: show them as one cluster
            if not any(term in t2 or t2 in term for t2 in same["terms"]):
                same["terms"].append(term)
            continue
        # drop a term that only covers part of a cluster already listed
        if any(set(o["requests"]) > ids for o in out):
            continue
        customers = {(by_id[i].customer or i).lower() for i in ids}
        if len(customers) < min_count:  # one customer saying it twice is not hidden demand
            continue
        out.append({"term": term, "terms": [term], "count": n, "customers": len(customers),
                    "requests": sorted(ids, key=lambda x: (len(x), x))})
        if len(out) >= top:
            break
    return out


def kpi_for(text: str) -> dict | None:
    """A KPI from the library whose words appear in the text, with the problem it measures."""
    folded = guard.fold(text)
    best = max(KPI_LIBRARY, key=lambda k: len(hits(folded, k["phrases"])))
    return {"kpi": best["kpi"], "solves": best["solves"]} if hits(folded, best["phrases"]) else None


def themes(items, rules: dict, min_customers: int = 3, top: int = 6) -> list[dict]:
    """Problems that cut across areas and request types: phrases that at least `min_customers`
    different customers use, which no product or request-type rule names. Example: three teams
    in three areas all say they do something "by hand in Excel"."""
    known = {p.lower() for ps in rules["products"].values() for p in ps}
    known |= {p.lower() for k in rules["kinds"].values() if isinstance(k, dict) for p in k.get("phrases", [])}
    pool = [t for t in items if t.route not in ("review", "skip")]
    who: dict[str, set] = {}
    where: dict[str, set] = {}
    for t in pool:
        for term in set(_terms(t.text)):
            if " " not in term or term in known:
                continue  # phrases only: single words are too vague across a whole file
            who.setdefault(term, set()).add((t.customer or t.id).lower())
            where.setdefault(term, set()).add(t.id)
    out: list[dict] = []
    for term in sorted(who, key=lambda x: (-len(who[x]), -len(x), x)):
        if len(who[term]) < min_customers:
            break
        ids = where[term]
        same = next((o for o in out if set(o["requests"]) == ids or set(o["requests"]) > ids), None)
        if same:
            if set(same["requests"]) == ids and not any(term in t2 or t2 in term for t2 in same["terms"]):
                same["terms"].append(term)
            continue
        areas = sorted({t.product for t in pool if t.id in ids})
        out.append({"term": term, "terms": [term], "customers": len(who[term]), "count": len(ids),
                    "areas": areas, "requests": sorted(ids, key=lambda x: (len(x), x))})
        if len(out) >= top:
            break
    return out


def kpis(items, road: list[dict], hid: list[dict]) -> list[dict]:
    """KPIs worth tracking, ranked by how many customers they cover.
    Each says which problem it measures and whether it comes from a rule or is new (from hidden demand)."""
    out: dict[str, dict] = {}
    for r in road:
        if r["kpi"] == "Customers affected":
            continue  # the default for unclear asks: not a KPI worth tracking
        k = out.setdefault(r["kpi"], {"kpi": r["kpi"], "solves": r["kind"], "customers": set(), "asks": 0,
                                       "source": "rules"})
        k["customers"].update(c.lower() for c in r["customers"])
        k["asks"] += 1
    by_id = {t.id: t for t in items}
    for h in hid:
        text = " ".join(by_id[i].text for i in h["requests"] if i in by_id)
        lib = kpi_for(text) or {"kpi": f"Requests about {h['term']} per month", "solves": "demand nobody serves yet"}
        name = f"{lib['kpi']} for {h['term']}"
        out[name] = {"kpi": name, "solves": lib["solves"],
                     "customers": {(by_id[i].customer or i).lower() for i in h["requests"] if i in by_id},
                     "asks": 1, "source": "new: from hidden demand"}
    rows = [{**v, "customers": len(v["customers"])} for v in out.values()]
    rows.sort(key=lambda v: (-v["customers"], v["source"] != "rules", v["kpi"]))
    return rows


def stale(items, rules: dict) -> list[dict]:
    """Requests asked once, at P3, and older than stale_days before the newest request: archive candidates,
    so the list does not just keep growing."""
    days = int(rules.get("stale_days", 90) or 0)
    dated = [(parse_date(t.date, _order(rules)), t) for t in items]
    dated = [(d, t) for d, t in dated if d]
    if not dated or days <= 0:
        return []
    newest = max(d for d, _ in dated)
    out = [{"id": t.id, "ask": t.problem, "age_days": (newest - d).days, "customer": t.customer}
           for d, t in dated
           if (newest - d).days > days and t.demand <= 1 and t.label == "P3" and t.route not in ("review", "experts")
           and not t.same_as and not t.decision]
    return sorted(out, key=lambda r: -r["age_days"])


def ask_first(items) -> list[dict]:
    """Asks to understand before building, with the questions to ask (one row per different ask)."""
    seen, out = set(), []
    for t in items:
        if t.route != "users" or group_key(t) in seen:
            continue
        seen.add(group_key(t))
        out.append({"id": t.id, "customer": t.customer, "ask": t.problem, "questions": t.questions})
    return out


def goals_summary(items, rules: dict) -> list[dict]:
    out = []
    for g in rules.get("goals", []):
        ts = [t for t in items if g["name"] in t.goals and t.route != "review"]
        out.append({"goal": g["name"], "requests": len(ts),
                    "customers": len({(t.customer or t.id).lower() for t in ts}),
                    "p1": sum(1 for t in ts if t.label == "P1")})
    return out


def savings(items, rules: dict) -> dict:
    minutes = {**DEFAULT_MINUTES, **(rules.get("minutes") or {})}
    by = {r: sum(1 for t in items if t.route == r) for r in ("automate", "ai")}
    total = sum(by[r] * float(minutes.get(r, 0)) for r in by)
    return {"automate": by["automate"], "ai": by["ai"], "minutes_each": {r: minutes[r] for r in by},
            "hours": round(total / 60, 1), "estimate": True}


_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d/%m/%Y", "%Y/%m/%d", "%m/%d/%Y", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M")


_MDY_FORMATS = ("%Y-%m-%d", "%m/%d/%Y", "%m-%d-%Y", "%Y/%m/%d", "%d/%m/%Y", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d %H:%M")


def _order(rules: dict | None) -> str:
    from .regions import get
    return get((rules or {}).get("region")).date_order


def parse_date(text: str, order: str = "dmy") -> date | None:
    """A date as the file gives it. order "mdy" (the US region) reads 04/05/2026 as 5 April."""
    s = (text or "").strip()
    if not s:
        return None
    s = s.replace("Z", "")[:19]
    for fmt in (_MDY_FORMATS if order == "mdy" else _DATE_FORMATS):
        try:
            return datetime.strptime(s, fmt).date()
        except ValueError:
            continue
    try:
        return datetime.strptime(s[:10], "%Y-%m-%d").date()
    except ValueError:
        return None


def trend(items, order: str = "dmy") -> list[dict]:
    """Requests per ISO week, for requests with a date the tool can read."""
    weeks: Counter = Counter()
    for t in items:
        d = parse_date(t.date, order)
        if d:
            y, w, _ = d.isocalendar()
            weeks[f"{y}-W{w:02d}"] += 1
    return [{"week": k, "requests": weeks[k]} for k in sorted(weeks)]


def bucket(d: date, grain: str) -> str:
    """The period a date falls in: day 2026-11-03, week 2026-W45, month 2026-11, quarter 2026-Q4."""
    if grain == "day":
        return d.isoformat()
    if grain == "week":
        y, w, _ = d.isocalendar()
        return f"{y}-W{w:02d}"
    if grain == "month":
        return f"{d.year}-{d.month:02d}"
    return f"{d.year}-Q{(d.month - 1) // 3 + 1}"


WINDOWS = [("7d", "Last 7 days", 7, "day"), ("30d", "Last 30 days", 30, "week"),
           ("90d", "Last 90 days", 90, "week"), ("all", "All time", None, "")]


def periods(items, rules: dict) -> dict:
    """The same output, cut by duration: last 7, 30 and 90 days, and all time.

    Windows end on the newest date in the file, not today, so an old export still reads well.
    Requests with no readable date only count under "All time".
    """
    order = _order(rules)
    dated = [(t, parse_date(t.date, order)) for t in items]
    days = [d for _, d in dated if d]
    if not days:
        return {"anchor": "", "windows": [{"key": "all", "name": "All time", "grain": "", "series": [],
                                           **_window_stats(items, rules)}]}
    end = max(days)
    span = (end - min(days)).days
    out = []
    for key, name, n, grain in WINDOWS:
        if n is None:
            grain = "month" if span > 120 else "week"
            sub = items
        else:
            if span < n // 3 and key != "7d":
                continue  # the file covers too little time for this window to add anything
            sub = [t for t, d in dated if d and (end - d).days < n]
        series: dict = {}
        for t in sub:
            d = parse_date(t.date, order)
            if not d:
                continue
            k = bucket(d, grain)
            row = series.setdefault(k, {"period": k, "P1": 0, "P2": 0, "P3": 0, "requests": 0})
            row[t.label] = row.get(t.label, 0) + 1
            row["requests"] += 1
        if n is not None:  # show every period in the window, empty ones too, so the time axis is honest
            step = 1 if grain == "day" else 7
            for i in range(0, n, step):
                k = bucket(end - timedelta(days=i), grain)
                series.setdefault(k, {"period": k, "P1": 0, "P2": 0, "P3": 0, "requests": 0})
        out.append({"key": key, "name": name, "grain": grain,
                    "series": [series[k] for k in sorted(series)], **_window_stats(sub, rules)})
    return {"anchor": end.isoformat(), "windows": out}


def _window_stats(sub, rules: dict) -> dict:
    lanes = Counter(t.lane for t in sub)
    labels = Counter(t.label for t in sub)
    road = roadmap(sub)
    return {"requests": len(sub), "P1": labels.get("P1", 0), "P2": labels.get("P2", 0), "P3": labels.get("P3", 0),
            "routine": lanes.get("routine", 0), "creative": lanes.get("creative", 0), "held": lanes.get("held", 0),
            "hours": savings(sub, rules)["hours"], "asks": len(road),
            "top": [{"hawk": r["hawk"], "ask": r["ask"], "label": r["label"], "score": r["score"],
                     "demand": r["demand"], "kpi": r["kpi"]} for r in road[:5]]}


def build(items, rules: dict) -> dict:
    by_hawk: Counter = Counter(t.product for t in items if t.route not in ("review", "skip"))
    road, hid, th = roadmap(items), hidden(items, rules), themes(items, rules)
    return {"roadmap": road, "hidden": hid, "themes": th, "savings": savings(items, rules),
            "trend": trend(items, _order(rules)), "by_hawk": dict(by_hawk.most_common()),
            "kpis": kpis(items, road, hid + [t for t in th if not any(set(t["requests"]) == set(h["requests"]) for h in hid)]), "stale": stale(items, rules), "ask_first": ask_first(items),
            "goals": goals_summary(items, rules), "area_label": rules.get("area_label", "Hawk"),
            "periods": periods(items, rules)}
