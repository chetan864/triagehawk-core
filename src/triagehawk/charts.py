"""Lego block 10, charts: small SVG charts drawn in Python, so pages stay JavaScript-free.

Every chart picks the shape that fits its data:
  * donut      - parts of one whole (routine vs creative, P1/P2/P3 split)
  * hbars      - counts to compare across many names (requests per Hawk, per route)
  * stacked    - counts over time split by priority (requests per week or month)
  * line       - one rate over time (share of P1, hours saved)
  * decision   - the conclusion chart: every ask placed by impact and effort, so the
                 quadrant it lands in says what to do with it

All text is escaped. Colours are fixed per meaning, so P1 is the same red everywhere.
"""
from __future__ import annotations

import html
import math

COLORS = {"P1": "#cf222e", "P2": "#d4a72c", "P3": "#8c959f",
          "routine": "#1a7f37", "creative": "#257de0", "held": "#191919", "skip": "#bfc5cc",
          "do": "#1a7f37", "plan": "#257de0", "quick": "#d4a72c", "drop": "#8c959f"}
PALETTE = ["#257de0", "#1a7f37", "#d4a72c", "#cf222e", "#8250df", "#0e8a8a", "#bc4c00", "#8c959f"]


def _e(x) -> str:
    return html.escape("" if x is None else str(x), quote=True)


def donut(parts: list[tuple[str, int, str]], title: str, size: int = 150) -> str:
    """parts: (label, count, colour). Returns an SVG donut with an HTML legend beside it."""
    parts = [p for p in parts if p[1] > 0]
    total = sum(p[1] for p in parts)
    if not total:
        return "<p class='why'>Nothing yet.</p>"
    r, c = 52, size / 2
    circ = 2 * math.pi * r
    off = 0.0
    arcs = []
    for label, n, col in parts:
        frac = n / total
        arcs.append(f"<circle cx='{c}' cy='{c}' r='{r}' fill='none' stroke='{col}' stroke-width='22' "
                    f"stroke-dasharray='{frac * circ:.2f} {circ:.2f}' stroke-dashoffset='{-off * circ:.2f}' "
                    f"transform='rotate(-90 {c} {c})'><title>{_e(label)}: {n} ({round(100 * frac)}%)</title></circle>")
        off += frac
    svg = (f"<svg class='donut' viewBox='0 0 {size} {size}' width='{size}' height='{size}' role='img' "
           f"aria-label='{_e(title)}'>{''.join(arcs)}"
           f"<text x='{c}' y='{c - 2}' text-anchor='middle' class='big'>{total}</text>"
           f"<text x='{c}' y='{c + 16}' text-anchor='middle'>total</text></svg>")
    legend = "".join(f"<li><i style='background:{col}'></i>{_e(label)} <b>{n}</b> "
                     f"<span class='why'>{round(100 * n / total)}%</span></li>" for label, n, col in parts)
    return f"<div class='pie'>{svg}<ul class='legend'>{legend}</ul></div>"


def stacked(periods: list[dict], keys: list[str], title: str, w: int = 640, h: int = 200,
            names: dict | None = None) -> str:
    """periods: [{'period': '2026-W45', 'P1': 2, 'P2': 1, ...}]. Bars stacked by keys."""
    if not periods:
        return "<p class='why'>Add a date column to see this over time.</p>"
    pad, bottom = 28, 34
    top = max(sum(p.get(k, 0) for k in keys) for p in periods) or 1
    step = (w - 2 * pad) / len(periods)
    bw = max(6, min(46, step - 8))
    parts = [f"<line x1='{pad}' y1='{h - bottom}' x2='{w - pad}' y2='{h - bottom}'/>"]
    for i, p in enumerate(periods):
        x = pad + i * step + (step - bw) / 2
        y = h - bottom
        tot = 0
        for k in keys:
            n = p.get(k, 0)
            if not n:
                continue
            bh = (h - bottom - pad) * n / top
            y -= bh
            tot += n
            parts.append(f"<rect x='{x:.1f}' y='{y:.1f}' width='{bw:.1f}' height='{bh:.1f}' "
                         f"style='fill:{COLORS.get(k, '#257de0')}'><title>{_e(p['period'])} {_e(k)}: {n}</title></rect>")
        label = str(p["period"])
        short = label[5:] if len(label) > 7 else label
        parts.append(f"<text x='{x + bw / 2:.1f}' y='{h - 14}' text-anchor='middle'>{_e(short)}</text>")
        parts.append(f"<text x='{x + bw / 2:.1f}' y='{y - 4:.1f}' text-anchor='middle'>{tot}</text>")
    names = names or {}
    legend = "".join(f"<li><i style='background:{COLORS.get(k, '#257de0')}'></i>{_e(names.get(k, k))}</li>" for k in keys)
    return (f"<svg viewBox='0 0 {w} {h}' width='100%' role='img' aria-label='{_e(title)}'>{''.join(parts)}</svg>"
            f"<ul class='legend row'>{legend}</ul>")


