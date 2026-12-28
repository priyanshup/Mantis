# Questions to Mantis

Part of the workflow (index and the rules for every task: `../WORKFLOW.md`). Use this file for: The owner asks Mantis a question, in chat or with the Ask box on the Today page (MANTIS-IMP-081).

## Search Mantis first (every assistant, every entry point)

For a question about the owner's work, projects, people, decisions or anything Mantis may hold:

- Search Mantis before answering, with the topic, the names and synonyms. Read the feature card, then open
  the digest sections or register entries the answer rests on (Dig deeper, step 2). A search snippet or a
  card alone is not enough when a detail matters. Never say you checked a source you did not open.
- Consult the decisions, gaps and conflicts that touch the answer.
- If the evidence is incomplete, old or conflicting, say so. Keep what the sources say apart from your own
  reading and from any assumption.
- Name the supporting document in plain words, mainly for the claims that matter; no label on every
  sentence. In anything meant for other people, no internal IDs.
- Search the web only when the owner asks, or when current outside information would clearly improve the
  answer, not just because Mantis has a gap. Link what comes from the web and say it did. Put no company
  detail (names, projects, internal terms) into a search, and respect the paid-call rule (`MANTIS_CORE.md`, "Approval").
  Only a chat session can do this: the Ask box and unattended jobs have no web access.
- If Mantis has no evidence, say that; do not fill the gap with a guess.

A general question that has nothing to do with Mantis is answered normally: do not search the owner's files
to satisfy this rule. This sets how an answer reads. What is filed in the repository still follows the
core rules (rule 1).

## Quick answers (the default)

The Ask box, and `python tools/ask.py answer "<question>"` in chat, answer in one step
(MANTIS-IMP-085, 086): the search index (`tools/search.py`, refreshed by every rebuild and before
every question, no AI) returns the best 3 card lines, the cited relations of the people, systems and
features the question names, and the best 6 paragraphs (about 1,000 tokens). The model is called
once with only those, from an empty folder with a one-line instruction; code then checks every
quote. About 2,000 to 3,000 tokens and 15 seconds; the same question on unchanged evidence is
answered from the saved answer with no AI. Passages are short excerpts (the part that matches the question, cut ends marked "…"), and
the answer ends with a line saying how many excerpts it rests on and that no full document was opened.
Question words the pack does not contain are listed to the model as a search hint only; "enough" is judged from what the passages say. A
cached answer recounts the line from the same pack. When the quick answer is not enough, or weak, it names what is missing and says Dig
deeper has not been run; use Dig deeper (the steps below). In a long chat session `ask.py answer` costs less than
answering by hand (every step of a session re-reads the whole session), but it is a model call of its own: use it when the owner asks for it.

## Answering a question (Dig deeper)

1. **Gather.** `python tools/ask.py gather "<question>"`. It prints, cheapest first: the two cards
   that match best (their curated part), the closest sources (their Summary; ranked by the search
   index on the whole text, so a fact outside the summary still finds its source), open questions,
   decisions and glossary rows that touch the question. Mishearings and aliases are folded in.
   If the question names one market and `mantis/config/markets.json` exists, sources recorded only
   for other markets rank lower and the pack marks them "other market"; a source with no recorded
   market is marked "market not recorded". Nothing is dropped, and a market is never inferred
   from free text (`tools/scope.py`).
   History is on request only. A question with explicit wording ("history of", "what changed",
   "previously", "earlier version", "originally", "as of <date>") adds a HISTORY section: excerpts
   of the earlier versions kept in `03_archive` (marked ARCHIVED, not current), the current excerpt
   beside them, and the digest's change-log line as written. Each carries three dates: processed
   (`generated_on`: when Mantis processed that version, not when the fact was written or changed), document date and effective date. The effective date is always
   "not recorded", so answer "as processed by Mantis on <date>", never "true on <date>", and say when the
   excerpts cannot show the state on the date asked. "Wording differs" is an exact-text comparison, not proof that the meaning changed. Only versions replaced by a newer one are
   read; there is no archive index. Ask for it in plain words; the site has no separate button.
2. **Check the passage.** For a business rule, number, date, owner or scope, open the exact section
   it rests on: `python tools/ask.py section <DOC-ID> "Business Rules"`. Never state one of those
   from a card or a summary alone. If the gathered sources look wrong, say so and search further
   (`python tools/graph.py <name>`, `python tools/search.py "<words>"`; never read `MAP.md` whole) rather than answering from what was printed.
3. **Write the answer** as JSON (format: `python tools/ask.py`):
   - `answer`: two or three sentences that answer the question directly, written to the owner
     ("you drafted", never "the owner drafted"). If the sources do not answer it, say so first ("No
     source says when telesales goes live").
   - `points`: each fact the answer rests on, with the document it comes from and an exact
     `quote` from that digest (copied, not paraphrased; join two pieces with "..."). A point is
     something a source states; what no source says goes in `unknowns`, never in a point.
   - `conflicts`: open questions, possible conflicts or disagreeing sources that touch the answer.
   - `unknowns`: what the sources do not say that the owner may need.
   - `strength`: Strong, Moderate or Weak (rules: Evidence Strength) and why, in words. Several
     summaries repeating one source are one source, not corroboration. No percentages.
   A point that rests on what the owner said has no `doc` and no quote: give `"source": "Owner answer, <date>"`.
4. **Save.** `python tools/ask.py save <file>`. It checks every quote against its digest and marks
   any it cannot find; fix those or drop the point, then save again. The answer opens on the Today
   page under Ask Mantis. In chat, also give the answer in a few lines.

An answer is a reading of the knowledge, not new knowledge: it is never cited as a source, and
nothing in a card, register or digest changes because of it. If answering reveals a gap or a
conflict, show the proposed entry and add it (`tools/entry.py`) once the owner agrees.
