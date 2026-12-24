"""`triagehawk api`: rank customer requests from your help desk or CRM, over an HTTP API you run yourself.

Rules only: it calls no AI model. Names and personal data are masked in every answer."""
from __future__ import annotations

import json

from . import __version__, rules as rules_mod
from .apihost import Route, add_arguments, rows, serve
from .intake import IntakeError, parse
from .report import prepare
from .triage import summary, triage_all

SHOW = ("id", "rank", "label", "score", "problem", "kpi", "kind", "kind_label", "lane", "route", "impact", "effort", "severity", "confidence",
        "product", "customer", "demand", "same_as", "reasons", "questions", "security", "expert", "at_risk")


def triage(body, q):
    rules = rules_mod.load(None, body.get("pack"), body.get("region"))
    items = triage_all(parse(json.dumps(rows(body, "requests", 5000)), "json"), rules)
    if not items:
        raise IntakeError("no request had any text; each needs a 'text'")
    total = summary(items)
    prepare(items, {"input": "api"}, False, rules)          # masks names and personal data
    return {"summary": total, "requests": [{k: v for k, v in t.to_dict().items() if k in SHOW} for t in sorted(items, key=lambda t: t.rank)]}


def rules(body, q):
    return rules_mod.load(None, q.get("pack"), q.get("region"))


ROUTES = [
    Route("POST", "/v1/triage", "Rank requests: the problem, the KPI, the route and the priority of each", triage,
          {"region": "IN", "requests": [{"id": "1", "customer": "Acme", "text": "The export takes 3 hours every day and we miss our deadline"},
                                        {"id": "2", "customer": "Beta", "text": "Please add dark mode"}]}),
    Route("GET", "/v1/rules", "The rules behind the ranking", rules, query={"pack": "a rules pack", "region": "a region code"}),
]


def setup(sub):
    p = sub.add_parser("api", help="run an HTTP API on this computer, so your own systems can use TriageHawk")
    add_arguments(p, 8706)
    p.set_defaults(fn=lambda a: serve("triagehawk", __version__, ROUTES, a, (IntakeError, rules_mod.RulesError)))
