"""Ask Mantis a question; get a sourced answer (MANTIS-IMP-081).

    python tools/ask.py answer "question"          one step (the Ask box): best passages by code, one model call, quotes checked (~4,000 tokens)
    python tools/ask.py evidence "question"        the passages a one-step answer would get, with no model call
    python tools/ask.py gather "question"          the evidence, cheapest first: cards, document summaries, open questions, decisions, glossary
    python tools/ask.py section <DOC-ID> "Heading"  one section of a digest, whole (the exact passage a point rests on)
    python tools/ask.py save FILE                   check every quote against its source, then save the answer for the site

Code finds the evidence; Claude writes the answer (docs/rules/workflow/questions.md). Finding: the
question's words, with glossary mishearings and registered aliases folded in, scored against each
card and each digest's title, topics, entities and Summary (BM25: rare words count more). Saving:
every quoted passage must appear in the digest it cites (ignoring case, spacing and quote marks), or
the point is marked "quote not found". That catches an invented or misattributed quote; whether a
paraphrase is fair is the verifier's job (tools/support.py).

Answer JSON (save):
  {"question": "...", "answer": "two or three sentences", "strength": "Strong | Moderate | Weak: why, in words",
   "points": [{"text": "...", "doc": "MANTIS-DOC-XXXX", "quote": "exact words from the digest"},
              {"text": "...", "source": "Owner answer, <date>"}],   # no doc: shown as cited in words, not quote-checked
   "conflicts": ["..."], "unknowns": ["..."]}
Saved as a brief of kind "answer" in mantis/tasks/briefs/, so it opens on the Today page.
"""
import json, math, re, sys
from collections import Counter
from datetime import date, datetime
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from knowledge import frontmatter

ROOT = Path(__file__).resolve().parent.parent
M = ROOT / "mantis"
K = M / "knowledge"
BRIEFS = M / "tasks" / "briefs"
from knowledge.queryterms import GENERIC, STOP, expand, section, words   # moved out so search.py need not import this module (cycle ask <-> search)


def docs():
    out = {}
    for p in sorted((M / "02_digests").glob("MANTIS-DOC-*.md")):
        t = p.read_text(encoding="utf-8")
        fm, body = frontmatter.split(t)
        summ = section(body, "Summary")
        field = " ".join([fm.get("original_title", "")] * 2 + list(fm.get("topics", []) or []) + list(fm.get("key_entities", []) or []) + [summ])
        out[p.stem] = {"title": fm.get("original_title", ""), "summary": summ, "text": field}
    return out


def cards():
    out = {}
    for f in ("features.json", "topics.json"):
        mp = K / "map" / f
        for c in (json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else []):
            p = M / c["card"]
            if p.exists():
                fm, body = frontmatter.split(p.read_text(encoding="utf-8"))
                cur = body.split("<!-- GENERATED")[0].strip()
                out[c["slug"]] = {"title": c["title"], "curated": cur,
                                  "text": " ".join([c["title"]] * 3 + list(fm.get("match_topics", []) or []) + [cur])}
    return out


CARD_B = 0.5   # BM25 length normalisation for cards. Cards range from a few hundred to several thousand words, so the usual 0.75 let a short, barely related card outrank the long card that is the real subject (Q1: promotions, 2026-12-03). Source summaries keep 0.75.


def bm25(query, items, k1=1.4, b=0.75):
    """Score each item's text against the query words; rare words weigh more."""
    toks = {i: words(v["text"]) for i, v in items.items()}
    n = len(toks) or 1
    avg = sum(len(t) for t in toks.values()) / n or 1
    df = Counter(w for t in toks.values() for w in set(t))
    q = set(query)
    out = []
    for i, t in toks.items():
        tf = Counter(t)
        s = sum(math.log(1 + (n - df[w] + 0.5) / (df[w] + 0.5)) * tf[w] * (k1 + 1) / (tf[w] + k1 * (1 - b + b * len(t) / avg))
                for w in q if w in tf)
        if s > 0:
            out.append((round(s, 2), i))
    return sorted(out, reverse=True)


