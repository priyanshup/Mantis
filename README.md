<div align="center">

# Mantis

### A personal workbench for product managers and product owners

Turn meeting notes, tickets and documents into a daily plan, recorded decisions and drafts, with a source for every claim.

![Mantis Today page with example data](docs/images/today-example.png)

<sub>Example data only: invented tasks and meetings, not a real workspace.</sub>

</div>

> Your private data in `mantis/` is never committed (only `mantis/README.md` and the templates in `mantis/TEMPLATES/` are); `tools/` contains the Mantis program.

---

## What Mantis is

Product work is scattered: decisions sit in meeting notes, requirements in wiki pages, and the one detail you need in an email from three weeks ago. Mantis keeps what you give it in one place and organises it for you.

- **Who it is for:** one person. It is a personal tool, not a team product, and has no accounts or sharing.
- **Where it runs:** on your own computer. Your knowledge is plain Markdown files in a folder, and the website you use is generated from them at `http://localhost:8000`.
- **What the AI does:** [Claude Code](https://claude.com/claude-code) reads your notes and writes summaries, answers and drafts, but only when you start it. Searching, ranking, checking and the website are ordinary code.
- **Its main rule:** every statement it keeps cites a source or is marked as an assumption. When two sources disagree it records both and leaves the choice to you.

## How information moves through Mantis

1. **Inputs.** Drop files or paste notes into the inbox (`mantis/00_inbox/`). Optionally connect Jira and Confluence.
2. **Pull and review.** You tell Mantis to *pull*. It reads what is new and proposes changes: a short cited summary of each document (a *digest*), updates to the *card* for each feature or topic, and open questions. You approve before they are kept.
3. **Knowledge.** Approved changes become Markdown files: digests, cards, and registers of questions, conflicts and decisions. Conflicts and unclear points go on the Questions page, and only you close them.
4. **Answers.** The site shows your plan for today, meetings, cards and questions. You can search, ask a question, or prepare a meeting brief.
5. **Outputs.** Ask for a weekly log, an update for leadership, an epic or a handover. You get a draft in `mantis/outputs/` to check against its sources and paste where it belongs.

```mermaid
flowchart LR
    A["Inputs<br/>notes and files: mantis/00_inbox<br/>Jira and Confluence: fetched"] --> B{"Pull and review<br/>you start it<br/>you approve"}
    B --> C["Digests<br/>cited summaries<br/>02_digests"]
    C --> D["Knowledge<br/>cards, questions, decisions<br/>knowledge"]
    D --> E["Your local site<br/>rebuilds itself"]
    E --> F["Answers<br/>plan, briefs, Ask<br/>you start each one"]
    F --> G["Outputs<br/>drafts you check and paste<br/>mantis/outputs"]

    classDef you fill:#0b7a55,stroke:#0b7a55,color:#ffffff;
    classDef auto fill:#ffffff,stroke:#0b7a55,color:#1d1d1f;
    class A,B,F,G you;
    class C,D,E auto;
```

Green boxes are steps you start or decide. White boxes follow from them: the site rebuilds whenever the Markdown changes. The AI runs only inside the steps you start. The rules say nothing becomes knowledge until you have approved it; the box below says how much of that code enforces. Mantis never writes to Jira or Confluence; it drafts text and you paste it.

> **How "approve" works.** In a Claude Code chat, a pull lists each proposed change (file, what changes, which source) and waits for your "apply". That is a rule the assistant follows, written in [`docs/rules/workflow/pull.md`](docs/rules/workflow/pull.md). Code refuses the pull's own write commands until an "apply" is recorded, but it cannot tell who typed it, and nothing stops a direct file edit. The site's *Fetch and preview, then Apply* route on Sources is enforced by code: it takes a backup first and has an Undo for each card.

## Jira and Confluence: is the pull complete?

Mantis reads Jira and Confluence with read-only keys. Three things keep that honest:

- **Reliable windows.** A fetch covers everything changed since the last *complete* run. If a search hits its cap or stalls, the run is reported as incomplete and the same window is read again next time. Nothing is called up to date after a partial run.
- **Reconcile.** `python tools/atl.py reconcile` lists everything in scope with no time window and reports three things apart: *inventory* (is everything listed), *freshness* (does the local copy match, comments and attachments included) and *digestion* (what waits for your approval or has no card). With `--fetch` it brings missing or stale items into the private mirror and the waiting list. It never digests, maps or edits knowledge.
- **Weekly, automatically.** `python tools/reconcile_weekly.py install` registers a Windows scheduled task (Monday 07:00, catches up a missed start, one run at a time, three attempts). A failed or overdue run shows as a warning on the Health page. `uninstall` removes it.

What is not covered is stated in every report: attachment *files* are never downloaded, only their names and versions; comments on whiteboards and attachments on comments are not read; anything the connection cannot see is listed as inaccessible; and a search result never proves nothing else exists.

`python tools/pullkit/backlog.py` shows what waits, in batches, current work first, each item with its reason and source link. It only reads. A ticket that shares a Jira Feature between two cards is never mapped by default: it stays visibly unmapped until you map it.

## Around the site

```mermaid
flowchart LR
    subgraph IN["1. Bring in"]
        CAP["Capture<br/>add a note or file"] --> SRC["Sources<br/>inbox, Jira and Confluence updates"]
    end
    subgraph KB["2. Knowledge"]
        LIB["Library<br/>pages, notes, diagrams, decisions"] --> FEAT["Features<br/>one card per subject"]
        FEAT <--> QUEST["Questions<br/>gaps and conflicts you settle"]
    end
    subgraph DAY["3. Your day"]
        TODAY["Today<br/>what to do next"] --> MEET["Meetings<br/>prepare, then save takeaways"]
        MEET -- "actions" --> TASKS["Tasks<br/>list or board"]
    end
    SRC -- "after a pull" --> LIB

    classDef page fill:#ffffff,stroke:#0b7a55,color:#1d1d1f;
    class CAP,SRC,LIB,FEAT,QUEST,TODAY,TASKS,MEET page;
    style IN fill:#f4f7f5,stroke:#c9d6cf,color:#1d1d1f
    style KB fill:#f4f7f5,stroke:#c9d6cf,color:#1d1d1f
    style DAY fill:#f4f7f5,stroke:#c9d6cf,color:#1d1d1f
```

The left rail has three groups. **Work** holds Today, Tasks, Meetings, Questions and Features. **Reference** holds Library, People (everyone Mantis knows about) and Growth (your record of wins and learning). **Manage** holds Sources. The search box at the top (Ctrl K) finds what Mantis holds, source summaries included, and is also where you ask a question. A System health page lists what needs you, the backups and checks with what each does not prove, and engine maintenance; it is not in the rail. A job shows its progress and result in a panel in the corner.

## Where things live

<!-- folder-tree:start (generated by tools/folderguide.py from docs/system/FOLDERS.json; do not edit) -->
```text
Mantis/
├── mantis/             partly committed        your data lives here
│   ├── 00_inbox/       INPUT, private          START HERE: drop notes and files
│   ├── 01_sources/     private                 originals, never overwritten
│   ├── 02_digests/     private                 one cited summary per document
│   ├── 03_archive/     private                 old versions, kept as a record
│   ├── state/          private                 engine state, not yours to edit
│   ├── transcripts/    private                 meeting transcripts
│   ├── knowledge/      private                 cards, questions, decisions, people
│   │   ├── features/   private                 feature cards
│   │   ├── topics/     private                 topic cards
│   │   ├── registers/  private                 questions, decisions, conflicts
│   │   └── map/        private                 generated indexes
│   ├── tasks/          private                 your tasks, meetings, briefs
│   │   └── briefs/     OUTPUT, private         briefs and saved answers
│   ├── growth/         private                 your growth record
│   ├── outputs/        OUTPUT, private         drafts for Confluence and Jira
│   ├── mirror/         private                 copy of Jira and Confluence
│   ├── jobs/           private                 log of button jobs
│   ├── config/         private                 your settings and keys
│   └── TEMPLATES/      committed               shapes for pages and drafts
├── tools/              committed               the Python commands and the site
├── docs/               partly committed        rules and guides
│   ├── rules/          committed               what Mantis must do
│   ├── system/         partly committed        how it is built, setup
│   │   └── generated/  committed               generated maps
│   └── project/        private                 plans and history
│       └── reviews/    private                 open and done reviews
│           ├── open/   private                 undecided: look here
│           └── done/   private                 decided, kept as evidence
├── .claude/            partly committed        Claude Code settings and skills
│   └── worktrees/      private                 Claude Code agent copies
└── .github/            partly committed        assistant instructions
```
<!-- folder-tree:end -->

- **Put an input** in `mantis/00_inbox/` (or use *Capture* on the site).
- **Find an answer** on the site: Today, Questions and Features. A saved *Ask* answer or brief opens from the site; its file is in `mantis/tasks/briefs/`.
- **Find an output** (a draft for Confluence or Jira) in `mantis/outputs/`, in `confluence/`, `epics/` or `user-stories/`.
- **Find open reviews** in `docs/project/reviews/open/`. Each has a `STATUS.md`; decided ones are in `done/`. The folder is private.
- **Private** means git-ignored: it never goes into the repository, but it still sits in your folder, so a synced folder (OneDrive, for example) syncs it too. Everything under `mantis/` except `README.md` and `TEMPLATES/` is private, and so is `docs/project/`.
- **Outside the folder:** the built website and your daily backup zips live in `%LOCALAPPDATA%\Mantis\`.
- Every folder, who writes it and whether it is safe to delete: [`docs/system/generated/FOLDER_GUIDE.md`](docs/system/generated/FOLDER_GUIDE.md). It is generated from one small file, `docs/system/FOLDERS.json`, and a check fails if a folder has no stated purpose.

## What you can do with it

- **Ask what changed.** Ask in plain words, for example *"What changed in the onboarding document?"* or *"history of the promotions page"*. Ask then adds the earlier versions Mantis kept, marked as archived and not current, with the date Mantis processed each one. That is not when anything changed, and Ask does not say when something was true: that date is not recorded. A difference in wording is flagged, but it does not prove the meaning changed. Ordinary questions never use the archive.
- **Get ready for a meeting.** Say *"I'm meeting Sam, what should I discuss?"* and Mantis writes a brief from what it holds about Sam and the topics involved. You decide what to raise. After the meeting, save the takeaways: your actions become tasks and what others owe you becomes follow-ups.
- **Make sense of messy notes.** Paste a transcript. Mantis writes a cited summary and lists unclear names, missing dates and contradictions as questions. You answer them.
- **Ask what you already know.** Type a question in the search box (Ctrl K) and choose *Ask Mantis*, a paid model call. In the app it opens the Library search box with your question typed in, and starts only when you click *Ask* there or press Ctrl+Enter. The answer quotes its sources, and the quotes are checked against those sources. Whether the reading of a quote is fair is still your call.
- **Draft something for others.** Ask for a weekly impact log, a one-pager for leadership, an epic or a handover. Nothing is sent and nothing in Jira is edited; you review and paste.
- **Plan your day.** Tasks rank themselves by priority, then nearest date, then shortest. Today suggests a next step and says why. Mantis suggests deadlines but never sets one without you.

## Try it safely

You need Python 3.12 or newer and Git. For the AI steps you also need VS Code with the Claude Code extension, signed in to a Claude subscription. Everything else on this page works without it.

```bash
git clone https://github.com/priyanshup/Mantis.git
cd Mantis
python -m pip install -r requirements.txt
python tools/init.py             # creates an empty knowledge base under mantis/
python tools/build_map.py        # builds the site and search index
python tools/serve.py --open     # opens http://localhost:8000
```

1. **Look around.** The site opens with nothing in it yet. Add a task on **Tasks** if you want to see the day plan work.
2. **Add a small made-up note.** Inputs go in `mantis/00_inbox/`. Save this as `mantis/00_inbox/sample-notes.md` (or paste it into *Capture*):
   ```markdown
   # Weekly sync, 10 December
   Attendees: Sam Rivera, Alex Morgan
   - Agreed the bulk upload launch criteria: files up to 5,000 rows, errors shown per row.
   - Alex will check whether the discount rule also applies to returns.
   - Open question: who confirms the pilot date with the platform team?
   ```
   It appears on **Sources → Inbox**, waiting. Nothing is read or changed yet.
3. **Pull.** Open the folder in VS Code, start a Claude Code chat and say *"pull"*. This is the step that uses the AI and your subscription.
4. **Review.** Read the proposed changes and answer *"apply"* only if they look right.
5. **Find the result.** The summary should appear in search (Ctrl K), a page for the subject in **Features**, and anything unresolved on **Questions**. Try *"I'm meeting Sam, what should I discuss?"* next.

When you start a session in this folder, Claude Code starts the site for you and reports what is waiting in the inbox. To connect Jira and Confluence, see [`docs/system/SETUP.md`](docs/system/SETUP.md).

## Privacy and AI, honestly

**Stored on your computer:** your notes, summaries, cards, tasks, meetings and growth entries, the search index and the website. The site listens on localhost only.

**Sent to an AI provider when you start an AI feature:**
- *Ask* in the search box sends selected passages and summaries plus your question.
- *Pull, briefs, handovers, deep answers and drafts* run Claude Code in this folder. It can read any file in the project, including `mantis/config/.env` where Jira and Confluence keys live. Mantis's rules tell it not to send credentials, but nothing technical stops a job that can read files from opening that file.

**Other network use:** Jira and Confluence Cloud, read-only, if you connect them; `pip` downloads the Python packages once; the optional, manual skill scanner (`tools/skillscan.py`) downloads its tools once if you run it. The site's own pages and icons are bundled with it and load from your computer.

**What does not happen:** nothing is sent until you start something, and Mantis does not write to Jira, Confluence or email. Your folder is only as private as where it lives: if it sits in OneDrive or another synced location, those files are synced too.

The engine repository holds no knowledge, by design: an allow-list `.gitignore` plus a leak check before each commit. Details: [`docs/system/SETUP.md`](docs/system/SETUP.md).

## Limits and help

- One person, one machine. Built and used on Windows; macOS and Linux are untested.
- Jira and Confluence Cloud are the only connectors, and attachment files are not read (see above). There are no mail or chat connectors, so notes arrive by file or paste.
- It knows only what you give it. A decision never written down is not there.
- The AI steps need a Claude Code subscription. Other assistants can follow the same rules through [`AGENTS.md`](AGENTS.md), but that is less tested.
- Citation checks catch an invented or misplaced quote. They cannot tell whether a summary is fair, so read what matters.
- The site's Apply step for Jira and Confluence changes was not yet verified against a real update when the pull rules were last written.
- The site's Apply takes a backup before it writes and a daily backup covers the rest, both on this computer; moving to another machine means copying your folder.
- No licence file yet, so all rights are reserved by default.

| Need | Read |
|---|---|
| Setup, restarting the site, new machine, another AI tool | [`docs/system/SETUP.md`](docs/system/SETUP.md) |
| How the pieces fit, and what each stored object is | [`docs/system/SYSTEM_ARCHITECTURE.md`](docs/system/SYSTEM_ARCHITECTURE.md) |
| Cleaning up, generated files, backups | [`docs/system/MAINTENANCE.md`](docs/system/MAINTENANCE.md) |
| The rules Mantis follows | [`docs/rules/MANTIS_CORE.md`](docs/rules/MANTIS_CORE.md) |
| Skills and the tools list | [`docs/system/SKILLS.md`](docs/system/SKILLS.md), [`tools/README.md`](tools/README.md) |
| All documentation, and pictures of every site page | [`docs/README.md`](docs/README.md) |
| This page as a web page, with the diagrams drawn | [`docs/mantis-readme.html`](docs/mantis-readme.html), made by `python tools/readme_html.py`; never edit it by hand |

Mantis is a personal tool, used every day by the product owner who built it and shared as it is. Ideas and issues are welcome.
