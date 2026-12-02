<div align="center">

# Mantis

### Your product knowledge, connected. Your day, clearer. Your impact, evidenced.

A private workbench for product managers and product owners. It runs on your own computer and turns meeting notes, tickets and documents into a daily plan, recorded
decisions and a record of your work, with sources you can check.

Built on [Claude Code](https://claude.com/claude-code) · Markdown source of truth · Runs on your machine

![Mantis Today page with example data](docs/images/today-example.png)

<sub>Example data only: invented tasks and meetings, not a real workspace.</sub>

</div>

---

## Who it is for

Product managers and product owners whose work sits in fragments: decisions in meeting notes, requirements in wiki pages, blockers in chat, and the one detail they need in an email from
three weeks ago. It is a personal tool for one person, not a team product.

## What you get

1. **A plan for today.** Tasks rank themselves (priority, then the nearest date, then the shortest), can be seen as a list or a board, and Today suggests what to do next and why.
2. **Decisions and questions that are kept.** Mantis's rules require every statement in the knowledge base to cite its source or be marked as an assumption, and citations are checked on every rebuild.
   Gaps, conflicts and decisions are recorded for you to settle; only you close a question.
3. **Meetings you walk into prepared, and leave with follow-ups.** A brief per person or meeting, takeaways that become tasks and follow-ups, and handovers for when you are away.
4. **A record of your work.** A growth record you control, and drafting skills for a weekly impact log, stakeholder updates, one-pagers and a quarterly review, built from what Mantis recorded.
   The skills are told to label what is unknown instead of filling it in; you still check each draft against the sources it names.

## What makes it different

- **Cited or flagged.** A claim has a source or is marked as an assumption. When two sources disagree Mantis records both and leaves the choice to you.
- **Changes are shown before they are written.** The in-app pull previews its proposals, takes a backup, writes only the cards you approve and can undo each one. In chat, a pull or a card refresh shows
  its proposed changes before it writes.
- **Yours.** Knowledge is Markdown on your disk and is the source of truth; your tasks, meetings and growth entries are small JSON files. Derived files (the search index `search.db`, caches and the
  generated website) can be rebuilt at any time. This repository holds the engine only.
- **Code does the routine work.** Searching, ranking and checking run as code on your machine. Writing and answering use Claude on your own subscription, and only when you start them.

> **Local storage is not local AI.** Your files stay on your computer, but when an AI feature runs, the relevant text (selected passages, digests, or, for background jobs, whatever Claude Code reads in your project)
> goes to your configured AI provider. Nothing is sent until you start something.

## The problem

Product owners drown in fragments. Decisions live in meeting notes, requirements in wiki pages,
blockers in chat threads, and the one detail you need is in an email from three weeks ago.
AI assistants help, until they confidently make something up.

**Mantis is built to avoid guessing.** Its rules require each statement it keeps to point to the source it came
from, and the citations are checked on every rebuild. When it doesn't know, it is meant to say so and add the question to your list. When two sources
disagree, it shows you both instead of picking one.

## What it does for you

### 📥 Feed it anything
Drop in Word files, PDFs, Confluence exports, meeting transcripts, or just paste a message.
Mantis reads it once, writes a cited summary, and files it under the right subjects.
Unclear names, missing dates and contradictions become questions for you to settle.
A newer version of a document keeps its identity; the earlier digest moves to an archive folder and each dated source snapshot is kept, never overwritten.

### 🗃️ Every file in the inbox gets an outcome
Digest it, mark it as used as reference (and say where it was used), mark it not relevant, or snooze it. Mantis never deletes the file, and digests it only when you start a pull. A dismissed file
comes back only when its content changes, and name rules keep files such as your own design notes out of the inbox.

### 🔄 Pull only what changed
Choose the Jira and Confluence filters you care about. Press Pull and Mantis fetches what
changed since last time, works out the difference, and sets the noise aside: a status flip,
a moved ticket, a formatting-only page edit. What's left is read one feature at a time and
summed up in a short "since last pull" brief. Mantis only reads from Jira and Confluence and
never writes to them.

### 🗂️ One page per subject, always current
Every feature and topic gets a card: a short summary, every source behind it, the open
questions and the people involved. New information shows up on the card the moment it
arrives, flagged until the summary catches up. Feature cards also name the problem, the
outcome and how success will be measured, and Mantis tells you when a feature is ready to
decide on.

### 💬 Ask, and get a sourced answer
Ask *"what's the target for this?"* and get a short answer with quotes from the sources
behind it. The quotes are checked against the sources before you see them. Ask again later
and, if nothing new has come in, you get the same answer without paying for it twice.

### ☀️ A Today page that thinks ahead
Your task list ranks itself: high priority first, then the nearest deadline, then the
shortest task, so you finish something sooner. Group tasks under a feature or a name of your
own; a group ranks with its most urgent task and folds away when you don't need it. Drag a
task or a group to where you want it and it stays there until the task is done. The same tasks can be shown as a board (New, In progress, Blocked, Done): drag a whole card to another lane, or use its ⋯ menu. Tasks left
over from earlier days are flagged so you decide on each one, and undated tasks get a
*suggested* deadline with a reason, which you accept or decline. Mantis never sets one
behind your back. Next to the list: what Mantis suggests you do today, and why.

### 🤝 Walk into every meeting prepared
Say *"I'm meeting Sam, what should I discuss?"* and get a brief in seconds: what to update
them on, what to ask, what to decide together, what to chase. Every bullet opens to its
background and source. After the meeting, save the takeaways: your actions become tasks,
what others owe you becomes follow-ups, and the next brief starts from there. Each recurring
meeting has its own page with an agenda that builds itself from what is open with the people
in it, and you can move or skip one occurrence.

### ✈️ Leave without dropping anything
Tell Mantis when you're away. It lists what falls inside that window, nudges you about what
has to happen before you go, and writes the handover for whoever covers, shaped to them:
steps and contacts for an analyst, decisions and priorities for a peer, status and risks
for your manager.

### 📄 From knowledge to Confluence and Jira
Feature pages, epics and stories are written from your sources, following your team's own
format. Before you see a draft, Mantis checks it for sentences that say the same thing
twice. After you paste a page into Confluence, Mantis remembers that version and next time
shows only the sections that changed.

### 🛡️ Checks its own work
Citations are checked on every rebuild, and claims can be checked against the source they
cite. A decision records what it rests on, and Mantis flags it when that changes.

### 🖱️ Buttons that start background jobs
Some buttons on the site start a job that runs Claude Code on your project in the background: pull, refresh a card, the daily brief, a meeting brief, the weekly status update, a handover, and Ask. They use
your own subscription, can read any file in the project, and stop to ask when a decision is yours; each can be paused, and a paused job tells you to run it in chat. Rebuilding the site is a job that runs no AI.
The site can also fetch from Jira and Confluence and show a preview, with an Undo for each card you apply.

### ✍️ Drafts for the moments that matter
Say *"what did I achieve this week"*, *"log this decision"*, *"write this up for leadership"*, *"review this PRD"*, *"are we ready to launch"*, *"who do I need to align"* or *"quarterly review"* and a skill drafts it
from what Mantis recorded, with facts, assumptions and recommendations kept apart and sources and dates attached. They are drafts only: nothing is sent, no Jira page is edited and no knowledge changes until you approve.

## How it works

```mermaid
flowchart LR
    A["📥 Inbox<br/>files, notes, pastes"] --> B["🗄️ Sources<br/>dated, never overwritten"]
    J["🔄 Pull<br/>Jira · Confluence changes"] --> B
    B --> C["📝 Digests<br/>every claim cited"]
    C --> D["🗂️ Cards<br/>one per subject"]
    C --> E["❓ Questions<br/>gaps · conflicts · decisions"]
    D --> F["🌐 Your local site"]
    E --> F
    F --> G["☀️ Today · 🤝 Briefs · ✈️ Handovers"]
    F --> H["📄 Confluence and Jira pages"]
    E -. "your answers" .-> C

    classDef in fill:#e6f4ee,stroke:#0b7a55,color:#0b3d2c;
    classDef core fill:#ffffff,stroke:#0b7a55,color:#1d1d1f;
    classDef out fill:#0b7a55,stroke:#0b7a55,color:#ffffff;
    class A,J in;
    class B,C,D,E,F core;
    class G,H out;
```

Knowledge is Markdown on your disk and is the source of truth. The website is generated from it, so there is nothing to lock you in. Tasks, meetings, follow-ups and growth entries are small JSON files, and
derived files (the SQLite search index `search.db`, caches and the generated pages) can be rebuilt at any time. The site has nine pages (Today, Tasks, Meetings, Questions, Features, Library, People, Growth and Sources),
a light and a dark theme, and a navigation rail you can collapse. Answers, page edits and dropped files wait in the inbox for the next pull, and an applied pull preview takes a backup first and can be undone
card by card. Tasks, meetings, follow-ups and growth entries are yours and are saved as you change them.

## Built on three promises

| | |
|---|---|
| **Cited or flagged** | The rules require every statement to have a source or be marked as an assumption; citations are checked, and what the checks cannot judge is yours to review. |
| **Never silently changed** | Conflicts are recorded, not resolved behind your back. Only you close a question. |
| **Yours, and shared only as needed** | Your knowledge lives on your machine, and this repository holds the engine only. Using an AI feature sends text to your AI provider under your own subscription. One-step answers and claim checks send selected passages and digests. Briefs, handovers and deep answers run Claude Code in your project, which can read any file in it. Credentials sit in a file Mantis never copies into a prompt, but a job that can read files could open it. Nothing is sent until you start something. |

## Your knowledge stays private

This is a public repository, and none of anyone's knowledge is in it, by design:

- **An allow-list `.gitignore`.** Only engine files can be committed. Everything else is skipped by default.
- **A leak check before every commit.** It blocks document IDs, email addresses, company links,
  and every name in your local knowledge: people, teams, products, markets.
- **Instance details live in local files** (`CLAUDE.local.md`, `mantis/config/`) that are never committed.

## Get started in five minutes

You need Python 3.12+, Git, and VS Code with the Claude Code extension.

```bash
git clone https://github.com/priyanshup/Mantis.git
cd Mantis
python -m pip install -r requirements.txt
python tools/init.py                      # creates your empty, private knowledge base
python tools/build_map.py                 # builds the site and indexes from it
python tools/skills.py install            # restores the skills, then: python tools/skills.py verify
git config core.hooksPath tools/githooks  # turns on the leak check
python tools/serve.py --open              # opens http://localhost:8000
```

Then:

1. Tell Mantis who you are in `CLAUDE.local.md`.
2. Open the folder in Claude Code.
3. Drop your first documents into `mantis/00_inbox/` and say *"pull"*.
4. Optional: connect Jira and Confluence. Put your keys in `mantis/config/.env`, check them
   with `python tools/atl.py login`, then add filters with `python tools/pull.py filter add`
   or on the Sources page.

The full guide, covering new machines, restarting the site and switching AI provider, is in
[`docs/system/SETUP.md`](docs/system/SETUP.md).

## Not tied to one AI

Mantis runs best on Claude Code, but nothing in your knowledge base depends on it. Other
assistants (Copilot, Codex, Cursor, Gemini) start from [`AGENTS.md`](AGENTS.md) and follow the
same rules. Switch tools and your knowledge comes with you.

## Under the hood

| Path | What's inside |
|---|---|
| `tools/` | Python commands: ingest, pull, check, verify, search, build, serve, tasks, follow-ups, briefs, background jobs |
| `tools/site_assets/` | The website: hand-written CSS and JavaScript, no framework, no build step |
| `docs/rules/` | How Mantis must behave: citing, ingesting, pulling, writing for a reader |
| `docs/rules/workflow/` | One file per task: pull, ingest, answers, questions, your day |
| `docs/system/` | How it's built: architecture, setup, maintenance |
| `mantis/TEMPLATES/` | Templates for digests, cards, feature pages, epics, stories, briefs, meeting notes and handovers |
| `.claude/skills/` | 20 project skills, with sources, licences and checksums in `docs/system/skills.manifest.json` (plus the humanizer, a required user skill that `skills.py install` restores) |

## Skills

| For | Skills |
|---|---|
| Framing and writing | `pm-feature-framing`, `pm-jtbd`, `pm-personas`, `pm-success-metrics`, `pm-epics-stories`, `pm-edge-cases`, `pm-plain-writing`, `pm-ramp-up` |
| Drafting from your records | `weekly-impact-log`, `decision-record`, `stakeholder-update`, `executive-one-pager`, `prd-reviewer`, `premortem-release-readiness`, `stakeholder-map`, `quarterly-results-review` |
| The site's own UI | `emil-design-eng`, `apple-motion`, `break-ui`, `review-animations` (MIT-licensed, derived from [emilkowalski/skills](https://github.com/emilkowalski/skills); notice in `docs/system/vendor/emil-skills/`) |
| User skills | `humanizer` (required, restored by `skills.py install`); `apple-design` (optional, not installed by Mantis) |

Say what you want and the skill whose description matches runs (the routing table is in [`docs/system/SKILLS.md`](docs/system/SKILLS.md)). At a few moments (a decision in a meeting note, a feature near
release, Friday afternoon, a leadership meeting, a PRD arriving, a new conflict, a quarter end) Mantis only suggests one, once a day, and runs nothing. Mantis scans skills with a local static scanner
([SkillSpector](https://github.com/NVIDIA/SkillSpector)) and expects you to read the result before relying on a skill; a clean scan is not proof of safety. Scanning needs `uv` and a one-off install (see `docs/system/SKILLS.md`).

## Limitations

- **One person, one machine.** There are no accounts or sharing beyond what your own folder sync gives you. The site listens on localhost only.
- **Built and used on Windows.** macOS and Linux are untested.
- **AI steps need a Claude Code subscription.** The site, search, ranking, checks and tasks work without it.
- **Jira and Confluence Cloud are the only source connectors,** read-only, with keys you put in `mantis/config/.env`. Mantis never writes to them; you paste what it drafts. They are not its only network use: AI features contact your AI provider, installing the Python packages contacts PyPI, and setting up the skill scanner (`uv` and SkillSpector) fetches from the network once.
- **No mail or chat connectors.** Notes arrive by file or paste.
- **It knows what you give it.** A source that was never ingested, or a decision never written down, is not there.
- **No licence file yet.** The repository has no top-level `LICENSE`, so by default all rights are reserved. The third-party parts keep their own licences (Lucide icons ISC, IBM Plex Mono under the SIL Open Font License, four skills and the humanizer MIT).
- **The logo mark's licence is unresolved,** so do not reuse the Mantis mark elsewhere.
- **A known intermittent issue, not reproduced:** a first click on a navigation link has reportedly not registered once or twice. A suspected cause (a cross-page view transition) was removed; the original problem has not been reproduced.
- **Your knowledge is not backed up for you.** Mantis keeps local backups before it writes, but moving to another machine means copying your folder (`docs/system/SETUP.md`).

## Status

Mantis is a personal tool, used every day by the product owner who built it, and shared as-is.
Ideas and issues are welcome.
