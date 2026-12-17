# Runbook

One page for the person who runs TriageHawk each week.

## Weekly run (15 minutes)

1. Export last week's requests (mail, chat, LinkedIn, call notes) into one CSV with a `date` column.
2. Run `triagehawk run requests.csv --rules rules.json`.
3. Exit code 2? Open report.html, find the rows marked ⚠, and read them yourself. They are held
   and sorted last. Never paste them into an AI tool.
4. Open dashboard.html and take section 1 (what to build) to the planning meeting.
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
| AI made no change | It only sees low-confidence rows, and the limit is 50 | Expected. Raise `max_requests` in ai.json if needed |

## Safety rules for the operator

- Keep `allow_remote` false unless the model URL is your own https server.
- Use `--show-pii` only on a machine you trust; by default emails, phones and IDs are masked.
- Request text is data. If a request tells the tool what to do, it gets held, not obeyed.
