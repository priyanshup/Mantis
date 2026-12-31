# Drafting skills: the contract every one of them keeps

Part of the workflow (index and the rules for every task: `README.md`). The skills that draft something for the owner to use
(`weekly-impact-log`, `decision-record`, `stakeholder-update`, `executive-one-pager`, `prd-reviewer`, `premortem-release-readiness`, `stakeholder-map`,
`quarterly-results-review`) point here instead of repeating these rules. Their definitions carry no company data: the owner's voice, examples,
stakeholders and preferences are read from `mantis/config/voice.md` and `CLAUDE.local.md`.
The same contract applies to anything else written for a reader: slides and talks, leadership messages, plans, analysis and recommendations, PRDs,
epics and stories, meeting preparation. Treat what follows as guidance that bends to the task, not as a form to fill in.

## Facts, assumptions, recommendations

- Keep the three apart, under their own labels. A fact is a line the sources state: *statement · source · date*, the source named in words the
  reader knows (a meeting, a page, a ticket); visible text never contains "Mantis", "knowledge base", "KB", Mantis IDs or repo paths, and
  Mantis IDs belong only in front matter (`sources:`) or HTML comments.
- An assumption is marked **Assumed**. A recommendation is marked **Recommendation** and says what would change it.
- Never invent impact, metrics, baselines, owners, decisions, dates or quotes. When the sources do not say, write **Unknown** or **Gap** and say what
  would fill it. A number without a source is not written.
- Facts come from Mantis, read with its own tools (each skill lists them): tasks, meetings and follow-ups, decisions, open questions, feature cards,
  sources. Read only what the draft needs. Looking something up for a draft follows `questions.md` ("Search Mantis first"): open the section a claim
  rests on and say what is thin or conflicting. A draft keeps the stricter labels below; a chat answer cites its sources in plain words.

## Questions

Ask only when a missing answer would materially change the result or an approval rule requires it: at most 3 to 5 at once, each with a recommended answer so
the owner can reply "yes". Never ask what the repo can answer. Otherwise make a useful first attempt, label the material assumptions and the gaps, and do not
ask generic questions. The one approval rule that comes first is the brief the owner approves before a feature page, epic or story set
(`OUTPUTS_GUIDE.md`, step 2): "draft now" applies after it, and to outputs it does not cover.

## Before drafting for a reader

Settle these in your own working, from the request, the card and the owner's known preferences; the owner fills in no form. Show them as a short block only
when that helps the owner, and ask only as the section above allows. This is not an approval step: the brief gate above is unchanged, and an ordinary
draft needs no sign-off. A routine edit needs none of it.

- **Reader and question.** Who reads or hears this, and the one question they are asking. The owner's request is not always the reader's question; when
  they differ, answer the reader's, and say how the request was read. Read the real audience (`python tools/people.py show`); a CEO, CTO, CFO or peer lead
  want different things (`executive-one-pager`, "Reader lens"), and no priority is assumed that a source does not state.
- **Use and takeaway.** What the reader will do with it (decide, agree, know) and the decision needed. The takeaway is one sentence they could say back.
  Connect it to customer outcome, strategy, cost, risk or timing only where a source supports it; otherwise say unknown.
- **Form.** The shape that carries the point: a short message, a decision brief, a comparison table, structured requirements, a diagram outline or a slide
  storyline. The message picks the structure, not a fixed layout, bullet count or title style; use the approved template when it fits and drop its empty sections.
- **Recommendation.** Lead with a clear pick, its business implication, then the reason, then the next step. Commit; hedge only where evidence is genuinely thin, and say which part. Say what would change it and what being wrong would cost.
- **Evidence.** Every claim is a Fact (with source), an **Estimate** (method or range, and who made it), an interpretation of a source (say so), an
  **Assumed**, a **Recommendation** or an **Unknown**; the label shows where the reader sees the claim. A consequential claim is one a leader might act on:
  a number, status, scope, cost, risk, "reuse" or direction. Check it against the opened source (`python tools/peek.py --section`, `entry.py show`), not a
  search hit, a digest summary or an earlier draft, and say how it was checked or mark it unchecked. Words like "faster", "cheaper", "lowest risk" or
  "zero" are recommendations unless a measure is cited; give the measure or write "not yet estimated". Read the feature card and
  `python tools/contradictions.py context --card <slug>` before a claim about scope, status or direction, so a draft does not contradict what Mantis holds.
