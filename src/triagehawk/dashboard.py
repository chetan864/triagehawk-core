"""Lego block 9, dashboard: one offline HTML page a product lead can open in a meeting.

What it answers, top to bottom:
  1. What should we build next, and which number proves it worked?   (roadmap + expected KPI)
  2. Which KPIs to track, including new ones found in the data       (KPIs)
  3. What are customers asking for that nothing serves yet?          (hidden demand)
  3. How much routine work can a script or an AI take?               (hours, an estimate)
  4. Where do requests go, per Hawk and per week?                    (bars)

Ask box (0.5): type a question ("what should we build next?", "r12", an area name) and get
an answer worked out from this report by rules (ask.py). The page's one small script only picks an
answer and writes it as plain text. No web fonts, no network: the Content-Security-Policy allows
only that script (by a one-time nonce) and blocks every connection (connect-src 'none'). Every bit
of request text is escaped. Hover a bar to see its number.
"""
from __future__ import annotations

import html
import secrets

from . import __version__, ask as ask_mod, charts, plugins
from .triage import ROUTES, summary

_CSS = """:root{--bg:#fff;--fg:#191919;--sub:#666;--line:#d8dee4;--panel:#f6f8fa;--bar:#257de0}
@media (prefers-color-scheme:dark){:root{--bg:#191919;--fg:#efefef;--sub:#9c9c9c;--line:#3a3a3a;--panel:#222;--bar:#338ced}}
body{font:15px/1.45 system-ui,sans-serif;margin:24px auto;padding:0 16px;color:var(--fg);background:var(--bg);max-width:1180px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:32px 0 6px}.sub,.why{color:var(--sub)}.why{font-size:12px}
.cards{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin:18px 0}
.card{border:1px solid var(--line);border-radius:8px;padding:10px 14px;background:var(--panel)}
.card b{display:block;font-size:26px;font-variant-numeric:tabular-nums}
table{border-collapse:collapse;width:100%;font-size:14px}th,td{border-bottom:1px solid var(--line);padding:6px 8px;text-align:left;vertical-align:top}
th{background:var(--panel);font-weight:600}td.n{text-align:right;font-variant-numeric:tabular-nums}
.pill{border-radius:10px;padding:1px 8px;font-size:12px;font-weight:600}
.P1{color:#fff;background:#cf222e}.P2{color:#191919;background:#f2cc60}.P3{color:#191919;background:#d0d7de}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(320px,1fr));gap:24px}
.bars div{display:grid;grid-template-columns:150px 1fr 40px;gap:8px;align-items:center;margin:4px 0;font-size:14px}
.bars span.b{height:12px;border-radius:0 4px 4px 0;background:var(--bar);display:block;min-width:2px}
.bars span.n{text-align:right;font-variant-numeric:tabular-nums}
.note{border-left:3px solid var(--bar);padding:6px 12px;background:var(--panel);margin:8px 0}
svg text{fill:var(--sub);font:12px system-ui,sans-serif}svg rect{fill:var(--bar)}svg line{stroke:var(--line)}
.concl{display:grid;grid-template-columns:minmax(0,1.5fr) minmax(0,1fr);gap:20px;align-items:start}
@media(max-width:820px){.concl{grid-template-columns:minmax(0,1fr)}}
.zone{border:1px solid var(--line);border-radius:8px;padding:8px 12px;margin-bottom:8px;background:var(--panel)}
.zone b{font-size:15px}.zone .n{float:right;font-size:20px;font-weight:700}
.wcards{display:grid;grid-template-columns:repeat(auto-fit,minmax(120px,1fr));gap:10px;margin:10px 0}
.wcards div{border:1px solid var(--line);border-radius:8px;padding:8px 12px}.wcards b{display:block;font-size:22px}
"""+charts.CSS


def _e(x) -> str:
    return html.escape("" if x is None else str(x), quote=True)


