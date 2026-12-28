# SYSTEM_ARCHITECTURE

This document defines the data model for Mantis: the core objects tracked by the
system and how they relate to one another. It exists so that any future digest,
workflow, or tooling decision has a stable, shared vocabulary to build on.

## Core Objects

### Document
A logical source document — e.g. one wiki page, one PDF, one PPT deck.

- Has a permanent ID, format `MANTIS-DOC-0001`.
- The ID never changes, even if the document's title changes later.
- A Document is a container for history: it can have multiple Versions over time,
  but it is not itself a file — the file lives in a Version.

### Version
A dated snapshot of a Document's source file.

- Stored as dated snapshots that are not edited. A new export is added as a new Version and
  the previous one moves to `03_archive/sources/`; where an original was removed before
  2026-11-20, only its page-marked text remains there. A second, hash-named copy of every
  source is kept outside OneDrive (`tools/vault.py`), and nothing is deleted automatically:
  weekly source pruning is off.
- Each Version belongs to exactly one Document.
- At any point in time, a Document has one current Version (the most recent), but
  prior Versions remain retrievable.

### Digest
A markdown summary generated from the current Version of a Document.

- This is the "working knowledge" layer: cited and tagged, and what future reading
  and question-answering actually uses instead of re-reading raw source files.
- A Digest is generated from exactly one Version of exactly one Document.
- When a Document gets a new Version, its Digest is regenerated (see docs/rules/workflow/README.md,
  Phase 4, for the rules governing that transition — this document only defines
  the objects, not the process).

### Assumption
Something stated in a Digest that was not explicitly present in the source.

- ID format: `MANTIS-ASM-001`.
- Status: `Open` / `Confirmed` / `Corrected`.
- Tracks a list of which Digests reference it — an Assumption can be shared across
  multiple Digests if the same unverified claim shows up in more than one place.

### Conflict
Two or more sources disagreeing on a fact.

- ID format: `MANTIS-CFL-001`.
- Records the competing statements together with their sources.
- Status: `Open` / `Unconfirmed` (a possible conflict) / `Potential Resolution` / `Resolved`; the
  owner may also record `Closed (not a conflict)` or `Deferred`.
- Tracks which Digests are affected by the conflict.
- Conflicts are never auto-resolved — resolution is a human decision, recorded
  against the Conflict's status.

### Decision
A product/business decision made on top of the knowledge — distinct from a
documented fact. Example: "we chose to build Feature X using SAP."

- Kept separate from factual Digests so that a knowledge update (a new Version, a
  regenerated Digest) never silently overwrites a Decision's rationale.
- A Decision can reference the Digests that informed it, but it is not itself
  derived from a single Version the way a Digest is.

### Knowledge Gap
Something the Mantis corpus doesn't yet know — the source simply doesn't cover a
point, and no inference is made to fill it, unlike an Assumption. Example:
"SAP is mentioned; which SAP module is never specified in this source."

- ID format: `MANTIS-GAP-001`.
- Status: `Open` / `Potential Resolution` / `Promoted` / `Closed` (and `Deferred`). Only the owner
  closes or promotes a gap; strong evidence sets `Potential Resolution`, shown with its source.
- Tracks which Digests are affected by the gap.
- A Knowledge Gap can later be promoted to an Assumption, or escalated into a
  real question for an SME, if something built on top of the knowledge base
  (e.g. an Output) needs the missing detail. (See docs/rules/workflow/README.md, Assumptions vs.
  Knowledge Gaps.)

### Output
Anything generated for external use — onboarding guide sections, user stories,
epics.

- Outputs always cite Digests directly.
- Outputs are never used as a source for other Outputs. This is a hard rule: it
  prevents errors from compounding across generations (an Output built on an
  Output built on an Output, with no path back to an original source).

## Relationships Diagram

```
Document (MANTIS-DOC-0001)
   |
   |  1..N (dated snapshots, kept; older ones in the archive)
   v
Version (2026-07-02, 2026-05-14, ...)
   |
   |  1 current Version -> regenerated on new Version
   v
Digest (cited, tagged working knowledge)
   |
   |  cited by (never used as a source for another Output)
   v
Output (onboarding guide section, user story, epic)

Attached to Digest(s) via ID reference, not by containment:

  Assumption   (MANTIS-ASM-001)  --- referenced by ---> [Digest, Digest, ...]
  Conflict     (MANTIS-CFL-001)  --- affects        ---> [Digest, Digest, ...]
  Decision     (MANTIS-DEC-001)  --- informed by     ---> [Digest, Digest, ...]
  Knowledge Gap (MANTIS-GAP-001) --- affects         ---> [Digest, Digest, ...]
```

