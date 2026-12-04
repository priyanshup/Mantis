---
name: stakeholder-update
description: Draft a short status update for one audience (a director, a lead, a partner team) from Mantis's records. Use when the owner asks for "an update for X", "status for leadership", "what should I tell Y", or accepts the suggestion before a leadership meeting or 1:1. Do not use for a meeting brief (brief.py), a handover while away (away.py), a one-page decision case (executive-one-pager) or a weekly log.
---

# Stakeholder update

Follow `docs/rules/workflow/drafting.md`. Template: `mantis/TEMPLATES/stakeholder-update.md`. The owner's preferred update format and the audience's briefing style are in `mantis/config/voice.md` and `knowledge/people.md`; read them, do not guess.

## Read

1. The audience: `python tools/people.py show "<name>"` (role, briefing style, open follow-ups) or the meeting: `python tools/brief.py gather "<name or meeting>"`.
2. What changed: `python tools/brief.py status 14`. Open questions on the features they care about: the cards' generated part; decisions: `python tools/decisions.py`.

## Write

Answer first (one sentence: on track, at risk or blocked, and why, with the decision or action wanted if there is one). Then at most three points, each *what changed · what it means for them (customer, cost, risk or timing, only if a source says; else unknown) · source and date*. Pitch it to the reader's lens (`executive-one-pager`, "Reader lens"). Put a material uncertainty next to the claim it limits.
Then **Decisions needed** (what, by whom, by when) and **Risks** with an owner. No internal IDs or file paths; name sources the reader knows. A section with nothing goes.
Anything not stated by a source is **Assumed** or left out. A date or number without a source is not written.

## Then

Show the draft; send nothing. Offer to save it as a brief (`python tools/brief.py save`) or to add follow-ups for the asks (`followups.py add`) after approval.
