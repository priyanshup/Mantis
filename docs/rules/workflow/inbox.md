# The inbox: every file gets an outcome

Part of the workflow (index and the rules for every task: `../WORKFLOW.md`). Use this file for anything in `mantis/00_inbox/` that is not an answers or edit file.
A file used to stay in the inbox until a pull digested it, so reference material and rejected files stayed forever. Now each file has an outcome,
chosen by the owner on Sources > Inbox (or with `python tools/inbox_outcomes.py`), and remembered by name and content hash.

| Outcome | What it means | Effect |
|---|---|---|
| Needs a decision | new, or changed since it was decided | counts in the inbox badge; still listed by the next pull (undecided files are digested by default) unless you decide otherwise |
| Digest | read on the next pull | stays in the pull's list (`pull.py plan` shows it under "Inbox ... to digest next"); knowledge changes only when you run the pull and approve what it proposes. Nothing is read or changed until then |
| Used as reference | the knowledge stays as it is; the file helped with a meeting, task, decision or chat | linked to every place it was used (mark it again for another), moved to History, not read, not counted |
| Not relevant | dismissed, with an optional reason | not read, not counted; stays away until its content changes |
| Snoozed | hidden until a chosen date | not read, not counted; returns on that date |
| Digested | the file left the inbox, a copy of the same content is kept under `01_sources/` or `03_archive/` (where ingest puts the original), and a digest names that copy as its source | History only |
| Outcome unknown | the file left the inbox without that evidence: a kept copy no digest names, or no copy at all. A file converted before it was read, or a meeting note taken in through the lighter flow, also leaves no copy, so this does not mean no pull read it | History only; it is pending again if it comes back |

## Rules

- Choosing an outcome never deletes or moves the file. Only a pull that digests it moves the original out of the inbox, into `01_sources/` (`ingest.md`, step 9). Nothing is digested automatically: a pull is started by the owner and shows its preview first.
- Looking at the inbox (Sources > Inbox, `inbox_outcomes.py` list) changes nothing. Digested and Outcome unknown are worked out when the list is shown and saved only
  with the next decision you make. A record from before this rule that says Digested is kept as it is; when the evidence is not found, it is shown with a note that it is not verified.
- Each decision and each undo made through the site or `inbox_outcomes.py` is also written to the knowledge history (Sources > History); if that
  entry cannot be written, the decision is still saved and the screen says it was not recorded.
- Content decides, not the name: a dismissed file comes back only when its hash changes; the same content under another name stays dismissed.
- Ignore rules (`mantis/config/inbox.json`, managed on Sources > Connections) keep matching files out of the inbox for good, for example Mantis's own
  design artefacts. A rule is a file-name pattern (`mantis-design-*`). Folder rules are refused: the inbox lists only the files directly in `00_inbox` and never reads subfolders.
- Optionally, after N days (`stale-days`, off by default) old undecided files are grouped under "Still relevant?". They still count.
- The rules and every decision live in this instance's `mantis/config/inbox.json`; the engine holds none of them.

## When you use a file as a reference

When a chat or a skill run read an inbox file only as a reference (it informed an answer, a meeting brief or a decision, and nothing was ingested), **offer** at the
end to mark it "Used as reference", naming the file and where it was used. Ask first; never do it silently. If the owner agrees:
`python tools/inbox_outcomes.py reference "<file>" --link "meeting: <name>"` (the kind is meeting, task, decision, chat or other). If they decline, leave it.
