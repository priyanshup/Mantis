# SKILLS

What Mantis needs installed to work as a product assistant, and how to set it up on a new
machine. Created 2026-10-09 after the owner approved the PM skills.

## Setting up a new machine

1. Copy or sync this whole folder (it lives in OneDrive). The project skills in
   `.claude/skills/` come with it and load automatically when Claude Code opens the folder.
2. Restore the skills: `python tools/skills.py install` (idempotent; it copies the humanizer from `docs/system/vendor/` when it is missing, never overwrites a skill that is already there,
   and merges your skill settings from `mantis/config/skills.json`), then `python tools/skills.py verify`. The manifest is `docs/system/skills.manifest.json`.
3. Install the Python packages the tools use: `python -m pip install -r requirements.txt`.
   The site then starts by itself with each Claude Code session (or run
   `python tools/serve.py --open`, or double-click `Open Mantis.cmd`).
4. Open the folder in Claude Code and ask: "Read CLAUDE.md and docs/system/SKILLS.md and check that every
   skill listed is available." Claude lists anything missing.

Claude's private memory does not move between machines. Everything it must know is in the
repo: rules in `docs/rules/OUTPUTS_GUIDE.md`, `docs/rules/workflow/README.md` and `docs/rules/WRITING_STYLE.md`, terms in
`mantis/knowledge/glossary.md`.

## Project skills (in the repo, nothing to install)

| Skill | Use it for | Method |
|---|---|---|
| `pm-feature-framing` | Spotting and framing a feature, MVP scope, RICE | Opportunity solution tree, Shape Up pitch, RICE |
| `pm-jtbd` | Jobs to be done | Job stories (Intercom) |
| `pm-personas` | Persona cards and the persona register | Nielsen Norman Group persona types |
| `pm-success-metrics` | Metrics with baseline and target | Google HEART, Goals-Signals-Metrics |
| `pm-epics-stories` | Epics, stories, acceptance criteria | Team format (reference in `CLAUDE.local.md`), INVEST, Given/When/Then |
| `pm-edge-cases` | Boundary scenarios | Example mapping plus Mantis checklist |
| `pm-plain-writing` | Clear, non-repetitive writing | GOV.UK clear language |
| `apple-motion` | Site motion: springs, gestures, interruptible transitions (renamed from a second `apple-design` on 2026-10-10 so it no longer shadows the user-level HIG reviewer) | Apple WWDC talks, from github.com/emilkowalski/skills |
| `emil-design-eng` | Site UI review (Before/After/Why table), animation rules | Emil Kowalski, same repository |
| `break-ui` | Stress-testing site screens with worst-case data | Same repository (with `CATALOG.md`) |
| `pm-ramp-up` | Getting to a first useful result with an unfamiliar tool, system or dataset; the owner runs it by name, it never starts by itself | One blocking question at a time; first-result plan |
| `weekly-impact-log` | The week's log of what you did and what it changed | Mantis's own records; no invented impact |
| `decision-record` | A decision entry from what a source says was decided | `entry.py` and `decisions.py`; you approve before it is written |
| `stakeholder-update` | A short update for one audience | Answer first, three points, decisions needed, risks |
| `executive-one-pager` | One page for a leader's decision | Problem, options, recommendation, measure |
| `prd-reviewer` | Findings on a PRD or spec, not a rewrite | A fixed checklist plus what the cards and sources say |
| `premortem-release-readiness` | What could go wrong at launch, and whether the evidence says it is ready | Pre-mortem and readiness checks |
| `stakeholder-map` | Who to align, in what order, about what | People, cards and follow-ups; stance only when a source says it |
| `quarterly-results-review` | A quarter's results against the goals you state | Output kept apart from outcome |
| `review-animations` | Reviewing site motion | Same repository (with `STANDARDS.md`) |

