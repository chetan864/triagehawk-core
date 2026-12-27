"""Command line:  triagehawk run requests.csv   (see  triagehawk --help)

TriageHawk: the Cursor for product managers. It helps a team decide what to build.

Exit codes: 0 done, 2 done but some requests carry security flags, 4 setup error.
"""
from __future__ import annotations

import argparse
import json
import os
import sys

from . import __version__, alerts, ask as ask_mod, assist, plugins, providers, regions, retention, rules as rules_mod
from . import feedback
from . import addons as addons_mod
from .addons import ai_priority as ai_priority_mod, intake as addon_intake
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

# The same settings for OpenAI's own API. The key stays in the shell (OPENAI_API_KEY), never in the file.
# allow_remote is true here because this sends masked request text to OpenAI: use it only where that is approved.
AI_TEMPLATE_OPENAI = {
    "provider": "openai",
    "model": "gpt-6.3-astra",
    "url": "https://api.openai.com/v1",
    "api_key": "${OPENAI_API_KEY}",
    "allow_remote": True,
    "max_requests": 50,
}


def _run(path, rules_path, out, ai_path, show_pii, top, pack=None, store=None, region=None,
         dry_run=False, alert=None, alert_kind=None, alert_top=3, alert_text=False, since=None, audit=None,
         key=None, addons_path=None, ai_priority=False, ai_priority_mode=None):
    addon_cfg = addons_mod.load(addons_path)           # a bad add-ons file stops the run before anything is read
    ap = dict(addon_cfg["ai_priority"])
    if ai_priority:
        ap["enabled"] = True
    if ai_priority_mode:
        ap["enabled"], ap["mode"] = True, ai_priority_mode
    if ap["enabled"] and not ai_path:
        raise addons_mod.AddonError("AI priority needs a model: add --ai ai.json (it is off unless you ask for it)")
    rules = rules_mod.load(rules_path, pack, region)
    reqs = load_requests(path)
    items = triage_all(reqs, rules)
    out = out or os.path.join(os.path.dirname(os.path.abspath(path)), "triagehawk-report")
    alert_url = alerts.check_url(alert) if alert else None   # a bad address stops the run before anything is written
    if alert_url:
        alerts.kind_of(alert_url, alert_kind)
    pro = plugins.load_pro() if (store or audit or key is not None) else None
    data_key, key_note = None, ""
    if key is not None or (store or "").endswith(".enc"):
        if pro is None or not hasattr(pro, "data_key"):
            key_note = (f"--key needs TriageHawk Pro ({plugins.PLANNED_PRO['key']}). {plugins.TRIAL_NOTE} "
                        "Names were still replaced by stand-ins and request text hidden.")
        else:
            try:
                data_key = pro.data_key(key)       # read from the file or TRIAGEHAWK_DATA_KEY; never written out
            except Exception as e:
                print(f"triagehawk: {e} Nothing was written.", file=sys.stderr)
                return 4
    since = since or os.path.join(out, "triage.json")
    previous = alerts.load_previous(since)                   # read before this run overwrites it
    if dry_run:
        if data_key is not None:
            print(f"Data key:  checked. A real run would seal names and text in {os.path.join(out, 'protected.enc')}"
                  + (f" and encrypt {store}" if (store or '').endswith('.enc') else ""))
        elif key_note:
            print(f"triagehawk: {key_note}", file=sys.stderr)
        if ap["enabled"]:
            print(f"AI priority: would ask about up to {ai_priority_mod.eligible(items, ap)} request(s) in "
                  f"{ap['mode']} mode; held, safety and regulated requests are never sent")
        return _dry_run(path, items, rules, out, ai_path, top, store, audit, alert_url, alert_kind, pro, previous,
                        alert_top, show_pii)
    ai_used = 0
    if ai_path:
        provider, cfg = providers.load(ai_path)
        ai_used = assist.apply(items, provider, rules, limit=int(cfg.get("max_requests", 50)))
        for t in items:
            score(t, rules)
        rank(items)
        if ap["enabled"]:
            log_path = addon_cfg["log"] or os.path.join(out, "addons-log.jsonl")
            pc = ai_priority_mod.apply(items, provider, ap, rules.get("region"), log_path, str(cfg.get("model", "")))
            what = (f"set {pc['changed']} label(s) (at most {ap['max_step']} step from the rules)"
                    if ap["mode"] == "apply" else f"suggested {pc['suggested']} label(s), unverified; rules labels kept")
            print(f"AI priority ({ap['mode']}): asked {pc['asked']}, {what}, discarded {pc['discarded']}, "
                  f"skipped {pc['skipped']}. Log: {log_path}")
    holder = {}
    originals = ({str(t.id): {"customer": t.customer, "text": t.text} for t in items}
                 if data_key is not None else None)   # captured before the report masks them

    def changes(masked_items):
        holder["c"] = alerts.compare(masked_items, previous, alert_top, since if previous else "")
        return {"changes": holder["c"]}

    paths = write(out, items, {"input": os.path.basename(path), "ai": bool(ai_path), "ai_used": ai_used,
                               "region_why": rules.get("region_why", "")},
                  show_pii=show_pii, rules=rules, extra=changes,
                  salt=pro.key_salt(data_key) if data_key is not None else None)
    change = holder["c"]
    sealed = None
    if data_key is not None:
        sealed = pro.seal_report(out, originals, data_key)
    with open(os.path.join(out, "alerts.json"), "w", encoding="utf-8") as f:
        json.dump(change, f, indent=2, ensure_ascii=False)
    print(text_summary(items, top))
    print(f"\nSince last run: {change['sentence']}")
    code = 2 if any(t.security for t in items) else 0
    if sealed:
        print(f"Sealed:    real names and request text in {sealed} (read them with  triagehawk reveal {out} --key ...)")
    if key_note:
        print(f"\ntriagehawk: {key_note}", file=sys.stderr)
        code = 4
    if alert_url:
        from .triage import summary
        try:
            sent = alerts.send(alert_url, alerts.facts(change, summary(items), os.path.basename(path), alert_text,
                                                       rules.get("region")), alert_kind)
            print(f"Alert:     sent to {alerts.host_of(alert_url)} ({sent})")
        except alerts.AlertError as e:
            print(f"triagehawk: {e} The report was still written.", file=sys.stderr)
    if store:
        if pro is None or not hasattr(pro, "record_history"):
            print(f"\ntriagehawk: --history needs TriageHawk Pro ({plugins.PLANNED_PRO['history']}). "
                  f"{plugins.TRIAL_NOTE} The report above was still written.", file=sys.stderr)
            code = 4
        else:
            try:
                h = (pro.record_history(store, items, os.path.basename(path), data_key) if data_key is not None
                     else pro.record_history(store, items, os.path.basename(path)))
                print(f"\nHistory:   {h['written']} request(s) saved to {store} ({h['engine']}, {h['total']} "
                      f"in all). See trends with  triagehawk history {store}")
            except Exception as e:  # licence or store problems: the report is already written
                print(f"\ntriagehawk: {e} The report above was still written.", file=sys.stderr)
                code = 4
    if audit:
        if pro is None or not hasattr(pro, "record_audit"):
            print(f"\ntriagehawk: --audit needs TriageHawk Pro ({plugins.PLANNED_PRO['audit']}). "
                  f"{plugins.TRIAL_NOTE} The report above was still written.", file=sys.stderr)
            code = 4
        else:
            try:
                a = pro.record_audit(audit, items, path, rules, ai_used)
                print(f"\nAudit:     {a['written']} decision(s) added to {audit} ({a['total']} records, chain checked). "
                      f"Check it any time with  triagehawk audit verify {audit}")
            except Exception as e:
                print(f"\ntriagehawk: {e} The report above was still written.", file=sys.stderr)
                code = 4
    if ai_path:
        print(f"\nAI assist improved {ai_used} unclear request(s); rules set every priority.")
    print(f"\nDashboard: {paths['dashboard']}\nReport:    {paths['html']}\nData:      {paths['json']}\n"
          f"           {paths['csv']}")
    return code