def line(points: list[tuple[str, float]], title: str, unit: str = "", w: int = 640, h: int = 180) -> str:
    """One value over time, with each point labelled."""
    if not points:
        return "<p class='why'>Nothing over time yet.</p>"
    pad, bottom = 32, 34
    top = max(v for _, v in points) or 1
    n = len(points)
    step = (w - 2 * pad) / max(1, n - 1) if n > 1 else 0
    xy = [(pad + i * step if n > 1 else w / 2, h - bottom - (h - bottom - pad) * v / top) for i, (_, v) in enumerate(points)]
    path = " ".join(f"{'M' if i == 0 else 'L'}{x:.1f},{y:.1f}" for i, (x, y) in enumerate(xy))
    parts = [f"<line x1='{pad}' y1='{h - bottom}' x2='{w - pad}' y2='{h - bottom}'/>",
             f"<path d='{path}' fill='none' stroke='#257de0' stroke-width='2.5'/>"]
    for (lab, v), (x, y) in zip(points, xy):
        shown = f"{v:g}{unit}"
        parts.append(f"<circle cx='{x:.1f}' cy='{y:.1f}' r='4' fill='#257de0'><title>{_e(lab)}: {_e(shown)}</title></circle>")
        parts.append(f"<text x='{x:.1f}' y='{y - 8:.1f}' text-anchor='middle'>{_e(shown)}</text>")
        short = str(lab)[5:] if len(str(lab)) > 7 else str(lab)
        parts.append(f"<text x='{x:.1f}' y='{h - 14}' text-anchor='middle'>{_e(short)}</text>")
    return f"<svg viewBox='0 0 {w} {h}' width='100%' role='img' aria-label='{_e(title)}'>{''.join(parts)}</svg>"


ZONES = [
    ("do", "Do first", "high impact, small effort"),
    ("plan", "Plan as a project", "high impact, big effort"),
    ("quick", "Quick fixes", "lower impact, small effort"),
    ("drop", "Rethink or drop", "lower impact, big effort"),
]


def zone(impact: int, effort: int) -> str:
    high = impact >= 6
    small = effort <= 3
    return {(True, True): "do", (True, False): "plan", (False, True): "quick", (False, False): "drop"}[(high, small)]


