---
name: decision-record
description: Draft a decision entry from what a meeting, chat or source says was decided. Use when the owner says "log this decision", "record that we decided", or accepts the suggestion after a meeting note holds a decision. Do not use to make or recommend a decision, to record an open question (that is a gap) or to change a card.
---

# Decision record

Follow `docs/rules/workflow/drafting.md`. Template: `mantis/TEMPLATES/decision-entry.md` (the entry format `tools/entry.py` and `tools/decisions.py` read).

## Steps

1. Find the decision in the source and quote its wording. If the source only discusses options, it is not a decision: say so and offer a gap or an assumption instead.
2. Check it is new: `python tools/decisions.py` and `python tools/search.py "<decision in a few words>"`. If one exists, point to it; propose `reviewed` or a superseding entry, never a duplicate.
3. Draft the entry. **Decision** in plain words; **Reasoning** only as the sources give it; **Alternatives** only if stated, else "Not recorded"; **Sources/knowledge it was
   based on**: every document, assumption, gap and conflict it rests on, by ID, because `decisions.py` watches that list and flags the decision when one changes.
4. Add the **Who decided** and **Date** only if the source states them; otherwise **Unknown**.
5. Show the draft. Only after the owner approves: `python tools/entry.py next dec`, then `python tools/entry.py add dec FILE`. Claim the ID at that moment, never earlier.

A recommendation in a draft, one-pager or chat is **Proposed**, not a decision; only a source that says someone decided makes an entry.

Never record a decision nobody made, a date nobody gave or a reason inferred from silence. Ask at most 3 questions, for example "who decided this?".