def _dry_run(path, items, rules, out, ai_path, top, store, audit, alert_url, alert_kind, pro, previous, alert_top,
             show_pii):
    """Triage and say what a real run would do; write nothing, send nothing, call no AI."""
    from .report import prepare
    print(text_summary(items, top))
    print("\nDry run: nothing was written, sent or asked of an AI.")
    print(f"Region:    {rules.get('region')} ({rules.get('region_why', 'default')})")
    print(f"Would write {os.path.join(out, '')}: triage.json, triage.csv, report.html, dashboard.html, alerts.json")
    prepare(items, {"input": os.path.basename(path)}, show_pii, rules)    # masks, in memory only
    change = alerts.compare(items, previous, alert_top)
    print(f"Since last run: {change['sentence']}")
    if alert_url:
        print(f"Would send an alert to {alerts.host_of(alert_url)} ({alerts.kind_of(alert_url, alert_kind)})"
              + ("" if change["new"] else ", saying nothing new reached the top"))
    if ai_path:
        provider, cfg = providers.load(ai_path)             # checks the AI settings without calling the model
        unclear = sum(1 for t in items if t.confidence == "low" and not t.security)
        print(f"Would ask the AI ({cfg.get('provider')}) about up to {min(unclear, int(cfg.get('max_requests', 50)))} "
              f"unclear request(s); flagged requests never go to it")
    for flag, name in ((store, "history"), (audit, "audit")):
        if flag:
            ok = pro is not None and hasattr(pro, "record_" + name)
            print(f"Would add this run to {flag} ({name})" + ("" if ok else f": needs TriageHawk Pro. {plugins.TRIAL_NOTE}"))
    return 2 if any(t.security for t in items) else 0


