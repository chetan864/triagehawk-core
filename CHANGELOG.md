# Changelog

## 0.4.0 (2026-12-17)
- Conclusion chart on the dashboard: every ask by impact against effort, in four decision zones,
  with a one-line conclusion and the rows in each zone.
- Duration views: last 7, 30 and 90 days and all time, as tabs that work without JavaScript. Each
  shows counts, a stacked chart by priority and the top asks. Empty days and weeks are shown too.
- Pie charts for routine or creative, and for the priority split.
- Run history (TriageHawk Pro, needs a licence key or the 14-day trial): `run --history STORE` and `triagehawk history STORE --by week|month|quarter`.
  DuckDB for `.duckdb` stores (needs `pip install duckdb`), sqlite3 otherwise. Stores only
  masked problem lines and numbers; re-running an export replaces its rows.

## 0.3.0 (2026-12-17)
- Tagline: "the Cursor for product managers" in the README, CLI help and dashboard. The name stays
  TriageHawk; it isn't affiliated with Cursor.
- From forum asks (Product Hunt, Indie Hackers, Jira community): goals with weights, severity 1-5,
  reach and votes, paying share, at-risk customers, questions to ask before building, archive
  candidates for old one-off asks, and a decision column so people keep the final say.
- Research and STEM pack (`--pack research`): areas for biotech and pharma, robotics, engineering,
  architecture and lab operations; experiment, equipment, protocol, design, data, safety and
  regulatory request types; a KPI library and new KPI suggestions from hidden demand and
  cross-area themes.
- Safety and regulated work goes to a qualified person: never sent to an AI model, and the KPI and
  priority are marked as suggestions.
- Better repeat-ask merging (plurals, reworded asks in the same area), "crashed", "is down" and
  "outage" count as bugs, and the unclear-ask KPI is no longer listed as worth tracking.
- From a test on real mail: thank-yous, auto-replies, forwards and listing offers are "Not a request"
  (ranked last, kept off the feature list), and GST reconciliation asks no longer count as ParityHawk.

## 0.2.0 (2026-12-17)
- Offline dashboard (dashboard.html) with the feature list, expected KPIs, hidden demand,
  routine hours saved (estimate) and requests per week. No JavaScript, strict content policy.
- Discovery data in triage.json: roadmap, hidden demand, savings, trend, per-Hawk counts.
- Reworded repeat asks now merge (word overlap), and demand counts different customers.
- "Alert me when it fails" counts as an integration ask, not a bug; "pipeline" points to PipeHawk.
- Bigger demo (30 dated requests, `--small` for the old 12). Docs: how-to, runbook, edge cases,
  demand and ROI.
- Planned Pro `dashboard` renamed `track` (check shipped features against their KPI).

## 0.1.0 (2026-12-17)
- First version: requests from CSV, JSON or JSONL; problem and KPI; routine or creative sort;
  route (automate, AI, engineers, users); same-ask grouping; impact ÷ effort priority.
- Offline rules, merged with your own rules.json.
- Opt-in AI assist for unclear requests, with prompt-injection protection; AI never sets priority.
- Attacks inside requests are held for a person at P3 and never sent to a model.
- Reports: HTML, JSON, CSV; personal data masked by default.