def _bars(pairs: list[tuple[str, int]], label_for=lambda k: k) -> str:
    if not pairs:
        return "<p class='why'>Nothing yet.</p>"
    top = max(n for _, n in pairs) or 1
    rows = "".join(
        f"<div title='{_e(label_for(k))}: {n}'><span>{_e(label_for(k))}</span>"
        f"<span class='b' style='width:{max(2, round(100 * n / top))}%'></span><span class='n'>{n}</span></div>"
        for k, n in pairs)
    return f"<div class='bars'>{rows}</div>"


def _trend_svg(trend: list[dict]) -> str:
    if not trend:
        return "<p class='why'>Add a date column to see requests per week.</p>"
    w, h, pad = 640, 180, 28
    top = max(t["requests"] for t in trend) or 1
    step = (w - 2 * pad) / len(trend)
    bw = max(6, step - 6)  # 6px gap between bars
    parts = [f"<line x1='{pad}' y1='{h - pad}' x2='{w - pad}' y2='{h - pad}'/>"]
    for i, t in enumerate(trend):
        bh = (h - 2 * pad) * t["requests"] / top
        x = pad + i * step + (step - bw) / 2
        y = h - pad - bh
        parts.append(f"<rect x='{x:.1f}' y='{y:.1f}' width='{bw:.1f}' height='{bh:.1f}' rx='3'>"
                     f"<title>{_e(t['week'])}: {t['requests']} requests</title></rect>")
        parts.append(f"<text x='{x + bw / 2:.1f}' y='{h - 10}' text-anchor='middle'>{_e(t['week'][5:])}</text>")
        parts.append(f"<text x='{x + bw / 2:.1f}' y='{y - 4:.1f}' text-anchor='middle'>{t['requests']}</text>")
    return (f"<svg viewBox='0 0 {w} {h}' width='100%' role='img' aria-label='Requests per week'>"
            + "".join(parts) + "</svg>")


def _facts(r: dict) -> str:
    bits = [f"severity {r['severity']}/5"]
    if r["customers"]:
        bits.append(f"{r['paying']} of {r['demand']} paying")
    if r["reach"] == "many":
        bits.append("many affected")
    if r["votes"]:
        bits.append(f"{r['votes']} votes")
    if r["at_risk"]:
        bits.append(f"{r['at_risk']} at risk of leaving")
    if r["goals"]:
        bits.append("goal: " + ", ".join(r["goals"]))
    return " · ".join(bits)


ZONE_ADVICE = {"do": "Build these next. They move a KPI for the least work.",
               "plan": "Worth doing, but big. Size them and put them on the roadmap.",
               "quick": "Small fixes. Batch them, or hand them to a script or an AI if they repeat.",
               "drop": "Big work for a small gain. Ask the customer again, or say no."}


def _conclusion(road: list[dict]) -> str:
    if not road:
        return "<p class='why'>No feature asks yet, so nothing to place.</p>"
    zones = charts.conclusion(road)
    side = "".join(
        f"<div class='zone'><span class='n'>{z['count']}</span><b>{_e(z['name'])}</b>"
        f" <span class='why'>{_e(z['what'])}</span><br>{_e(ZONE_ADVICE[z['zone']])}"
        f"{('<br><span class=why>Rows ' + _e(', '.join(map(str, z['rows']))) + ' · ' + str(z['customers']) + ' customers</span>') if z['rows'] else ''}</div>"
        for z in zones)
    do = zones[0]
    lead = (f"<div class='note'><b>Conclusion:</b> {do['count']} of {len(road)} asks land in “Do first”, backed by "
            f"{do['customers']} customers. Start with row 1"
            f"{' and the other “Do first” rows' if do['count'] > 1 else ''}, and track the KPI beside each one.</div>"
            if do["count"] else
            "<div class='note'><b>Conclusion:</b> nothing is both high impact and small effort. "
            "Pick from “Plan as a project”, and ask customers about the rest.</div>")
    return lead + f"<div class='concl'><div>{charts.decision(road)}</div><div>{side}</div></div>"


