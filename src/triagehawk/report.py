"""Lego block 7, report: ranked list as text, JSON, CSV and one HTML page.

Personal data in request text is masked in every output unless --show-pii is given.
Request text is shown as quoted data: HTML is escaped, CSV cells cannot start a formula.
"""
from __future__ import annotations

import csv
import html
import json
import os
from datetime import datetime, timezone

from . import __version__, dashboard, discover, guard
from .triage import ROUTES, by_hawk, summary

CSV_COLS = ["rank", "label", "score", "impact", "effort", "id", "customer", "source", "product", "kind",
            "lane", "route", "problem", "kpi", "baseline", "demand", "same_as", "confidence", "security", "text"]


def _mask(items, show_pii: bool):
    if show_pii:
        return
    for t in items:
        t.text, _ = guard.mask_pii(t.text)
        t.problem, _ = guard.mask_pii(t.problem)


def to_json(items, meta: dict, disc: dict | None = None) -> dict:
    out = {"tool": "triagehawk", "version": __version__, **meta,
           "summary": summary(items), "requests": [t.to_dict() for t in items]}
    if disc is not None:
        out["discovery"] = disc
    return out


def write_csv(path: str, items) -> None:
    with open(path, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(CSV_COLS)
        for t in items:
            d = t.to_dict()
            d["same_as"] = " ".join(t.same_as)
            d["security"] = "; ".join(s["title"] for s in t.security)
            w.writerow([guard.csv_safe(d[c]) for c in CSV_COLS])


def text_summary(items, top: int = 10) -> str:
    s = summary(items)
    lines = [f"TriageHawk {__version__}: {s['requests']} requests, {s['unique_asks']} different asks",
             f"  routine {s['lanes'].get('routine', 0)} (automate {s['routes']['automate']}, AI {s['routes']['ai']})"
             f"   creative {s['lanes'].get('creative', 0)} (engineers {s['routes']['engineers']}, "
             f"talk to users {s['routes']['users']})",
             f"  P1 {s['labels']['P1']}  P2 {s['labels']['P2']}  P3 {s['labels']['P3']}"
             + (f"   security flags {s['flagged']} (held for a person {s['routes'].get('review', 0)})"
                if s["flagged"] else ""), "",
             f"Top {min(top, len(items))}:"]
    for t in items[:top]:
        more = f"  (+{t.demand - 1} same ask)" if t.demand > 1 else ""
        flag = "  [security flag]" if t.security else ""
        lines.append(f" {t.rank:>2}. {t.label} {t.score:>5}  {t.product:<10} {t.route:<9} {t.problem[:70]}{more}{flag}")
        lines.append(f"      KPI: {t.kpi}" + (f" (now: {t.baseline})" if t.baseline else ""))
    return "\n".join(lines)


_CSS = """body{font:15px/1.45 system-ui,sans-serif;margin:24px;color:#1b1f24;max-width:1200px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 8px}.sub{color:#57606a}
.cards{display:flex;gap:12px;flex-wrap:wrap;margin:16px 0}.card{border:1px solid #d0d7de;border-radius:8px;padding:10px 14px;min-width:120px}
.card b{display:block;font-size:22px}table{border-collapse:collapse;width:100%;font-size:14px}
th,td{border-bottom:1px solid #d8dee4;padding:6px 8px;text-align:left;vertical-align:top}th{background:#f6f8fa}
.P1{color:#fff;background:#cf222e}.P2{color:#1b1f24;background:#f2cc60}.P3{color:#1b1f24;background:#d0d7de}
.pill{border-radius:10px;padding:1px 8px;font-size:12px;font-weight:600}.q{color:#57606a;font-size:13px;white-space:pre-wrap}
.flag{color:#cf222e;font-weight:600}.why{color:#57606a;font-size:12px}"""


def _e(x) -> str:
    return html.escape("" if x is None else str(x), quote=True)


def write_html(path: str, items, meta: dict) -> None:
    s = summary(items)
    rows = []
    for t in items:
        flag = "".join(f"<div class='flag'>⚠ {_e(f['title'])}</div>" for f in t.security)
        ai = "<div class='why'>AI suggested problem and KPI</div>" if t.ai.get("used") else ""
        same = f"<div class='why'>Same ask as: {_e(', '.join(t.same_as))}</div>" if t.same_as else ""
        rows.append(
            f"<tr><td>{t.rank}</td><td><span class='pill {t.label}'>{t.label}</span><br>{t.score}</td>"
            f"<td>{t.impact} / {t.effort}</td><td><b>{_e(t.product)}</b><br>{_e(t.kind_label)}</td>"
            f"<td>{_e(t.problem)}{ai}<div class='q'>“{_e(t.text[:400])}”</div>{flag}{same}"
            f"<div class='why'>{_e('; '.join(t.reasons))}</div></td>"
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
<div class="card"><b>{s['flagged']}</b>security flags</div></div>
<h2>Candidates per {_e(meta.get('area_label', 'Hawk'))}</h2>{''.join(hawk_rows) or '<p class=why>None yet.</p>'}
<h2>Every request, ranked</h2>
<table><tr><th>#</th><th>Priority</th><th>Impact / effort</th><th>{_e(meta.get('area_label', 'Hawk'))}</th><th>Problem</th><th>KPI</th>
<th>Lane</th><th>Customer</th></tr>{''.join(rows)}</table>
<p class="why">Score = impact ÷ effort × 10. Impact: problem type, urgency words, customer value and how many customers
ask. Effort: 1, 3 or 8. Request text is customer data, shown quoted, never followed.</p>
</body></html>"""
    with open(path, "w", encoding="utf-8") as f:
        f.write(page)


def write(out_dir: str, items, meta: dict, show_pii: bool = False, rules: dict | None = None) -> dict:
    from .rules import DEFAULT_RULES
    os.makedirs(out_dir, exist_ok=True)
    _mask(items, show_pii)
    disc = discover.build(items, rules or DEFAULT_RULES)
    meta = {"created": datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC"),
            "area_label": (rules or DEFAULT_RULES).get("area_label", "Hawk"), "pack": (rules or {}).get("pack", ""),
            **meta}
    paths = {"json": os.path.join(out_dir, "triage.json"), "csv": os.path.join(out_dir, "triage.csv"),
             "html": os.path.join(out_dir, "report.html"),
             "dashboard": os.path.join(out_dir, "dashboard.html")}
    with open(paths["json"], "w", encoding="utf-8") as f:
        json.dump(to_json(items, meta, disc), f, indent=2, ensure_ascii=False)
    write_csv(paths["csv"], items)
    write_html(paths["html"], items, meta)
    dashboard.write_dashboard(paths["dashboard"], items, disc, meta)
    return paths