def indexed_sources(question, q, n_docs):
    """(sources, problem): the sources the search index ranks highest for a question (one per source, best passage first), or
    (None, the error) when the index cannot be used. Same index as the one-step pack (evidence), so gather and evidence rank sources
    the same way (MANTIS-IMP-086). The caller falls back to the summary scan and says so."""
    con = None
    try:
        import search
        con = search.connect()
        search.update(con)
        picked, *_ = search.search(question, q, n_passages=n_docs, per_doc=1, con=con)
        return list(dict.fromkeys(d for d, _, _ in picked)), ""
    except Exception as err:   # not silent: the error is returned and gather prints it
        return None, f"{type(err).__name__}: {err}"[:200]
    finally:
        if con is not None:
            con.close()


def docs_by_id(ids):
    """The same records as docs(), for the named digests only."""
    out = {}
    for i in ids:
        p = M / "02_digests" / f"{i}.md"
        if p.exists():
            fm, body = frontmatter.split(p.read_text(encoding="utf-8"))
            out[i] = {"title": fm.get("original_title", ""), "summary": section(body, "Summary"), "text": ""}
    return out


def collect(question, n_cards=2, n_docs=6, legacy=False):
    """Everything code can find for a question, with no AI: cards, sources, open questions, glossary rows, decisions.
    Sources come from the search index (the passages' best matches, so a fact outside a summary still finds its source) and only those
    digests are read. legacy=True, or an unusable index, ranks every digest's summary instead (the earlier behaviour)."""
    q = expand(question)
    cs = cards()
    ids, problem = (None, "") if legacy else indexed_sources(question, q, n_docs)
    if ids is None:
        ds = docs()
        top_c, scored = bm25(q, cs, b=CARD_B)[:n_cards], bm25(q, ds)
        top_d = scored[:n_docs]
        rank = {d: s for s, d in scored}
    else:
        top_c = bm25(q, cs, b=CARD_B)[:n_cards]
        cited_ids = [d for _, slug in top_c for d in dict.fromkeys(re.findall(r"MANTIS-DOC-\d{4}", cs[slug]["curated"]))]
        ds = docs_by_id(dict.fromkeys(ids + cited_ids))
        top_d = [(f"rank {n}", d) for n, d in enumerate((d for d in ids if d in ds), 1)]
        rank = {}
    if top_c:   # sources a top card itself cites are curated links: add up to 3 per card the word scores missed
        shown = {d for _, d in top_d}
        for _, slug in top_c:
            cites = re.findall(r"MANTIS-DOC-\d{4}", cs[slug]["curated"])
            cited = [d for d in dict.fromkeys(cites) if d in ds and d not in shown]
            add = sorted(((cites.count(d), rank.get(d, 0), d) for d in cited), reverse=True)[:3]   # Q2: a second card's citations (customer-onboarding) were ignored
            top_d += [(rank.get(d, 0) if ids is None else "cited by the card", d) for _, _, d in add]
            shown |= {d for _, _, d in add}
    items = json.loads((K / "map" / "open-items.json").read_text(encoding="utf-8")) if (K / "map" / "open-items.json").exists() else []
    qs = set(q)
    hits = sorted(((len(qs & set(words(o["topic"]))), o) for o in items), key=lambda x: -x[0])
    opens = [o for s, o in hits if s >= 2][:5]
    gl = K / "glossary.md"
    gloss = []
    for line in (gl.read_text(encoding="utf-8").splitlines() if gl.exists() else []):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and words(cells[0]) and set(words(cells[0])) <= set(words(question)):
            gloss.append(" | ".join(cells)[:300])
    import decisions
    decs = [d for d in decisions.decisions() if len(qs & set(words(d["decision"]))) >= 3]
    return {"q": q, "cards": cs, "docs": ds, "top_c": top_c, "top_d": top_d, "open": opens, "glossary": gloss, "decisions": decs,
            "problem": problem, "owner": owner_facts(q)}


