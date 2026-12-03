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

1. **The ask** in one sentence: the decision wanted, from whom, by when.
2. **Why now**: the problem and who feels it, with evidence and its source. Opinions are labelled as opinions.
3. **Options** including doing nothing, and what each costs. **Recommendation**, marked as such, with what would change it.
4. **How we will know**: primary measure, baseline, target and decision rule. No baseline in the sources: write "Unknown" and how to get it. No measurement, no success claim.
5. **Risks and open questions**, each with an owner or "no owner yet".

Conflicts between sources are shown, not smoothed over. No IDs or paths in the text. Show the draft; do not send it or edit the card.