The eight drafting skills (from `weekly-impact-log` down) are original to Mantis and share one contract, `docs/rules/workflow/drafting.md`: facts apart from assumptions and
recommendations, nothing invented, at most 3 to 5 questions, drafts only, your templates. They carry no company data; your voice, stakeholders and examples are read from `mantis/config/voice.md`
and `CLAUDE.local.md`. Their templates are in `mantis/TEMPLATES/`. Sources for each method are inside the skill file. Review site changes on real screenshots, not
by reading CSS: `npm i playwright-core` in a scratch folder, `npx playwright-core install
chromium-headless-shell` (Edge headless is blocked by policy), then screenshot
http://localhost:8000 pages at 1440 and 1024 px in light and dark.

## User skills (install once per machine)

| Skill | Why | Where from |
|---|---|---|
| `humanizer` | Removes AI writing patterns before anything is handed over (`docs/rules/WRITING_STYLE.md`) | https://github.com/blader/humanizer, into `~/.claude/skills/humanizer/` |
| `apple-design` | Optional. UI and design reviews against Apple's Human Interface Guidelines; not needed for PM documents | Already in `~/.claude/skills/` on the current machine; source not recorded |

## Tools

Every Mantis command and module, what it does and which packages it needs: `tools/README.md`. That
list is written by `python tools/toollist.py` from each tool's own help text, so it cannot drift;
`python tools/selftest.py` fails when it is out of date.

### Jira and Confluence (read-only)

`tools/atl.py` reads Jira and Confluence and never writes to them. Keys live in `mantis/config/.env`
(never committed): `JIRA_URL`, `JIRA_EMAIL`, `JIRA_API_TOKEN` and the same three with `CONFLUENCE_`.
When a token expires, replace its line and save. Filters, saved queries and the Jira fields to keep
are in `mantis/config/atlassian.json`.

**Filters** decide what a pull fetches. Each has a label, a type (jira: JQL that picks the root
issues, whose children are followed; confluence: a page URL or ID for its whole tree, or CQL), an
active flag, its last run and what that run found. Pages Mantis has digested are always checked.

| To | Run |
|---|---|
| See the filters | `python tools/pull.py filters` |
| Add one | `python tools/pull.py filter add jira "Label" "project = X AND ..."` (or `confluence "Label" <page URL>`) |
| Change, switch on or off | `python tools/pull.py filter set <id> [--label X] [--value V] [--on \| --off]` |
| See how many items it selects | `python tools/pull.py filter test <id>` |
| Remove one | `python tools/pull.py filter remove <id>` |

The bulk and one-off reads:

| To | Run |
|---|---|
| Check both keys work | `python tools/atl.py login` |
| Save your starred Jira filters by name | `python tools/atl.py filters` |
| List what a saved query or any JQL returns | `python tools/atl.py jira changed-24h` or `python tools/atl.py jira "project = X AND ..."` |
| Fetch Features with all their children, and the pages they link | `python tools/atl.py sync-jira [query name]` |
| See a folder's outline (titles only) | `python tools/atl.py tree <root name or page URL>` |
| Mirror a folder's pages (only changed ones are fetched) | `python tools/atl.py sync-confluence [root name]` |
| Compare the mirrored pages with the digests | `python tools/atl.py compare` |
| Fetch single pages or issues | `python tools/atl.py page <url> ...`, `python tools/atl.py issue <KEY> ...` |
| Download a page's images and diagrams (once each) | `python tools/atl.py attachments <url> ...`, or `--digested` for every page a digest names |

The Confluence token needs these read-only classic scopes: `read:confluence-content.all`,
`read:confluence-user`, `read:confluence-space.summary`, `readonly:content.attachment:confluence`
(images and diagrams) and `search:confluence` (searches). Never tick `write:`, `delete:` or `manage:`.

To save a query for `atl.py jira`, add it under `jira_queries` in the config with a short name. To
follow another folder or query in every pull, add a filter. Reports go to `mantis/mirror/reports/`.
Nothing fetched is digested until the owner starts a pull (`docs/rules/workflow/pull.md`).

Removed: the Quor MCP server (2026-10-09, AD-015). Its compress-every-read instruction clashed with
keeping citations, and it indexes code only. To restore it, put its entry back in `.mcp.json`
(`python -m quor.mcp.launcher`).

## What Mantis defines and loads (inventory, 2026-12-02)

