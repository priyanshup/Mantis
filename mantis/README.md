# mantis — the knowledge base

Knowledge moves left to right through the numbered folders. The numbers keep that order visible;
document IDs and citations depend on these paths, so they do not change.

| Folder | What it holds | Rules |
|---|---|---|
| `00_inbox/` | New files and pastes waiting for ingest; answers (`answers-*.md`) and page edits (`edit-*.md`) from the site. | Ingest moves each original out to `01_sources/` (step 9 of `workflow/ingest.md`), and a processed answers or edits file moves to `03_archive/`. Choosing an outcome on the Sources page never deletes or moves a file, so a file you set aside stays here. `.extracted/` holds Markdown copies made by `tools/extract.py`. |
| `01_sources/<ID>/<date>.*` | The original of every ingested document, one dated snapshot per version. | Never overwritten. Weekly housekeeping removes duplicate exports, and replaces a superseded version's binary with its page-marked text (`tools/prune_sources.py`, zip backup first). The snapshot a current digest cites is never removed. |
| `02_digests/<ID>.md` | One cited digest per document. | Edited only with a preview and the owner's approval. |
| `03_archive/` | Kept as a record, never used day to day. Written by code at these paths: `MANTIS-DOC-NNNN-vN.md` (a digest's previous version), `answers/` and `edits/` (processed site answers and page edits), `sources/` (superseded source snapshots), `consolidation-log.md`. One-off snapshots taken before a restructure go in `<year>/<what>-<MMDD>/`, for example `2026/cards-snapshot-1011`. | Never deleted automatically; the health report lists items older than 90 days and you decide. Not read by the site build or search. |
| `knowledge/` | The working layer: cards, registers, glossary, personas, entities, focus. | See below. |
| `outputs/` | The one outputs folder: pages, epics and stories for Confluence and Jira (`confluence/`, `epics/`, `user-stories/`, `knowledge-docs/`), working drafts (`prep/`), practice material (`practice/`), and exports (`export.py` writes `.docx` and `.pptx` into `files/<YYYY-MM>/`). | Written from `TEMPLATES/`; edited on the site or by Claude. You review a draft and paste it where it belongs. |
| `transcripts/` | Meeting transcripts kept for reference after the notes were written. Moved here from `03_archive/transcripts/`; not read by the site build. | By hand, with the owner. |
| `state/` | Files the tools keep for themselves, never the owner's content: the pull's approval, brief, fetch result, proposal and undo copies, the weekly reconcile result and log, the knowledge history, hand-applied pull items, the change log, output and decision sync records, ID claims, source-support verdicts, and `bak/` (the one-step undo copy of each saved data file, as `bak/<path under mantis/>.bak`). Moved here from `tasks/` and `knowledge/` (`tools/folder_moves.py`). | The tools only; safe to ignore, deleting a file resets what it remembers. |
| `tasks/` | The owner's task list and daily brief; follow-ups, meetings, away periods, suggested deadlines, and saved briefs (`briefs/`). | Through the site or the tools (`tasks.py`, `followups.py`, `schedule.py`, `brief.py`, `away.py`) only. |
| `growth/` | The owner's growth record toward the next role: the role's strengths quoted from its job description (`framework.json`, `sources/`), and every opportunity, win, learning and recognition (`growth.json`). About the owner, not the product: never cited in cards or outputs. | The Growth tab or `tools/growth.py` only; `framework.json` with the owner. |
| `mirror/` | A read-only copy of Jira issues and Confluence pages as Markdown, with indexes, diffs and comparison reports. Not a source: nothing in it is cited until it is ingested. | `tools/atl.py` only; safe to delete (the next sync refills it). |
| `eval/` | Test questions and results used to measure answer quality (`runs.jsonl` grows with every run). | `tools/evaluate.py` only. |
| `jobs/` | Records of background jobs started from the site's buttons (the newest 60 are kept). | `tools/jobs.py` |
| `config/` | This instance's local settings and the leak-check denylist. Never committed. | By hand, with the owner |
| `TEMPLATES/` | Templates for digests, register entries, cards, pages, epics and stories. | Change with care: outputs follow them. |

## knowledge/

| Path | What | Edited by |
|---|---|---|
| `features/<slug>.md` | One card per roadmap feature. | Hand above the GENERATED marker; generated below it. |
| `topics/<slug>.md` | One card per other subject. | Same. |
| `registers/{documents,gaps,assumptions,conflicts,decisions,assets}/<ID>.md` | One file per entry. | `tools/entry.py` only; `documents/` is generated except each entry's Notes. |
| `glossary.md`, `personas.md`, `entity_register.md`, `user_knowledge.md` | Terms, personas, names and relations, owner-supplied facts. | Claude, cited. |
| `assets/scan.json`, `assets/files/`, `assets/decisions.json`, `assets/sheets/` | Every image found in the sources; the files of registered diagrams (others are extracted again when needed and pruned weekly); images someone chose to ignore; contact sheets for triage (MANTIS-IMP-008, 067). | `tools/assets.py` only. |
| `focus.json` | What the owner follows, has on the roadmap, or archived. | The site's Topics page. |
| `map/` | MAP, cards list, topics, open items, health report, graphs. | Generated by `tools/build_map.py`; never by hand. |