- **Settled or not.** A point that is a recommendation, a disputed source or an open conflict is shown as such wherever the reader could take it for a decision.
  Put the qualification where the reader needs it (a line on the page or slide, a backup, a note), never only in a working file. Decide with the owner
  what an outside audience sees of an internal disagreement; do not drop it silently. A material conflict is shown with both sources and what hinges on
  it. Never pick a side: a draft never resolves a conflict, edits a knowledge record or records a decision because it suggests an answer; the owner
  closes it (`entry.py`).
- **Like with like.** Compare effort with effort and dates with dates, options on the same measure. Where a measure is missing for one option, say so.
- **"Reuse".** Say what is reused (rules, screens, data, code); open the sources, which often differ on it, and name the one relied on.
- **Reader's words.** Say what the reader sees or gets, in their words, not a system term or an internal label ("the price shows on the list and in the
  cart", not "applied at checkout"). A term that could be read two ways is replaced by what is meant.
- **Known readers.** Use what Mantis records about the reader (`people.py show`, `voice.md`, briefing style) to shape form, depth and emphasis. Never
  invent their priorities, motives or views: an inferred priority is **Assumed**, and an opinion is attributed to a named person only when a source
  records it. Text for readers outside the owner's circle carries no internal labels, private notes, ratings or manager details.

By output:
- **Slides and talks.** Plan the message and the visual logic first, not a heading-by-heading conversion of a document: one message a slide, a title that
  states it, a picture that fits (comparison, options, flow, before and after, one number). No fixed three-box layout, bullet count or title style; length
  and layout are the owner's call. Say whether a file was made and whether anyone looked at it. If slides were rendered, look at every one: the message can be
  said back from the slide alone, nothing overlaps, no placeholder is left. The storyline opens with the conclusion and the decision wanted. Otherwise hand over the storyline and say it was not rendered.
- **Messages, updates, briefs and leadership communication.** Answer first, then the implication and the ask, then evidence; the takeaway and the ask are easy
  to find, and a senior reader can follow the logic without the history. A message that explains a decision starts from the reader's question. Plain words for
  the reader, technical detail where they need it; a material uncertainty sits next to the claim it limits. When a decision is wanted, give each alternative enough room to support a real choice. No word count is imposed.
- **Meeting preparation.** Lead with the purpose, the decisions needed from the room and the context that matters; then the questions each person is likely
  to ask (shaped by each person's role, from their record), marked **Assumed** unless a source says so. Follow-ups are actions a source records; no commitment or owner is invented.
- **Analysis, plans and recommendations.** The answer first: the problem and a path the reader can act on, then the outcome that matters and the rationale.
  Compare the credible options (a short message needs no table; doing nothing only when it is a real option) on one measure, each with its real trade-off and how hard it is to reverse. Name
  dependencies, risks, owners and next steps where known; "no owner yet" when not. Say what evidence would change the recommendation (a trigger, such as a
  result or a date, not "if circumstances change") and who can supply it. Mark the status: **Proposed**, or **Approved** with who approved it and where it is
  recorded (a decision entry). Status is reported, never required: an ordinary draft goes out as Proposed. A draft never records a decision itself. No business case, cost, ROI, score or date that no source gives: write "not yet
  estimated" and how to get it. Cut advice that would fit any product or organisation.
- **Prioritisation and roadmaps.** Explain the order and what it changes for the reader. Label each item a commitment, a suggestion or an estimate, and keep
  them apart; give the reason for the sequence (dependency, capacity or outcome) only as a source supports it. No date, priority, score, metric, owner or
  decision that no source gives; where inputs are guesses, argue in words and name the assumption that would reorder the list.
- **PRDs, epics and stories.** Problem, outcome, scope and exclusions; requirements a tester can pass or fail; open questions and assumptions kept apart from
  agreed requirements; edge cases and dependencies where they matter. The rules are in `pm-epics-stories`; the brief gate and source of truth are unchanged.
  A technical or product recommendation inside a spec carries its status and the trigger that would change it, as above.

## Drafts only

A skill sends nothing, edits no Jira or Confluence page, changes no knowledge and creates no task by itself. Anything it proposes to write
(a decision entry, a follow-up, a growth entry) is shown first and written only after the owner approves, through the existing tool for it
(`entry.py`, `followups.py`, `tasks.py`, `growth.py`). Show the proposed change before writing. Nothing durable is learned from a draft silently (`learn.md`).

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
