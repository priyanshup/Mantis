"""History on request: earlier versions of a document, read from the archive, for questions that explicitly ask about the past.

    python tools/history.py "what changed in <subject>?"     the archived excerpts and the section Ask would add
    python tools/history.py list                             archived versions: id, version, date Mantis processed it

Ordinary questions never see the archive. Only a question that asks for history ("history of", "what changed", "previously",
"earlier version", "used to", "originally", "superseded", "version 1", or "as of <date>") gets a HISTORY section, built from
`mantis/03_archive/MANTIS-DOC-nnnn-vN.md` (the digests that a newer version replaced) and read straight from the files, with no
separate index. Everything in it is labelled as archived and not current, with three kinds of date kept apart:
  processed       when Mantis processed that version (`generated_on`); always present. It is not when the fact was recorded
                  at its source, became effective or changed
  document date   `document_date`, when the document says it was written; usually not recorded
  effective date  when something was true in the world; no field holds it, so it is always "not recorded"
No date is inferred from another, and an archived version is never said to have been true on a date. The digest's own change-log
line is quoted as written. Nothing here writes to knowledge.
"""
import re, sys
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from knowledge import frontmatter
from knowledge.queryterms import expand

ROOT = Path(__file__).resolve().parent.parent
M = ROOT / "mantis"
MONTH = r"(?:jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)"
ASKS = re.compile(
    r"\b(histor(?:y|ical|ically)|what (?:has |have |had )?changed|how (?:has|have|did|does)\b.{0,60}\bchang\w*|chang(?:es|ed) (?:since|between|over time)|"
    r"previous(?:ly)?|earlier (?:version|draft|position|state)|(?:older|prior|original|first) version|originally|used to|"
    r"supersed\w*|archived|outdated version|versions? \d+|v\d\b|as of (?:\d|" + MONTH + r"\b|q[1-4]))", re.I)
DATE = re.compile(r"\b(\d{4}-\d{2}(?:-\d{2})?|" + MONTH + r"\b\.?(?:\s+\d{1,2}(?!\d)(?:st|nd|rd|th)?)?(?:,?\s+\d{4})?|q[1-4]\s*\d{4}|in \d{4})", re.I)
NOT_RECORDED = "not recorded"


def wants_history(question):
    return bool(ASKS.search(question))


def requested_dates(question):
    """Dates the question mentions, as written. A bare "may" counts only after in/as of/since/before/by (the verb is not a month)."""
    out = []
    for m in DATE.finditer(question):
        t = m.group(1)
        if re.fullmatch(r"may", t, re.I) and not re.search(r"\b(?:in|as of|since|before|by|until)\s+may\b", question, re.I):
            continue
        out.append(t)
    return out


def _chunks(text):
    import search
    return search.chunks_of(text)


def archived(archive=None):
    """[(archived path, document id, version, front matter, body)], oldest document first."""
    folder = Path(archive) if archive else M / "03_archive"
    out = []
    for p in sorted(folder.glob("MANTIS-DOC-*-v*.md")) if folder.is_dir() else []:
        m = re.fullmatch(r"(MANTIS-DOC-\d{4})-v(\d+)", p.stem)
        if m:
            fm, body = frontmatter.split(p.read_text(encoding="utf-8"))
            out.append((p, m.group(1), int(m.group(2)), fm, body))
    return out


def _score(text, keys):
    low = text.lower()
    hit = sum(1 for k in keys if k in low)
    return hit if hit >= min(2, len(keys)) else 0


def _date(fm, key):
    v = str(fm.get(key, "") or "").strip()
    return v[:10] if v else NOT_RECORDED


def _label(doc, tag, version, title, fm):
    return (f'[{doc} {tag} version {version} "{title[:80]}"] (processed by Mantis {_date(fm, "generated_on")}; document date: '
            f'{_date(fm, "document_date")}; effective date: {NOT_RECORDED})')


def section(question, per_doc=2, n_docs=3, archive=None, digests=None, excerpt=None):
    """The HISTORY part of an evidence pack, or "" when the question does not ask for history. When it does and nothing in the
    archive matches, the section says so, so the answer does not invent an earlier position."""
    if not wants_history(question):
        return ""
    digests = Path(digests) if digests else M / "02_digests"
    excerpt = excerpt or (lambda text, keys: text[:700])
    keys = list(dict.fromkeys(w[:5] for w in expand(question) if len(w) >= 4))
    head = ["=== HISTORY (the question asks about the past. Excerpts marked ARCHIVED come from earlier versions that a newer one replaced; "
            "they are not current. Processed = when Mantis processed that file (not when the fact was written, became effective or changed); document date = when the document says it was written; "
            "effective date = when it was true in the world, which no source records. Never say an archived version was true on a date, "
            "and say so when the excerpts cannot show what was true then.) ==="]
    dates = requested_dates(question)
    if dates:
        head.append(f"The question refers to: {', '.join(dates)}. No excerpt below is dated by when it applied; compare only the processing dates shown, "
                    "and say that the state on the requested date is not established if they do not settle it.")
    flat = lambda t: re.sub(r"\s+", " ", t).strip().lower()
    found = {}
    for p, doc, version, fm, body in archived(archive):
        cur = digests / f"{doc}.md"
        now = flat(frontmatter.split(cur.read_text(encoding="utf-8"))[1]) if cur.exists() else None
        scored = [(_score(c, keys), c) for c in _chunks(body)]
        # text that is no longer in the current version ranks first: that is what changed. None is claimed when the current digest is missing.
        ranked = sorted(((s, c, (now is not None and flat(c) not in now)) for s, c in scored if s), key=lambda x: (-x[2], -x[0]))
        if ranked:
            found[(doc, version)] = (fm, body, ranked[:per_doc], sum(1 for r in ranked if r[2]) * 10 + ranked[0][0])
    if not found:
        return "\n".join(head + ["No archived earlier version matches this question. Do not describe an earlier position; say none is kept."])
    lines = list(head)
    for (doc, version), (fm, body, top, _) in sorted(found.items(), key=lambda kv: -kv[1][3])[:n_docs]:
        title = str(fm.get("original_title", ""))
        lines += [f"{_label(doc, 'ARCHIVED', version, title, fm)} ({'wording differs from the current version: an exact-text comparison, so the meaning may or may not differ' if diff else 'the same text is in the current version'}) {excerpt(c, keys)}"
                  for _, c, diff in top]
        cur = digests / f"{doc}.md"
        if cur.exists():
            cfm, cbody = frontmatter.split(cur.read_text(encoding="utf-8"))
            main = re.split(r"(?m)^##\s+Change Log\s*$", cbody)
            cc = sorted(((_score(c, keys), c) for c in _chunks(main[0])), key=lambda x: -x[0])
            if cc and cc[0][0]:
                lines.append(f"{_label(doc, 'CURRENT', cfm.get('version', '?'), str(cfm.get('original_title', '')), cfm)} {excerpt(cc[0][1], keys)}")
            log = [l.strip() for l in (main[1].splitlines() if len(main) > 1 else []) if l.strip().startswith("-")]
            if log:
                lines.append(f"[{doc} CHANGE LOG, as written in the current digest] {log[-1][:400]}")
    return "\n".join(lines)


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if argv[:1] == ["list"]:
        for p, doc, v, fm, _ in archived():
            print(f"{doc} version {v} processed {_date(fm, 'generated_on')}")
    elif argv:
        q = " ".join(argv)
        print(section(q) or "Not a history question: nothing from the archive would be added.")
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
