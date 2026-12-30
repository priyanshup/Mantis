"""The checks a model-proposed card edit must pass before it is shown (tools/cardpass.py). Code only, no model.

    check(edit, card_text, linked, source_text, settings) -> (ok, reason, edit as cleaned)

An edit is {"section": heading, "old_text": exact text on the card ("" adds to the end of the section, or starts a new
"Changes of <date>" section), "new_text": what replaces it, "cites": [digest ids]}. It is refused, with the reason in one line, when:
- it cites nothing (an uncited claim), cites a digest that does not exist, or cites one that is not linked to this card;
- it names a digest in its text that it does not cite;
- its section is not on the card's curated part (a generated "(auto)" section is never edited), or old_text is not in that section;
- old_text does not occur exactly once in the whole card file;
- a quoted phrase is not found in any cited digest (case, spacing and quote marks ignored, as tools/ask.py quote_found);
- it brings in a date or a status that neither old_text nor any cited digest holds (a digest's Change Log is not evidence);
- it drops a hedge old_text had ("may", "planned", "not yet" ...): a qualifier is never removed by a fold-in;
- it drops a source id old_text cited (neither new_text nor cites keeps it): a cited claim is never replaced silently (M6).
Product names are normalised, not refused: local settings {"product_names": {"Canonical name": ["alias", ...]}} turn each alias
into the canonical name and fix its case. When new_text carries none of its cited ids, they are added at its end in brackets.

check_question and check_todo do the same for a proposed question status (always a Potential Resolution, built by code) and a
proposed to-do or follow-up; their docstrings list what each refuses.

What this cannot tell: whether the edit is a fair reading of the source, whether it matters, or whether it settles a question.
The owner reads the diff for that; the claim verifier (tools/support.py) can check support afterwards.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
_MON = "|".join(m.capitalize() for m in MONTHS)
ISO = re.compile(r"\b(20\d\d)-(\d\d)-(\d\d)\b")
DMY = re.compile(rf"\b(\d{{1,2}}) ({_MON}) (20\d\d)\b")
MDY = re.compile(rf"\b({_MON}) (\d{{1,2}}),? (20\d\d)\b")
MY = re.compile(rf"\b({_MON}) (20\d\d)\b")
DOC = re.compile(r"\bMANTIS-DOC-\d+\b")
QUOTE = re.compile(r"\"([^\"\n]{12,})\"|\u201c([^\u201d\n]{12,})\u201d")
STATUSES = ["ready for deployment", "ready for testing", "ready for release", "in testing", "in progress", "in review", "code review",
            "on hold", "signed off", "go-live", "to do", "done", "blocked", "released", "deployed", "live", "shipped", "closed",
            "resolved", "cancelled", "approved", "rejected", "decided", "agreed", "launched", "completed", "merged"]
HEDGES = ["may", "might", "could", "would", "likely", "unlikely", "possibly", "probably", "planned", "proposed", "expected",
          "tentative", "tentatively", "not yet", "to be confirmed", "tbc", "pending", "appears", "seems", "reportedly", "draft",
          "assumed", "unconfirmed", "suggested"]
NEW_SECTION = re.compile(rf"^Changes of (\d{{1,2}} (?:{_MON}) 20\d\d)$")
MAX_NEW = 3000


def dates(text):
    """Every date the text states, as YYYY-MM-DD, or YYYY-MM for a month named without a day."""
    out = {f"{y}-{m}-{d}" for y, m, d in ISO.findall(text)}
    out |= {f"{y}-{MONTHS.index(mo.lower()) + 1:02d}-{int(d):02d}" for d, mo, y in DMY.findall(text)}
    out |= {f"{y}-{MONTHS.index(mo.lower()) + 1:02d}-{int(d):02d}" for mo, d, y in MDY.findall(text)}
    days = {x[:7] for x in out}
    out |= {m for m in (f"{y}-{MONTHS.index(mo.lower()) + 1:02d}" for mo, y in MY.findall(text)) if m not in days}
    return out


def _phrases(text, vocab):
    low = " ".join(text.lower().split())
    return {v: len(re.findall(rf"(?<![\w-]){re.escape(v)}(?![\w-])", low)) for v in vocab}


def statuses(text):
    return {k for k, n in _phrases(text, STATUSES).items() if n}


def hedges(text):
    text = MY.sub(" ", DMY.sub(" ", MDY.sub(" ", text)))   # the month May is not the hedge "may"
    return {k: n for k, n in _phrases(text, HEDGES).items() if n}


def quotes(text):
    return [a or b for a, b in QUOTE.findall(text) if len((a or b).split()) >= 3]


def evidence_text(digest_text):
    """What a digest says, for these checks: its body without the Change Log, plus its document date (front matter dates such as
    generated_on are when Mantis processed it, not facts)."""
    from knowledge import frontmatter
    fm, body = frontmatter.split(digest_text)
    body = re.split(r"(?m)^##\s+Change Log\s*$", body)[0]
    return (f"document date {fm['document_date']}\n" if fm.get("document_date") else "") + body


def normalise_names(text, settings):
    """(text, [what changed]) with each configured alias turned into its canonical product name."""
    names = (settings or {}).get("product_names") or {}
    if not isinstance(names, dict):
        return text, []
    changed, keep = [], []
    for canon, aliases in names.items():
        canon = str(canon)
        def hold(m, canon=canon):
            if m.group(0) != canon:
                changed.append(f"{m.group(0)} -> {canon}")
            keep.append(canon)
            return f"\x00{len(keep) - 1}\x00"
        text = re.sub(rf"(?<![\w]){re.escape(canon)}(?![\w])", hold, text, flags=re.I)
        for a in aliases if isinstance(aliases, list) else []:
            def swap(m, canon=canon):
                changed.append(f"{m.group(0)} -> {canon}")
                keep.append(canon)
                return f"\x00{len(keep) - 1}\x00"
            text = re.sub(rf"(?<![\w]){re.escape(str(a))}(?![\w])", swap, text)
    return re.sub(r"\x00(\d+)\x00", lambda m: keep[int(m.group(1))], text), changed


def curated_span(card_text):
    """(start, end) of the curated part: after the front matter, before the generated marker."""
    from knowledge import frontmatter
    m = frontmatter.FRONT.match(card_text.lstrip("\ufeff"))
    start = (m.end() if m else 0) + (1 if card_text.startswith("\ufeff") else 0)
    end = card_text.find("<!-- GENERATED")
    return start, (end if end >= 0 else len(card_text))


def sections(card_text):
    """{heading: (start, end)} of each "## " section in the curated part."""
    start, end = curated_span(card_text)
    heads = [(m.group(1).strip(), m.start()) for m in re.finditer(r"(?m)^## (.+)$", card_text[start:end])]
    out = {}
    for i, (h, s) in enumerate(heads):
        out.setdefault(h, (start + s, start + (heads[i + 1][1] if i + 1 < len(heads) else end - start)))
    return out


def check(edit, card_text, linked, source_text, settings=None):
    """source_text(doc id) -> the digest's text, or None when it has no digest."""
    import ask
    no = lambda why: (False, why, edit)
    if not isinstance(edit, dict) or not all(isinstance(edit.get(k), str) for k in ("section", "old_text", "new_text")) \
            or not isinstance(edit.get("cites"), list) or not edit["new_text"].strip():
        return no("not a complete edit (section, old_text, new_text and cites are needed)")
    sec, old, new = edit["section"].strip().lstrip("# ").strip(), edit["old_text"], edit["new_text"]
    cites = [str(c).strip() for c in edit["cites"] if str(c).strip()]
    if not cites:
        return no("cites no source: an uncited claim is never written")
    texts = {}
    for c in cites:
        t = source_text(c)
        if t is None:
            return no(f"cites {c}, which has no digest")
        if c not in linked:
            return no(f"cites {c}, which is not linked to this card")
        texts[c] = evidence_text(t)
    secs = sections(card_text)
    if sec.endswith("(auto)"):
        return no(f"section '{sec}' is generated on every rebuild and is never edited")
    if sec not in secs and not (old == "" and NEW_SECTION.match(sec)):
        return no(f"section '{sec}' is not on the card (a new section must be 'Changes of <day Month year>' with an empty old_text)")
    if old:
        n = card_text.count(old)
        if n == 0:
            return no("old_text is not in the card")
        if n > 1:
            return no(f"old_text occurs {n} times in the card, so it is not unique")
        at = card_text.find(old)
        if sec in secs and not (secs[sec][0] <= at and at + len(old) <= secs[sec][1]):
            return no(f"old_text is not in section '{sec}'")
    if new.strip() == old.strip():
        return no("changes nothing")
    if len(new) > MAX_NEW:
        return no(f"new_text is over {MAX_NEW} characters")
    new, renamed = normalise_names(new, settings)
    named = set(DOC.findall(new)) - set(cites) - set(DOC.findall(old))
    if named:
        return no(f"names {', '.join(sorted(named))} without citing it")
    dropped = set(DOC.findall(old)) - set(DOC.findall(new)) - set(cites)
    if dropped:   # replacing a cited claim with another source's claim resolves a conflict silently (core rule 2; M6, 2026-12-29)
        return no(f"drops the citation of {', '.join(sorted(dropped))} that the card had: keep it, or say what changed and cite both")
    body = {c: ask.norm(t) for c, t in texts.items()}
    for q in quotes(new):
        if q in old:
            continue
        parts = [ask.norm(x).strip(" .\"'") for x in re.split(r"\s*(?:\.\.\.|\u2026)\s*", q) if len(ask.norm(x)) > 3]
        if not parts or not any(all(p in b for p in parts) for b in body.values()):
            return no(f"quote not found in its cited source: \"{q[:80]}\"")
    known = set().union(*(dates(t) for t in texts.values())) | dates(old)
    for d in sorted(dates(new + ("\n" + sec if sec not in secs else "")) - dates(old)):
        if d not in known and not (len(d) == 7 and any(k.startswith(d) for k in known)):
            return no(f"brings in the date {d}, which no cited source states")
    said = set().union(*(statuses(t) for t in texts.values())) | statuses(old)
    for s in sorted(statuses(new) - statuses(old)):
        if s not in said:
            return no(f"brings in the status '{s}', which no cited source states")
    kept = hedges(new)
    for h, n in hedges(old).items():
        if kept.get(h, 0) < n:
            return no(f"drops the hedge '{h}' that the card had")
    if not any(c in new for c in cites):
        new = new.rstrip() + f" ({', '.join(cites)})"
    return True, "", dict(edit, section=sec, new_text=new, cites=cites, normalised=renamed)