| Kind | Where | What it does | Trigger | Overlaps and rules |
|---|---|---|---|---|
| Project skills (20) | `.claude/skills/<name>/SKILL.md`, listed in `docs/system/skills.manifest.json` | the table above | each skill's `description` | `pm-*` frame and write; the drafting skills draft from records; `emil-design-eng`, `apple-motion`, `break-ui`, `review-animations` review the site's UI |
| User skills | `~/.claude/skills/` (`humanizer`; `apple-design` is optional) | writing clean-up; HIG reviews | on all writing (`WRITING_STYLE.md`); by request | `apple-motion` was renamed so it no longer shadows `apple-design` |
| Skill overrides | `.claude/settings.json` (`skillOverrides`): four skills are `user-invocable-only` | stops them starting by themselves | you type the name | your own overrides go in `mantis/config/skills.json` |
| Hook | `.claude/settings.json` SessionStart runs `tools/session_start.py` | starts the site, reports the inbox and core files, and offers drafting skills (`skill_suggest.py`) | every session | suggestions are one line, once a day, never run |
| Optional safety scan | `tools/skillscan.py` (SkillSpector) | scans skills when you run it; nothing calls it automatically | only when you run it | advisory: it blocks nothing and raises no warnings on Health, at session start or in `selftest` |
| Manifest and restore | `tools/skills.py`, `docs/system/skills.manifest.json`, `docs/system/vendor/` | `list`, `verify`, `install`; checksums; the humanizer's licensed copy | new machine, `selftest` | `verify` fails on a missing, changed or undeclared skill |
| Templates | `mantis/TEMPLATES/` | the shapes outputs and drafts take | named by each skill | seven added with the drafting skills: `impact-log`, `stakeholder-update`, `one-pager`, `prd-review`, `premortem`, `stakeholder-map`, `quarterly-review` |
| Rules | `docs/rules/` and `docs/rules/workflow/` | how every task is done; `drafting.md` and `inbox.md` are the newest | `CLAUDE.md` reading order | skills point to the rules instead of repeating them |
| Commands and agents | none of its own: the site's buttons run `tools/jobs.py` jobs; there is nothing under `.claude/commands` or `.claude/agents` | | | |

## Which skill should I use?

| You say | Skill |
|---|---|
| "what did I achieve this week", "log my week" | `weekly-impact-log` |
| "log this decision" | `decision-record` |
| "status for leadership", "an update for X" | `stakeholder-update` |
| "write this up for leadership", "one pager for X", "I need a decision from X" | `executive-one-pager` (frame the problem first with `pm-feature-framing` if it is not clear) |
| "review this PRD", "check this spec" | `prd-reviewer` |
| "are we ready to launch", "premortem for X" | `premortem-release-readiness` |
| "who do I need to align", "map the people around X" | `stakeholder-map` |
| "quarterly review", "how did the quarter go" | `quarterly-results-review` |
| a feature, its jobs, persona, metrics, epic or edge cases | `pm-feature-framing`, `pm-jtbd`, `pm-personas`, `pm-success-metrics`, `pm-epics-stories`, `pm-edge-cases` |
| writing to hand over | `pm-plain-writing`, then `humanizer` |

**Suggested, never run**, at these moments (`python tools/skill_suggest.py peek`): a meeting digest holds decisions no entry cites (`decision-record`); a feature in build nears its review date
(`premortem-release-readiness`); Friday from 13:00 (`weekly-impact-log`); a leadership meeting or 1:1 within three hours (`stakeholder-update`); a file named like a PRD or spec arrives
(`prd-reviewer`); a new conflict appears (`stakeholder-map`); the last 10 days of a quarter (`quarterly-results-review`). Each is one line, shown at most once a day, dismissed with
`python tools/skill_suggest.py dismiss KEY`. They are heuristics that offer; they run nothing and write nothing.

## Required, optional and unavailable skills

`python tools/skills.py verify` reports each manifest entry as **required** (a missing or changed one fails), **optional** (absent is reported as information; `apple-design` is optional) or
**unavailable** (an optional skill whose entry says `install: blocked`, because neither a copy nor its source and licence are recorded, so `install` cannot supply it). The four design skills
derived from emilkowalski/skills are MIT-licensed; their licence text and a notice are in `docs/system/vendor/emil-skills/`, and `verify` fails if that notice is missing.

