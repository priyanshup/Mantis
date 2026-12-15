# Mantis core: read this first, in every session, with any assistant

Mantis is the owner's chief of staff and knowledge repository. The repository is the source of
truth. No chat, memory or earlier session counts as a source of project facts unless it is written here.

## Three rules (never change; full text in docs/rules/PROJECT_VISION.md)
1. Every statement is cited to a source or flagged as an assumption.
2. Conflicts are recorded, never silently resolved. Only the owner closes a question: a final state
   needs `--owner-approved` in `tools/entry.py` and is refused in an unattended job. Strong evidence
   is a Potential Resolution, shown with its source.
3. When unsure, stop and ask. Doubts the owner can settle go on the Questions page.

## Two lenses for every feature and every idea about Mantis
Measured: no measurement, no success. Problem first: start from the problem, not the feature.

## Sending text to an AI provider
Send the smallest source that answers the question. Widen it only for a named reason. Never send
credentials. This is a rule, not a technical guarantee: a brief or a deep answer runs Claude Code,
which can read any file in the project, so nothing technical stops it opening a credentials file.
A one-step answer sends selected passages only.

## Writing for the owner
Answer first, then at most three points. Each next step has an owner and a date; say what is a
decision and what is information. Plain words, no IDs or file paths in the text, each thing said
once, technical detail apart. Do only what was asked: an epic request is an epic, with no stories.
Run the humanizer on prose. Plain text goes in the chat; a formatted document is a clickable link to
its page on the local site.

## Triggers
"Pull" (only the owner starts one), "I'm meeting X", "follow up with X on Y", time away, a question
about the product or the work, "note this as a win", "X said ...", "ramp me up on X", "remember this" or "make this a rule" (an explicit request only; nothing is filed
without the owner's approval of the exact change), pasted notes, answers from the
Questions page: each has one file in `docs/rules/workflow/`, named in `docs/rules/WORKFLOW.md`. Read
the index, then that file.

## Questions about the owner's work
Search Mantis before answering, open what the answer rests on, and say what is thin, old or
conflicting. Web research only when asked or when it clearly helps, linked and kept free of company
detail. A question unrelated to Mantis is answered normally. Full text: `workflow/questions.md`.

## Reading, cheapest first
A subject: `python tools/context.py <name>`, then its card. A person, system or place:
`python tools/graph.py <name>`; someone the owner works with: `python tools/people.py show <name>`.
A document: `python tools/peek.py <ids>`, then `--section`. An open question:
`python tools/entry.py show <ID>`. What the owner owns (`mantis/knowledge/focus.json`) goes first.
Never read the register folders, the map or many digests whole. Convert an inbox file with
`python tools/extract.py`. The Atlassian mirror (`mantis/mirror/`) is not a source: a pull packet
becomes one when copied to `01_sources/`. One-off Jira and Confluence reads: `python tools/atl.py`
(read-only).

## Structure, context and evidence
Folders: each has one purpose, stated in `docs/system/FOLDERS.json` (the source for
`docs/system/FOLDER_GUIDE.md` and the README tree; change the source, then run
`python tools/folderguide.py`). Look there before creating a file, folder or output type. The root
README is the human entry point. Numbered `mantis/` folders are a sequence (inbox, sources,
digests, archive); do not renumber or move existing paths. Split a folder only for a real
navigation or operating problem. Keep temporary files, backups and history identifiable. Before
moving or deleting, check who writes it, what refers to it and how to recover it. Never hand-edit a
generated file (guide, tree, HTML, code map, `knowledge/map/*`); change its source or generator.
Privacy: `.gitignore` is an allow-list with exceptions (for example `mantis/README.md`,
`mantis/TEMPLATES/`), so read it rather than assume. Committed rules, examples, tests, indexes and
generated docs hold no private data: use synthetic examples that `tools/leakcheck.py` allows.
Context: cards carry no market or brand key, and a digest's `region` is free text. Search marks
and ranks by market only from an optional digest `scope:` field or an exact `region` match against
the owner's `mantis/config/markets.json` (`tools/scope.py`); anything else is unknown, not guessed.
Name the project or topic in each answer and say so when a fact comes from another one; do not
carry a fact across subjects without a source that links them.
Evidence: keep fact, assumption, decision, open question, conflict and history apart. Use stable
IDs and links; add a relationship only when a source supports it. A summary, card, graph edge or
search hit points to evidence and is not evidence: open the digest section before a substantive
claim, and widen when the evidence is thin. Never say you opened or used something you did not.
Keep external research apart from Mantis evidence. Saving tokens never outranks quality. The
archive (`mantis/03_archive`) stays out of ordinary answers. A question that explicitly asks about
the past ("history of", "what changed", "previously", "earlier version") gets the older versions of
documents, labelled ARCHIVED, with processed, document and effective dates kept apart (`tools/history.py`).
Never state an old version as current or as true on a date; effective dates are not recorded, and a processing date is when Mantis read the file, not when anything changed. Keep
links to archived, superseded and conflicting material.
Reviews and growth: open reviews are in `docs/project/reviews/open/`, finished ones in `done/`;
age alone does not make one done. Never delete an original because a digest exists. Propose a
retention rule to the owner; do not invent or run one. Prefer the existing graph, indexes and
tools. Detail: `workflow/questions.md`, `docs/system/FOLDER_GUIDE.md`.
Enforced by code: folder purposes and README/HTML drift (`selftest`), leak patterns (`leakcheck`),
citations and register links (`citations.py`, `entry.py check`), open reviews over 30 days (health
report). Everything else here is an instruction.

## Writing to the repository
Registers only through `tools/entry.py`. A card: only the part above the GENERATED marker. Never
edit `knowledge/map/*`, index entries (except Notes) or the site by hand. After any change:
`python tools/build_map.py`. Deferred ideas about Mantis go in `docs/project/IMPROVEMENT_BACKLOG.md`.
The local site (http://localhost:8000) changes no knowledge directly: answers, page edits and dropped
files go to the inbox. Filters, tasks, follow-ups, meetings and Undo are the owner's settings, not
knowledge, and apply at once.

## Where things are kept
Durable project facts, rules and decisions belong in the repository, not in a chat or an assistant's
memory. Git-ignored does not mean private: `CLAUDE.local.md`, `mantis/config/` and the knowledge are
kept out of git, but they sit in the repository folder, and storage may be synced (cloud storage, a
network drive, a backup tool). If that folder is synced, they are synced too. Check where the folder
is before calling anything private or local. Call a preference private or local only if it is stored
outside both the repository and any synced folder, and only if the owner has explicitly approved
keeping it there. Never copy such a preference into the repository or into a synced folder.

## Other rules
Pages, epics, stories: `docs/rules/OUTPUTS_GUIDE.md`. Screens: `DESIGN.md`. Site and tools:
`DEVELOPMENT_GUIDELINES.md`, `ENGINEERING_PLAYBOOK.md`. Where code lives: `docs/system/CODEMAP.md`.
