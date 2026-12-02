---
name: weekly-impact-log
description: Draft the owner's weekly log of what they did and what it changed, from Mantis's own records. Use when the owner asks "what did I achieve", "what did I ship this week", "log my week" or "summarise my week", or accepts the Friday suggestion. Do not use for an update to someone else (stakeholder-update), a quarter (quarterly-results-review) or the daily brief.
---

# Weekly impact log

Follow `docs/rules/workflow/drafting.md` (facts apart from assumptions, no invented impact, drafts only). Template: `mantis/TEMPLATES/impact-log.md`.

## Read (free, no AI)

1. `python tools/brief.py status 7`: what changed on followed cards this week.
2. Tasks done this week: `python tools/tasks.py list` shows today's; earlier ones are in `mantis/tasks/archive.json` (kept 7 days; read it, never edit it by hand). `python tools/followups.py list` shows what was unblocked or is still waited on.
3. `python tools/decisions.py` for decisions dated this week; `python tools/growth.py list` for entries already logged.
4. `python tools/meetingnotes.py list` for the week's meeting digests.

## Write

Fill the template: finished, decisions, what moved or was unblocked for others, evidence of impact, learning, next week, gaps. Every line is
*what · source · date*. **Evidence of impact** holds only a measured change a source states (metric, before, after, where it came from). With no measure,
write "No measure yet" and propose how it could be measured (`pm-success-metrics`), never a guess. Separate output (done) from outcome (changed).

## Then

Offer, do not do: add an item to the growth record (`python tools/growth.py add ...`) for each line the owner agrees is a contribution. Questions: at most
3, only if the week's sources are missing (for example no meeting notes were recorded).