Reading the diagram: Documents accumulate Versions; each current Version produces
a Digest; Digests are what Outputs cite. Assumptions, Conflicts, Decisions, and
Knowledge Gaps are not part of that spine — they are separate registers (see
`mantis/knowledge/registers/assumptions/`, `conflicts/`, `decisions/` and `gaps/`, one file per
entry since 2026-10-09) that attach to
one or more Digests by ID reference, so a single Assumption, Conflict, or
Knowledge Gap can be traced across every Digest it touches without duplicating
its record.

## Why Decisions and Digests Are Separate
A Digest is a derived artifact — it can be regenerated wholesale if the source
Version changes, without loss, because the source is still there to regenerate
from. A Decision is not derived from a source in that way; it is a record of a
choice made by a person, using the knowledge available at the time. Merging the
two would mean a routine Digest regeneration could silently erase the rationale
behind a real business decision. Keeping them as separate objects, linked only by
ID reference, protects against that.

## Why Outputs Cannot Source Other Outputs
Allowing an Output to cite another Output would let a paraphrase of a paraphrase
become an implicit source of truth, with the citation trail growing further from
the original document at each step. Requiring every Output to cite Digests
directly keeps every generated artifact exactly one hop from cited, working
knowledge — and Digests, in turn, are one hop from an immutable Version of an
original source.

## Digests that are not one-per-file (added 2026-11-20)

Most digests are generated from one Version of one Document. Two kinds are written over time:
a card's monthly pull digest (one per card per month; each pull adds a dated section, cited
to ticket keys), and a recurring meeting's rolling digest (one per meeting series; each
saved session adds a dated section and keeps no transcript). Both keep earlier sections.

## What is authoritative and what can be rebuilt (added 2026-11-20)

| Authoritative: lost means lost | Rebuilt by `tools/build_map.py` or a pull |
|---|---|
| Sources (`01_sources`, `03_archive/sources`) and their vault copy | The map (`knowledge/map/*`) |
| Digests, including archived versions | A card's generated part and the site |
| Registers (gaps, assumptions, conflicts, decisions) | The document index entries (except their Notes) |
| A card's curated part, the shared registers, `focus.json` | The search index |
| Outputs, tasks, growth record, local configuration | Briefs and suggestions (rewritten each time) |

Backups. Each day the authoritative set is copied to `%LOCALAPPDATA%/Mantis/backups`, outside OneDrive (the last 14 days,
plus one copy a week for 8 weeks): tasks, the growth record, settings, knowledge, digests, the archive, meeting transcripts, outputs, the evaluation
cases, the engine's own state (`mantis/state`), the inbox, the pull state (`mirror/state.json` with its waiting list, `inventory.json`, the two mirror indexes and `skip-undo.json`,
the record of what each skip on Sources cleared), the review state (`freshness.json`, `health-state.json`) and the local notes (`docs/project`, `DECISION_LOG.md`,
`CLAUDE.local.md`). Left out: the credentials file (`.env`); temporary, lock, `.bak` and `.before-restore` files; browser
profile folders and files over 25 MB under `docs/project`; the other generated map files (rebuilt); and the rest of the
Atlassian mirror (fetched again). The waiting list, both mirror indexes and the filters' checkpoints are read while the copy
holds the locks the pull takes when it saves them, so a pull cannot change them halfway through the read; a copy that cannot
get the locks in 30 seconds is skipped and the last good one stays. Not every writer takes those locks: the inventory
(written by the reconcile) and configuration saves other than the checkpoints (a mapping, a skip, a filter change) can land at
any moment, so the copy holds whichever whole version was on disk, and such a save can still overwrite a checkpoint. Knowledge
files are read after that moment, which makes it likely, not certain, that a copy holds the digest of any change it no longer
lists as waiting. Restoring `mirror/state.json` puts back the waiting list, the indexes, the inventory, the skip record and the
checkpoints from one copy. The skip list itself is not rolled back: a skip taken back after the copy gets its rows back on the
restored list, and a skip made after the copy finds its rows waiting as they were then, with no record, so its Undo puts no
rows back. Either way such a row must be shown again by a packet before anything clears it. Changes made after that copy come back only through later fetches that succeed: they need working access to
Jira and Confluence, the same scope and filters, and items still readable by the API user. A change that was digested after
the copy can be queued again; one that the source no longer shows is not recovered. Sources are not in the zip; a second, hash-named copy of each is in the vault
(`%LOCALAPPDATA%/Mantis/vault`). Each daily run adds new sources to it but compares only path and size, so a source edited
without a change in size is not copied that day. The weekly deep check, which the site server starts, rehashes every source
and vault copy and adds such an edit; until it runs, the new version has no vault copy. Health shows a check that failed, did
not finish or is overdue. Both locations are on the same laptop and the same OneDrive account. A separate backup location
approved by the company would reduce that single-device risk; it would not remove it. `python tools/vault.py drill` unpacks
the newest backup and checks that every digest's source can be found.

