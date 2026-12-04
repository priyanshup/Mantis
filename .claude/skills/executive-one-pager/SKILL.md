---
name: executive-one-pager
description: Draft a one-page case for a leader to decide or approve, from a feature's card and sources. Use when the owner says "write this up for leadership", "one pager for X", "make the case for Y" or "I need a decision from Z". Do not use before the problem is framed (use pm-feature-framing first), for a progress update (stakeholder-update) or for a feature page, epic or stories.
---

# Executive one-pager

Follow `docs/rules/workflow/drafting.md`. Template: `mantis/TEMPLATES/one-pager.md`. If the card has no stated problem, run `pm-feature-framing` first and say so.

## Read

The feature card and its curated part (problem, outcome, measurement, risks, open questions), the decisions it rests on (`python tools/decisions.py`),
contradictions (`python tools/contradictions.py context --card <slug>`), and the people who decide (`python tools/people.py show "<name>"`).

## Write (one page; length follows the decision, no word budget)

1. **The ask** in one sentence: the conclusion, what it means for the business, and the decision wanted, from whom, by when.
2. **Why now**: the problem and who feels it, with evidence and its source. Link it to customer outcome, strategy, cost, risk or timing only where a source does; otherwise write "Unknown". No invented stakes. Opinions are labelled as opinions.
3. **Options** and what each costs; "do nothing" only when it is a real option. **Recommendation**: a clear pick with its reason, marked as such, with what would change it and what being wrong would cost. Hedge only where the evidence is thin, and say which part. The template's Options table, Status, Reversible? and Owner columns are starting points: rename, merge or drop them when the decision does not need them (a short ask needs no table), but compare every option on the same ones.
4. **How we will know**: primary measure, baseline, target and decision rule. No baseline in the sources: write "Unknown" and how to get it. No measurement, no success claim.
5. **Dependencies, risks and open questions**, each with an owner or "no owner yet". Put a material uncertainty beside the claim the reader would act on, not only here.

Conflicts between sources are shown, not smoothed over. No IDs or paths in the text. Show the draft; do not send it or edit the card.

## Reader lens

Read the real audience first (`python tools/people.py show "<name>"`); never assume priorities no source states. Starting points, to bend to the actual person, not a stereotype of the title:

| Reader | Needs first | Then |
|---|---|---|
| CEO | The strategic choice, the impact, what it costs to be wrong | Timing, who decides, what the alternative gives up |
| CTO | Architecture choice, feasibility, dependencies, operational risk | What is reversible and what is not, effort as a range, who owns it |
| CFO, board, peer lead | Differs again: ask the owner or read their record | Do not borrow the CEO or CTO view |

**CTO-style decision brief** (same skill, same page): lead with the recommended design and the decision wanted, then the options compared on the same columns (Effort as a range, Operational risk, Door: one-way or two-way), the dependencies and failure modes. Unknown effort or load is written "not yet estimated", never guessed. A diagram outline helps if the flow is the argument.
