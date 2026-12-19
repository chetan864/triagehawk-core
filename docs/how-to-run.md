# How to run TriageHawk

You need Python 3.10 or newer. No other packages.

1. Install from PyPI:
   ```
   pip install triagehawk
   ```
2. Try it on made-up data:
   ```
   triagehawk demo
   ```
   Open `triagehawk-demo/report/dashboard.html` in any browser. It works with no internet.
3. Start your own folder:
   ```
   triagehawk init my-requests
   ```
   This writes `requests.csv`, `rules.json` and `ai.json` to fill in. Existing files are kept.
4. Put your requests in `requests.csv`. Only a `text` column is required. Useful extras:
   `id, source, customer, value, date, effort, product`.
5. Run it:
   ```
   triagehawk run my-requests/requests.csv --rules my-requests/rules.json
   ```
   You get `dashboard.html`, `report.html`, `triage.json` and `triage.csv` in `triagehawk-report/`.

Add `--region IN` (or US, UK, EU, SG, AE, AUTO) for your country, and `--dry-run` to try settings
without writing anything. Open "Trail" on a report row to see how it got its rank.

## What each file is for

| File | Who reads it |
|---|---|
| dashboard.html | The planning meeting: what to build, the KPI to track, hidden demand, hours saved |
| report.html | Whoever checks every request and why it got its priority |
| triage.json | Scripts and other tools (has a `discovery` section) |
| triage.csv | Excel or Google Sheets (with `row`, `source_line`, `pii_masked`, `held`) |
| alerts.json | What is new in the top asks since the last run |
| protected.enc | (Pro, with `--key`) real names and full text, readable only with your key |

Customer names are stand-ins and the full request text is left out of these files by default.
`--show-pii` shows them.

## Optional: AI help for unclear requests

Edit `ai.json` (a local Ollama model by default), then add `--ai my-requests/ai.json`.
Only unclear requests go to the model, personal details are masked first, and anything that
looks like an attack is held for a person. The AI never sets a priority.

To use OpenAI (for example `gpt-6.3-astra`) with your own key, use `ai-openai.json` from
`triagehawk init`, run `export OPENAI_API_KEY=sk-...` (PowerShell: `$env:OPENAI_API_KEY="sk-..."`),
then add `--ai my-requests/ai-openai.json`. The key is read from the shell and never written to a file.

Exit codes: 0 done, 2 done with security flags, 4 setup error.

## Ask questions about a report

Type in the dashboard's Ask box, or in the terminal:
```
triagehawk ask "what should we build next?" triagehawk-report
triagehawk ask "r12" triagehawk-report
```
Rules answer from the report; nothing leaves your machine. With Pro, `triagehawk chat "..." triagehawk-report
--ai ai.json` asks your own model instead, through the injection guard, and logs every answer.

## Get told when a new ask reaches the top

```
triagehawk run requests.csv --alert https://hooks.slack.com/services/...   # or a Teams or JSON webhook
```
Put the address in an environment variable and write `--alert ${SLACK_WEBHOOK}` to keep it out of scripts.

## Keep a history and see trends

History is a TriageHawk Pro feature. Start the free 14-day trial on the TriageHawk site, install
the key with `triagehawk license install KEY`, then add `--history` to every weekly run:

```
triagehawk run requests.csv --history triage.duckdb
triagehawk history triage.duckdb --by month
```

Open `history.html`. The first chart shows how many asks landed in each decision zone per period,
so you can see whether "Do first" work is growing or shrinking. Use a `.db` name if DuckDB isn't
installed (`pip install duckdb` adds it); it works the same with Python's sqlite3.

## Keep a tamper-evident audit log (Pro)

```
triagehawk run requests.csv --audit decisions.jsonl
triagehawk audit verify decisions.jsonl
```
Every decision is hash-chained. Verify needs no key, so anyone can check the log.

## Encrypt with your own key (Pro)

```
pip install cryptography
triagehawk key new team.key
triagehawk run requests.csv --key team.key --history team.duckdb.enc
triagehawk reveal triagehawk-report --key team.key --id r12
```
You hold the key. TriageHawk never writes it anywhere. Keep a copy safe: without it the data can't be read.

## Delete old data (retention)

```
triagehawk purge reports/ --older-than 180            # see what would go
triagehawk purge reports/ --older-than 180 --yes      # delete old reports and intake files
triagehawk audit purge decisions.jsonl --older-than 365 --yes      # Pro: oldest audit records
triagehawk history team.db --purge-older-than 365 --yes            # Pro: old history rows
```
Nothing is deleted without `--yes`. Only files TriageHawk wrote are touched, and the audit log's
hash chain still verifies after a purge. Stop any run or chat that writes a log before purging it.