def owner_facts(q, n=3):
    """The owner-stated facts (mantis/knowledge/user_knowledge.md) that match the question words, from the search index (M7)."""
    try:
        import search
        con = search.connect()
        try:
            search.update(con)
            return search.owner_lines(con, search.fts_query(q), n)
        finally:
            con.close()
    except Exception:   # an unusable index: the rest of the evidence still stands
        return []


def gather(question, n_cards=2, n_docs=6):
    e = collect(question, n_cards, n_docs)
    cs, ds = e["cards"], e["docs"]
    print(f"QUESTION: {question}\nSearch words: {', '.join(dict.fromkeys(e['q']))}\n")
    if e["problem"]:
        print(f"NOTE: the search index could not be used ({e['problem']}). Sources below are ranked from their summaries only, "
              "so a fact that is not in a summary may be missed. Run `python tools/search.py rebuild`.\n")
    for s, slug in e["top_c"]:
        print(f"--- CARD {slug} ({cs[slug]['title']}), score {s} ---\n{cs[slug]['curated'][:3500]}\n")
    for s, d in e["top_d"]:
        how = s if isinstance(s, str) else f"score {s}"
        print(f"--- SOURCE {d} \"{ds[d]['title']}\", {how} ---\n{ds[d]['summary'][:900]}\n")
    for f in e.get("owner", []):
        print(f"OWNER FACT (the owner told Mantis; cite as \"User knowledge, <date>\"): {f[:500]}")
    for o in e["open"]:
        print(f"OPEN QUESTION {o['id']} [{o['status']}]: {o['topic'][:200]}")
    for g in e["glossary"]:
        print(f"GLOSSARY: {g}")
    for d in e["decisions"]:
        print(f"DECISION {d['id']} ({d['date']}): {d['decision'][:300]}")
    print("\nNext: open only the sections you need with `python tools/ask.py section <DOC-ID> \"Business Rules\"` "
          "(never answer a business rule, number or date from a summary alone), then write the answer JSON "
          "(format: python tools/ask.py) and save it with `python tools/ask.py save <file>`.")
    return e["top_c"], e["top_d"]


# One-step answers (MANTIS-IMP-085): code picks the passages, the model is called once ----------------
ONE_STEP = """You answer a product owner's question from their own knowledge base. Use ONLY the evidence below;
you know nothing else about this company. Write to the owner as "you".

Return JSON only, no prose:
{"answer": "two or three sentences; if the evidence does not answer it, say so first",
 "strength": "Strong | Moderate | Weak, and why in words (several summaries of one source are one source)",
 "points": [{"text": "a fact the answer rests on", "doc": "MANTIS-DOC-XXXX", "quote": "words copied exactly from that source's passage"}],
 "conflicts": ["open questions or disagreeing sources that touch the answer"],
 "unknowns": ["what the evidence does not say that the owner may need"],
 "enough": true or false: false when the passages below are not enough to answer and a deeper search is needed}

A HISTORY section (only when the question asks about the past) holds excerpts of earlier versions marked ARCHIVED, with three separate dates: processed
(when Mantis processed that version; not when the fact was written, became effective or changed), document date and effective date. Describe them as what an earlier version said, "processed by Mantis on <date>", never as what
was true on a date, and never as current. A point from an archived excerpt uses the id in its label, for example MANTIS-DOC-0001-v1. Compare with the CURRENT excerpt
when one is shown; if the excerpts cannot show what was true on the date asked, say so in "unknowns".
A passage marked "other market" comes from a source recorded for a different market than the one the question names (see the SCOPE section): use it for that market only if its own text says it applies. "market not recorded" means the source does not say which market it covers: judge from its text, and say that its market is not recorded.
Keep what the passages say apart from any reading of your own, and say in the answer when the evidence is thin, old or conflicting.
Passages are short excerpts, not whole documents: never say or imply you read a document. A section listing question words not
matched is only a search hint: the source may use other words. Judge "enough" from what the passages actually say: true only when they
answer the question; false when they answer it only in part or not at all, and then name what is missing in "unknowns".
Rules: every quote is copied character for character from a SOURCE passage below (join two pieces with "...").
A fact that only a CARD line states with "owner answer, <date>" becomes a point with "source": "Owner answer, <date>"
and no doc or quote. A fact that only an OWNER-STATED line gives becomes a point with "source": "User knowledge, <date>" (the date in
that line, if any) and no doc or quote. A passage label says "(dated <date>)", the date the document gives, or "(processed <date>)",
when Mantis processed it and the document gives none: when two sources disagree, say which is newer and by which date. What no passage says goes in unknowns, never in points. No numbers, dates or names that are not
in the evidence."""