def _periods(per: dict) -> str:
    wins = per.get("windows", [])
    if not wins:
        return ""
    checked = wins[0]["key"] if len(wins) == 1 else (wins[1]["key"] if len(wins) > 2 else wins[0]["key"])
    inputs, panes, rules = [], [], []
    grain_name = {"day": "day", "week": "week", "month": "month", "quarter": "quarter", "": "period"}
    for w in wins:
        k = _e(w["key"])
        inputs.append(f"<input type='radio' name='win' id='win-{k}'{' checked' if w['key'] == checked else ''}>"
                      f"<label for='win-{k}'>{_e(w['name'])}</label>")
        rules.append(f"#win-{k}:checked~.pane-{k}{{display:block}}")
        top = "".join(f"<tr><td><span class='pill {_e(t['label'])}'>{_e(t['label'])}</span></td><td><b>{_e(t['hawk'])}</b> "
                      f"{_e(t['ask'])}</td><td>{_e(t['kpi'])}</td><td class='n'>{t['demand']}</td></tr>" for t in w["top"])
        panes.append(
            f"<div class='pane pane-{k}'><div class='wcards'><div><b>{w['requests']}</b>requests</div>"
            f"<div><b>{w['P1']}</b>P1</div><div><b>{w['asks']}</b>asks to consider</div>"
            f"<div><b>{w['routine']}</b>routine</div><div><b>{w['hours']} h</b>routine hours (estimate)</div>"
            f"<div><b>{w['held']}</b>held</div></div>"
            + (f"<p class='why'>Requests per {grain_name.get(w['grain'], 'period')}, split by priority.</p>"
               + charts.stacked(w["series"], ["P1", "P2", "P3"], "Requests over time by priority") if w["series"] else "")
            + (f"<h3>Top asks in this window</h3><table><tr><th></th><th>Ask</th><th>KPI</th><th>Customers</th></tr>{top}</table>"
               if top else "<p class='why'>No feature asks in this window.</p>")
            + "</div>")
    anchor = per.get("anchor")
    note = f"<p class='why'>Windows end on the newest date in the file ({_e(anchor)}).</p>" if anchor else \
        "<p class='why'>Add a date column to cut this by 7, 30 and 90 days.</p>"
    return (f"<style>{''.join(rules)}</style>{note}<div class='tabs'>{''.join(inputs)}{''.join(panes)}</div>")


def _chat_ready() -> bool:
    pro = plugins.load_pro()
    return bool(pro is not None and getattr(pro, "CHAT", False))


def _changes(ch) -> str:
    if not ch or ch.get("first_run"):
        return ""
    new = "".join(f"<li><b>#{b['rank']} {_e(b['label'])} {_e(b['area'])}</b>: {_e(b['problem'])}</li>"
                  for b in ch.get("new", [])[:5])
    return (f"<div class='note'><b>{_e(ch['sentence'])}</b>{('<ul>' + new + '</ul>') if new else ''}"
            f"<span class='why'>Compared with the run of {_e(ch.get('previous_created', ''))}.</span></div>")


