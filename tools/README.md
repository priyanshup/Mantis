# tools

Run every command from the project folder: `python tools/<name>.py`; each file's first lines
explain its options. This list is written by `python tools/toollist.py` from each tool's own first
help line, so it always matches the code; edit a tool's docstring, not this file.

## Which skill should I use?

Say what you want; the skill whose description matches runs. The drafting skills below only draft: they send nothing and change no knowledge
(contract: `docs/rules/workflow/drafting.md`). `python tools/skills.py list` shows every skill; `python tools/skill_suggest.py peek` shows what is being suggested today.

| You say | Skill | Needs |
|---|---|---|
| "what did I achieve this week", "log my week" | `weekly-impact-log` | the week's tasks, follow-ups, decisions, meeting digests |
| "log this decision" | `decision-record` | the source that says it was decided; you approve before `entry.py add dec` |
| "status for leadership", "an update for X" | `stakeholder-update` | the audience's profile, card changes |
| "write this up for leadership", "one pager for X" | `executive-one-pager` | a framed feature card |
| "review this PRD", "check this spec" | `prd-reviewer` | the document, the feature card |
| "are we ready to launch", "premortem for X" | `premortem-release-readiness` | the feature card, open items |
| "who do I need to align", "map the people around X" | `stakeholder-map` | people, cards, follow-ups |
| "quarterly review" | `quarterly-results-review` | the quarter's records and your goals |
| a feature, jobs, persona, metrics, epic, edge cases | `pm-feature-framing`, `pm-jtbd`, `pm-personas`, `pm-success-metrics`, `pm-epics-stories`, `pm-edge-cases` | see docs/system/SKILLS.md |
| prose before it is handed over | `pm-plain-writing`, then `humanizer` | the draft |
| a file in the inbox | `python tools/inbox_outcomes.py list`, or Sources > Inbox | `docs/rules/workflow/inbox.md` |


## Everyday

| Tool | What it does | Needs |
|---|---|---|
| `pull.py` | Pull: what changed in Jira, Confluence and the inbox since the last pull, digested card by card. | standard library |
| `build_map.py` | Build Mantis's navigation map and reference graph. | standard library |
| `serve.py` | Serve the Mantis site at http://localhost:8000 and rebuild it when Markdown changes. | standard library |
| `tasks.py` | Add to or read the owner's task list from the command line (Claude uses this on request). | standard library |
| `followups.py` | Follow-ups per person: topics to raise with someone, or things waiting on them. | standard library |
| `brief.py` | Meeting briefs: "I'm meeting Sam now, what should I discuss?" | standard library |
| `briefcode.py` | Code-first briefs: code writes the factual sections, one model call picks and words the top points (algorithms report, candidate 2). | standard library |
| `export.py` | Turn a finished Mantis Markdown page into an editable Word file or slide deck, locally. No network, no AI, no skill. | python-docx, python-pptx |
| `away.py` | Away planner and handover. | standard library |
| `schedule.py` | The owner's recurring meetings and away periods. | standard library |
| `deadlines.py` | Suggested deadlines for undated tasks. | standard library |
| `people.py` | People the owner works with, read from mantis/knowledge/people.md. | standard library |
| `steps.py` | Next steps on cards: read the "## Next steps" table from every card's curated part. | standard library |
| `jobs.py` | Background jobs started from the site's buttons. | standard library |
| `inbox_outcomes.py` | What happened to each file in mantis/00_inbox: an explicit outcome, remembered by name and content hash. | standard library |
| `skill_suggest.py` | When to suggest a drafting skill: one line each, shown at most once a day, easy to dismiss, never run (docs/rules/workflow/drafting.md). | standard library |

## Ingest and answers

| Tool | What it does | Needs |
|---|---|---|
| `extract.py` | Turn inbox files into clean Markdown before Claude reads them (saves most of the reading tokens). | markdownify, pypdf, python-docx, python-pptx |
| `mishear.py` | Mishearings: words speech-to-text gets wrong. | standard library |
| `classify.py` | Classify a new document against the corpus before ingest. | standard library |
| `entry.py` | Read and write Mantis registers: one file per entry. | standard library |
| `entities.py` | Batch changes to the entity register in one call. | standard library |
| `answers.py` | Check the owner's answers before recording them. | standard library |
| `contradictions.py` | Contradiction check: what to compare when a source arrives or a summary is refreshed. | standard library |
| `support.py` | Does the cited source support the claim? An AI verifier, fed by code. | standard library |
| `estimates.py` | Import the team's estimation sheet onto the roadmap cards. | openpyxl |
| `assets.py` | Knowledge assets: reusable diagrams and visuals from the sources. | pillow, pypdf |
| `apply_edits.py` | Apply page, epic and story edits the owner saved from the site (mantis/00_inbox/edit-*.md). | standard library |
| `cardpass.py` | Card pass, code first: code drafts, one model call proposes, code checks, the owner applies exactly the bytes shown. | standard library |