Tripwire. Five jobs that write briefs (daily brief, meeting brief, status update, handover, deep answer) run behind
`tools/jobguard.py`. It detects changes to protected files (sources, digests, the archive, registers, outputs, settings, rules,
tools, the shared registers and a card's authored part), puts them back, keeps the changed version and fails the job. It will
not start while a protected file is open in another program. It does not stop a job from reading files, it does not cover the
one-step Ask (which has no tools) or rebuilds, and it cannot tell the owner's own edit from a job's, so protected files are not
edited while a brief job runs. Pull and card refresh are paused until their changes are shown for approval.

## Generated layers (added 2026-10-09, AD-009)

Two layers are derived from the Markdown and never edited by hand. Both are rebuilt by
`python tools/build_map.py`.

- **Map** (`mantis/knowledge/map/`): one-line indexes of documents, topics, entities, open
  register entries and features, plus `graph.json`. Sessions read these instead of the
  full registers.
- **Index** (`mantis/knowledge/registers/documents/`): one entry per document, generated from
  the digest's front matter and the current register statuses, so it cannot drift. Each entry
  keeps a hand-written `#### Notes` section (MANTIS-IMP-013).
- **Site** (`%LOCALAPPDATA%/Mantis/site`, outside OneDrive so rebuilds do not sync): the read-only reading view, served at http://localhost:8000. It shows
  the roadmap from feature card front matter and, per feature, the card, the Confluence
  page, the epic and the stories from `mantis/outputs/`. It strips Mantis IDs so pages paste
  cleanly into Confluence and Jira. Since it holds no knowledge of its own, it is outside
  the citation chain: a page copied from it is the Output it was generated from.

## Cards: the reading layer (added 2026-10-09, AD-014)

Every subject has one card: roadmap features in `mantis/knowledge/features/`, everything else in
`mantis/knowledge/topics/`. A card has a curated summary (cited, written by Claude or the owner)
and a generated part that `tools/knowledge/cards.py` rewrites on every rebuild: every digest linked to the
card by its topic tags, each with its one-line summary, the open questions with live status, and
the people and systems named. Sources the summary does not cover yet are marked new, and the
card says so, so freshness is visible instead of silently lost. Reading a card replaces opening
the digests behind it: a subject with 30 documents costs about 1,500 tokens instead of 60,000.

The owner chooses which cards matter on the site's Features page: **Follow** puts a card in
Following (ranked by the owner), and **Roadmap** adds a topic card to the Roadmap board or takes a
roadmap feature off it. The choices live in `mantis/knowledge/focus.json`, written by `tools/serve.py`; they are
preferences, not knowledge, so they skip the inbox and apply at once.

## Engine and knowledge (added 2026-10-10, MANTIS-IMP-036)

The engine (tools, site code, rules, templates, skills) is version-controlled on its own and
holds no knowledge. The knowledge (`mantis/` except `TEMPLATES/` and `README.md`), instance notes
(`CLAUDE.local.md`, `mantis/config/`) and project history (`docs/project/`, the architecture
decisions) stay local. `.gitignore` is an allow-list and `tools/leakcheck.py` blocks any commit
that names local knowledge. `tools/init.py` creates an empty knowledge base, so a fresh clone
works from the first run. Setup: `docs/system/SETUP.md`.

## The owner's day (added 2026-10-10)

People (`knowledge/people.md`), follow-ups, recurring meetings, away periods and suggested
deadlines live beside the tasks in `mantis/tasks/`. They are preferences and working state, not
source knowledge, so the site writes them directly (`/api/followups`, `/api/schedule`,
`/api/deadlines`) and reads them live (`/api/extra`). Cards may carry a "Next steps" table;
`tools/steps.py` reads it into `map/steps.json`, which feeds follow-ups, deadlines, the away
planner and briefs. Meeting briefs, handovers and status updates are gathered by code for free
and written by Claude; they are saved in `mantis/tasks/briefs/` and never cited as sources.

## Background jobs (added 2026-10-10, MANTIS-IMP-034)

The site's buttons start fixed jobs through `tools/serve.py` and `tools/jobs.py`: free jobs run
Python, Claude jobs run Claude Code headless in the project with the same rules (so CLAUDE.md
applies), one at a time, on the owner's subscription. An unattended job never asks: items that
need the owner end the job as "needs you". `build_map.py` takes a lock so builds started by the
server, a job and a session never overlap.

## Advice that changes nothing (added 2026-11-20)

Three layers help the owner decide. They read the system and report; none of them edits knowledge, tasks or rules.

- **Core files stay current** (`tools/corefresh.py`, `docs/system/CORE_FILES.json`). Each core document lists what it depends on: a file,
  the files in a folder (by content, or by name only), or a fact such as the site's pages or the kinds of file in the sources. When a
  dependency has changed since the document was last reviewed, the document is flagged "needs review" with the evidence, on the Health page
  and at session start. A flag means look at it, not that it is wrong. The reviewed state is in `mantis/config/core_review.json`.
- **Evaluation** (`tools/evaluate.py`, `mantis/eval/`). A fixed set of cases (identity, retrieval, discovery, citation, support, counter, qa,
  pack, conflict, recall, answer) runs free after each pull and whenever asked (`python tools/evaluate.py routine`). Every run records the code commit and a hash of what it ran
  against. The verifier is the evaluation's only paid step, and the routine never runs it. Health shows the last run, its status counts and the trend.
  Real-question recall cases are 6 of the 10 planned; four real questions are still missing, and none is invented.
- **Focus ranking** (`tools/focus_rank.py`). A shadow ranking of the owner's open tasks from five optional inputs, each task with a one-line
  reason and an "inputs known" count. It runs beside the Today list for a two-week trial (to 2026-12-04), keeps the owner's corrections (too
  high, too low, wrong reason) in `mantis/tasks/focus_corrections.json`, and never changes a task, a deadline or the order. The owner decides
  afterwards whether it becomes the default.

