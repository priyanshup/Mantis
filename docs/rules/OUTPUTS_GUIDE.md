# OUTPUTS_GUIDE

How Mantis writes anything a person reads: feature pages, epics, stories, answers and
summaries. `docs/rules/workflow/ingest.md` covers ingesting sources. This file covers writing from them.
Approved by the owner on 2026-10-09 (the "Mantis upgrade proposal" doc).

## The reader

On a feature page, leadership, product, engineering and business read the same page. Most read only the
top. Write for them first: what is it, why does the company care, what do you want from me.
Organise around what the reader needs, never around the order of a meeting.

Other outputs have their own reader and question, and one output does not serve every reader: a leadership slide, a story and a partner update differ in depth and
vocabulary. Lead with what the reader gains, keep out reasons they cannot influence, and give a rejected option as much room as the reader's question needs.
How to think this through before drafting is in `docs/rules/workflow/drafting.md` ("Before drafting for a reader").

## The rule that matters most: say each thing once

There is no word limit. Length is fine when every line adds something. Repetition is what
makes a page long and boring.

- Each fact lives in one section. Elsewhere, refer to it ("see Scope") and don't restate it.
- Status appears only in the header line.
- At a glance is the only summary. No "key takeaways", recap or closing summary.
- Glossary terms and personas live in the shared registers
  (`mantis/knowledge/glossary.md`, `mantis/knowledge/personas.md`). Pages link to them and
  copy only what this page needs.
- No empty sections. If there is nothing to say, drop the heading or say so in one line.
- Templates are a starting point, not a form to fill in. Drop or merge sections that
  don't help this feature.

## Plain first, technical apart (owner instruction, 2026-10-27)

Every page, brief and handover reads in plain words first: what it is, why it matters, what is
needed. What only engineers need (systems, APIs, data, edge cases) goes in its own section,
Technical detail on a page and Technical notes in an epic, never mixed into the plain ones. A fact
sits in one of the two, not both. The plain part never needs the technical part to make sense.

## Write only what was asked

An epic request means the epic. Write user stories only when the owner asks for them
(owner instruction, 2026-10-09). Offer the next piece in one line at most.

## Problem first, measured, in proportion

A page or brief starts from the problem and ends with how success will be measured
(`pm-feature-framing`, `pm-success-metrics`), as deep as the decision needs: a routine edit needs
neither; approved or mandatory work records its constraint, outcome and how it is validated or
proven; a new initiative gets the full framing. When the evidence for a request is weak, say so
and recommend discovery rather than writing a build-ready spec.

## Steps for every page, epic or story

1. **Find.** Read the subject's card (`mantis/knowledge/map/cards.md` lists them): its
   curated summary and its generated list of sources with one-liners. Read digests with `python tools/peek.py <ids>`; open a
   whole digest only when its summary is not enough.
2. **Brief.** Fill `mantis/TEMPLATES/brief.md` and show it to the owner. Write only once
   it is approved. Small edits to an existing page skip this step.
3. **Draft** from the right template in `mantis/TEMPLATES/`, applying the PM skills in
   `.claude/skills/` (see `docs/system/SKILLS.md`). When a picture would help the reader,
   first check the card's "Diagrams" section (or `map/assets.md`): its description says what
   each one shows. Reuse one when it serves the reader with `![what it shows](asset:<ID>)`;
   the site shows the image. If none fits, triage the card's image candidates:
   `python tools/assets.py sheet --card <slug>` makes contact sheets (four per image); open them,
   ignore the rest in one call (`assets.py ignore h1,h2 "why"`), and register only the keepers
   (`assets.py new <hash>`, opening that one image full size to write its cited description,
   then `entry.py add ast`). Draw a new diagram only when nothing fits, or the owner asks for a
   new one (for example a simpler version for executives).
   **Diagram draft from one card** (`tools/diagramdraft.py`, no model call): `gather <card> --question "..."`
   prints the evidence and a suggested kind (flow, sequence or context). You write a spec JSON in which each solid
   box or line cites a source linked to the card; a proposal, assumption or unknown carries its basis and draws dashed;
   a disputed element names the open conflict. `check <spec>` checks structure and source links only (a solid part must cite a digest linked to the card, a conflict must be open on it; it warns when a named actor or system is absent from the card). It does not check that a source supports the assertion, so you read each solid box against its source before the draft goes anywhere. `draft <spec>` saves
   `mantis/outputs/prep/<card>-<kind>-diagram.md` with the SVG preview, editable Mermaid, sources and open questions.
   It never overwrites an existing or approved file and changes no knowledge.
4. **Self-check** (below), then run the `humanizer` skill (`docs/rules/WRITING_STYLE.md`), then
   `python tools/repeats.py <file>`: fix every repeat it lists.
