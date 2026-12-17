"""Command line:  triagehawk run requests.csv   (see  triagehawk --help)

TriageHawk: the Cursor for product managers. It helps a team decide what to build.

Exit codes: 0 done, 2 done but some requests carry security flags, 4 setup error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, assist, plugins, providers, rules as rules_mod
from .demo import write_research_sample, write_sample
from .packs import PACKS
from .intake import IntakeError, load as load_requests
from .report import text_summary, write
from .triage import rank, score, triage_all

AI_TEMPLATE = {
    "provider": "ollama",
    "model": "llama3.1:8b",
    "url": "http://localhost:11434",
    "allow_remote": False,
    "max_requests": 50,
}


def _run(path, rules_path, out, ai_path, show_pii, top, pack=None, store=None):
    rules = rules_mod.load(rules_path, pack)
    reqs = load_requests(path)
    items = triage_all(reqs, rules)
    ai_used = 0
    if ai_path:
        provider, cfg = providers.load(ai_path)
        ai_used = assist.apply(items, provider, rules, limit=int(cfg.get("max_requests", 50)))
        for t in items:
            score(t, rules)
        rank(items)
    out = out or os.path.join(os.path.dirname(os.path.abspath(path)), "triagehawk-report")
    paths = write(out, items, {"input": os.path.basename(path), "ai": bool(ai_path), "ai_used": ai_used},
                  show_pii=show_pii, rules=rules)
    print(text_summary(items, top))
    code = 2 if any(t.security for t in items) else 0
    if store:
        pro = plugins.load_pro()
        if pro is None or not hasattr(pro, "record_history"):
            print(f"\ntriagehawk: --history needs TriageHawk Pro ({plugins.PLANNED_PRO['history']}). "
                  f"{plugins.TRIAL_NOTE} The report above was still written.", file=sys.stderr)
            code = 4
        else:
            try:
                h = pro.record_history(store, items, os.path.basename(path))
                print(f"\nHistory:   {h['written']} request(s) saved to {store} ({h['engine']}, {h['total']} "
                      f"in all). See trends with  triagehawk history {store}")
            except Exception as e:  # licence or store problems: the report is already written
                print(f"\ntriagehawk: {e} The report above was still written.", file=sys.stderr)
                code = 4
    if ai_path:
        print(f"\nAI assist improved {ai_used} unclear request(s); rules set every priority.")
    print(f"\nDashboard: {paths['dashboard']}\nReport:    {paths['html']}\nData:      {paths['json']}\n"
          f"           {paths['csv']}")
    return code


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="triagehawk",
                                description="TriageHawk, the Cursor for product managers: every request gets a problem, a KPI "
                                            "and a priority, so the team knows what to build next.")
    p.add_argument("--version", action="version", version=f"triagehawk {__version__}")
    sub = p.add_subparsers(dest="cmd")

    r = sub.add_parser("run", help="triage a CSV, JSON or JSONL file of requests")
    r.add_argument("file")
    r.add_argument("--rules", help="your rules.json, merged on top of the defaults")
    r.add_argument("--pack", choices=sorted(PACKS), help="ready-made rules for a kind of team, e.g. research")
    r.add_argument("--out", help="report folder (default: triagehawk-report next to the file)")
    r.add_argument("--ai", metavar="AI.json", help="opt-in AI assist for unclear requests (local model by default)")
    r.add_argument("--show-pii", action="store_true", help="keep emails, phones and IDs in the report")
    r.add_argument("--top", type=int, default=10, help="how many to print (default 10)")
    r.add_argument("--history", metavar="STORE", help="(Pro) also save this run to a history store (.duckdb or .db)")

    d = sub.add_parser("demo", help="run on made-up sample requests")
    d.add_argument("--out", default="triagehawk-demo")
    d.add_argument("--small", action="store_true", help="only the 12 basic sample requests")
    d.add_argument("--pack", choices=sorted(PACKS), help="demo a pack, e.g. research (labs, STEM)")

    i = sub.add_parser("init", help="write a sample requests.csv, rules.json and ai.json to fill in")
    i.add_argument("folder", nargs="?", default=".")

    rl = sub.add_parser("rules", help="print the default rules as JSON")
    rl.add_argument("--pack", choices=sorted(PACKS), help="print the rules with a pack on top")

    pro = plugins.load_pro()
    if pro is not None and hasattr(pro, "register"):
        pro.register(sub)
    for name, what in plugins.PLANNED_PRO.items():
        if name not in sub.choices:
            later = "" if name in plugins.PRO_NOW else ", coming later"
            sub.add_parser(name, help=f"(Pro{later}) {what}").add_argument("args", nargs="*", help="Pro only")

    a = p.parse_args(argv)
    try:
        if a.cmd == "run":
            return _run(a.file, a.rules, a.out, a.ai, a.show_pii, a.top, a.pack, a.history)
        if hasattr(a, "pro_func"):
            return a.pro_func(a)
        if a.cmd == "demo":
            if a.pack == "research":
                path = write_research_sample(os.path.join(a.out, "requests.csv"))
            else:
                path = write_sample(os.path.join(a.out, "requests.csv"), more=not a.small)
            return _run(path, None, os.path.join(a.out, "report"), None, False, 10, a.pack)
        if a.cmd == "init":
            os.makedirs(a.folder, exist_ok=True)
            made = []
            for name, write_fn in (
                    ("requests.csv", lambda f: write_sample(f)),
                    ("rules.json", lambda f: open(f, "w", encoding="utf-8").write(
                        json.dumps({"urgency": rules_mod.DEFAULT_RULES["urgency"]}, indent=2))),
                    ("ai.json", lambda f: open(f, "w", encoding="utf-8").write(json.dumps(AI_TEMPLATE, indent=2)))):
                path = os.path.join(a.folder, name)
                if os.path.exists(path):
                    print(f"kept {path} (already there)")
                    continue
                write_fn(path)
                made.append(path)
            for m in made:
                print(f"wrote {m}")
            print("Next: put your requests in requests.csv, then run  triagehawk run requests.csv")
            return 0
        if a.cmd == "rules":
            print(json.dumps(rules_mod.load(None, a.pack), indent=2))
            return 0
        if a.cmd in plugins.PLANNED_PRO:
            if a.cmd in plugins.PRO_NOW:
                print(f"'{a.cmd}' needs TriageHawk Pro: {plugins.PLANNED_PRO[a.cmd]}. {plugins.TRIAL_NOTE}")
            else:
                print(f"'{a.cmd}' needs TriageHawk Pro, which is not out yet: {plugins.PLANNED_PRO[a.cmd]}.")
            return 4
        p.print_help()
        return 0
    except (IntakeError, rules_mod.RulesError, providers.ProviderError) as e:
        print(f"triagehawk: {e}", file=sys.stderr)
        return 4
