# What teams ask about prioritizing feedback

Read on 2026-12-17. Each line is what people in the thread said, in my words, and what TriageHawk does about it.

## Sources

- Product Hunt: https://www.producthunt.com/discussions/how-do-you-prioritize-feedback
- Jira Product Discovery community: https://community.atlassian.com/t5/Jira-Product-Discovery-questions/How-is-everyone-measuring-Impact/qaq-p/2604681
- Indie Hackers: https://www.indiehackers.com/post/how-do-you-deal-with-feedback-56c79fb3fb

## The asks, and what 0.3 does

| Ask | Where | TriageHawk 0.3 |
|---|---|---|
| Score against goals or a North Star, with weights | Jira | `goals` in rules.json, up to +3 impact, a per-goal table |
| A 1-5 severity scale | Jira | `severity` on every request |
| Reach: one user or all users; votes as a proxy | Jira, Indie Hackers | `votes` column and reach phrases raise impact |
| Most requests come from free users; weigh paying ones | Product Hunt, Indie Hackers | `paying` share shown per ask |
| Churn risk and MRR matter | Indie Hackers | `at_risk` column raises impact |
| Understand the underlying problem first | Product Hunt | "Ask first" questions for unclear asks |
| Enough people should ask before you build | Product Hunt | demand counts different customers (since 0.2) |
| The backlog keeps growing | Indie Hackers | archive candidates after `stale_days` |
| Don't let the spreadsheet replace product vision | Indie Hackers | `decision` column; TriageHawk suggests, people decide |

## Not built

- Revenue bands like "$1M ARR+" per account: needs a CRM connection (Pro later).
- Public voting boards: Canny and others do this well; TriageHawk reads their export instead.