# ---- question statuses and to-dos (pull.md 3.3 and 3.5, for one card) ----
STRENGTHS = ("strong", "moderate")   # Evidence Strength: only these are recorded as a Potential Resolution
RECORD_ID = re.compile(r"\bMANTIS-[A-Z]+-\d+\b")


def _source(c, linked, source_text):
    """(evidence text, reason): the cited digest's evidence, or None and why it cannot be cited."""
    t = source_text(c)
    if t is None:
        return None, f"cites {c}, which has no digest"
    if c not in linked:
        return None, f"cites {c}, which is not linked to this card"
    return evidence_text(t), ""


def _new_facts(text, body, name):
    """The first date or status in text that the evidence does not state, as a reason, or ""."""
    known = dates(body)
    for d in sorted(dates(text)):
        if d not in known and not (len(d) == 7 and any(k.startswith(d) for k in known)):
            return f"brings in the date {d}, which {name} does not state"
    for s in sorted(statuses(text) - statuses(body)):
        return f"brings in the status '{s}', which {name} does not state"
    return ""


def check_question(q, open_items, linked, source_text, today):
    """A proposed Potential Resolution for one of the card's open questions -> (ok, reason, action). open_items: {id: open-items.json row}
    for this card. The model never writes the status: code builds "Potential Resolution (<today>: <evidence>; source <DOC>)", so nothing is
    closed, resolved or confirmed here (entry.py owner_gate refuses those anyway). Refused when the question is not open on this card, the
    evidence is not Strong or Moderate, the quote is not in the one cited source, or the evidence brings in a date or status that source lacks."""
    no = lambda why: (False, why, q)
    if not isinstance(q, dict) or not all(isinstance(q.get(k), str) for k in ("id", "strength", "evidence", "quote")) or not isinstance(q.get("cites"), list):
        return no("not a complete question status (id, strength, evidence, quote and cites are needed)")
    rid, ev = q["id"].strip(), " ".join(q["evidence"].split()).rstrip(".")
    quote = " ".join(q["quote"].split()).strip(" \"'\u201c\u201d")
    cites = [str(c).strip() for c in q["cites"] if str(c).strip()]
    if rid not in open_items:
        return no(f"{rid} is not an open question on this card")
    if q["strength"].strip().lower() not in STRENGTHS:
        return no("only Strong or Moderate evidence is recorded as a Potential Resolution")
    if len(cites) != 1:
        return no("must cite exactly one source, which the status names")
    body, why = _source(cites[0], linked, source_text)
    if body is None:
        return no(why)
    if not ev or len(ev) > 300:
        return no("the evidence must be one short sentence")
    if RECORD_ID.search(ev):
        return no("the evidence names a record ID; the status names its source itself")
    if len(quote.split()) < 3:
        return no("needs a quote of at least three words from the source")
    import ask
    if ask.norm(quote).strip(" .") not in ask.norm(body):
        return no(f"quote not found in {cites[0]}: \"{quote[:80]}\"")
    why = _new_facts(ev, body, cites[0])
    if why:
        return no(why)
    return True, "", {"type": "question", "id": rid, "was": open_items[rid].get("status_full") or open_items[rid].get("status", ""),
                      "status": f"Potential Resolution ({today}: {ev}; source {cites[0]})", "quote": quote, "cites": cites,
                      "topic": str(open_items[rid].get("topic", ""))[:160]}