def chunks(text):
    """A digest body as bullets and paragraphs, without its References and Change Log."""
    body = re.split(r"(?m)^##\s+(?:References|Change Log)\s*$", text)[0]
    out, cur = [], []
    for line in body.splitlines():
        if line.startswith("## ") or not line.strip() or (line.startswith("- ") and cur):
            if cur:
                out.append(" ".join(cur))
            cur = [] if (line.startswith("## ") or not line.strip()) else [line.strip()]
        else:
            cur.append(line.strip())
    if cur:
        out.append(" ".join(cur))
    return [c for c in out if len(c) > 40]


EXCERPT = 700   # characters of one passage the pack carries


def excerpt(text, keys, width=EXCERPT):
    """The part of a passage the pack carries. A long passage used to be cut at its first 700 characters, so the sentence that matched the
    question could be left out; now the window holding most of the question's words is kept, and a cut end is marked with an ellipsis so
    the pack never looks like the whole passage (2026-12-14)."""
    if len(text) <= width:
        return text
    low = text.lower()
    hits = sorted(m.start() for k in keys for m in re.finditer(re.escape(k), low))
    start = 0
    if hits:
        best = max(hits, key=lambda h: sum(1 for x in hits if h <= x < h + width - 80))
        start = max(0, min(best - 60, len(text) - width))
    return ("… " if start else "") + text[start:start + width].strip() + (" …" if start + width < len(text) else "")


def stems(words_):
    """Distinct content stems of the question's words (a crude suffix strip, five letters), for the coverage check."""
    out = []
    for w in words_:
        w = re.sub(r"(ing|ed|es|s)$", "", w) if len(w) > 5 else w
        if len(w) >= 4 and w[:5] not in out:
            out.append(w[:5])
    return out


def evidence(question, n_passages=6, card_lines=3, n_rel=4):
    """The evidence pack for one call, from the search index (tools/search.py, MANTIS-IMP-086): the best card lines,
    cited relations of the people, systems and features the question names, and the best passages, at most 3 per source."""
    import search
    con = search.connect()
    search.update(con)   # cheap when nothing changed: only files whose content changed are re-indexed
    q = expand(question)
    picked, card_rows, rels, ents = search.search(question, q, n_passages=n_passages, n_card=card_lines, n_rel=n_rel, con=con)
    parts = [f"QUESTION: {question}", "", "=== CARD LINES (curated summaries; they cite their sources) ==="]
    parts += [f"[{slug}] {line[:700]}" for slug, line in card_rows]
    if rels:
        parts += ["", "=== RELATIONS (from the entity register, each with its source; quote from passages, not from these) ==="]
        parts += [f"{line} ({src})" for line, src in rels]
    parts += ["", "=== SOURCE PASSAGES (quote only from these) ==="]
    keys = [w[:5] for w in dict.fromkeys(q) if len(w) >= 4]
    marks, scope_note = scope_marks(con, question, picked)
    dates = search.doc_dates(con, {d for d, _, _ in picked})
    owner = search.owner_lines(con, search.fts_query(q), 3)
    con.close()
    parts += [f"[{doc} \"{title[:80]}\"]{marks.get(doc, '')} {excerpt(text, keys)}" for doc, title, text in sorted(picked, key=lambda x: x[0])]
    if scope_note:
        parts += ["", scope_note]
    extra = side_evidence(question, q)
    import history
    hist = history.section(question, excerpt=excerpt)   # only a question that asks about the past; read from the archive, no index
    if hist:
        extra += ["", hist]
    if owner:   # what the owner told Mantis (mantis/knowledge/user_knowledge.md, M7)
        extra = ["", "=== OWNER-STATED FACTS (the owner told Mantis; cite as \"User knowledge, <date>\", with no doc or quote) ==="] + [o[:500] for o in owner] + extra
    seen = " ".join((parts + extra)[1:]).lower()   # without the QUESTION line, which holds every word of the question
    missing = [s for s in stems(q) if s not in seen]   # question words the pack does not contain: a retrieval hint for the model, not proof that evidence is missing
    if missing:
        extra += ["", "=== QUESTION WORDS NOT MATCHED ABOVE (a search hint only: the source may use other words, so the evidence can still answer) ===",
                  ", ".join(missing)]
    return _dated("\n".join(parts + extra), dates)   # dates go in last, so the words above and the saved-answer key are as before (M13)


