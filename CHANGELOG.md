# Changelog

## 0.7.5 (2026-12-27)

- **Feedback line**: after a normal run at a terminal, one line on stderr links to the GitHub issues page so you can
  say what worked, broke or is missing. Nothing is sent and nothing is collected. It stays off with `--json` or
  `--quiet`, in CI, when output isn't a terminal, and when `TRIAGEHAWK_NO_FEEDBACK=1` (or `HAWK_NO_FEEDBACK=1`) is set.

## 0.7.4 (2026-12-25)

- **Toil and one-way doors**: each request shows the Google SRE signs of toil (0 to 6, with "automate it away" at 4+)
  and whether the decision is hard to undo (Amazon's one-way and two-way doors). Suggestions only; the rank is unchanged.

## 0.7.2 (2026-12-24)

- **Private HTTP API**: `triagehawk api` lets your own systems use TriageHawk. It listens only on this computer unless you choose
  otherwise, needs a token, describes itself at `/openapi.json`, and gives each app
  its own key, allowed calls, speed limit and end date (`--keys`). Long work can run in the background
  (`Prefer: respond-async`). No new dependencies.

## 0.7.1 (2026-12-22)
Large request files (same results, much faster):
- **Same-ask matching scales**: requests are no longer compared with every other request. Each
  request is indexed by its rarest words, so only requests that could pass a same-ask rule are
  compared, and requests with identical words are compared once. The groups are exactly the ones
  the old every-pair comparison gives (checked against it on thousands of random files).
  20,000 requests now take about 30 seconds and 0.4 GB (before: over 8 minutes, then out of memory).
- **Big same-ask groups stay small in reports**: `same_as` lists the first 50 other ids; new fields
  `group` (the group's first request), `group_size` and `same_as_more` (ids not listed) give the
  rest. The report says "and N more". CSV gets `group` and `group_size` columns.
- **CSV and JSONL are read a line at a time**, up to 2 GB (was 20 MB). JSON is still read whole and
  stays at 20 MB; save it as JSONL for bigger files.

## 0.7.0 (2026-12-19)
Retention and deletion (nothing is deleted unless you run a purge with `--yes`):
- **`triagehawk purge FOLDER --older-than DAYS`** lists TriageHawk report folders and `intake`
  requests files older than DAYS; `--yes` deletes them. Only TriageHawk's own files go (reports:
  `triage.json`, `triage.csv`, `report.html`, `dashboard.html`, `alerts.json`, `protected.enc`), only
  where TriageHawk's `triage.json` marks the folder; other files and their folders stay; symbolic
  links are never followed. `--logs` also removes add-ons log lines older than DAYS.
  `TRIAGEHAWK_RETENTION_DAYS` gives a default period.
- **Pro 0.7.0**: `triagehawk audit purge LOG --older-than DAYS` removes the oldest whole runs from
  the audit log or chat log as one run from the start, never from the middle. A purge receipt on
  line 1 and a purge record at the end of the chain keep `audit verify` working and catch an edited
  or forged receipt; `audit verify` and `audit show` say what was removed and when. A broken log is
  never purged. `triagehawk history STORE --purge-older-than DAYS` deletes history rows stored before
  then (sqlite: secure delete and VACUUM; `.enc` stores need your key). Neither needs a licence key.
  `TRIAGEHAWK_AUDIT_RETENTION_DAYS` gives a default for the audit purge. Pro now allows core < 0.8.

## 0.6.0 (2026-12-18)
Enterprise add-ons (free core, every add-on off until `addons.json` turns it on):
- **Intake from Slack, Jira, Confluence and SAP** (SAP Cloud for Customer tickets):
  `triagehawk intake` reads each tool's export or saved webhook deliveries from local files and
  writes one requests file to review, then `triagehawk run`. No network calls. Each add-on has
  its own allow and deny lists (deny wins, `*` wildcards, case ignored); a typo in the config
  stops the run. Slack and Atlassian webhook signatures are checked, with Slack's 5-minute replay
  window; retries are counted once; secrets come only from environment variables; reporter
  emails are never copied. Jira and Confluence formatting becomes plain text, and every item goes
  through the injection guard. `triagehawk addons --example` prints a starter config, and `init`
  now writes `addons.json` too.
- **Opt-in AI-set priority** (`--ai-priority`, needs `--ai`): `suggest` mode (default) only shows
  the model's P1/P2/P3 as "unverified". `--ai-priority-mode apply` can move a label one step at
  most, never for held, safety or regulated requests. The model sees a masked facts sheet, never
  the request text or customer name; any reply that isn't exact JSON is dropped. Every decision
  goes to an append-only log with no request text.
- triage.csv gains `source_priority` and `ai_priority` (added at the end); the report and Trail
  show an AI-set priority line.

## 0.5.1 (2026-12-18)
- **OpenAI with your own key, ready to use**: `triagehawk init` also writes `ai-openai.json`
  (OpenAI's `gpt-6.3-astra`, key read from `OPENAI_API_KEY`, never stored). Works for `--ai` and
  for Pro's `triagehawk chat`, through the same injection guard and masking. Local Ollama stays
  the default, and a cloud model still needs `allow_remote: true` and https.
- OpenAI provider: if a model refuses the temperature setting it is retried once without it;
  `"temperature": null` leaves it out; optional `"reasoning_effort"`.
- Clearer errors: a key variable that is not set is named before any call, and an HTTP error
  shows the status and the server's message with anything key-like hidden.

## 0.5.0 (2026-12-17)
Free core:
- **Source-to-rank trail** in report.html: open "Trail" on any row to see each step, from the file
  row and line, through cleaning, masking, the injection scan, problem and KPI, route and merge,
  to the score and rank, plus the rules that fired. triage.csv gains `row`, `source_line`,
  `pii_masked` and `held`.
- **Personal data masked in the real report**, not only on the website: emails, phones, cards and
  national IDs (Aadhaar, PAN, GSTIN, UPI, SSN, NI number, IBAN, NRIC, Emirates ID) in the request
  text, the customer column and security snippets. The report says how many were masked.
- **Region switch** `--region IN|US|UK|EU|SG|AE|GLOBAL|AUTO`, like AnswerHawk's country packs:
  which IDs are masked, the currency and customer-value thresholds (lakh and crore are read),
  day-first or month-first dates, and local regulators as compliance words (DPDP, RBI, HIPAA,
  GDPR, EU AI Act, MAS ...). GLOBAL, the default, masks every format, so nothing is masked less
  than in 0.4. AUTO reads only this machine's time zone or language.
- **Dry run** `run --dry-run`: triage and say what would be written, sent and asked of an AI;
  nothing is written or sent and no model is called. Bad alert or AI settings still show up.
- **New at the top**: every run compares its top asks with the last run (or `--since FILE`),
  prints what is new, writes alerts.json and shows it on the dashboard.
- **Alerts** `--alert URL` to Slack, Microsoft Teams or any JSON webhook (`--alert-top N`,
  `--alert-kind`). https only (http only to this machine). An alert says ranks, areas, kinds,
  counts and ids, never request text unless `--alert-text` (masked; never for flagged rows).
  A failed alert never changes the exit code.
- **Ask box** on the dashboard and `triagehawk ask "question" REPORT`: questions answered by rules
  from the report (what to build next, P1, hidden demand, held requests, a request id, an area ...).
  The page's one small script runs with a nonce, and `connect-src 'none'` blocks every connection.
- **Health data (PHI) masked** with the personal data: patient names (after "Patient:", "pt -" or a
  title), medical record numbers, dates of birth, health and insurance member ids, and diagnoses
  ("diagnosed with ...", "dx:", ICD codes). Ordinary words like "patient portal" stay.
- **Names and text protected by default**: customer names become stable stand-ins ("Customer
  3fa2c1", so demand counts still work) and the full request text is kept out of report.html,
  triage.json and triage.csv (a SHA-256 of it is kept). The masked one-line problem stays.
  `--show-pii` shows everything, as before. **Behaviour change** from 0.4.

TriageHawk Pro 0.5.0 (needs core 0.5; works with every licence key, including the trial):
- **Tamper-evident audit log** `run --audit decisions.jsonl`: a run record (input and rules
  SHA-256, region, version) and one hash-chained record per decision. `triagehawk audit verify LOG`
  finds any edited, removed or moved line, and `audit show LOG` lists runs and priority changes.
  Verifying needs no key. Raw request text is never logged, only its SHA-256.
- **Opt-in AI chat** `triagehawk chat "question" REPORT --ai ai.json`: your own model answers from
  a short facts sheet, through the injection guard (question scanned; facts masked, scanned and
  fenced with a canary; held and regulated asks as counts only; replies with a leaked canary,
  links, jailbreak talk or delete/download commands withheld). Labelled "AI suggestion,
  unverified", logged in a hash-chained ai-chat-log.jsonl, repeat questions reuse the logged
  answer, 20 a minute at most. `--show-context` prints exactly what the model would see.
- **Your own data key** (CMEK-style): `triagehawk key new team.key` makes a random 256-bit key that
  only you hold. `run --key team.key` gives stand-ins keyed by it and seals the real names and full
  text in protected.enc (AES-256-GCM); `triagehawk reveal REPORT --key team.key [--id ID]` reads
  them. A history store named `*.enc` (e.g. `team.duckdb.enc`) is encrypted at rest and opened
  only in a private temporary folder during a run. A changed file or another key is refused.
  The key is never written to a report, store, log or the repo. `key encrypt` / `key decrypt`
  convert a store. Needs `pip install cryptography`. Reading your own data
  (`reveal`, `key decrypt`) works even after a licence ends.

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