## Look up

| Tool | What it does | Needs |
|---|---|---|
| `ask.py` | Ask Mantis a question; get a sourced answer. | standard library |
| `search.py` | Search index for questions: SQLite full-text search plus the entity graph. | standard library |
| `peek.py` | Read a digest in two tiers: the short form (title, confidence, open items and Summary), then one section at a time. | standard library |
| `graph.py` | Query the Mantis entity graph (built by build_map.py into map/entities.json). | standard library |
| `readiness.py` | Decision readiness of roadmap features: problem evidence, measurement plan, launch review. | standard library |
| `decisions.py` | Decisions know what they rest on. | standard library |

## Housekeeping and setup

| Tool | What it does | Needs |
|---|---|---|
| `maintain.py` | Mantis housekeeping: safe automatic cleanup plus a health report. | standard library |
| `session_start.py` | SessionStart hook: start the site and tell Claude what is waiting in the inbox. | standard library |
| `init.py` | Create an empty Mantis knowledge base on a new machine. | standard library |
| `skills.py` | The skills Mantis relies on: one manifest, one command to restore them on a new machine. | standard library |
| `archgraph.py` | Write docs/system/MODULE_GRAPH.md: which layer of tools/ imports which, as Mermaid diagrams. | standard library |
| `leakcheck.py` | Check that files bound for the public engine repo carry no knowledge. | standard library |
| `selftest.py` | Self-test for the Mantis engine. Run before every commit (the pre-commit hook does). | standard library |
| `toollist.py` | Write tools/README.md, the one list of tools, from each tool's own first help line. | standard library |
| `codemap.py` | Write docs/system/CODEMAP.md: every tool and front-end file with its one-line purpose, size and neighbours. | standard library |
| `folderguide.py` | Folder guide: what every folder is for, written once in docs/system/FOLDERS.json and shown in two generated places. | standard library |
| `readme_html.py` | Make docs/mantis-readme.html from README.md: one page, light and dark theme, a contents list, diagrams drawn offline. | markdown |
| `stylelint.py` | Style lint: keeps colour, type and layout in the theme, not in widgets. | standard library |
| `unusedcss.py` | Find (and with --apply remove) CSS rules whose class or id appears nowhere in the site. | standard library |
| `citations.py` | Citation checks that code can do: do the cited sources exist and belong where they are cited? | standard library |
| `repeats.py` | Repetition check: what an output says twice. Stdlib, no AI. | standard library |
| `evaluate.py` | Evaluation set: does Mantis still get known cases right? | standard library |
| `answered.py` | What the owner has already settled, so Mantis never asks it again. | standard library |
| `prune_sources.py` | Free space in the source snapshots without losing evidence. Stdlib for planning; pypdf to keep text. | standard library |
| `refresh_report.py` | What a card refresh changed and what it cost: curated part before and after, plus exact token use. | standard library |
| `algomeasure.py` | Measure the code-first routes offline, and compare a later paid run with the baselines of the algorithms report. No model call. | standard library |

## Jira and Confluence (read-only)

| Tool | What it does | Needs |
|---|---|---|
| `atl.py` | Jira and Confluence, read-only: fetch, mirror and compare with what Mantis already holds. | standard library |
| `tasksplit.py` | Check an epic's BE/FE task split against its plan: lint the plan offline, then compare Jira with it (read-only). | standard library |

## Modules (used by the commands)

