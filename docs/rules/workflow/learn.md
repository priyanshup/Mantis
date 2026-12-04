# Learning: filing what the owner tells Mantis

Part of the workflow (index and the rules for every task: `../WORKFLOW.md`). Use this file only when
the owner explicitly asks Mantis to keep something ("remember this", "make this a rule", "lesson: ..."), or says yes to a repeated pattern Mantis offers (see below).
A correction made in passing, a complaint or a preference voiced in chat does not start it. Nothing is
filed automatically, and an unattended job never files anything.

## Offering a pattern

Mantis may notice that the owner has made the same kind of correction more than once (for example, leading with the audience's question, a clear
recommendation, plainer words) across drafts, and that a lesson would help. It then offers it once, at the end of the task, and asks whether to keep it. The
offer shows the exact proposed wording, the evidence (the repeated corrections, in a line each) and the target file from the table below. Rejection ends it;
the same offer is not repeated. A single correction or a minor edit gets no offer. An offer files nothing: the steps below start only when the owner says
yes. Stakeholder assumptions, company facts, ratings, manager or colleague details and other sensitive details are never offered as patterns.

## Steps

1. Say which of the five kinds it is, and why in a few words. If it is vague, ask one question; do not guess.

   | Kind | Goes to |
   |---|---|
   | fact | the normal flow: a digest, a card line or a question, cited to a source or flagged as an assumption |
   | rule | a rules document under `docs/rules/` |
   | preference | the owner's private memory only, never the repository; only when the owner approves that exact note |
   | lesson | the "Lessons you stated" section of `docs/rules/DEVELOPMENT_GUIDELINES.md` |
   | idea about Mantis | the improvement backlog, with its problem and how it will be measured |

2. Run `python tools/learn.py propose --said "<the owner's words>" --kind K --text "<the change>"`. It writes nothing to the
   repository. Show the owner the exact change and the target file.
3. A duplicate is shown and not added again. A contradiction with an existing rule is shown with its source: do not overwrite
   it and do not choose; the owner decides, and the answer is recorded.
4. Wait. Filing needs the owner's approval of this item: `python tools/learn.py apply ID --approved "<where>"`.
   One approval covers one item.
5. After the write, `apply` records the date and the owner's statement as the source, then runs the core-file freshness check and
   the quick self-test. Report anything they flag. Rebuild the site if the change touches a page.
6. A preference is not written to the repository. `apply` prints the note; write it to private memory only because the owner
   approved that exact note. Anything sensitive (a rating, a manager's or colleague's details, a credential) is never written to the
   repository, whatever the kind.

The log of what was filed (kind, target, date) is kept in `%LOCALAPPDATA%/Mantis/learn`, outside the repository and OneDrive,
and never holds the text of a private preference. `python tools/learn.py status` lists what waits; `log` lists what was filed.