def ask_box(items, disc: dict, meta: dict, nonce: str) -> str:
    """The Ask box: its data (worked out here) and the small script that picks an answer."""
    s = summary(items)
    d = {"requests": [t.to_dict() for t in items], "discovery": disc, "region": meta.get("region", "GLOBAL"),
         "show_pii": meta.get("show_pii", False), "summary": dict(s, pii=_pii(items))}
    tab = ask_mod.table(d)
    chat = _chat_ready()
    cfg = {"chat": chat, "args": f" {meta.get('report_dir') or 'triagehawk-report'} --ai ai.json"}
    sugg = "".join(f"<button type='button'>{_e(q)}</button>" for _, q, _, _ in ask_mod.INTENTS[:6])
    hint = ("With TriageHawk Pro, each answer also shows a  triagehawk chat  command to ask your own AI model."
            if chat else "Answers come from this report by rules. TriageHawk Pro adds an opt-in AI chat in the terminal.")
    return (f"<section class='ask' aria-label='Ask about this report'><h2>Ask about this report</h2>"
            f"<p class='why'>Offline: rules answer from this report, no AI, nothing leaves the page. {_e(hint)}</p>"
            f"<div class='asklog' id='asklog' role='log' aria-live='polite'></div>"
            f"<div class='askrow'><input id='askq' maxlength='500' autocomplete='off' "
            f"placeholder='e.g. what should we build next?' aria-label='Your question'>"
            f"<button type='button' id='asksend'>Ask</button></div><div class='sugg'>{sugg}</div></section>"
            f"<script type='application/json' id='ask-data'>{ask_mod.json_script(tab)}</script>"
            f"<script type='application/json' id='ask-cfg'>{ask_mod.json_script(cfg)}</script>"
            f"<script nonce='{nonce}'>{ask_mod.SCRIPT}</script>")


def _pii(items) -> dict:
    kinds: dict = {}
    for t in items:
        for k, n in (t.pii or {}).items():
            kinds[k] = kinds.get(k, 0) + n
    return {"items": sum(kinds.values()), "requests": sum(1 for t in items if t.pii), "kinds": kinds}


CSP = ("default-src 'none'; style-src 'unsafe-inline'; script-src 'nonce-{n}'; connect-src 'none'; "
       "img-src data:; base-uri 'none'; form-action 'none'")