_DATE_MARK = re.compile(r'(?m)^(\[MANTIS-DOC-\d{4} "[^\n]*?"\]) \((?:dated|processed) \d{4}-\d{2}-\d{2}\)')


def _dated(pack, dates):
    """Each source passage's label with its date: "(dated <document date>)", else "(processed <date>)", else nothing."""
    def mark(m):
        when = dates.get(m.group(2), ("", ""))
        return m.group(1) + (f" (dated {when[0]})" if when[0] else f" (processed {when[1]})" if when[1] else "")
    return re.sub(r'(?m)^(\[(MANTIS-DOC-\d{4}) "[^\n]*?"\])', mark, pack)


def evidence_key(pack):
    """The saved-answer key: the pack without the passage dates added on 2026-12-29, so no answer saved before then is recomputed (M13)."""
    import hashlib
    return hashlib.sha1(_DATE_MARK.sub(r"\1", pack).encode("utf-8")).hexdigest()[:16]


def scope_marks(con, question, picked):
    """({doc: ' (label)'}, note) when the question names exactly one market and a markets file exists; otherwise ({}, ''). A source
    recorded only for other markets is marked, one with no recorded market is marked, and both stay in the pack (tools/scope.py)."""
    import scope, search
    cfg = scope.load()
    named = scope.question_markets(question, cfg) if cfg else []
    if not named or scope.is_cross(question, named):
        return {}, ""
    sc = search.doc_scopes(con, {d for d, _, _ in picked}, cfg)
    marks = {}
    for d, s in sc.items():
        lab = scope.label(scope.classify(named, s), s)
        if lab:
            marks[d] = f" ({lab})"
    if not marks:
        return {}, ""
    return marks, (f"=== SCOPE ===\nThe question names {', '.join(named)}. A passage marked \"other market\" comes from a source recorded only for a different "
                   "market: use it only if the source says it applies here, and say so. \"market not recorded\" means the source does not say which market it covers.")


def side_evidence(question, q):
    """Glossary rows, open questions and decisions that touch the question: small, and read without the full collect()."""
    out = []
    gl = K / "glossary.md"
    gloss = []
    for line in (gl.read_text(encoding="utf-8").splitlines() if gl.exists() else []):
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and words(cells[0]) and set(words(cells[0])) <= set(words(question)):
            gloss.append(" | ".join(cells)[:300])
    if gloss:
        out += ["", "=== GLOSSARY ==="] + gloss
    items = json.loads((K / "map" / "open-items.json").read_text(encoding="utf-8")) if (K / "map" / "open-items.json").exists() else []
    qs = set(q)
    opens = [o for s, o in sorted(((len(qs & set(words(o["topic"]))), o) for o in items), key=lambda x: -x[0]) if s >= 2][:4]
    if opens:
        out += ["", "=== OPEN QUESTIONS ==="] + [f"{o['id']} [{o['status']}]: {o['topic'][:220]}" for o in opens]
    import decisions
    decs = [d for d in decisions.decisions() if len(qs & set(words(d["decision"]))) >= 3]
    if decs:
        out += ["", "=== DECISIONS ==="] + [f"{d['id']} ({d['date']}): {d['decision'][:300]}" for d in decs]
    return out