def decision(asks: list[dict], w: int = 640, h: int = 380) -> str:
    """The conclusion chart. asks: roadmap rows with impact, effort, label, demand.

    x = effort (1 small, 3 medium, 8 big), y = impact (1-10). Bubble size = how many different
    customers asked. The number on each bubble is the row in 'What to build next'.
    """
    if not asks:
        return "<p class='why'>No feature asks to place yet.</p>"
    pad, bottom, left = 24, 40, 44
    xs = {1: 0.17, 3: 0.5, 8: 0.83}
    pw, ph = w - left - pad, h - bottom - pad
    midx = left + pw * 0.665
    midy = pad + ph * (1 - 5.5 / 10)
    parts = [
        f"<rect x='{left}' y='{pad}' width='{midx - left:.1f}' height='{midy - pad:.1f}' class='z do'/>",
        f"<rect x='{midx:.1f}' y='{pad}' width='{left + pw - midx:.1f}' height='{midy - pad:.1f}' class='z plan'/>",
        f"<rect x='{left}' y='{midy:.1f}' width='{midx - left:.1f}' height='{pad + ph - midy:.1f}' class='z quick'/>",
        f"<rect x='{midx:.1f}' y='{midy:.1f}' width='{left + pw - midx:.1f}' height='{pad + ph - midy:.1f}' class='z drop'/>",
        f"<text x='{left + 8}' y='{pad + 18}' class='zl'>Do first</text>",
        f"<text x='{midx + 8:.1f}' y='{pad + 18}' class='zl'>Plan as a project</text>",
        f"<text x='{left + 8}' y='{pad + ph - 8:.1f}' class='zl'>Quick fixes</text>",
        f"<text x='{midx + 8:.1f}' y='{pad + ph - 8:.1f}' class='zl'>Rethink or drop</text>",
        f"<line x1='{left}' y1='{pad + ph}' x2='{left + pw}' y2='{pad + ph}'/>",
        f"<line x1='{left}' y1='{pad}' x2='{left}' y2='{pad + ph}'/>",
    ]
    for e, name in ((1, "small"), (3, "medium"), (8, "big")):
        parts.append(f"<text x='{left + pw * xs[e]:.1f}' y='{h - 20}' text-anchor='middle'>{name} effort</text>")
    for v in (1, 5, 10):
        parts.append(f"<text x='{left - 8}' y='{pad + ph * (1 - v / 10) + 4:.1f}' text-anchor='end'>{v}</text>")
    parts.append(f"<text x='{left - 30}' y='{pad + ph / 2:.1f}' transform='rotate(-90 {left - 30} {pad + ph / 2:.1f})' "
                 f"text-anchor='middle'>impact</text>")
    seen: dict = {}
    for i, a in enumerate(asks, 1):
        eff = a.get("effort", 3)
        eff = eff if eff in xs else (1 if eff < 2 else 3 if eff < 6 else 8)
        imp = max(1, min(10, int(a.get("impact", 1))))
        k = (eff, imp)
        j = seen.get(k, 0)
        seen[k] = j + 1
        dx = ((j % 5) - 2) * 15  # spread asks that land on the same spot
        dy = (j // 5) * 14
        x = left + pw * xs[eff] + dx
        y = pad + ph * (1 - imp / 10) + dy
        rad = 7 + min(4, int(a.get("demand", 1))) * 2
        col = COLORS.get(a.get("label", "P3"), "#8c959f")
        parts.append(f"<g><circle cx='{x:.1f}' cy='{y:.1f}' r='{rad}' style='fill:{col}' class='dot'>"
                     f"<title>{i}. {_e(a.get('label'))} · {_e(a.get('hawk'))}: {_e(a.get('ask', '')[:120])} "
                     f"(impact {imp}, effort {eff}, {a.get('demand', 1)} customers)</title></circle>"
                     f"<text x='{x:.1f}' y='{y + 4:.1f}' text-anchor='middle' class='dn'>{i}</text></g>")
    return f"<svg class='dec' viewBox='0 0 {w} {h}' width='100%' role='img' aria-label='Asks by impact and effort'>{''.join(parts)}</svg>"


def conclusion(asks: list[dict]) -> list[dict]:
    """What the decision chart says, zone by zone, in words."""
    out = []
    for key, name, what in ZONES:
        rows = [(i, a) for i, a in enumerate(asks, 1) if zone(int(a.get("impact", 1)), int(a.get("effort", 3))) == key]
        out.append({"zone": key, "name": name, "what": what, "count": len(rows),
                    "rows": [i for i, _ in rows], "customers": sum(int(a.get("demand", 1)) for _, a in rows)})
    return out


CSS = """.pie{display:flex;gap:16px;align-items:center;flex-wrap:wrap}.pie svg text{font-size:12px}
.pie svg text.big,svg text.big{font-size:26px;font-weight:700;fill:var(--fg)}
.legend{list-style:none;margin:0;padding:0;display:grid;gap:4px;font-size:14px}.legend.row{display:flex;flex-wrap:wrap;gap:6px 16px;margin-top:4px}
.legend i{display:inline-block;width:11px;height:11px;border-radius:3px;margin-right:6px;vertical-align:-1px}
svg.dec .z{stroke:none}svg.dec .z.do{fill:#2da44e22}svg.dec .z.plan{fill:#257de01c}svg.dec .z.quick{fill:#d4a72c1f}svg.dec .z.drop{fill:#8c959f1c}
svg.dec .zl{font-weight:700;fill:var(--fg)}svg.dec .dn{fill:#fff;font-size:11px;font-weight:700}svg.dec .dot{stroke:var(--bg);stroke-width:2}
.tabs{margin-top:10px}.tabs>input{position:absolute;opacity:0;pointer-events:none}
.tabs>label{display:inline-block;padding:6px 14px;border:1px solid var(--line);border-radius:16px;margin:0 6px 6px 0;cursor:pointer;font-weight:600;font-size:14px}
.tabs>input:checked+label{background:var(--fg);color:var(--bg);border-color:var(--fg)}
.tabs>input:focus-visible+label{outline:2px solid var(--bar);outline-offset:2px}
.pane{display:none;margin-top:8px}"""
