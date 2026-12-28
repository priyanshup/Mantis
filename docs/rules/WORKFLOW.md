# WORKFLOW: index

Read this before any Mantis task. The full rules, definitions and examples are in
`docs/rules/WORKFLOW_RULES.md`; open a named section there only when a step needs it. On what is
allowed, the rules win. On how to do it, this checklist wins: registers are written with
`tools/entry.py`, never by opening and editing the large files. Paths are relative to
`mantis/` unless they start with `tools/` or `docs/`, or name a root file.

The workflow is split by task so a session or job reads only what it needs (MANTIS-IMP-058).
Read this index, then the one file for the task:

| Task (section names other files refer to) | File |
|---|---|
| Pull: what changed in Jira, Confluence and the inbox since the last pull (the owner says "pull") | `workflow/pull.md` |
| Before you start, For each document, End of batch, Estimation sheet | `workflow/ingest.md` |
| Owner answers from the site, Decisions | `workflow/answers.md` |
| Owner edits from the site, Exports of our own pages | `workflow/edits.md` |
| Daily brief and the owner's tasks, People, follow-ups and next steps, Meeting briefs, Away planner and handover | `workflow/day.md` |
| Answering a question (the Ask box, or a question in chat that needs the knowledge base) | `workflow/questions.md` |
| The owner's growth record: opportunities to step up, wins, learnings, recognition, the appraisal record | `workflow/growth.md` |
| Learning an unfamiliar tool, system or dataset, to a first useful result (the owner says "ramp me up on X") | `workflow/rampup.md` |
| A file in the inbox: choosing its outcome (digest next pull, used as reference, not relevant, snoozed) | `workflow/inbox.md` |
| Drafting anything for a reader (a skill such as weekly log, update, one-pager, PRD review, pre-mortem, stakeholder map, decision record, quarterly review; or a page, message, plan or slides) | `workflow/drafting.md` |
| The owner explicitly asks Mantis to keep something ("remember this", "make this a rule"); nothing is filed without the owner's approval of that exact change | `workflow/learn.md` |

## Buttons on the site (background jobs)

The site's buttons run fixed jobs (`tools/jobs.py`): free ones run Python; ones marked ✦ run
Claude Code headless in this folder, on the owner's normal subscription quota. An unattended job
follows these same rules but never asks: wherever a rule says stop and ask, it leaves that item,
lists it under "NEEDS YOU:" in its final message, and the job ends as "needs you". Process
those items in chat. Recent jobs and their results are under Health and jobs on the Sources page.

## Never

- Edit an existing digest without a preview and the owner's approval, then a Change Log
  line (rules: Modifying Existing Digests). One exception: a pull adds a dated section to the
  card's monthly pull digest (`pull.md`, 3.2).
- Resolve a conflict or close an item without the owner. Strong evidence on an open question (gap)
  sets Potential Resolution, cited; only the owner closes it (rules: Potential Resolution).
- Edit generated files: `knowledge/map/*` or the site (`%LOCALAPPDATA%/Mantis/site`).
- Start a paid model call the owner did not ask for (`MANTIS_CORE.md`, "Approval").
