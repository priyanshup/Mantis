---
name: quarterly-results-review
description: Draft a review of a quarter's results from Mantis's records, covering what shipped, what was decided, what changed and what was learned. Use when the owner says "quarterly review", "how did the quarter go", "results for Q3", or accepts the quarter-end suggestion. Do not use for a week (weekly-impact-log), for a single feature's launch review or for an appraisal write-up the owner has not asked for.
---

# Quarterly results review

Follow `docs/rules/workflow/drafting.md`. Template: `mantis/TEMPLATES/quarterly-review.md`. Confirm the quarter's start and end dates first (one question if unclear).

## Read

`python tools/growth.py record --months 3` (the record by strength), the weekly logs if the owner kept them, `python tools/decisions.py`, feature cards whose status or `review_on` fell in the quarter,
`python tools/brief.py status 90`, closed and open questions, and the goals the owner has stated (ask for them; do not assume).

## Write

1. **Outcomes against goals**: each goal the owner gave, *result · measure · baseline · source*. A goal with no measure is listed as "no measure", not as met or missed.
2. **Shipped and decided**: output, kept apart from outcome. 3. **What changed for users or the business**: only measured changes a source states; each with its launch-review evidence.
4. **Misses and why**, factual. 5. **Learning**. 6. **Next quarter**: the few bets, as a recommendation.

No invented numbers, attribution or praise. Contributions go to the growth record only when the owner agrees (`growth.py add`). At most 5 questions. Show the draft; share nothing.