5. **Save** it where the site picks it up (table below), with the template's front matter
   and `status: draft`, then run `python tools/build_map.py`. The owner reads and copies it
   from the site (http://localhost:8000). Do not write HTML by hand. Set `status: review`
   when it is ready for the owner, `in-jira` once it is in Jira, `done` when finished.
   Record provenance in the front matter so a later change can reach the draft: `feature: <card slug>` (the card it is
   about) and `sources: [MANTIS-DOC ids]` (the digests its statements come from). Freshness (`tools/freshness.py`) follows only
   these declared links; an output without them is not tracked and appears among the dependency gaps.

## Updating a page already in Confluence or Jira

The owner pastes changes into Confluence and Jira by hand, so a full rewrite costs them the most.
The site tracks what was last pasted: a Confluence page shows the sections that changed since
"I copied this to Confluence"; an epic or story shows the Jira fields that changed (Summary,
Description, Acceptance criteria) since "I updated Jira", naming the labelled parts inside them.
Keep the bold labels (**Problem statement**, **Acceptance criteria**) stable so that tracking
can name them.

When the owner has published a Mantis Confluence page, record which Confluence page it became: `python tools/atl.py link-page mantis/outputs/confluence/<page>.md <page ID or link>`.
The page comparison then shows it as "ours" instead of "new: no digest matches", and a pull does not queue it as a new page.
A digest that covers many pages lists them in `confluence_pages: [id, id@version, ...]`; a later edit to any of them is queued by the pull.

- Change only what the update needs. Keep the page's existing section order unless the owner
  asks for a restructure.
- When handing over, list every changed section by the heading it has **on the Confluence
  page**, saying which rows or paragraphs changed, which are new and which were removed.
  Say "no change" for nothing; just leave unchanged sections off the list.
- Bump `updated:` in the front matter and the date in the header line.

## Messages

Short messages for a person (Teams, email, a reply to a vendor) are written in chat for the
owner to send. They are not saved in `outputs/`. If the message records a fact or a request
that matters later, capture it with the session's source document (`workflow/ingest.md`, "Before you start").

## Templates

| Output | Template | Saved to |
|---|---|---|
| Feature page (Confluence) | `mantis/TEMPLATES/feature-page.md` | `mantis/outputs/confluence/<slug>.md` |
| Epic (Jira) | `mantis/TEMPLATES/epic.md` | `mantis/outputs/epics/<name>.md`; `feature: none` for a generic epic |
| PRD or requirements page | `feature-page.md`, adapted: problem, scope in and out, then the criteria as in the epic; open questions and assumptions in their own section, apart from agreed requirements | `mantis/outputs/confluence/<slug>.md` |
| Slides or talk | Plan the storyline first, in chat: each slide's message and the picture that carries it. `feature-kickoff.md` or `one-pager.md` only when the owner wants a page to export from | storyline in chat; a file only as the "Editable files" paragraph below says |
| User story (Jira) | `mantis/TEMPLATES/user-story.md` | `mantis/outputs/user-stories/<slug or other>/<nn>-<name>.md`; `epic: none` if it stands alone |
| Brief before drafting | `mantis/TEMPLATES/brief.md` | shown in chat, not saved |
| Feature card (knowledge) | `mantis/TEMPLATES/feature-card.md` | `mantis/knowledge/features/<slug>.md` |
| Feature kickoff (deck or page that starts a feature) | `mantis/TEMPLATES/feature-kickoff.md` | `mantis/outputs/confluence/<slug>-kickoff.md` |
| Discovery brief (topic with no requirements yet) | `mantis/TEMPLATES/discovery-brief.md` | `mantis/outputs/confluence/<slug>.md` |
| Handover (time away) | `mantis/TEMPLATES/handover.md` | brief JSON, `tools/away.py save` |
| Meeting notes and transcripts | `mantis/TEMPLATES/meeting-notes.md` | takeaways JSON, `tools/brief.py takeaways` |
| Meeting brief, status update | `tools/brief.py` (its docstring) | brief JSON, `tools/brief.py save` |
| Since-last-pull lines | `docs/rules/workflow/pull.md`, step 3.6 | `tools/pull.py headline` |

Reference examples of each output and the voice samples for this instance: `mantis/config/voice.md`
(local). Read it before writing a page, epic, story or brief; nothing else needs it.

**Editable files.** When the owner needs a Word file or a deck, the Markdown page is the source and
`tools/export.py` is only the last step. It runs locally, writes to `mantis/outputs/`, never
overwrites without `--force`, and uses no skill: do not use the `pptx` or `docx` skills for this output.

- **Word file:** finish and check the page (the steps above), then `python tools/export.py docx <page>`.
- **Deck: plan before you export.** A heading is not a slide. First, in chat, plan each slide: the
  message (the sentence the room should be able to say back), the structure that carries it
  (`statement` for one claim, `cards` for parallel points, `flow` for steps or states, `table`
  for a comparison, `bullets` for a short list) and the evidence and its source. Then write the
  deck source, a page with one H2 per slide, the H2 being the message, and a line under each heading:
  `<!-- slide: layout=cards | subtitle=... | notes=what to say -->`. Save it as `mantis/outputs/prep/<slug>-deck.md`
  (`type: prep`) unless the owner wants the Confluence page itself exported. Then `python tools/export.py pptx <page>`.
- **Read the report.** The export lists the slides as built and anything that leaves Mantis (IDs, repo
  paths, unfilled placeholders), images it did not carry, slides too dense to read, titles that look
  like labels, and slides whose layout it had to guess because there was no plan. Fix the page and export again.
- **Look at it.** Open every slide before saying it is ready; say plainly if you could not.
- **Edits stay in the file.** Changes made in Word or PowerPoint do not update the Markdown page, and
  the next export replaces nothing without `--force`. Tell the owner: edit the page and export again,
  or treat the file as the only copy from then on. Both files carry that reminder.
- **Company look.** The deck uses the Mantis house style (green headings, pale cards). There is no clean
  company template file in the repo; `--template` and `--layout` use another deck's master, but its content
  layouts are not mapped yet.

Tell the owner the file path and that it is a draft to review.

`<slug>` is the feature card's `feature` value; that is how the site files an output under
its feature. A page with no feature card shows in the site's Library.

## Sources and honesty

- Put the source once per section, as an italic line under the heading, named the way a
  reader knows it ("Market team connect, 7 Oct"). Visible text never contains "Mantis",
  "knowledge base", "KB", Mantis IDs or repo paths. Mantis IDs belong only in front matter
  (`sources:`) or HTML comments. Outputs are pasted into Confluence and Jira, where those
  internal references mean nothing. The
  trail to Mantis sources lives in the feature card. Not on every line, and no
  Confirmed/Proposed/Open tag on every bullet: that reads like an audit trail.
- Never invent facts, owners, dates, metric baselines or acronym meanings. Write [TBC] or
  [define]. Where a section needs a judgement the sources lack (RICE scores, metric
  targets), propose a value, label it Proposed and ask the owner to confirm.
- Cross-check the draft against field notes and digests. Check and label claims as `workflow/drafting.md` ("Evidence") says. Put any material
  contradiction in a ⚠️ callout near the top, and, if it is new, propose a conflict entry and add it (`python tools/entry.py add cfl`) once the owner agrees.
- Do not copy company information, ratings, manager details or personal preferences into an output for outside readers beyond what they need. An output
  shown outside the owner's circle carries no internal labels or private notes.
- Resolve garbled names against the repo (`python tools/graph.py <name>`, `knowledge/user_knowledge.md`).
  Ask the owner when unsure.

## Terms

Use the product names and spellings the glossary and `CLAUDE.local.md` prescribe. Do not open the whole glossary: `python tools/glossary.py check <draft>` lists the terms the draft uses and any wrong product name, and `python tools/glossary.py lookup <term>` gives one row.
Spell out every acronym on first use or link the glossary.

## Quality bar and self-rating (owner instruction, 2026-12-27)

This applies to every output Mantis produces for the owner or for someone else: pages, epics, stories, briefs,
status updates, handovers, answers, card summaries, reports and code work handed back. It applies in chat and in
background jobs alike.

- Write for the audience and purpose. Give the reader the context, evidence, decisions and next steps they need,
  in proportion. Every sentence earns its place: no filler, repetition, vague claims or decorative jargon. Keep
  nuance and uncertainty; never invent a fact. Aim for polished, executive-ready work that shows the owner's
  contribution well.
- Before delivering substantial work, assess it against its purpose, audience, accuracy, completeness and
  clarity, and revise any material weakness that can be fixed now.
- Then give the owner a self-rating out of 10 with a one-line reason and any important uncertainty. 9.7 is the
  aim, never a score to invent. The rating goes to the owner only (in chat, or in the job's closing note); it
  never appears inside text meant to be sent or published.
- If the work cannot reach the bar without missing information, a decision or an approval, say what is
  blocking it. Do not delay indefinitely, hide uncertainty or call work complete to reach the score.
- If a job is interrupted or cannot finish, say so plainly. Never present partial work as complete.

## Self-check before handing over

- [ ] At a glance answers: what, why, what do you want from me.
- [ ] Each fact appears once; `python tools/repeats.py <file>` lists nothing. Status only in the header.
- [ ] Plain sections read on their own; technical detail sits in its own section.
- [ ] No empty sections; nothing copied from the glossary or persona register.
- [ ] Persona: one card, marked assumed or interviewed, with its source.
- [ ] Every metric has a baseline (or "baseline unknown"), a target, a date and a data source.
- [ ] Every story passes INVEST; its acceptance criteria are plain one-liners (no
      Given/When/Then, which is for the epic), checkable one by one.
- [ ] Edge-case checklist run on each story (`.claude/skills/pm-edge-cases`).
- [ ] Sources are present once per section; contradictions are in a ⚠️ callout.
- [ ] The reader's question is answered on the first screen, and a claim about scope, status, direction or "faster/cheaper" was checked against the card and
      its open conflicts (`docs/rules/workflow/drafting.md`, "Before drafting for a reader"). Anything unsettled is shown as unsettled where the reader sees it.
- [ ] Slides, documents and pages that can be rendered were rendered and looked at. If a file was not made or not looked at, the hand-over says so.
- [ ] Humanizer has run, and every citation survived it.
- [ ] Assessed against "Quality bar and self-rating" above; the owner gets the rating, reason, uncertainty and
      any blocker, outside the text to be sent.
