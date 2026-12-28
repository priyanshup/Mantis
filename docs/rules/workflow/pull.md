# Pull: what changed since the last pull

Part of the workflow (index and the rules for every task: `../WORKFLOW.md`). Use this file when the
owner says "pull" or presses the Pull button. Only the owner starts a pull; never start one yourself.

Code fetches, diffs and sorts. You read only the changes, once per card. Cards and the site are
rebuilt once, at the end. Noise (a ticket whose only change is its status, parent or attachments, a
page edit that changed formatting only) never reaches you; the brief counts it.

While the pull job is paused (`paused_jobs` in local settings lists `pull`), run the full pull in
chat. The limited in-app route (below) is separate: it writes only what its approved proposal says. After the changes are read and before writing any card, digest, register or output, show the
owner the list of proposed changes (one line each: file, what changes, which source) and wait for
"apply". Anything not approved stays unwritten and goes to NEEDS YOU. This rule ends when `pull` is
no longer paused and a diff-before-apply step exists.

**What is not approval.** "Pull", "digest", "pull and digest", "go on", "yes" and "ok" ask for the proposal; they never approve it, however the
request is worded. Approval is the owner writing "apply" (or "approve") after seeing the proposal. Then record it: `python tools/pull.py approve "<their words>"`.
While `pull` is paused, `pull.py done`, `pull.py finish` and `pulldraft.py apply|cardnote|all` refuse without it. An approval covers the changes waiting when it was
recorded; one queued or changed after it (a second fetch in the same pull, the weekly reconcile) makes them refuse again until the owner has seen it and written
"apply" again. The owner's words are kept in `mantis/tasks/pull-approval.json`. Inbox digests, register entries and card edits made
by hand are covered by the same rule. A write made without approval is reported to the owner, never quietly kept or reverted.

**What the approval check does not do.** Keep this list true when the check changes (the same list is in `tools/pullkit/approval.py`):
- It is procedural, not a technical lock. Claude Code can run `approve` itself and can edit cards and digests directly, so the rule is a promise to show
  first. The recorded words make a wrong use visible afterwards; they do not prevent it.
- The word check looks for "apply" or "approve". It does not read meaning: "don't apply" passes.
- An approval covers every change waiting when it was recorded, not only the cards whose diffs were shown, and it binds those changes, not the text
  shown: `pulldraft.py apply` computes the digest and card text again when it runs.