def pack_note(pack, enough=True, unknowns=None, strength=""):
    """What the owner is told about the evidence behind an answer, counted from the pack itself so it also holds for a cached answer.
    It carries short excerpts, never whole documents. When the passages were not enough, or the answer is weak, say what is missing
    and point to Dig deeper, which this has not run."""
    docs_ = re.findall(r'^\[(MANTIS-DOC-\d{4}) "', pack, re.M)
    arch = re.findall(r"^\[(MANTIS-DOC-\d{4}) ARCHIVED version", pack, re.M)
    cards_ = re.findall(r"^\[[a-z0-9-]+\] ", pack, re.M)
    more = [name for head, name in (("=== RELATIONS", "relations"), ("=== OPEN QUESTIONS", "open questions"),
                                    ("=== DECISIONS", "decisions"), ("=== GLOSSARY", "glossary rows")) if head in pack]
    bits = [f"{len(docs_)} short excerpt(s) from {len(set(docs_))} document(s)", f"{len(cards_)} card line(s)"] + more
    if arch:
        bits.append(f"{len(arch)} excerpt(s) from {len(set(arch))} archived earlier version(s), shown as history and not as current")
    elif "=== HISTORY" in pack:
        bits.append("a history section with no matching archived version")
    note = "Based on " + ", ".join(bits) + ". An excerpt may be cut; no full document was opened."
    if not enough:
        miss = "; ".join(str(u)[:160] for u in (unknowns or [])[:3]) or "the passages do not say"
        note += (f"\nNot enough evidence for a full answer. Missing: {miss}. "
                 "Dig deeper would search wider and open the full sections; it has not been run for this answer.")
    elif strength.strip().lower().startswith("weak"):
        note += "\nThe evidence is weak. Dig deeper would search wider and open the full sections; it has not been run for this answer."
    return note


def answer(question):
    """One-step answer: evidence by code, one model call, quotes checked by code. Reuses a saved answer when the
    same question meets the same evidence. Returns {"summary", "usage", "reused", "failed"}: failed is True when the model gave no
    usable answer (no reply, an error reply, a reply with no answer in it), so the job is reported as failed, never as done."""
    import hashlib, support
    pack = evidence(question)
    key = evidence_key(pack)
    same = lambda t: re.sub(r"[^a-z0-9 ]", "", t.lower()).split()
    for p in sorted(BRIEFS.glob("*-answer.json"), reverse=True):
        try:
            b = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        if b.get("evidence_key") == key and same(b.get("title", "")) == same(question):
            first = b["sections"][0]["bullets"][0]
            unk = [x["text"] for s in b["sections"] if s["name"] == "Not known" for x in s["bullets"]]
            note = pack_note(pack, b.get("enough", True), unk, first.get("detail", ""))   # counted from this pack, which is the saved one
            return {"summary": "Answered before from the same evidence; nothing has changed since, so it was reused (no AI used).\n\n"
                    + first["text"] + "\n\n" + note + _saved_line(b), "usage": None, "reused": True, "failed": False}
    try:
        out, usage = support.run_model_text(ONE_STEP + "\n\n" + pack, role="ask", bare=True)
    except SystemExit as e:   # no reply the CLI could give as JSON (not signed in, a limit, no agent): said plainly, never a crash
        return {"summary": f"Ask Mantis did not get an answer: {str(e.code or '')[:300]}", "usage": None, "reused": False, "failed": True}
    m = re.search(r"\{.*\}", out or "", re.S)
    try:
        a = json.loads(m.group(0)) if m else {}
    except ValueError:
        a = {}
    if not isinstance(a, dict) or not a.get("answer"):
        said = " ".join(str(out or "").split())[:200]   # an error reply (a usage or budget limit) is short and says why; an answer would have parsed
        return {"summary": "The answer could not be read from the model's reply. Try again, or use Dig deeper." + (f" The reply began: \"{said}\"" if said else ""),
                "usage": usage, "reused": False, "failed": True}
    a["question"] = question
    note = pack_note(pack, a.get("enough", True), a.get("unknowns"), a.get("strength", ""))
    a["note"] = note
    tmp = BRIEFS / f".answer-{key}.json"
    BRIEFS.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(a, ensure_ascii=False), encoding="utf-8")
    brief = save(tmp, extra={"evidence_key": key, "mode": ONE, "enough": a.get("enough", True), "usage": usage})
    tmp.unlink(missing_ok=True)
    return {"summary": a["answer"] + "\n\n" + note + _saved_line(brief), "usage": usage, "reused": False, "failed": False}


