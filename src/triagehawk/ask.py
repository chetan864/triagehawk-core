"""Lego block 11, Ask: questions about a report, answered by rules from the report's own data.

    triagehawk ask "what should we build next?" triagehawk-report/
    triagehawk ask "r12"                                   # one request: its rank and trail

The same answers sit in the dashboard's Ask box, which works in the saved HTML file: no server,
no model, nothing sent (the page's Content-Security-Policy blocks every connection). Every
answer is worked out here, once, from triage.json; the page's small script only picks one.

Request text is customer data: the answers quote the masked one-line problem, never follow it.
For an AI answer, TriageHawk Pro adds  triagehawk chat  (opt-in, guarded, logged).
"""
from __future__ import annotations

import json
import os
import re

from .triage import ROUTES


class AskError(Exception):
    pass


def load(path: str) -> dict:
    """triage.json from a report folder (or the file itself)."""
    p = os.path.join(path, "triage.json") if os.path.isdir(path) else path
    if not os.path.isfile(p):
        raise AskError(f"no triage.json at {path}; run  triagehawk run requests.csv  first")
    try:
        with open(p, encoding="utf-8") as f:
            d = json.load(f)
    except (OSError, ValueError) as e:
        raise AskError(f"{p} is not a TriageHawk report: {e}") from None
    if not isinstance(d, dict) or d.get("tool") != "triagehawk" or not isinstance(d.get("requests"), list):
        raise AskError(f"{p} is not a TriageHawk report")
    return d


def _n(x: int, word: str) -> str:
    return f"{x} {word}" + ("" if x == 1 else "s")


def _row(r: dict) -> str:
    return (f"#{r.get('rank')} {r.get('label')} {r.get('product')}: {r.get('problem')}"
            f" (KPI: {r.get('kpi')}; asked by {r.get('demand', 1)})")


def _road(d: dict) -> list[dict]:
    return (d.get("discovery") or {}).get("roadmap", [])


def _a_next(d):
    road = _road(d)
    if not road:
        return "Nothing to build yet: no request needs engineers or a qualified person."
    lines = [f"Build first, by score (impact ÷ effort), {len(road)} ask(s) in all:"]
    for i, r in enumerate(road[:5], 1):
        lines.append(f"{i}. {r['label']} {r['hawk']}: {r['ask']}\n   KPI: {r['kpi']} · asked by {r['demand']}"
                     + (f" · your decision: {r['decision']}" if r.get("decision") else ""))
    lines.append("The score is a suggestion; your decision column wins.")
    return "\n".join(lines)


def _a_p1(d):
    rows = [r for r in d["requests"] if r.get("label") == "P1" and r.get("route") not in ("review", "skip")]
    if not rows:
        return "No P1 asks in this report."
    return f"{_n(len(rows), 'P1 request')}:\n" + "\n".join("• " + _row(r) for r in rows[:10])


def _a_hidden(d):
    hid = (d.get("discovery") or {}).get("hidden", [])
    if not hid:
        return "No hidden demand: nothing repeats in the unclear requests."
    return "Asks that keep coming up that no area covers yet:\n" + "\n".join(
        f"• {' · '.join(h['terms'])}: {h['count']} requests from {h['customers']} customers ({' '.join(h['requests'])})"
        for h in hid[:6])


def _a_held(d):
    rows = [r for r in d["requests"] if r.get("security")]
    if not rows:
        return "No request looked like an attack on an AI."
    held = [r for r in rows if r.get("route") == "review"]
    lines = [f"{_n(len(rows), 'request')} carry security flags; {len(held)} held for a person at P3, never sent to an AI:"]
    for r in rows[:10]:
        lines.append(f"• {r['id']}: " + "; ".join(f["title"] for f in r["security"]))
    return "\n".join(lines)


def _a_routine(d):
    sv = (d.get("discovery") or {}).get("savings") or {}
    if not sv:
        return "No routine work found."
    return (f"{sv.get('automate', 0)} requests a script or template can answer and {sv.get('ai', 0)} an AI can draft: "
            f"about {sv.get('hours', 0)} hours of work by hand in this file (an estimate; set your own minutes "
            f"in rules.json).")