| Tool | What it does | Needs |
|---|---|---|
| `build_site.py` | Build the read-only Mantis website from the Markdown files. | standard library |
| `theme.py` | The theme: site_config/theme.json -> assets/tokens.css, plus checks. | standard library |
| `layout.py` | The layout: site_config/layout.json -> window.APP_LAYOUT, plus checks. | standard library |
| `wiring.py` | Wiring check for the app: every control it draws must be connected to something. | standard library |
| `site_chrome.py` | Page chrome both page shells share: head links, theme-colour meta tags and the theme switch. | standard library |
| `pagecheck.py` | Static checks for the packages tools/pagebuild/ (page builders), tools/webserver/ (the site server) and tools/pullkit/ (the pull), run by selftest.py. | standard library |
| `sitecache.py` | Incremental site build (Phase 3, task 1). | standard library |
| `csskit.py` | A small CSS walker: list a stylesheet's rules with their positions, and rewrite it keeping only the rules a test keeps. | standard library |
| `site_app.py` | The front end (2026-11-11): the approved mock's own screens, run on live data. | standard library |
| `cards.py` | Cards: the reading layer for every subject. | standard library |
| `changes.py` | What changed, and which card summaries are behind. | standard library |
| `index_gen.py` | Generate the knowledge index entries (registers/documents/<ID>.md) from digests. | standard library |
| `kgraph.py` | Entity knowledge graph for Mantis. | standard library |
| `tasks_store.py` | The owner's task list: storage, validation and the daily rollover. | standard library |
| `edit_common.py` | Shared by build_site.py and apply_edits.py: what part of an output file the owner can edit. | standard library |
| `frontmatter.py` | The one front-matter reader for Mantis files: digests, cards, outputs. | standard library |
| `buildlock.py` | One build at a time: the site server, a background job and a chat session can all start one. | standard library |
| `textcache.py` | Cached file reads for the rebuild. | standard library |
| `extra.py` | Live data for the Today and People pages: follow-ups, suggested deadlines, meetings, away, briefs. | standard library |
| `local_config.py` | Read this instance's local settings (mantis/config/settings.json). Never committed. | standard library |
| `onecall.py` | The one model call of a code-first route (the card pass, tools/cardpass.py; the code-first briefs, tools/briefcode.py). | standard library |
| `cardpass_check.py` | The checks a model-proposed card edit must pass before it is shown (tools/cardpass.py). Code only, no model. | standard library |

## Other