- `pull.py skip` (and the mapping route's skip), hand edits and the site's Apply are not checked against it. Skip writes no knowledge; the site's Apply
  has its own preview and click.
- An approval recorded while no pull is open stops counting when a pull starts; until then only the changes it saw bound it.

**Clearing only what was shown.** `pull.py packet` records each change as the packet showed it. `pull.py done` and `pull.py skip` (the mapping route's
skip included) clear only those, and only while unchanged; the site's Apply clears only items still as its preview showed them. A change queued or merged
in after the packet or preview stays waiting, and the command names it: run the packet again to see it before clearing it.

## Two routes: the limited in-app route and the full pull in chat

**Limited in-app route (Sources: Fetch and preview, then Apply).** Code only, no model, and `pull` and `refresh-card` stay paused as jobs. Fetch and preview reads Jira and
Confluence and writes only the mirror, the pull state and one proposal file (`mantis/tasks/pull-proposal.json`). For each card with something waiting, a pull digest for
this month and changes it can read, the proposal holds the exact bytes of: the digest's dated section (with its Summary sentence and Change Log line), the card's "Changes of
<date>" paragraph, the copy of the source packet, and the digested mark. The owner ticks cards (or "Select all eligible") and presses Apply. Apply writes those saved bytes
and nothing regenerated, after checking the proposal's id, seal and age (24 hours), the source packet, every destination's hash and that the items still wait unchanged; a card
that fails a check is refused and nothing of it is written. A backup comes first; items are marked digested only after all the card's writes are verified, and only
those still exactly as the preview showed them (an item a fetch changed during the apply keeps waiting and is named in the card's result); a failed write is put
back; a repeated click writes nothing again; Undo puts back only files still exactly as written, and only the items this route cleared. Code: `tools/pullkit/apply.py`, `appview.py`; tests: `tests/test_pullapply.py`.

*Verification status, 2026-11-30:* a live fetch and preview passed (nothing was pending, so the proposal was empty and no knowledge changed). **The first live Apply is not yet verified**: it waits for a genuine Jira or Confluence update, and the owner approves that card's exact diff first.

Left for the full pull in chat, always: open questions and their evidence, status changes and Potential Resolutions, to-dos and follow-ups, headlines and the brief, new Confluence
pages, a card with no pull digest this month (a new one needs its own ID), tickets no card owns, and anything the owner has not ticked. A card the in-app route applied has no
pass left for these writes, but its questions, headline and to-dos are still done in chat. This route never closes or resolves a register entry.

**Full pull in chat (below).** Everything else. Run it when the preview shows "left for chat", or when the owner says "pull".

## 0. What the owner sent from the site

Answers (`00_inbox/answers-*.md`) per `answers.md`, then page edits (`edit-*.md`) per `edits.md`.
They come first: an answer can settle a question a packet would otherwise show. Skip their own
rebuilds; the finish rebuilds once.

## 1. Fetch

`python tools/pull.py`. It pulls the active filters (`python tools/pull.py filters`), sets the noise
aside and prints the plan: inbox files, then one pass per card, followed cards first. Say nothing yet.
Tickets no card owns are not digested. Mapping or skipping them is the owner's decision: on Sources > Updates (Map to a card,
Skip, each confirmed first and undoable) or in the chat pull (step 4, Finish). Nothing maps or skips them automatically.

The fetch prints one line per product: complete up to its cutoff, or INCOMPLETE and why (a search
that hit a cap or stalled, or an item that could not be read). After an incomplete run nothing is
"up to date": the checkpoint stays, what was fetched is kept and queued, and the next fetch covers
the same window again. Jira windows are epoch milliseconds (the Jira user's zone is not this
computer's); a filter that never ran also takes the items older than its first window.
If the pull state cannot be read, `python tools/backup.py restore mantis/mirror/state.json` puts back, together from one daily
backup, the waiting list, both mirror indexes and each filter's checkpoint; the next fetch then covers everything since that copy.
`python tools/atl.py reconcile` lists everything in scope with no time window and reports three
things apart: inventory (is everything listed), freshness (is what the mirror holds current: body,
comments and attachments compared on their own) and digestion (waiting for approval, no card). With
`--fetch` it brings missing and out-of-date items in scope up to date; they wait for approval like
any other row. `--list <flag>` pages one flag; `excluded` shows the reason for each.
A Confluence comment or attachment is its own item with its own modified time, so it is read from
the comment and attachment search of the space, not from the page version. Jira moves an issue's
`updated` for both. Comment replies are covered (they belong to their page). Attachment metadata and
version are covered, so a replaced file shows as a new version; attachment files are never downloaded
or read, so their content is not in Mantis. Not supported: comments on whiteboards, attachments on
comments, global attachments, and anything the API user cannot read. A few pages are flagged
`search_gap`: the space search omits some of their comments or attachments, so the daily pull and every
fetching reconcile read their own listing instead. The report states what is not covered; a body-only
check is never called full coverage.
Page titles are not an exclusion: a page called "template" is fetched like any other. Only
`skip_titles` the owner lists in `atlassian.json`, pages the owner published from Mantis, and
`jira_skip` are excluded, and `reconcile --list excluded` shows each with its reason.
A Jira Feature that two cards list (a shared Feature) owns nothing by itself: a ticket under it maps
only through an explicit item in `card_jira` or a story that names its card; otherwise it stays
unmapped and visible on `pull.py unmapped`. The first card never wins silently.
`python tools/pullkit/backlog.py [substantive|status|formatting|unmapped] [--page N]` (also `pull.py backlog` where wired) shows what waits, in
batches of eight, current work first, each item with its reason and source link. It reads only;
nothing is digested, approved or dropped.
Weekly: the Windows task "Mantis weekly reconcile" runs `python tools/reconcile_weekly.py` on Monday at 07:00
local (a missed start runs when the computer is next on). It runs `atl.py reconcile --fetch` once, under a lock so
two runs never overlap, with 3 attempts 5 minutes apart. It fetches only into the mirror and the waiting list,
never digests, edits knowledge or calls a paid model. A run counts as good only if the inventory it wrote is
complete for both products with nothing failed. The result is in `mantis/tasks/reconcile-weekly.json` and the log
in `mantis/tasks/reconcile-weekly.log`; a failed or 9-day-old run shows as a warning on the Health page.
`python tools/reconcile_weekly.py status` shows the last run, `uninstall` removes the task.
Text the owner approved and that was written on a card by hand, outside a digest, is listed in
`mantis/tasks/applied-by-hand.json`. `python tools/pullkit/backlog.py applied` shows those items: they stay in the
queue, and the card pass must not write them again unless the ticket changed after the hand edit. Nothing is
cleared automatically.

## 2. Inbox files first

Digest each file the plan lists (`ingest.md`, "For each document", steps 1 to 7 and 9; not its End of
batch), then `python tools/pull.py plan --rebuild`. Their cards now show them as new sources.

## 3. One pass per card, in the plan's order

1. `python tools/pull.py packet <card>`. The packet is the whole change: diffs, new comments, new
   tickets, the card's open questions and new sources. Open a mirror file or a digest only when the
   packet points to it and the change cannot be judged without it.
2. **Digest: one per card per month.** When the packet names this month's pull digest, run
   `python tools/pulldraft.py apply <card>`: code writes the dated section (cited to ticket keys or page
   sections), the Summary sentence and the Change Log line, and copies the packet to `01_sources/`.
   Read the section it wrote, fix what is wrong or thin, and add what it means for the owner; delete
   it if the changes add nothing. If the packet names no digest, write one by hand as below. Otherwise,
   if the changes say something new, copy the packet to
   `01_sources/<ID>/<date>.md` and:
   - the packet names this month's pull digest: add a `## <date>` section to it, cited to ticket keys
     or page sections, rewrite its Summary to cover the month and add a Change Log line (rules:
     Modifying Existing Digests, the exception). Change nothing else in it;
   - it names none: claim one DOC ID and write the digest from `TEMPLATES/digest.md` with title "Jira
     and Confluence changes: <card>, <YYYY-MM>", `pull_card: <card>` and `pull_month: <YYYY-MM>` in its
     front matter, the card's match tags as topics, Summary first, then the `## <date>` section.
   A NEW PAGE in the packet gets its own digest from its mirror file, with `confluence_page_id` and
   `confluence_version`. Changes that add nothing (a reworded ticket, a moved section) get no digest.
3. **Questions.** For each open question the changes bear on (rules: Evidence Strength). A question
   under "Also touch this card" is judged in its first card's pass; judge it here only when this
   card's changes bear on it:
   - Strong or Moderate evidence, on any question, conflict or assumption: `python tools/entry.py status <ID> "Potential Resolution (<date>: <evidence>; source <DOC>)"`.
     Only the owner closes or resolves; the brief lists each Potential Resolution for the owner;
   - a change that disagrees with the card: an unconfirmed conflict (`ingest.md` step 7); the card keeps its claim;
   - a new question: `ingest.md` step 6.
4. **Card.** After `apply`, run `python tools/pulldraft.py cardnote <card>`: it writes the card's
   "Changes of <date>" paragraph from the digest section, so the same fact is never typed twice. Read
   it and edit it. Then edit the curated part once: fold in what matters, cited. List a source in `source_documents` only
   when the curated text now cites it. A new source you have read that adds nothing to this card is not listed: if it does not belong on the card at all,
   add it to the card's `exclude_documents` (it then never links again, later versions included); if it belongs but changes nothing, record
   `python tools/cardreview.py mark <card> <DOC> --reason "<why>"` (tied to the digest's content, so a changed version comes back as new; a rebuild shows it).
   Mark only a source you read in this pass; never mark in bulk or in an unattended job. Never write a mention only to clear a warning. The intake itself
   is already recorded: the digest, the source copy, `pull.py done` and the brief.
5. **To-dos.** A deadline, or something the owner must do or ask: write suggestions as in `day.md`
   ("Daily brief") and save them with `python tools/tasks.py suggest <file> --add`. Something owed by
   or to someone else: `python tools/followups.py add`.
6. `python tools/pull.py headline <card> "<line> | <line>"`: at most two lines, plain words, what
   changed and what it means for the owner, no IDs. Then `python tools/pull.py done <card>`.


## 4. Finish, once

1. Offer `python tools/support.py check --card <card>` for each card you edited and run it only when the owner says so:
   it is a paid call (`ingest.md`, "End of batch").
2. `python tools/changes.py behind`: update each page, epic and story it lists, only the parts the
   changed card sections touch, per `docs/rules/OUTPUTS_GUIDE.md`; set `updated`.
3. Anything only the owner can settle: `python tools/pull.py decide "<question>" --option "<label> | <evidence> | <what follows if chosen>" --option "..." --source <KEY> [--recommend "<label>"] [--unsure "<what is not known>"]`
   (at least two options; it leads the report). A plain note with no options: `python tools/pull.py needs "<sentence>"`. What happens next:
   `python tools/pull.py next "<sentence>"` (a deploy waiting, a follow-up due, a date).
4. Before closing, look at Health, "Needs review: a dependency changed" (the build flags items whose
   dependency changed). Update the item, or `python tools/freshness.py review <item> no_change` when
   it still holds. Never rewrite a decision, priority, scope, task status or evidence to clear one.
5. `python tools/pull.py finish`. It rebuilds once and prints the report in four parts: decisions needing the owner (each option with its evidence and
   what follows), what changed (with its digest and ticket links), what happens next, and maintenance warnings apart, with impact and urgency (core-file
   reviews, freshness flags, the safety net, backup; read live, not part of the pull). Give the owner the report as printed and nothing else unless asked.
   Tickets no card owns are never mapped or skipped by a pull: `python tools/pull.py unmapped` lists them in groups of four items with a word-overlap hint
   (a prompt, not a decision), and `python tools/pull.py unmapped <KEY>` pages through one item's tickets. The owner can map or skip
   each item on Sources > Updates; `pull.py` has no command for it. In chat, record a mapping or skip only when the owner names it:
   the site's mapping endpoint (`POST /api/mapping` with the root and a card, "skip", or `"undo": true`) does it and writes a
   knowledge-history entry; otherwise add the root to `card_jira` or `jira_skip` in `mantis/config/atlassian.json`. A skip made through
   the endpoint keeps a record of the rows it cleared, and its undo puts them back unless a newer change waits under the same ticket;
   a skip made by editing `atlassian.json` has no such record. A skip through the endpoint clears only rows a packet showed ("Clearing only
   what was shown").

## Token rules

- Never reread a page or ticket the packet already shows; never read a whole page to find a change.
- One digest and one card edit per card per pull. No rebuild between cards.
- `python tools/entry.py reopen <GAP>` undoes an earlier automatic close; no new ones are made.