def _a_understand(d):
    rows = (d.get("discovery") or {}).get("ask_first", [])
    if not rows:
        return "Every ask is clear enough to build."
    lines = [f"{_n(len(rows), 'ask')} to understand before building:"]
    for a in rows[:5]:
        lines.append(f"• {a['id']}: {a['ask']}\n   Ask: " + " / ".join(a["questions"][:3]))
    return "\n".join(lines)


def _a_experts(d):
    rows = [r for r in d["requests"] if r.get("route") == "experts"]
    if not rows:
        return "No safety or regulated asks: nothing needs a qualified person's decision."
    return (f"{_n(len(rows), 'request')} need a qualified person (safety or regulated work); their KPI and "
            f"priority are suggestions:\n" + "\n".join("• " + _row(r) for r in rows[:8]))


def _a_kpis(d):
    k = (d.get("discovery") or {}).get("kpis", [])
    if not k:
        return "No KPIs found yet."
    return "KPIs worth tracking:\n" + "\n".join(f"• {x['kpi']}: {x['solves']} ({x['customers']} customers)" for x in k[:8])


def _a_areas(d):
    by = (d.get("discovery") or {}).get("by_hawk", {})
    if not by:
        return "No requests matched an area."
    return "Requests per area:\n" + "\n".join(f"• {k}: {v}" for k, v in list(by.items())[:10])


def _a_trend(d):
    tr = (d.get("discovery") or {}).get("trend", [])
    if not tr:
        return "The file has no dates TriageHawk can read, so there is no trend."
    last = tr[-6:]
    return "Requests per week (latest last): " + ", ".join(f"{w['week']} {w['requests']}" for w in last) + "."


def _a_skip(d):
    rows = [r for r in d["requests"] if r.get("route") == "skip"]
    if not rows:
        return "Every row was a real request."
    return f"{_n(len(rows), 'row')} were not requests (thank-yous, auto-replies, forwards, offers): " + \
        " ".join(r["id"] for r in rows[:20]) + "."


def _a_new(d):
    ch = (d.get("discovery") or {}).get("changes")
    if not ch:
        return "No earlier run to compare with in this report folder."
    if ch.get("first_run"):
        return ch["sentence"]
    lines = [ch["sentence"]]
    for b in ch.get("new", [])[:5]:
        lines.append(f"• #{b['rank']} {b['label']} {b['area']}: {b['problem']}")
    if ch.get("left"):
        lines.append("Dropped out of the top: " + "; ".join(f"{b['area']} ({b['kind']})" for b in ch["left"][:5]))
    return "\n".join(lines)


def _a_pii(d):
    p = (d.get("summary") or {}).get("pii") or {}
    if not p.get("items"):
        return "No personal data found in the requests."
    kinds = ", ".join(f"{n} {k}" for k, n in p.get("kinds", {}).items())
    shown = d.get("show_pii")
    return (f"{p['items']} personal detail(s) in {p['requests']} request(s) ({kinds}), "
            f"{'kept, because the run used --show-pii' if shown else 'masked in every output'}. Region {d.get('region', 'GLOBAL')}.")


INTENTS = [
    ("next", "What should we build next?", ["next", "build", "roadmap", "first", "top", "priorit", "what to do"], _a_next),
    ("p1", "Which asks are P1?", ["p1", "urgent", "do first", "highest", "critical"], _a_p1),
    ("new", "What is new at the top since last run?", ["new", "since", "last run", "changed", "alert", "moved"], _a_new),
    ("hidden", "What hidden demand is there?", ["hidden", "demand", "missing", "gap", "nobody", "keeps coming"], _a_hidden),
    ("understand", "What should we ask users first?", ["understand", "unclear", "ask users", "questions", "why", "before building"], _a_understand),
    ("routine", "How much routine work can we automate?", ["routine", "automat", "hours", "saved", "script", "ai draft"], _a_routine),
    ("held", "Which requests were held as attacks?", ["held", "attack", "injection", "security", "flag", "suspicious"], _a_held),
    ("experts", "Which asks need a qualified person?", ["safety", "regulat", "expert", "qualified", "compliance"], _a_experts),
    ("kpis", "Which KPIs should we track?", ["kpi", "metric", "measure", "number"], _a_kpis),
    ("areas", "Which area gets the most requests?", ["area", "hawk", "product", "most requests", "where"], _a_areas),
    ("trend", "How are requests trending?", ["trend", "week", "month", "over time", "growing"], _a_trend),
    ("skip", "Which rows were not real requests?", ["not a request", "auto-repl", "thank", "skip", "noise", "spam"], _a_skip),
    ("pii", "Was personal data masked?", ["personal", "pii", "privacy", "masked", "email", "phone"], _a_pii),
]