def render(items, disc: dict, meta: dict) -> str:
    nonce = secrets.token_urlsafe(18)
    s = summary(items)
    sv = disc["savings"]
    road = disc["roadmap"]
    hidden = disc["hidden"]
    area = disc.get("area_label", "Hawk")
    areas = area.lower() + "s" if area != "Hawk" else "Hawks"
    road_rows = "".join(
        f"<tr><td class='n'>{i}</td><td><span class='pill {_e(r['label'])}'>{_e(r['label'])}</span> "
        f"<span class='why'>{r['score']}</span></td><td><b>{_e(r['hawk'])}</b><br><span class='why'>{_e(r['kind'])}</span></td>"
        f"<td>{_e(r['ask'])}<br><span class='why'>{_e(ROUTES.get(r['route'], r['route']))}</span>"
        f"<br><span class='why'>{_e(_facts(r))}</span>"
        f"{('<br><b>Your decision: ' + _e(r['decision']) + '</b>') if r['decision'] else ''}</td>"
        f"<td>{_e(r['kpi'])}{('<br><span class=why>now: ' + _e('; '.join(r['baselines'])) + '</span>') if r['baselines'] else ''}</td>"
        f"<td class='n'>{r['demand']}</td><td>{_e(', '.join(r['customers']))}"
        f"<br><span class='why'>{_e(' '.join(r['requests']))}</span></td></tr>"
        for i, r in enumerate(road, 1))
    hid_rows = "".join(
        f"<tr><td><b>{_e(' · '.join(h['terms']))}</b></td><td class='n'>{h['count']}</td>"
        f"<td class='n'>{h['customers']}</td><td class='why'>{_e(' '.join(h['requests']))}</td></tr>"
        for h in hidden)
    hid_note = ""
    if hidden:
        hid_note = (f"<div class='note'>“{_e(hidden[0]['term'])}” came up in {hidden[0]['count']} requests from "
                    f"{hidden[0]['customers']} customers that none of your {_e(areas)} cover. That is either a missing "
                    f"rule in rules.json or something nobody has built yet.</div>")
    theme_rows = "".join(
        f"<tr><td><b>{_e(' · '.join(t['terms']))}</b></td><td class='n'>{t['customers']}</td>"
        f"<td>{_e(', '.join(t['areas']))}</td><td class='why'>{_e(' '.join(t['requests']))}</td></tr>"
        for t in disc.get("themes", []))
    kpi_rows = "".join(
        f"<tr><td><b>{_e(k['kpi'])}</b></td><td>{_e(k['solves'])}</td><td class='n'>{k['customers']}</td>"
        f"<td class='why'>{_e(k['source'])}</td></tr>" for k in disc.get("kpis", []))
    ask_rows = "".join(
        f"<tr><td>{_e(a['ask'])}<br><span class='why'>{_e(a['customer'])} · {_e(a['id'])}</span></td>"
        f"<td><ul>{''.join('<li>' + _e(q) + '</li>' for q in a['questions'])}</ul></td></tr>"
        for a in disc.get("ask_first", []))
    stale_rows = "".join(
        f"<tr><td>{_e(x['ask'])}</td><td class='n'>{x['age_days']}</td><td class='why'>{_e(x['customer'])} · {_e(x['id'])}</td></tr>"
        for x in disc.get("stale", []))
    goal_rows = "".join(
        f"<tr><td><b>{_e(g['goal'])}</b></td><td class='n'>{g['requests']}</td><td class='n'>{g['customers']}</td>"
        f"<td class='n'>{g['p1']}</td></tr>" for g in disc.get("goals", []))
    experts = [r for r in road if r["expert"]]
    expert_note = (f"<div class='note'>{len(experts)} asks are safety or regulated work. A qualified person decides "
                   f"those; their KPI and priority are suggestions only.</div>") if experts else ""
    routes = [(k, s["routes"].get(k, 0)) for k in ("engineers", "experts", "users", "automate", "ai", "review", "skip")
              if s["routes"].get(k)]
    route_names = {"engineers": "Engineers build it", "experts": "A qualified person decides",
                   "users": "Talk to users first", "automate": "Script or template",
                   "ai": "AI drafts a reply", "review": "Held: looks like an attack", "skip": "Not a request"}
    lane_pie = charts.donut([("Routine: script or AI", s["lanes"].get("routine", 0), charts.COLORS["routine"]),
                             ("Creative: people", s["lanes"].get("creative", 0), charts.COLORS["creative"]),
                             ("Held: possible attack", s["lanes"].get("held", 0), charts.COLORS["held"])],
                            "Routine or creative")
    prio_pie = charts.donut([("P1 do first", s["labels"]["P1"], charts.COLORS["P1"]),
                             ("P2 next", s["labels"]["P2"], charts.COLORS["P2"]),
                             ("P3 later", s["labels"]["P3"], charts.COLORS["P3"])], "Priority split")
    page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{CSP.format(n=nonce)}">
<title>TriageHawk dashboard</title><style>{_CSS}{ask_mod.CSS}</style></head><body>
<h1>TriageHawk dashboard</h1>
<div class="sub">The Cursor for product managers: decide what to build next.
· {_e(meta.get('input', ''))} · {_e(meta.get('created', ''))} · TriageHawk {__version__}
· {'AI assist used' if meta.get('ai') else 'rules only, offline'}</div>
<div class="cards">
<div class="card"><b>{s['requests']}</b>requests</div>
<div class="card"><b>{len(road)}</b>asks to consider</div>
<div class="card"><b>{s['labels']['P1']}</b>P1 (do first)</div>
<div class="card"><b>{len(hidden)}</b>hidden demand clusters</div>
<div class="card"><b>{len(disc.get('ask_first', []))}</b>to understand before building</div>
<div class="card"><b>{sv['hours']} h</b>routine work a script or AI can take (estimate)</div>
<div class="card"><b>{s['flagged']}</b>held as possible attacks</div></div>
{_changes(disc.get('changes'))}
{ask_box(items, disc, meta, nonce)}

<h2>The conclusion: where each ask lands</h2>
<p class="why">Every ask from section 1, placed by impact (up) and effort (across). Bigger bubbles mean more
different customers asked. The number on a bubble is its row in section 1. Hover a bubble for the ask.</p>
{_conclusion(road)}

