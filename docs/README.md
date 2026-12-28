# docs

How Mantis works. Three groups, by the question each answers.

## rules/ — how Mantis must behave

| File | Read it when |
|---|---|
| `MANTIS_CORE.md` | First, in every session: the rules, the triggers, the reading order and what code enforces. |
| `PROJECT_VISION.md` | Always: the purpose and the rules that never change. |
| `workflow/README.md` | Index of the procedures: which file in `workflow/` to read for each task. |
| `workflow/` | One file per task (pull, ingest, inbox, answers, edits, day, questions, growth, drafting, ramp-up, learn). `workflow/README.md` names which. |
| `RULES_AND_TERMS.md` | Rules, definitions and terms. A checklist step points to a rule (confidence, conflicts, assumptions). Open only the section named. |
| `OUTPUTS_GUIDE.md` | Writing anything for a reader: feature pages, epics, stories, answers. |
| `WRITING_STYLE.md` | Checking tone and wording before handing text over. |
| `DESIGN.md` | Changing how a screen looks or reads. |
| `DEVELOPMENT_GUIDELINES.md`, `ENGINEERING_PLAYBOOK.md` | Changing the site or the tools: the code rules, then the method for each kind of work. |

## system/ — how Mantis is built

| File | Read it when |
|---|---|
| `SYSTEM_ARCHITECTURE.md` | Changing how the pieces fit: layers, generated files, the site. |
| `DECISION_LOG.md` | You need the reason behind a design choice (AD-001 onwards). |
| `generated/FOLDER_GUIDE.md` | Finding out what a folder is for and whether it is private (generated from `FOLDERS.json`). |
| `MAINTENANCE.md` | Cleaning up: what is generated, what is removed automatically, what is kept. |
| `SKILLS.md` | Setting up a machine, or choosing a skill or tool. |
| `site-journeys/SITE_JOURNEYS.html` | Open in a browser: pictures of every site page, how pages connect, what each action does, and pages with no way in. |

`generated/CODEMAP.md`, `generated/MODULE_GRAPH.md`, `generated/FOLDER_GUIDE.md` and `mantis-readme.html` are generated: change their source, not them. `docs/system` is committed except `DECISION_LOG.md`, which names company detail and is git-ignored.

## project/ — plans and history (private, git-ignored)

| File | Read it when |
|---|---|
| `IMPROVEMENT_BACKLOG.md` | Recording or picking up an idea for improving Mantis itself (shown on the site's backlog page). |
| `PROJECT_PLAN.md` | Checking what was planned for Mantis and in what order. |
| `RENAME_LOG.md` | You meet the old name PKB and need to know what changed. |