def _fold(text: str) -> str:
    return " " + re.sub(r"[^a-z0-9%.\- ]+", " ", (text or "").lower()) + " "


def _has_key(t: str, key: str) -> bool:
    return re.search(r"(?<![a-z0-9])" + re.escape(key) + r"(?![a-z0-9])", t) is not None


def _items(d: dict) -> list[dict]:
    items, alone = [], []
    for r in d["requests"]:
        key = _fold(str(r.get("id", ""))).strip()
        trail = "\n".join(f"  {x['stage']}: {x['text']}" for x in r.get("trail", []))
        a = (f"{r.get('id')}: rank {r.get('rank')}, {r.get('label')} (score {r.get('score')})\n"
             f"{r.get('problem')}\nKPI: {r.get('kpi')}\nRoute: {ROUTES.get(r.get('route'), r.get('route'))}"
             + (f"\nYour decision: {r['decision']}" if r.get("decision") else "")
             + (f"\nTrail:\n{trail}" if trail else ""))
        if len(key) >= 2 and not key.isdigit():
            items.append({"key": key, "a": a})
        elif key:                                  # a plain number is an id only when it's the whole question
            alone.append({"key": key, "a": a, "alone": True})
    by_area: dict[str, list] = {}
    for r in d["requests"]:
        if r.get("product") and r.get("product") != "Unsure" and r.get("route") not in ("review", "skip"):
            by_area.setdefault(r["product"], []).append(r)
    for area, rows in by_area.items():
        key = _fold(area).strip()
        if len(key) >= 3:
            items.append({"key": key, "a": f"{area}: {_n(len(rows), 'request')}.\n" +
                          "\n".join("• " + _row(r) for r in rows[:8])})
    items.sort(key=lambda x: -len(x["key"]))   # longest first, so "r12" wins over "r1"
    return alone + items


def table(d: dict) -> dict:
    """The Ask box's whole knowledge, worked out once; the page's script only picks an entry."""
    return {"intents": [{"id": i, "q": q, "kw": kw, "a": fn(d)} for i, q, kw, fn in INTENTS],
            "items": _items(d),
            "help": ("I answer from this report, with rules and no AI. Try: " +
                     "; ".join(f"\"{q}\"" for _, q, _, _ in INTENTS[:5]) +
                     ". You can also type a request id (like r12) or an area name.")}


def match(tab: dict, text: str) -> dict:
    """Pick the answer for a question. The dashboard's script does exactly the same."""
    t = _fold(text)
    for it in tab["items"]:
        if it["key"] and (t.strip() == it["key"] if it.get("alone") else _has_key(t, it["key"])):
            return {"kind": "item", "key": it["key"], "text": it["a"]}
    best, score = None, 0
    for it in tab["intents"]:
        s = sum(1 for k in it["kw"] if k in t)
        if s > score:
            best, score = it, s
    if best is None:
        return {"kind": "help", "text": tab["help"]}
    return {"kind": "intent", "key": best["id"], "text": best["a"]}


def answer(d: dict, text: str) -> dict:
    return match(table(d), text)


def json_script(obj) -> str:
    """JSON that is safe inside a <script type="application/json"> block."""
    return json.dumps(obj, ensure_ascii=True).replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")