<h2>The same output over time</h2>
{_periods(disc.get('periods', {}))}

<div class="grid">
<div><h2>Routine or creative</h2>{lane_pie}</div>
<div><h2>Priority split</h2>{prio_pie}</div>
</div>

<h2>1. What to build next, and the number that proves it</h2>
<p class="why">One row per different ask, with repeat asks merged. Demand counts different customers, and
"paying" shows whether the ask comes from paying customers or mostly free ones. Score = impact ÷ effort × 10.
The score is a suggestion: your decision column wins.</p>{expert_note}
<table><tr><th>#</th><th>Priority</th><th>{_e(area)}</th><th>Ask</th><th>Expected KPI</th><th>Customers</th><th>Who asked</th></tr>
{road_rows or '<tr><td colspan=7 class=why>No feature asks yet.</td></tr>'}</table>

<h2>2. KPIs worth tracking</h2>
<p class="why">Each KPI says which problem it measures. "New" KPIs come from hidden demand: a problem no rule knew.</p>
<table><tr><th>KPI</th><th>Problem it measures</th><th>Customers</th><th>From</th></tr>
{kpi_rows or '<tr><td colspan=4 class=why>None yet.</td></tr>'}</table>

<h2>3. Hidden demand: what keeps coming up that none of your {_e(areas)} serve</h2>
{hid_note}<table><tr><th>Words that repeat</th><th>Requests</th><th>Customers</th><th>Which</th></tr>
{hid_rows or '<tr><td colspan=4 class=why>Nothing repeats in the unclear requests.</td></tr>'}</table>

{('<h3>Across areas</h3><p class=why>Phrases several customers use in different requests, which no rule names: '
  'often a problem bigger than any one ask.</p><table><tr><th>Phrase</th><th>Customers</th><th>Where</th><th>Which</th></tr>'
  + theme_rows + '</table>') if theme_rows else ''}

<h2>4. Understand before building</h2>
<p class="why">The problem behind these is not clear yet. Ask these before anyone builds.</p>
<table><tr><th>Ask</th><th>Questions</th></tr>
{ask_rows or '<tr><td colspan=2 class=why>Every ask is clear enough.</td></tr>'}</table>
{('<h2>Your goals</h2><table><tr><th>Goal</th><th>Requests</th><th>Customers</th><th>P1</th></tr>' + goal_rows + '</table>') if goal_rows else ''}

<h2>5. Routine work saved</h2>
<p>{sv['automate']} requests a script or template can answer and {sv['ai']} an AI can draft, at
{sv['minutes_each']['automate']} and {sv['minutes_each']['ai']} minutes each by hand, is about <b>{sv['hours']} hours</b>
in this file. <span class="why">Estimate. Put your own minutes in rules.json as "minutes".</span></p>

<div class="grid">
<div><h2>6. Where requests go</h2>{_bars(routes, lambda k: route_names.get(k, k))}</div>
<div><h2>7. Requests per {_e(area.lower() if area != 'Hawk' else 'Hawk')}</h2>{_bars(list(disc['by_hawk'].items()))}</div>
</div>
<h2>8. Requests per week</h2>{_trend_svg(disc['trend'])}
{('<h2>Archive candidates</h2><p class=why>Asked once, low priority and old. Archive them so the list stays short.</p>'
  '<table><tr><th>Ask</th><th>Days old</th><th>Who</th></tr>' + stale_rows + '</table>') if stale_rows else ''}
<p class="why">Request text is customer data: it is counted and shown escaped, never followed.
Personal details are masked unless the run used --show-pii. TriageHawk is not affiliated with Cursor.</p>
</body></html>"""
    return page


def write_dashboard(path: str, items, disc: dict, meta: dict) -> None:
    with open(path, "w", encoding="utf-8") as f:
        f.write(render(items, disc, meta))
