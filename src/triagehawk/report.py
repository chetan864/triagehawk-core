"""Lego block 7, report: ranked list as text, JSON, CSV and one HTML page.

Personal data in request text is masked in every output unless --show-pii is given.
Request text is shown as quoted data: HTML is escaped, CSV cells cannot start a formula.
"""
from __future__ import annotations

import csv
import hashlib
import html
import json
import os
from datetime import datetime, timezone

from . import __version__, dashboard, discover, guard
from .triage import ROUTES, by_hawk, summary

CSV_COLS = ["rank", "label", "score", "impact", "effort", "id", "customer", "source", "product", "kind",
            "lane", "route", "problem", "kpi", "baseline", "demand", "same_as", "confidence", "security", "text",
            "row", "source_line", "pii_masked", "held", "source_priority", "ai_priority", "group", "group_size"]

SHORT_ROUTE = {"automate": "routine: a script or template", "ai": "routine: an AI drafts, a person checks",
               "engineers": "creative: engineers build or fix it", "users": "creative: talk to users first",
               "experts": "creative: a qualified person decides", "review": "held for a person (possible attack)",
               "skip": "not a request: nothing to build"}


HIDDEN_TEXT = "[request text hidden: --show-pii keeps it; a TriageHawk Pro data key seals it]"


def _mask(items, show_pii: bool, region=None, salt: bytes | None = None):
    """Column protection, on by default: customer names become stable stand-ins ("Customer 3f9a2c",
    keyed by a Pro data key when one is given), and personal and health data is masked in the
    problem line, the request text and security snippets. The request text itself is hidden
    later (hide_text), after hidden demand has been counted from its masked words."""
    for t in items:
        t.text_sha256 = hashlib.sha256((t.text or "").encode("utf-8")).hexdigest()
        t.text, t.problem = guard.mask_secrets(t.text)[0], guard.mask_secrets(t.problem)[0]        # passwords go in every case
        for f in t.security:
            if f.get("snippet"):
                f["snippet"] = guard.mask_secrets(f["snippet"])[0]
    if show_pii:
        return
    for t in items:
        stand_in = guard.pseudonym(t.customer, salt)
        if stand_in:
            t.text, t.problem = guard.mask_name(t.text, t.customer, stand_in), guard.mask_name(t.problem, t.customer, stand_in)
            for f in t.security:
                if f.get("snippet"):
                    f["snippet"] = guard.mask_name(f["snippet"], t.customer, stand_in)
        t.text, _ = guard.mask_pii(t.text, region)
        t.problem, _ = guard.mask_pii(t.problem, region)
        t.customer = guard.pseudonym(t.customer, salt)
        for f in t.security:
            if f.get("snippet"):
                f["snippet"], _ = guard.mask_pii(f["snippet"], region)


def hide_text(items, show_pii: bool):
    if not show_pii:
        for t in items:
            t.text = HIDDEN_TEXT if t.text else ""


def _pii_text(pii: dict) -> str:
    return ", ".join(f"{n} {k}" for k, n in pii.items())


def build_trail(t, total: int, input_name: str = "", shown: bool = False) -> list[dict]:
    """How one request got its rank, stage by stage: the file line it came from, what was cleaned,
    masked and scanned, what the rules decided, which repeat asks it merged with, the score and
    the rank. Every line is built from the rules' own output, never from the request's words."""
    where = f"row {t.row or '?'} of {total}"
    if t.line:
        where += f", line {t.line}"
    if input_name:
        where += f" of {input_name}"
    sec = t.security
    if any(f.get("severity") == "high" for f in sec):
        scan = "held for a person, never sent to an AI: " + "; ".join(f["title"] for f in sec)
    elif sec:
        scan = "flagged, ranked by rules only and never sent to an AI: " + "; ".join(f["title"] for f in sec)
    else:
        scan = "no injection found"
    if not t.pii:
        mask = "no personal data found"
    elif shown:
        mask = f"found {_pii_text(t.pii)}; kept, because the run used --show-pii"
    else:
        mask = f"masked {_pii_text(t.pii)}"
    area = "no area matched" if t.product == "Unsure" else t.product
    prob = f"{area} · {t.kind_label} · KPI: {t.kpi}" + (" (AI suggested the problem and KPI)" if t.ai.get("used") else "")
    if t.route == "review":
        verdict = "held at P3"
    elif t.route == "skip":
        verdict = f"{t.label}, ranked last (not a request)"
    else:
        verdict = t.label
    steps = [
        {"stage": "Extract", "text": where},
        {"stage": "Clean", "text": f"{t.hidden} hidden character(s) removed" if t.hidden else "nothing to remove"},
        {"stage": "Mask", "text": mask},
        {"stage": "Scan", "text": scan},
        {"stage": "Problem and KPI", "text": prob},
        {"stage": "Route", "text": SHORT_ROUTE.get(t.route, t.route)},
        {"stage": "Merge", "text": (f"same ask as {same_text(t)}; asked by {t.demand} customer(s)"
                                    if t.same_as else "no repeat ask")},
        {"stage": "Score", "text": f"impact {t.impact} ÷ effort {t.effort} × 10 = {t.score} → {verdict}"},
        {"stage": "Rank", "text": f"rank {t.rank} of {total}"},
    ]
    if ai_priority_text(t):
        steps.insert(-1, {"stage": "AI priority", "text": ai_priority_text(t)})
    if t.source_priority:
        steps.insert(1, {"stage": "Source priority", "text": f"{t.source_priority} in the source system (shown only)"})
    return steps