def check_todo(t, card, linked, source_text):
    """A proposed to-do from the card's new sources -> (ok, reason, action). "suggestion": something the owner must do or ask, or a deadline
    (it joins today's suggestions, tasks.py suggest --add, where the owner adds or dismisses it). "followup": something owed by or to someone
    else (followups.py add; "raise" when the owner must ask them, "wait" when the owner waits on them). Refused when it cites no linked source,
    names a record ID, brings in a date or status no cited source states, or names a person no cited source names."""
    no = lambda why: (False, why, t)
    if not isinstance(t, dict) or not all(isinstance(t.get(k, ""), str) for k in ("kind", "title", "why", "who")) or not isinstance(t.get("cites"), list):
        return no("not a complete to-do (kind, title, why, who and cites are needed)")
    kind, title, why_ = t.get("kind", "").strip().lower(), " ".join(t.get("title", "").split()), " ".join(t.get("why", "").split())
    who, cites = " ".join(t.get("who", "").split()), [str(c).strip() for c in t["cites"] if str(c).strip()]
    if kind not in ("suggestion", "followup"):
        return no("kind must be 'suggestion' (the owner does it) or 'followup' (owed by or to someone else)")
    if not cites:
        return no("cites no source: a to-do comes from a source")
    if not 3 <= len(title) <= 200:
        return no("the title must be one short line")
    if RECORD_ID.search(title + " " + why_):
        return no("names a record ID; to-dos are written in plain words")
    bodies = []
    for c in cites:
        body, why = _source(c, linked, source_text)
        if body is None:
            return no(why)
        bodies.append(body)
    joined = "\n".join(bodies)
    why = _new_facts(title + "\n" + why_, joined, "any cited source")
    if why:
        return no(why)
    if kind == "followup" and not who:
        return no("a follow-up needs the person it is with")
    import ask
    if who and ask.norm(who) not in ask.norm(joined):
        return no(f"names {who}, whom no cited source names")
    src = f"card {card}: {', '.join(cites)}"
    if kind == "suggestion":
        return True, "", {"type": "suggestion", "title": title, "why": why_, "who": who, "priority": "medium", "source": src, "cites": cites}
    return True, "", {"type": "followup", "person": who, "topic": title, "detail": why_, "card": card,
                      "kind": "wait" if str(t.get("direction", "")).strip().lower() == "wait" else "raise", "source": src, "cites": cites}
