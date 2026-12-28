# Maintenance and cleanup

How Mantis stays tidy without losing anything. The principle: delete only what can be
regenerated or was always temporary; archive what was knowledge; let the owner decide the rest.

## Three kinds of file

| Kind | Examples | What happens to it |
|---|---|---|
| **Knowledge** (the source of truth) | `mantis/01_sources/`, `02_digests/`, `knowledge/` cards and registers, `outputs/`, `tasks/`, `docs/` | Never deleted automatically. Replaced versions go to `mantis/03_archive/`. One exception in `01_sources/`, off unless `"auto_prune_sources": true` is in local settings: duplicate exports, and the binary of a superseded snapshot (its page-marked text stays), are removed weekly by `tools/prune_sources.py` after a zip backup. While it is off, the weekly run only reports them. |
| **Generated** (rebuilt from knowledge) | `mantis/knowledge/map/`, card text below the GENERATED marker, `registers/documents/` entries (except their Notes), the website, the search index (`%LOCALAPPDATA%\Mantis\search.db`, refreshed by every rebuild; `python tools/search.py rebuild` starts it again) | Never edited by hand. Rebuilt by `python tools/build_map.py`; safe to delete and rebuild. |
| **Temporary** | `__pycache__/`, editor and OS temp files, `00_inbox/.extracted/` copies whose original is gone, old site builds in `%TEMP%`, project backups beyond the newest five | Removed by `tools/maintain.py`. |

## What runs, and when

| When | What | How |
|---|---|---|
| Every rebuild | Health report (`map/health.md`, Health and jobs on the site's Sources page): files to fix, inbox waiting, old open items, large digests, near-duplicates, archive size. | `build_map.py` calls `maintain.py --report` |
| Weekly, at session start | Temporary-file cleanup plus the health report. | Session-start hook runs `maintain.py --if-due` |
| Daily, on first use | Done tasks move to `tasks/archive.json`; archived tasks and deleted tasks go after 7 days. | `tools/daily/tasks_store.py` rollover |
| After processing | Answer and edit files leave the inbox for `03_archive/answers/` and `03_archive/edits/`. | workflow files |
| Every job | Job records beyond the newest 60 are removed (`mantis/jobs/`). | `tools/jobs.py` |
| Before a big change | A whole-project zip in `%LOCALAPPDATA%\Mantis\backups` (outside OneDrive). | Claude, by hand; housekeeping keeps the newest five |
| Before and after changing rules, prompts, the classifier, the verifier or the model | The evaluation set (`mantis/eval/cases.json`, local): `python tools/evaluate.py run --label "<what changed>"` (add `--verify` when the verifier is affected: a paid call, so run `evaluate.py estimate` first and wait for the owner's approval), then `python tools/evaluate.py compare`. A change that loses a passing case is not kept. | Claude, by hand (MANTIS-IMP-077) |

## Archive retention

The health report keeps its history in `map/health-state.json` (`tools/checks/healthstate.py`). The counts and the Fix, To do and Note lines are the current findings only. A finding that no longer occurs moves to "Resolved" in `health.md`, with its date, but only when the check that reports it ran successfully this time. If a check failed, was skipped or did not run, its earlier findings stay under "Not verified this run" and are never counted as resolved. Snapshots, blocked skills and core-file reviews stay current until the owner deals with them: nothing here accepts or clears them.

`mantis/03_archive/` is never pruned automatically. The health report lists items older than
90 days; the owner decides whether to keep, compress or delete them. Put new one-off snapshot folders under
`03_archive/<year>/<what>-<MMDD>/`. The layout is in `mantis/README.md`.

## Cross-card freshness

`tools/freshness.py` tracks what an item depends on: cards, outputs, backlog items and core files, each with the cards, sources and versions it was written from. When a dependency changes after the item was last reviewed, Health shows one line under "Needs review: a dependency changed": the item, what changed (with its version or evidence), why it matters and a link. It means look, not wrong.

- Clear it by updating the item, or `python tools/freshness.py review <item> no_change|updated "why"`. A rebuild or a passing check never clears it; it moves to "Resolved" only when the check ran and no longer returns it. If the check could not run, it stays under "Not verified this run".
- Nothing is rewritten for you: decisions, priorities, scope, task status and evidence change only when the owner or a source says so.
- "Dependency gaps: N" is an informational count of relationships the tracker cannot see. It is not a promise that every relationship is tracked.
- The first time an item is seen it gets a baseline: "baseline recorded; freshness not assessed". That says nothing about whether the content is current. Only `review` marks an item reviewed.
- What is tracked, and only where declared: a digest in a card's `source_documents`; an output's `feature:` and `sources:`; a card's `parent:` and `related_cards: [slug]` (list a card there only when this card's statements rely on that card's content, never for a similar topic; an unknown slug is a gap); a backlog entry's `**Depends on:** file:PATH` line (it flags the entry for review when those files change; it never marks anything done or accepted). Not tracked: relationships nobody declared, outputs without `feature:`, cards with no `source_documents`. Existing backlog entries with clearly named implementation files carry a `Depends on` line; the rest have none.
- Privacy: the state lives in `mantis/knowledge/map/freshness.json`, which is git-ignored.

## Digest size and retention (IMP-109)

The Health page reports, as advice only: digests over 12 KB (split by section), a `confidence_reason` over 200 characters, tags shared by 8 or more small digests (roll-up
candidates), older source snapshots beside the cited one, and a mirror over 150 MB. `python tools/consolidate.py propose` lists them; `archive <DOC> --reason` and
`archive-snapshots --apply` move things to `03_archive` and log each move. A cited digest is refused, nothing is deleted, and a merge or roll-up needs a combined digest
written first, with the owner's approval. The mirror is a working copy: a sync re-fetches pages and tickets, attachments are fetched once, and the owner decides what to prune.
Read cheaply with `context.py <subject>`, `peek.py <id>` and `peek.py <id> --section "<name>"`.

## Where new things go

| You are adding | Put it in |
|---|---|
| A document to ingest | `mantis/00_inbox/` |
| A rule about how Mantis behaves | `docs/rules/` |
| A design decision | `docs/system/DECISION_LOG.md` (next AD number) |
| An idea for improving Mantis | `docs/project/IMPROVEMENT_BACKLOG.md` |
| A new command | `tools/`, listed in `tools/README.md` |
| A template | `mantis/TEMPLATES/` |
| A skill | `.claude/skills/<name>/SKILL.md`, listed in `docs/system/SKILLS.md` |