## Seeing and filing (added 2026-11-30)

Three tools were added under the approved Phase 3 specs and the owner's override of the entry criterion. None changes knowledge on its own.

- **How Mantis thinks** (`tools/thinking.py`). Health gains one section that answers five questions (which rules, today's picks and why,
  which model did what, whether quality is holding, what is stale) from files that already exist. Each line names its file. It makes no model
  call and writes only the generated `thinking.json` beside the health report. Cost is not shown: a list price is not what was paid.
- **Filing what you tell Mantis** (`tools/learn.py`, `docs/rules/workflow/learn.md`). Only an explicit request ("remember this", "make this a
  rule") starts it. `propose` shows the exact change and the target and writes nothing to the repository; `apply` needs the owner's approval
  of that item, refuses an unattended job, never overwrites a contradiction, and never writes a preference or anything sensitive to the
  repository. Pending items and the log live in `%LOCALAPPDATA%/Mantis/learn`, outside the repository and OneDrive.
- **Ask pilot runner** (`tools/pilot.py`). Freezes the evidence packs of the pilot questions, calls each model fresh with the same prompt
  (never through the production answer cache or briefs), and builds a blind A/B scoring sheet. The paid run is refused without the owner's
  written approval, a pinned model on each side and a worst case under the stated cap. The draft pass rule is `python tools/pilot.py rule`.