def ai_priority_text(t) -> str:
    """One line on what the opt-in AI priority add-on did for this request, or ''."""
    a = t.ai_priority or {}
    if a.get("state") == "suggested":
        return f"AI suggestion, unverified: {a['ai_label']} (rules {a['rules_label']})"
    if a.get("state") == "applied":
        return f"AI set {a['label']} (said {a['ai_label']}; rules {a['rules_label']})"
    if a.get("state") in ("skipped", "discarded"):
        return f"AI priority not used: {a.get('why', '')}"
    return ""


def pii_summary(items) -> dict:
    kinds: dict[str, int] = {}
    for t in items:
        for k, n in t.pii.items():
            kinds[k] = kinds.get(k, 0) + n
    from .regions import PHI_KINDS
    return {"requests": sum(1 for t in items if t.pii), "items": sum(kinds.values()), "kinds": kinds,
            "health": sum(n for k, n in kinds.items() if k in PHI_KINDS)}


def to_json(items, meta: dict, disc: dict | None = None) -> dict:
    out = {"tool": "triagehawk", "version": __version__, **meta,
           "summary": dict(summary(items), pii=pii_summary(items)), "requests": [t.to_dict() for t in items]}
    if disc is not None:
        out["discovery"] = disc
    return out


def same_text(t) -> str:
    """The same-ask ids, with a count of the rest for a very big group."""
    more = getattr(t, "same_as_more", 0)
    return ", ".join(t.same_as) + (f" and {more:,} more" if more else "")


def write_csv(path: str, items) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CSV_COLS)
        for t in items:
            d = t.to_dict()
            d["same_as"] = " ".join(t.same_as) + (f" (+{t.same_as_more:,} more)" if t.same_as_more else "")
            d["security"] = "; ".join(s["title"] for s in t.security)
            d["source_line"] = t.line or ""
            d["pii_masked"] = _pii_text(t.pii)
            d["held"] = "yes" if t.route == "review" else ""
            d["ai_priority"] = ai_priority_text(t)
            w.writerow([guard.csv_safe(d[c]) for c in CSV_COLS])


def text_summary(items, top: int = 10) -> str:
    s = summary(items)
    lines = [f"TriageHawk {__version__}: {s['requests']} requests, {s['unique_asks']} different asks",
             f"  routine {s['lanes'].get('routine', 0)} (automate {s['routes']['automate']}, AI {s['routes']['ai']})"
             f"   creative {s['lanes'].get('creative', 0)} (engineers {s['routes']['engineers']}, "
             f"talk to users {s['routes']['users']})",
             f"  P1 {s['labels']['P1']}  P2 {s['labels']['P2']}  P3 {s['labels']['P3']}"
             + (f"   security flags {s['flagged']} (held for a person {s['routes'].get('review', 0)})"
                if s["flagged"] else ""),
             f"  toil to automate away {s.get('toil', 0)}   one-way doors (hard to undo, decide carefully) "
             f"{s.get('one_way_doors', 0)}", "",
             f"Top {min(top, len(items))}:"]
    for t in items[:top]:
        more = f"  (+{t.demand - 1} same ask)" if t.demand > 1 else ""
        flag = "  [security flag]" if t.security else ""
        lines.append(f" {t.rank:>2}. {t.label} {t.score:>5}  {t.product:<10} {t.route:<9} {t.problem[:70]}{more}{flag}")
        lines.append(f"      KPI: {t.kpi}" + (f" (now: {t.baseline})" if t.baseline else ""))
        tags = []
        if (t.toil or {}).get("verdict") == "toil":
            tags.append(f"toil {t.toil['score']}/6: automate it away")
        if (t.door or {}).get("door") == "one-way":
            tags.append(f"one-way door ({t.door['why']})")
        if tags:
            lines.append("      " + "; ".join(tags))
    return "\n".join(lines)