## Scanning skills (SkillSpector): optional and manual

Since 2026-12-16 the scan is not part of the normal workflow: session start, Health, the build and `selftest` no longer run or read it, and no skill is blocked because of it. The tool and its record (`%LOCALAPPDATA%/Mantis/skillscan.json`) are kept for the day you want a scan. Skills are still reviewed by reading them, and `tools/skills.py verify` still checks that project skills are present and unchanged. Claude Code itself and other tools that scan or restrict skills on their own are outside Mantis and are not affected by this change.

A scan is a static, local pattern check (`--no-llm`); a SAFE verdict means it found no known pattern, not that the skill is safe. Reading the skill is still the owner's check.
- **Prerequisites:** `uv` and the pinned SkillSpector install command in `tools/skillscan.py` (it needs Python 3.13 beside your own Python). Nothing fails when it is missing.
- **Keep the install path short on Windows:** SkillSpector's dependencies include files with very long names. If the tool folder's full path pushes any file past 260 characters, Python cannot import it, the scan reports "No module named ..." and every skill shows as blocked. A normal `%APPDATA%\uv\tools` is fine; a deeply nested folder is not. In one test this looked like dependency drift but was not: the newest dependencies (anthropic 2.16.0) scan correctly at a short path.
- **Run:** `python tools/skillscan.py` scans every skill that is new or changed (about 6 minutes for 21 skills in a clean test), then `python tools/skillscan.py --list`.
- **What recording writes:** one file, `%LOCALAPPDATA%/Mantis/skillscan.json`, outside the repository: per skill the verdict, score, findings, scope, scanner version, scan time, and a content fingerprint
  (a SHA-256 over every file's path and bytes). Nothing in the skill folders or the knowledge base changes. A scan result is void when the fingerprint or the scanner version differs, so an edited
  skill shows "changed" until it is scanned again; a CAUTION or DO_NOT_INSTALL verdict is usable only after you accept it in writing (`--accept <name> "<reason>"`), and that acceptance ends with the next edit.
- **Expect two CAUTION verdicts on a new machine:** `break-ui` (its text quotes "ignore previous instructions" as something to flag) and `review-animations` (the scanner notes it analysed `STANDARDS.md` only partly). The owner accepted both in writing on
  2026-11-12 on the original machine; an acceptance is kept in that machine's `skillscan.json`, not in the repository, so on a new machine either restore that file from a backup or read the findings and accept again
  (`python tools/skillscan.py --accept <name> "<reason>"`).
  A restored acceptance counts only while the skill's content fingerprint, the verdict and the SkillSpector version all match what was accepted; otherwise the skill shows "changed" or "scanned with an older SkillSpector" and needs a fresh acceptance. Nothing carries an old acceptance onto changed content.
- **What a clean test could and could not show (2026-12-02):** with an empty home folder and empty `%LOCALAPPDATA%`, `skills.py install`, `verify`, `init`, `build_map.py` and the scan ran, and `selftest` failed only on those two verdicts. `pip install -r requirements.txt` and the
  SkillSpector install were not re-run from nothing in that test.
- **A candidate scan** (`python tools/skillscan.py <folder>`) prints the verdict and records nothing.
- **A finding is read, not silenced:** a skill's approval rules are never reworded to satisfy a pattern. (`quarterly-results-review` once scanned CAUTION with no findings because its frontmatter was not valid YAML and the
  scanner could not read its name; the fix was the frontmatter, and `verify` now checks for it.)

## Adding a skill later

Put it in `.claude/skills/<name>/SKILL.md` with a `name` and a one-line `description`
saying when to use it (and when not to), keep it to one page, add a row above, and add its entry to
`docs/system/skills.manifest.json` (`python tools/skills.py checksum <name>` prints the checksum). `python tools/skills.py verify` and `selftest` fail until it is listed. Optionally run
`python tools/skillscan.py` on a new or changed skill. Anything adapted from a public repository goes in with its licence notice and the pinned commit in the manifest;
`deanpeters/Product-Manager-Skills` (CC BY-NC-SA 4.0) is a source of ideas only and is never copied.