SCRIPT = r"""
(function(){
var T=JSON.parse(document.getElementById('ask-data').textContent);
var CFG=JSON.parse(document.getElementById('ask-cfg').textContent);
var log=document.getElementById('asklog'),inp=document.getElementById('askq'),btn=document.getElementById('asksend');
function fold(s){return ' '+String(s||'').toLowerCase().replace(/[^a-z0-9%.\- ]+/g,' ')+' ';}
function hasKey(t,k){var i=t.indexOf(k);while(i>=0){var a=t.charAt(i-1),b=t.charAt(i+k.length);
 if(!/[a-z0-9]/.test(a)&&!/[a-z0-9]/.test(b))return true;i=t.indexOf(k,i+1);}return false;}
function match(text){var t=fold(text),i,j;
 for(i=0;i<T.items.length;i++){if(T.items[i].key&&(T.items[i].alone?t.trim()===T.items[i].key:hasKey(t,T.items[i].key)))return T.items[i].a;}
 var best=null,score=0;for(i=0;i<T.intents.length;i++){var s=0;for(j=0;j<T.intents[i].kw.length;j++){if(t.indexOf(T.intents[i].kw[j])>=0)s++;}
 if(s>score){best=T.intents[i];score=s;}}return best?best.a:T.help;}
function chatCmd(text){var q=String(text).replace(/[^A-Za-z0-9 ?.,'%#:_\/-]+/g,' ').replace(/\s+/g,' ').trim().slice(0,300);
 return q?'triagehawk chat "'+q+'"'+CFG.args:'';}
function add(who,text,meta,cmd){var p=document.createElement('p');p.className='msg '+who;var s=document.createElement('span');
 s.textContent=text;if(cmd){var w=document.createElement('span');w.className='cmdrow';
  w.appendChild(document.createTextNode('Ask the AI in your terminal: '));var c=document.createElement('code');c.textContent=cmd;w.appendChild(c);s.appendChild(w);}
 if(meta){var m=document.createElement('span');m.className='meta';m.textContent=meta;s.appendChild(m);}
 p.appendChild(s);log.appendChild(p);log.scrollTop=log.scrollHeight;}
function ask(text){text=String(text||'').trim().slice(0,500);if(!text)return;add('me',text);inp.value='';
 add('bot',match(text),'Answered from this report (rules, no AI, nothing sent)',CFG.chat?chatCmd(text):'');inp.focus();}
btn.addEventListener('click',function(){ask(inp.value);});
inp.addEventListener('keydown',function(e){if(e.key==='Enter'){e.preventDefault();ask(inp.value);}});
Array.prototype.forEach.call(document.querySelectorAll('.sugg button'),function(b){b.addEventListener('click',function(){ask(b.textContent);});});
add('bot',T.help,'Rules-based, offline. Nothing leaves this page.');
})();
"""

CSS = """.ask{border:1px solid var(--line);border-radius:10px;padding:12px 14px;background:var(--panel);margin:18px 0}
.ask h2{margin:0 0 8px}.asklog{max-height:320px;overflow-y:auto;border:1px solid var(--line);border-radius:8px;padding:8px;background:var(--bg)}
.msg{margin:0 0 8px;white-space:pre-wrap;word-break:break-word;font-size:13.5px}.msg.me{text-align:right}
.msg.me span{background:#1f4fd1;color:#fff;border-radius:10px 10px 2px 10px;padding:6px 10px;display:inline-block;text-align:left}
.msg.bot span{border:1px solid var(--line);border-radius:10px 10px 10px 2px;padding:8px 10px;display:inline-block}
.msg .meta{display:block;font-size:11.5px;color:var(--sub);margin-top:3px}.cmdrow{display:block;margin-top:6px;font-size:12px}
.askrow{display:flex;gap:6px;margin-top:8px}.askrow input{flex:1;font:inherit;padding:7px;border:1px solid var(--line);border-radius:8px;background:var(--bg);color:var(--fg)}
.ask button{font:inherit;font-size:13px;padding:6px 11px;border-radius:8px;border:1px solid #1f4fd1;background:#1f4fd1;color:#fff;cursor:pointer}
.sugg{display:flex;flex-wrap:wrap;gap:6px;margin-top:8px}.sugg button{background:transparent;color:var(--fg);border-color:var(--line);font-size:12px;padding:3px 8px}
@media print{.ask{display:none}}
"""