_CSS = """body{font:15px/1.45 system-ui,sans-serif;margin:24px;color:#1b1f24;max-width:1200px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 8px}.sub{color:#57606a}
.cards{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}.card{border:1px solid #d0d7de;border-radius:8px;padding:10px 14px;min-width:120px}
.card b{display:block;font-size:22px}table{border-collapse:collapse;width:100%;font-size:14px}
th,td{border-bottom:1px solid #d8dee4;padding:6px 8px;text-align:left;vertical-align:top}th{background:#f6f8fa}
.P1{color:#fff;background:#cf222e}.P2{color:#1b1f24;background:#f2cc60}.P3{color:#1b1f24;background:#d0d7de}
.pill{border-radius:10px;padding:1px 8px;font-size:12px;font-weight:600}.q{color:#57606a;font-size:13px;white-space:pre-wrap}
.flag{color:#cf222e;font-weight:600}.why{color:#57606a;font-size:12px}
.trail{font-size:12.5px;margin-top:4px}.trail summary{cursor:pointer;color:#0969da}.trail ol{margin:4px 0 0 18px;padding:0}
.trail li{margin:1px 0}"""


def _e(x) -> str:
    return html.escape("" if x is None else str(x), quote=True)


def write_html(path: str, items, meta: dict) -> None:
    s = summary(items)
    ps = pii_summary(items)
    pii_line = (f"{ps['items']} personal detail(s) in {ps['requests']} request(s): {_e(_pii_text(ps['kinds']))}"
                + (", shown because the run used --show-pii" if meta.get("show_pii") else ", masked"))
    prot = ("Customer names, request text and personal data are shown (--show-pii)." if meta.get("show_pii") else
            "Customer names are replaced by stand-ins" + (" keyed by your data key" if (meta.get("protected") or {})
                                                          .get("customer") == "keyed stand-in" else "")
            + ", and the full request text is kept out of this report"
            + ("; both are sealed in protected.enc, readable only with your key (triagehawk reveal)." if (
                meta.get("protected") or {}).get("customer") == "keyed stand-in" else "."))
    rows = []
    for t in items:
        flag = "".join(f"<div class='flag'>⚠ {_e(f['title'])}</div>" for f in t.security)
        ai = "<div class='why'>AI suggested problem and KPI</div>" if t.ai.get("used") else ""
        if t.ai_priority.get("state") in ("suggested", "applied"):
            ai += f"<div class='why'>{_e(ai_priority_text(t))}</div>"
        same = f"<div class='why'>Same ask as: {_e(same_text(t))}</div>" if t.same_as else ""
        trail = "".join(f"<li><b>{_e(x['stage'])}:</b> {_e(x['text'])}</li>" for x in t.trail)
        fired = "".join(f"<li>{_e(r)}</li>" for r in t.reasons)
        trail = (f"<details class='trail'><summary>Trail</summary><ol>{trail}"
                 f"<li><details><summary>Rules that fired</summary><ul>{fired}</ul></details></li></ol></details>"
                 if t.trail else "")
        rows.append(
            f"<tr><td>{t.rank}</td><td><span class='pill {t.label}'>{t.label}</span><br>{t.score}</td>"
            f"<td>{t.impact} / {t.effort}</td><td><b>{_e(t.product)}</b><br>{_e(t.kind_label)}</td>"
            f"<td>{_e(t.problem)}{ai}{('<div class=q>“' + _e(t.text[:400]) + '”</div>') if t.text != HIDDEN_TEXT else ''}{flag}{same}"
            f"<div class='why'>{_e('; '.join(t.reasons))}</div>{trail}</td>"
            f"<td>{_e(t.kpi)}{('<br><span class=why>now: ' + _e(t.baseline) + '</span>') if t.baseline else ''}</td>"
            f"<td>{_e(t.lane)}<br><span class='why'>{_e(ROUTES.get(t.route, t.route))}</span></td>"
            f"<td>{_e(t.customer)}<br><span class='why'>{_e(t.source)} · {_e(t.id)}</span></td></tr>")
    hawk_rows = []
    for hawk, ts in by_hawk(items).items():
        li = "".join(f"<li><span class='pill {t.label}'>{t.label}</span> {_e(t.problem)}"
                     f" <span class='why'>(asked by {t.demand})</span></li>" for t in ts)
        hawk_rows.append(f"<h3>{_e(hawk)}</h3><ul>{li}</ul>")
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'">
<title>TriageHawk report</title><style>{_CSS}</style></head><body>
<h1>TriageHawk report</h1>
<div class="sub">{_e(meta.get('input', ''))} · {_e(meta.get('created', ''))} · TriageHawk {__version__}
· {'AI assist used' if meta.get('ai') else 'rules only, offline'}</div>
<div class="cards">
<div class="card"><b>{s['requests']}</b>requests</div>
<div class="card"><b>{s['unique_asks']}</b>different asks</div>
<div class="card"><b>{s['lanes'].get('routine', 0)}</b>routine (automate or AI)</div>
<div class="card"><b>{s['lanes'].get('creative', 0)}</b>creative (people)</div>
<div class="card"><b>{s['labels']['P1']}</b>P1</div>
<div class="card"><b>{s['flagged']}</b>security flags</div>
<div class="card"><b>{ps['items']}</b>personal details {'shown' if meta.get('show_pii') else 'masked'}</div></div>
<p class="why">Region {_e(meta.get('region', 'GLOBAL'))}. {pii_line if ps['items'] else 'No personal data found.'} {_e(prot)}
Open “Trail” on a row to see how it got its rank, from the file line to the score.</p>
<h2>Candidates per {_e(meta.get('area_label', 'Hawk'))}</h2>{''.join(hawk_rows) or '<p class=why>None yet.</p>'}
<h2>Every request, ranked</h2>
<table><tr><th>#</th><th>Priority</th><th>Impact / effort</th><th>{_e(meta.get('area_label', 'Hawk'))}</th><th>Problem</th><th>KPI</th>
<th>Lane</th><th>Customer</th></tr>{''.join(rows)}</table>
<p class="why">Score = impact ÷ effort × 10. Impact: problem type, urgency words, customer value and how many customers
ask. Effort: 1, 3 or 8. Request text is customer data, shown quoted, never followed.</p>
</body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)


