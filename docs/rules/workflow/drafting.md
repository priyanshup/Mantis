# Drafting skills: the contract every one of them keeps

Part of the workflow (index and the rules for every task: `../WORKFLOW.md`). The skills that draft something for the owner to use
(`weekly-impact-log`, `decision-record`, `stakeholder-update`, `executive-one-pager`, `prd-reviewer`, `premortem-release-readiness`, `stakeholder-map`,
`quarterly-results-review`) point here instead of repeating these rules. Their definitions carry no company data: the owner's voice, examples,
stakeholders and preferences are read from `mantis/config/voice.md` and `CLAUDE.local.md`.

## Facts, assumptions, recommendations

- Keep the three apart, under their own labels. A fact is a line the sources state: *statement · source · date*, the source named in words the
  reader knows (a meeting, a page, a ticket), never a Mantis ID or a file path in the finished text.
- An assumption is marked **Assumed**. A recommendation is marked **Recommendation** and says what would change it.
- Never invent impact, metrics, baselines, owners, decisions, dates or quotes. When the sources do not say, write **Unknown** or **Gap** and say what
  would fill it. A number without a source is not written.
- Facts come from Mantis, read with its own tools (each skill lists them): tasks, meetings and follow-ups, decisions, open questions, feature cards,
  sources. Read only what the draft needs.

## Questions

Ask only when a missing answer stops the draft, at most 3 to 5 at once, each with a recommended answer so the owner can reply "yes". Never ask what the
repo can answer. Otherwise draft now and label the gaps.

## Drafts only

A skill sends nothing, edits no Jira or Confluence page, changes no knowledge and creates no task by itself. Anything it proposes to write
(a decision entry, a follow-up, a growth entry) is shown first and written only after the owner approves, through the existing tool for it
(`entry.py`, `followups.py`, `tasks.py`, `growth.py`). Show the proposed change before writing.

## Shape and length

Short and plain: answer first, one fact once (`pm-plain-writing`), then the humanizer on the text before it is handed over. Follow the template named in the
skill (`mantis/TEMPLATES/`); drop a section with nothing in it. Detail lives in reference files a skill loads only when needed.
Hand a formatted piece over as a brief that opens from Today (`python tools/brief.py save FILE`) only if the owner wants it saved; otherwise show it in chat.

## When a skill runs

- **Runs when the request matches** its description (for example "what did I achieve", "write this up for leadership", "review this PRD",
  "are we ready to launch", "who do I need to align", "log this decision", "quarterly review").
- **Is suggested, never run, at set moments** (`tools/skill_suggest.py`): a meeting note holds a decision, a feature nears release, Friday afternoon, a
  leadership meeting or 1:1 is close, a PRD or spec arrives, a new or contested initiative appears, a quarter ends. A suggestion is one line, shown at
  most once a day, dismissed with one action, and runs nothing and writes nothing.
