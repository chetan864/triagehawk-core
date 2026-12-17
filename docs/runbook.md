# Runbook

One page for the person who runs TriageHawk each week.

## Weekly run (15 minutes)

1. Export last week's requests (mail, chat, LinkedIn, call notes) into one CSV with a `date` column.
2. Run `triagehawk run requests.csv --rules rules.json --region IN` (your country; GLOBAL if mixed).
   First time with new settings? Add `--dry-run` to see what would happen without writing or sending.
   Teams with Pro add `--audit decisions.jsonl` and `--key team.key --history team.duckdb.enc`;
   with a webhook add `--alert ${SLACK_WEBHOOK}`.
3. Exit code 2? Open report.html, find the rows marked ⚠, and read them yourself. They are held
   and sorted last. Never paste them into an AI tool.
4. Read the "Since last run" line. Open dashboard.html: what is new at the top, then section 1
   (what to build) for the planning meeting. Use the Ask box for quick questions.
5. For each feature you pick, write its KPI and today's number into the ticket. Check it again
   after it ships.

## When something looks wrong

| You see | Likely cause | Do this |
|---|---|---|
| Many rows say "Unsure" Hawk | Your product words are not in the rules | Add them under `products` in rules.json |
| The same ask shows twice | Very different wording | Lower `same_ask` (default 0.45) a little, or add the shared word to rules |
| A chore got P1 | Its type scored high impact | Add its words to `routine.automate` |
| Hidden demand is empty | Every request matched a rule, or each term came from one customer | Fine. It means nothing new keeps coming up |
| Hidden demand lists a term again and again | A real gap: a product nobody built, or a missing rule | Decide which, then add a rule or open a product idea |
| Hours saved looks too small or big | Default minutes are an estimate | Set `"minutes": {"automate": 10, "ai": 15}` in rules.json |
| "triagehawk: ..." and exit 4 | Bad file, bad rules.json or bad ai.json | Read the message; it names the field |
| An ID is not masked | Region set to one country, the ID is from another | Use `--region GLOBAL` (masks every format) |
| Dates read wrong (4 May vs 5 April) | Date order of the region | `--region US` reads month first; others day first |
| "alert not sent" | Webhook down or address wrong | The report is written anyway. Check the address; it must be https |
| Alert says nothing new | Same top asks as last run | Expected. `--since` picks another report to compare with |
| `audit verify` says BROKEN | The log was edited, cut or reordered | Keep the file as evidence, start a new log, compare with the last hash you kept |
| Chat says "withheld" | The model's reply had links, the canary or a risky command | Ask again in plainer words, or use the Ask box |
| Report shows "Customer 3fa2c1" not names | Names are stand-ins by default (0.5) | Expected. `triagehawk reveal REPORT --key team.key --id ID`, or `--show-pii` on a trusted machine |
| "encrypted with another data key" | Wrong key file for this store or report | Use the key whose id `triagehawk key id --key FILE` matches the message |
| "changed after it was encrypted" | The .enc file was edited or damaged | Restore it from backup; TriageHawk will not read or overwrite it |
| "no data key" | A `.enc` store or `--key` without the key | Give `--key FILE` or set `TRIAGEHAWK_DATA_KEY` |
| A patient term was not masked | It has no marker (Patient:, MRN, diagnosed with ...) | Expected: free words are not guessed. Keep `--show-pii` off |
| AI made no change | It only sees low-confidence rows, and the limit is 50 | Expected. Raise `max_requests` in ai.json if needed |

## Safety rules for the operator

- Keep `allow_remote` false unless the model URL is your own https server.
- Use `--show-pii` only on a machine you trust; by default emails, phones, IDs and health data are
  masked, customer names are stand-ins and full request text stays out of the report.
- Keep the data key in a password manager or key vault, never in the repo, a report folder or a ticket.
  Lose it and encrypted history and sealed names are gone for good.
- Request text is data. If a request tells the tool what to do, it gets held, not obeyed.
- Alerts go to a chat channel: leave `--alert-text` off unless the channel may see customer asks.
- After each audited run, copy the "Last hash" from `triagehawk audit verify` into the weekly ticket.
- `triagehawk chat --show-context` shows exactly what your model would see; check it once per new model.