def _saved_line(b):
    """What a saved answer's checks found, said the same way for a fresh and a reused answer (L2, L3)."""
    out = f"\n\n{b['quotes_not_found']} quote(s) not found in their source." if b.get("quotes_not_found") else ""
    if b.get("points_dropped"):
        out += f"\n\n{b['points_dropped']} point(s) in an unreadable shape were left out."
    return out


def norm(s):
    s = s.replace("’", "'").replace("‘", "'").replace("“", '"').replace("”", '"').replace("—", "-").replace("–", "-")
    return " ".join(re.sub(r"[*_`]", "", s).lower().split())


def quote_found(doc, quote):
    arch = re.fullmatch(r"(MANTIS-DOC-\d{4})-v(\d+)", doc.strip())   # an archived earlier version, shown only in a history pack
    p = M / "03_archive" / f"{doc.strip()}.md" if arch else M / "02_digests" / f"{doc}.md"
    if not p.exists() or not quote.strip():
        return False
    body = norm(frontmatter.split(p.read_text(encoding="utf-8"))[1])
    parts = [norm(x) for x in re.split(r"\s*(?:\.\.\.|…)\s*", quote) if len(norm(x)) > 3]   # "..." joins two exact pieces
    return bool(parts) and all(x.strip(" .\"'") in body for x in parts)


ONE, DEEP = "one step", "dig deeper"   # an answer's mode: a one-step answer never replaces a deeper one the same day


