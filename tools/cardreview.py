"""Record that a source was reviewed for one card and needs no change there (stdlib only).

    python tools/cardreview.py mark <card> <MANTIS-DOC-nnnn> [--reason "why nothing changes"]
    python tools/cardreview.py unmark <card> <MANTIS-DOC-nnnn>
    python tools/cardreview.py list [<card>]

The record is one line of the card's own front matter: `reviewed_documents: [MANTIS-DOC-0001@<12 hex>]`, the id and the
fingerprint of the digest at review time (cards.fingerprint). While the digest is unchanged the source stops counting as new for
that card; when its content changes the fingerprint no longer matches and it is new again. This is not `exclude_documents`
("does not belong"), and it never touches the curated text, `source_documents` or any claim. There is no bulk "mark all":
each source is reviewed and marked on its own. The card's generated part follows on the next rebuild.
Only the owner (or a pull run in chat with the owner) marks; an unattended job is refused.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import os
import re
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from knowledge import cards
from knowledge import frontmatter

LINE = re.compile(r"(?m)^reviewed_documents:.*$")


def _docs():
    out, summ = {}, {}
    for p in sorted(cards.DIGESTS.glob("MANTIS-DOC-*.md")):
        t = p.read_text(encoding="utf-8")
        out[p.stem] = frontmatter.parse(t)
        m = re.search(r"(?ms)^## Summary\s*\n(.*?)(?=^## |\Z)", t)
        summ[p.stem] = m.group(1).strip() if m else ""
    return out, summ


def _linked(slug=None):
    """[card dict] after linking; with slug, the one card (matched on slug or file name) or SystemExit."""
    docs, summ = _docs()
    cs = cards.link(cards.load(frontmatter.parse), docs, summ)
    if slug is None:
        return cs, docs, summ
    hit = [c for c in cs if slug in (c["slug"], c["path"].stem)]
    if not hit:
        sys.exit(f"No card named {slug}.")
    return hit, docs, summ


def _refuse_unattended():
    if os.environ.get("MANTIS_UNATTENDED"):
        sys.exit("Refused: an unattended job cannot mark a source as reviewed. Only the owner does, after reading it. Nothing was written.")


def with_ids(text, entries, name="the card"):
    """text (with "\\n" line ends) with its reviewed_documents line replaced, added or dropped when entries is empty; nothing else changes.
    Used by mark/unmark and by the card pass, whose proposal records the sources it read (bug hunt 2026-12-29, M9)."""
    bom = "\ufeff" if text.startswith("\ufeff") else ""
    text = text[len(bom):]
    m = frontmatter.FRONT.match(text)
    if not m:
        sys.exit(f"{name} has no front matter; nothing was written.")
    block = m.group(1)
    line = f"reviewed_documents: [{', '.join(f'{d}@{h}' for d, h in sorted(entries.items()))}]" if entries else None
    if LINE.search(block):
        block = LINE.sub(lambda _: line, block, count=1) if line else LINE.sub("", block, count=1).replace("\n\n", "\n").strip("\n")
    elif line:
        block = block + "\n" + line
    return bom + text[:m.start(1)] + block + text[m.end(1):]


def _write_ids(path, entries):
    """Replace (or add, or drop when empty) the reviewed_documents line in the front matter; nothing else changes. Read, changed and written
    under the card-write lock, so a rebuild cannot overwrite it (M8, 2026-12-29)."""
    import buildlock
    try:
        with cards.card_lock():
            raw = path.read_bytes().decode("utf-8")
            nl = "\r\n" if "\r\n" in raw else "\n"
            new = with_ids(raw.replace("\r\n", "\n"), entries, path.name)
            new = new.replace("\n", nl) if nl != "\n" else new
            tmp = path.with_name(path.name + ".part")
            tmp.write_bytes(new.encode("utf-8"))
            os.replace(tmp, path)
    except buildlock.LockTimeout as e:
        sys.exit(f"Refused: the card is busy ({e}). Nothing was written; try again in a moment.")


def _backup(target=None):
    """A copy before the write. Refused when the copy left out target because another program held it (BACKUP-SKIPPED.txt in the zip)."""
    import backup
    try:
        made = backup.make()   # (zip path, file count)
        left_out = set(backup.skipped_in(made[0])) if made else set()
    except Exception as e:
        sys.exit(f"The backup could not be made ({e}). Nothing was written.")
    if target is not None:
        from pathlib import Path
        rel = Path(target).resolve().relative_to(backup.ROOT.resolve()).as_posix()
        if rel in left_out:
            sys.exit(f"The backup left out {rel}: another program held it. Nothing was written. Close it (or wait for OneDrive) and try again.")


def mark(slug, doc, reason=""):
    _refuse_unattended()
    (c,), docs, summ = _linked(slug)
    if not (cards.DIGESTS / f"{doc}.md").exists():
        sys.exit(f"{doc} has no digest. Nothing was written.")
    if doc not in c["new"]:
        why = ("it is covered by the card's summary" if doc in c["covered"] else
               "it is excluded from this card" if doc in c["fm"].get("exclude_documents", []) else
               "it is already marked reviewed and unchanged" if doc in c["reviewed"] else
               "it is not linked to this card")
        sys.exit(f"Refused: {doc} is not new for {c['slug']} ({why}). Nothing was written.")
    print(f"{doc}: {cards.first_sentence(summ.get(doc, '')) or '(no summary)'}")
    entries = cards.reviewed_map(c["fm"])
    entries[doc] = cards.doc_fingerprint(doc)
    _backup(c["path"])
    _write_ids(c["path"], entries)
    print(f"Marked {doc} reviewed on {c['slug']} (no change needed)" + (f": {reason.strip()}" if reason.strip() else "") + ". It stops counting as new until its content changes.")
    return c["path"]


def unmark(slug, doc):
    _refuse_unattended()
    (c,), _, _ = _linked(slug)
    entries = cards.reviewed_map(c["fm"])
    if doc not in entries:
        sys.exit(f"{doc} is not marked reviewed on {c['slug']}. Nothing was written.")
    del entries[doc]
    _backup(c["path"])
    _write_ids(c["path"], entries)
    print(f"Unmarked {doc} on {c['slug']}: it counts as new again.")
    return c["path"]


def listing(slug=None):
    cs, _, _ = _linked(slug)
    for c in cs:
        if slug is None and not (c["reviewed"] or c["changed"] or c["new"]):
            continue
        print(f"{c['slug']}")
        for label, ids in (("reviewed", c["reviewed"]), ("stale (changed since reviewed)", c["changed"]),
                           ("new", [d for d in c["new"] if d not in c["changed"]])):
            print(f"  {label}: {', '.join(ids) if ids else '-'}")


def _history(route, action, path, slug, doc, outcome="ok", why=""):
    """Log the front-matter write after it is made (the reason the owner typed is not copied: it may quote the source)."""
    from knowledge import knowledge_log
    rel = Path(path).resolve().relative_to(cards.ROOT.resolve()).as_posix() if path and Path(path).resolve().is_relative_to(cards.ROOT.resolve()) else (Path(path).name if path else "")
    return knowledge_log.record(route, action, [rel] if rel else [], detail=f"{doc} on card {slug}" + (f" ({why})" if why else ""), outcome=outcome)


def _run(route, action, fn, slug, doc, *args):
    try:
        path = fn(slug, doc, *args)
    except OSError as e:   # the write itself failed: logged as failed (nothing is half-written: _write_ids replaces the file whole)
        if not _history(route, action, None, slug, doc, "failed", type(e).__name__):
            print(f"This failure is not recorded in the history either.")
        raise
    if not _history(route, action, path, slug, doc):
        print("Marked, but not recorded in the history." if route.endswith(".mark") else "Unmarked, but not recorded in the history.")


def main(a):
    if a[:1] == ["mark"] and len(a) >= 3:
        reason = a[a.index("--reason") + 1] if "--reason" in a and a.index("--reason") + 1 < len(a) else ""
        _run("cardreview.mark", "marked a source reviewed, no change needed", mark, a[1], a[2], reason)
    elif a[:1] == ["unmark"] and len(a) == 3:
        _run("cardreview.unmark", "unmarked a reviewed source", unmark, a[1], a[2])
    elif a[:1] == ["list"] and len(a) <= 2:
        listing(a[1] if len(a) == 2 else None)
    else:
        print(__doc__)


if __name__ == "__main__":
    main(sys.argv[1:])