def _intake(a) -> int:
    cfg = addons_mod.load(a.addons)
    files = {src: getattr(a, src) for src in addon_intake.READERS if getattr(a, src)}
    if not any(cfg[src]["enabled"] for src in addon_intake.READERS):
        print("triagehawk: no intake add-on is on. Set \"enabled\": true for slack, jira, confluence or sap in "
              f"{a.addons}.", file=sys.stderr)
        return 4
    log_path = a.log or cfg["log"] or os.path.join(os.path.dirname(os.path.abspath(a.out)), "addons-log.jsonl")
    reqs, stats = addon_intake.run(files, cfg, log_path)
    addon_intake.write_jsonl(a.out, reqs)
    print(addon_intake.describe(stats))
    print(f"\nWrote {len(reqs)} request(s) to {a.out}. Log: {log_path}\nNext:  triagehawk run {a.out}")
    return 0


def _main(argv=None) -> int:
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
    r.add_argument("--audit", metavar="LOG", help="(Pro) add every decision to a tamper-evident audit log (.jsonl)")
    r.add_argument("--region", choices=regions.CHOICES, type=str.upper,
                   help="country for ID masking, money, dates and regulators (default GLOBAL, or AUTO)")
    r.add_argument("--dry-run", action="store_true", help="triage and say what would happen; write and send nothing")
    r.add_argument("--alert", metavar="URL", help="post new top asks to Slack, Teams or a JSON webhook (https)")
    r.add_argument("--alert-kind", choices=["slack", "teams", "json"], help="message format (default: from the address)")
    r.add_argument("--alert-top", type=int, default=3, metavar="N", help="watch the top N asks (default 3)")
    r.add_argument("--alert-text", action="store_true", help="put each new ask's masked one-line problem in the alert")
    r.add_argument("--since", metavar="triage.json", help="compare with this earlier report (default: the one in --out)")
    r.add_argument("--key", metavar="KEYFILE", help="(Pro) your own data key: keyed stand-ins, sealed names and text, "
                                                    "and encrypted history for a store ending .enc")

    r.add_argument("--addons", metavar="ADDONS.json", help="enterprise add-ons config (AI priority settings live here)")
    r.add_argument("--ai-priority", action="store_true",
                   help="opt-in: let the --ai model suggest a P1/P2/P3 for each request (suggest mode unless set)")
    r.add_argument("--ai-priority-mode", choices=["suggest", "apply"],
                   help="suggest: shown beside the rules' label; apply: may move it one step (never for held, "
                        "safety or regulated requests)")

    it = sub.add_parser("intake", help="read Slack, Jira, Confluence and SAP exports or recorded webhooks into one "
                                       "requests.jsonl (each add-on is off unless addons.json turns it on)")
    it.add_argument("--addons", metavar="ADDONS.json", required=True, help="add-ons config with on/off and allow/deny lists")
    for src in addon_intake.READERS:
        it.add_argument(f"--{src}", action="append", default=[], metavar="FILE", help=f"{src} export or deliveries file")
    it.add_argument("--out", default="requests.jsonl", help="requests file to write (default requests.jsonl)")
    it.add_argument("--log", help="append-only add-ons log (default: addons-log.jsonl next to --out)")

    ad = sub.add_parser("addons", help="show which enterprise add-ons are on, with their allow and deny lists")
    ad.add_argument("--addons", metavar="ADDONS.json", help="add-ons config (none: everything is off)")
    ad.add_argument("--example", action="store_true", help="print an example addons.json")

    d = sub.add_parser("demo", help="run on made-up sample requests")
    d.add_argument("--out", default="triagehawk-demo")
    d.add_argument("--small", action="store_true", help="only the 12 basic sample requests")
    d.add_argument("--pack", choices=sorted(PACKS), help="demo a pack, e.g. research (labs, STEM)")
    d.add_argument("--region", choices=regions.CHOICES, type=str.upper, help="country rules for the demo")

    q = sub.add_parser("ask", help="ask a question about a report, answered by rules from the report (offline)")
    q.add_argument("question")
    q.add_argument("report", nargs="?", default="triagehawk-report", help="report folder or triage.json")
    q.add_argument("--json", action="store_true", help="print the answer as JSON")

    i = sub.add_parser("init", help="write a sample requests.csv, rules.json, ai.json (local model) and ai-openai.json (OpenAI) to fill in")
    i.add_argument("folder", nargs="?", default=".")

    rl = sub.add_parser("rules", help="print the default rules as JSON")
    rl.add_argument("--pack", choices=sorted(PACKS), help="print the rules with a pack on top")
    rl.add_argument("--region", choices=regions.CHOICES, type=str.upper, help="print the rules for a country")

    from .server import setup as api_setup
    api_setup(sub)
    pg = sub.add_parser("purge", help="delete reports and intake files older than N days (lists them first; --yes deletes)")
    pg.add_argument("folder", help="folder that holds your TriageHawk reports, e.g. triagehawk-report or a reports folder")
    pg.add_argument("--older-than", type=float, metavar="DAYS",
                    help="age in days (default: TRIAGEHAWK_RETENTION_DAYS, if set)")
    pg.add_argument("--logs", action="store_true", help="also remove add-ons log lines older than DAYS")
    pg.add_argument("--yes", action="store_true", help="really delete; without it nothing is deleted")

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
            return _run(a.file, a.rules, a.out, a.ai, a.show_pii, a.top, a.pack, a.history, a.region, a.dry_run,
                        a.alert, a.alert_kind, max(1, a.alert_top), a.alert_text, a.since, a.audit,
                        a.key, a.addons, a.ai_priority, a.ai_priority_mode)
        if a.cmd == "intake":
            return _intake(a)
        if a.cmd == "api":
            return a.fn(a)
        if a.cmd == "purge":
            try:
                return retention.run(a.folder, a.older_than, a.yes, logs=a.logs)
            except (ValueError, FileNotFoundError) as e:
                print(f"triagehawk: {e}", file=sys.stderr)
                return 4
        if a.cmd == "addons":
            if a.example:
                print(json.dumps(addons_mod.config.EXAMPLE, indent=2))
                return 0
            print(addons_mod.status(addons_mod.load(a.addons)))
            return 0
        if hasattr(a, "pro_func"):
            return a.pro_func(a)
        if a.cmd == "demo":
            if a.pack == "research":
                path = write_research_sample(os.path.join(a.out, "requests.csv"))
            else:
                path = write_sample(os.path.join(a.out, "requests.csv"), more=not a.small)
            return _run(path, None, os.path.join(a.out, "report"), None, False, 10, a.pack, region=a.region)
        if a.cmd == "ask":
            ans = ask_mod.answer(ask_mod.load(a.report), a.question)
            print(json.dumps(ans, indent=2, ensure_ascii=False) if a.json else ans["text"])
            return 0
        if a.cmd == "init":
            os.makedirs(a.folder, exist_ok=True)
            made = []
            for name, write_fn in (
                    ("requests.csv", lambda f: write_sample(f)),
                    ("rules.json", lambda f: open(f, "w", encoding="utf-8").write(
                        json.dumps({"urgency": rules_mod.DEFAULT_RULES["urgency"]}, indent=2))),
                    ("ai.json", lambda f: open(f, "w", encoding="utf-8").write(json.dumps(AI_TEMPLATE, indent=2))),
                    ("ai-openai.json", lambda f: open(f, "w", encoding="utf-8").write(
                        json.dumps(AI_TEMPLATE_OPENAI, indent=2))),
                    ("addons.json", lambda f: open(f, "w", encoding="utf-8").write(
                        json.dumps(addons_mod.config.EXAMPLE, indent=2)))):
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
            print(json.dumps(rules_mod.load(None, a.pack, a.region), indent=2, ensure_ascii=False))
            return 0
        if a.cmd in plugins.PLANNED_PRO:
            if a.cmd in plugins.PRO_NOW:
                print(f"'{a.cmd}' needs TriageHawk Pro: {plugins.PLANNED_PRO[a.cmd]}. {plugins.TRIAL_NOTE}")
            else:
                print(f"'{a.cmd}' needs TriageHawk Pro, which is not out yet: {plugins.PLANNED_PRO[a.cmd]}.")
            return 4
        p.print_help()
        return 0
    except (IntakeError, rules_mod.RulesError, providers.ProviderError, alerts.AlertError, ask_mod.AskError,
            addons_mod.AddonError) as e:
        print(f"triagehawk: {e}", file=sys.stderr)
        return 4
    except OSError as e:
        print(f"triagehawk: {e.strerror or e}: {e.filename or ''}".rstrip(": "), file=sys.stderr)
        return 4
    except Exception as e:  # noqa: BLE001  a customer gets one line, not a page of code
        if os.environ.get("TRIAGEHAWK_DEBUG"):
            raise
        print(f"triagehawk: {type(e).__name__}: {e}. Set TRIAGEHAWK_DEBUG=1 to see where", file=sys.stderr)
        return 4


def main(argv=None):
    code = _main(argv)
    feedback.after_run(argv, code)   # one feedback line for a person at a terminal; sends nothing
    return code