def save(path, extra=None):
    a = json.loads(Path(path).read_text(encoding="utf-8"))
    if not a.get("question") or not a.get("answer"):
        sys.exit("An answer needs 'question' and 'answer'.")
    titles = json.loads((K / "map" / "titles.json").read_text(encoding="utf-8")) if (K / "map" / "titles.json").exists() else {}
    pts, bad = [], 0
    raw = a.get("points") if isinstance(a.get("points"), list) else []   # a reply in an odd shape still saves its answer (L3)
    dropped = sum(1 for x in raw[:12] if not isinstance(x, dict)) + (1 if a.get("points") not in (None, []) and not isinstance(a.get("points"), list) else 0)
    listed = lambda k: [x for x in a.get(k)] if isinstance(a.get(k), list) else ([a[k]] if isinstance(a.get(k), str) and a[k].strip() else [])
    for x in [x for x in raw[:12] if isinstance(x, dict)]:
        if not x.get("doc"):   # the owner's own answer, or another source in words: nothing to quote-check
            pts.append({"text": x.get("text", "")[:400], "detail": "", "source": x.get("source", "") or "owner answer", "doc": "", "quote_ok": None})
            continue
        ok = quote_found(x["doc"], x.get("quote", ""))
        bad += not ok
        pts.append({"text": x.get("text", "")[:400], "detail": (f"“{x.get('quote', '')[:500]}”" if x.get("quote") else "")
                    + ("" if ok else " (quote not found in the source: check before relying on it)"),
                    "source": titles.get(x["doc"], "") or (("Archived earlier version of " + titles.get(x["doc"].rsplit("-v", 1)[0], x["doc"])) if re.fullmatch(r"MANTIS-DOC-\d{4}-v\d+", x["doc"].strip()) and ok else "source not found"), "doc": x["doc"], "quote_ok": ok})
    sections = [{"name": "Answer", "bullets": [{"text": a["answer"][:900], "detail": a.get("strength", "")[:300], "source": ""}]},
                {"name": "Evidence", "bullets": pts}]
    if listed("conflicts"):
        sections.append({"name": "Conflicts and open questions", "bullets": [{"text": str(c)[:400], "detail": "", "source": ""} for c in listed("conflicts")[:8]]})
    if listed("unknowns"):
        sections.append({"name": "Not known", "bullets": [{"text": str(u)[:400], "detail": "", "source": ""} for u in listed("unknowns")[:8]]})
    if a.get("note"):
        sections.append({"name": "About this answer", "bullets": [{"text": str(a["note"])[:700], "detail": "", "source": ""}]})
    brief = {"for": "Ask Mantis", "kind": "answer", "date": date.today().isoformat(), "title": a["question"][:120], "sections": sections,
             "quotes_checked": len(pts), "quotes_not_found": bad, **({"points_dropped": dropped} if dropped else {}), **(extra or {})}
    brief["mode"] = brief.get("mode") or DEEP   # saved from the command line: Dig deeper's agent, or an answer written in chat
    BRIEFS.mkdir(parents=True, exist_ok=True)
    same = lambda t: re.sub(r"[^a-z0-9 ]", "", t.lower()).split()
    for old in BRIEFS.glob(f"{brief['date']}-*-answer.json"):   # a re-save (after fixing a quote) replaces that day's earlier answer
        try:
            was = json.loads(old.read_text(encoding="utf-8"))
            if same(was.get("title", "")) == same(brief["title"]) and not (brief["mode"] == ONE and was.get("mode", DEEP) != ONE):
                old.unlink()   # a one-step answer never replaces a deeper one (M12)
        except (OSError, ValueError):
            pass
    stem = datetime.now().strftime('%Y-%m-%d-%H%M%S')
    for n in range(1, 100):   # two answers in one second each keep their own file (S6); the names still sort by time
        out = BRIEFS / (f"{stem}-answer.json" if n == 1 else f"{stem}-{n}-answer.json")
        try:
            with open(out, "x", encoding="utf-8") as f:
                f.write(json.dumps(brief, indent=1, ensure_ascii=False) + "\n")
            break
        except FileExistsError:
            continue
    else:
        sys.exit("Could not find a free file name for the answer; nothing was saved.")
    print(f"Saved: {len(pts)} point(s), {bad} quote(s) not found in their source. It opens on the Today page (Ask Mantis).")
    return brief


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if argv[:1] == ["gather"] and len(argv) >= 2:
        gather(" ".join(argv[1:]))
    elif argv[:1] == ["section"] and len(argv) == 3:
        did = argv[1] if argv[1].startswith("MANTIS-") else "MANTIS-" + argv[1]
        p = M / "02_digests" / f"{did}.md"
        if not p.exists():
            sys.exit(f"No digest {did}")
        print(section(frontmatter.split(p.read_text(encoding="utf-8"))[1], argv[2]) or f"No section '{argv[2]}' in {did}.")
    elif argv[:1] == ["save"] and len(argv) == 2:
        save(argv[1])
    elif argv[:1] == ["evidence"] and len(argv) >= 2:
        pack = evidence(" ".join(argv[1:]))
        print(pack + f"\n\n({len(pack)} characters, about {len(pack) // 4} tokens)")
    elif argv[:1] == ["answer"] and len(argv) >= 2:
        r = answer(" ".join(argv[1:]))
        u = r["usage"] or {}
        print(r["summary"] + (f"\n\nTokens: {u.get('input', 0) + u.get('cache_read', 0) + u.get('cache_write', 0)} in, {u.get('output', 0)} out; {u.get('wall', '?')} s." if u else ""))
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