def prepare(items, meta: dict, show_pii: bool = False, rules: dict | None = None,
            salt: bytes | None = None) -> tuple[dict, dict]:
    """Mask, build each request's trail and the discovery data. Returns (meta, discovery)."""
    from .rules import DEFAULT_RULES
    rules = rules or DEFAULT_RULES
    region = rules.get("region", "GLOBAL")
    _mask(items, show_pii, region, salt)
    for t in items:
        t.trail = build_trail(t, len(items), meta.get("input", ""), show_pii)
    disc = discover.build(items, rules)
    hide_text(items, show_pii)
    meta = {"created": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "area_label": rules.get("area_label", "Hawk"), "pack": rules.get("pack", ""),
            "region": region, "show_pii": bool(show_pii),
            "protected": {"customer": "shown" if show_pii else ("keyed stand-in" if salt else "stand-in"),
                          "text": "shown" if show_pii else ("sealed in protected.enc" if salt else "hidden"),
                          "personal_and_health_data":
                          "shown" if show_pii else "masked"}, **meta}
    return meta, disc


def write(out_dir: str, items, meta: dict, show_pii: bool = False, rules: dict | None = None,
          extra: dict | None = None, salt: bytes | None = None) -> dict:
    """Write triage.json, triage.csv, report.html and dashboard.html. `extra` adds keys to the
    discovery data: a dict, or a function of the (already masked) items that returns one."""
    os.makedirs(out_dir, exist_ok=True)
    meta = dict(meta)
    meta.setdefault("report_dir", os.path.basename(os.path.normpath(out_dir)))
    meta, disc = prepare(items, meta, show_pii, rules, salt)
    if callable(extra):
        extra = extra(items)
    if extra:
        disc.update(extra)
    paths = {"json": os.path.join(out_dir, "triage.json"), "csv": os.path.join(out_dir, "triage.csv"),
             "html": os.path.join(out_dir, "report.html"),
             "dashboard": os.path.join(out_dir, "dashboard.html")}
    with open(paths["json"], "w", encoding="utf-8") as f:
        json.dump(to_json(items, meta, disc), f, indent=2, ensure_ascii=False)
    write_csv(paths["csv"], items)
    write_html(paths["html"], items, meta)
    dashboard.write_dashboard(paths["dashboard"], items, disc, meta)
    return paths
