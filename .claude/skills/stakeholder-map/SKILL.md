---
name: stakeholder-map
description: Map who needs to be aligned on an initiative, in what order and about what, from the people, cards and follow-ups Mantis holds. Use when the owner asks "who do I need to align", "who are the stakeholders for X", "map the people around Y", or accepts the suggestion for a new or contested initiative. Do not use to judge people, guess their views or draft messages to them.
---

# Stakeholder map

Follow `docs/rules/workflow/drafting.md`. Template: `mantis/TEMPLATES/stakeholder-map.md`.

## Read

The feature card's people and systems, `python tools/people.py show "<name>"` for each (role, team, briefing style, owner's notes), `python tools/followups.py list "<name>"`, the steps waiting on them, decisions they made
(`python tools/decisions.py`), and `python tools/search.py "<initiative> approves OR decides OR owns"` for cited relations.

## Write

One row per person or team: *who · role (source) · what they own or decide on this (source) · what they need from the owner and what the owner needs from them · open items between them · suggested order*.
Influence, interest or stance is written only when a source says it, quoted and dated; otherwise **Assumed** or left out. Never label someone a blocker or an ally without a source, and never write a person's priorities, motives or opinions that no source records. Keep ratings, manager details and private notes out of the map. Open the source behind each role or ownership claim; a search hit is not enough.
Then a short **alignment order** (a recommendation: who first, why, which ask) and **Gaps** (roles the sources imply but name nobody for).

Names and roles come only from Mantis. Use they/them when a person's pronouns are not stated. Offer follow-ups (`followups.py add`) for the asks; each is added only after the owner approves it.