| Tool | What it does | Needs |
|---|---|---|
| `affected.py` | Which checks does a change need? (IMP-112 item 8) | standard library |
| `assoc.py` | How an open question relates to a feature card. | standard library |
| `backup.py` | Daily local copy of the owner's data, with a restore command (IMP-112 item 6). | standard library |
| `blocked.py` | Blocked tickets for the daily brief, read from the local Jira mirror. No model, no call to Jira, nothing written. | standard library |
| `briefcheck.py` | Is today's daily brief worth preparing? (IMP-099) A pure rule used by session_start.py. | standard library |
| `cardkeys.py` | The Jira keys and Confluence page IDs each card stands on (IMP-113): a generated map, never hand-kept. | standard library |
| `cardreview.py` | Record that a source was reviewed for one card and needs no change there. | standard library |
| `consolidate.py` | Consolidation proposals and safe archiving of digests (IMP-109). Nothing is ever deleted: originals move to mantis/03_archive and each move is logged. | standard library |
| `context.py` | Where do things stand on a subject? A few hundred tokens instead of the card and its digests (IMP-109). | standard library |
| `corefresh.py` | Core files stay current (improvement plan, IMP-121 step 5). | standard library |
| `datafile.py` | Reading and writing the owner's own data files (tasks, follow-ups, Growth, schedule, focus, the Atlassian settings). IMP-112 item 6. | standard library |
| `diagramdraft.py` | Draw a diagram DRAFT from one card: code gathers the evidence and checks structure and source links, Claude writes the content. | standard library |
| `diagramrender.py` | Draw a validated diagram spec (flow, sequence or context) as Mermaid source and as an inline SVG. | standard library |
| `digesthealth.py` | The digest-health report (IMP-109): is the knowledge staying cheap to read? | standard library |
| `docdate.py` | When was the document written, not when did Mantis add it? (IMP-055) | standard library |
| `dupcheck.py` | Possible duplicates before something new is created: a task, a follow-up, a register entry or a card. Code only, no AI. | standard library |
| `focus_rank.py` | Focus ranking in shadow mode (improvement plan, IMP-121 step 6). Read-only: it changes no task and no list. | standard library |
| `freshness.py` | Cross-card freshness: a change that matters to something else is shown, not found by accident. | standard library |
| `glossary.py` | Look up glossary terms instead of reading the whole glossary (IMP-100). | standard library |
| `growth.py` | The owner's growth record (Growth tab): opportunities to step up, what came of them, learnings, recognition. | standard library |
| `guard.py` | The self-running safety net (IMP-112 item 1): runs the checks without anyone asking, records the result for the Health page. | standard library |
| `guard_browser.py` | Real-browser checks of the running site, run by the Playwright interpreter (not by Mantis's Python). IMP-112 item 1. | standard library |
| `healthstate.py` | Health history: what is wrong now, what stopped being wrong, what could not be checked. | standard library |
| `history.py` | History on request: earlier versions of a document, read from the archive, for questions that explicitly ask about the past. | standard library |
| `inputscheck.py` | Does the incremental build know every file it reads? (IMP-111 step 7) | standard library |
| `jobguard.py` | Tripwire for unattended jobs that must not change knowledge (improvement plan, IMP-120 step 3, hardened 2026-11-20). | standard library |
| `knowledge_log.py` | Append-only history of knowledge changes made through Mantis's own write routes (review B19). | standard library |
| `learn.py` | Learning from what you tell Mantis: it is filed where it belongs, only after you approve. | standard library |
| `meetingnotes.py` | Recurring-meeting notes without a full source and digest each time (IMP-105). | standard library |
| `noconsole.py` | No console windows from background work (Windows). | standard library |
| `peopleview.py` | The people command line: list everyone, or show one person with their follow-ups (the part of tools/people.py that needs tools/followups.py). | standard library |
| `pilot.py` | Test runner for the Ask pilot (IMP-122 step 1): does a cheaper model answer as well as the current one? | standard library |
| `protect_status.py` | What protects the owner's data and catches engine breakage, as facts for Today and System health (read only). | standard library |
| `pulldraft.py` | Draft a pull pass by code, so the AI proofreads instead of retyping (IMP-114 items 1 and 2). | standard library |
| `queryterms.py` | The words of a question, and what they expand to: shared by ask.py and search.py so neither imports the other. | standard library |
| `reconcile_weekly.py` | The weekly reconcile, as Windows Task Scheduler runs it: `atl.py reconcile --fetch`, once, with a lock and bounded retries. | standard library |
| `scope.py` | Market scope for retrieval: which market a source is recorded for, and which one a question names. | standard library |
| `site_pages.py` | Page types and their bundles for the content pages. | standard library |
| `site_shell.py` | The shell of the content pages (feature, topic, people, library, documents, changes, work): the app's header, a main area, and | standard library |
| `skillscan.py` | Optional, manual: run Claude skills through NVIDIA SkillSpector and keep a record. Nothing in Mantis calls this automatically or blocks on it (owner decision, 2026-12-16; it was a rule from 2026-11-12). | standard library |
| `snapshots.py` | Structure snapshots of the built pages: a change to markup shows up as a diff the owner can accept (IMP-112 item 1). | standard library |
| `tempcheck.py` | Leftover browser profiles and headless browsers in %TEMP% (IMP-112 item 7). Reports on Health; cleans only when asked. | standard library |
| `thinking.py` | How Mantis thinks: one read-only Health section that answers five questions from files that already exist. | standard library |
| `topicmap.py` | The file-to-topic map (IMP-109): for every feature and topic card, which files hold its knowledge and what each costs to read. | standard library |
| `vault.py` | The source vault: a second copy of every source file, outside OneDrive (improvement plan, IMP-120 step 4). | standard library |

## Files that are not commands

| File | Role |
|---|---|
| `pagebuild/` | The page builders, one module per page type, and the shared parts they import |
| `pullkit/` | The pull split by job: state, grouping, commands, brief, filters; `pull.py` keeps the command line |
| `atlassian/` | Jira and Confluence: the client, the stores, the mirror and its updates, the rules for what a pull keeps; `atl.py` keeps the command line |
| `webserver/` | The site server split by job: config, watching, inbox, focus, the request handler |
| `site_assets/` | The site's CSS, JavaScript, logo and vendored libraries |
| `githooks/pre-commit` | Runs `leakcheck.py` and `selftest.py --quick` before every commit (`git config core.hooksPath tools/githooks`) |
| `classify_config.json` | Cut-offs for `classify.py` |
