"""Search index for questions: SQLite full-text search plus the entity graph (MANTIS-IMP-086).

    python tools/search.py "question"     the passages, card lines and relations a question would get
    python tools/search.py update         bring the index up to date (only changed files; build_map.py runs this)
    python tools/search.py rebuild        start the index again from nothing
    python tools/search.py status         what the index holds

The index lives outside OneDrive (%LOCALAPPDATA%/Mantis/search.db), like the site: it is generated,
never edited, and safe to delete. It holds every digest paragraph, every line of every card's
curated part, and every cited relation in the entity graph ("Sam Lee approves price changes for the
pricing tool", with its source). Each file is fingerprinted; an update re-indexes only what changed, so
a new digest or an edited card is searchable after the next rebuild, which Mantis runs after every
change. No AI is involved: building and searching cost no tokens.

Searching: the question's words (mishearings and aliases folded in, words stemmed so "promotion"
matches "promotions") are ranked with BM25. People, systems and features the question names are
looked up in the entity graph: their cited relations are added as evidence, and their documents
and the sources the best card cites rank higher. At most a few passages come from any one source,
so one long document cannot crowd out the rest.
"""
import hashlib, json, os, re, sqlite3, sys, tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).resolve().parent))
from knowledge import frontmatter

ROOT = Path(__file__).resolve().parent.parent
M = ROOT / "mantis"
K = M / "knowledge"
DB = (Path(os.environ["LOCALAPPDATA"]) / "Mantis" if os.environ.get("LOCALAPPDATA") else Path(tempfile.gettempdir()) / "Mantis") / "search.db"
VERSION = "3"   # raise when what is indexed or how it is cut changes: the next update rebuilds everything


def connect(path=None):
    p = Path(path or DB)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(str(p))
    con.execute("CREATE TABLE IF NOT EXISTS files (path TEXT PRIMARY KEY, hash TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS meta (k TEXT PRIMARY KEY, v TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS docscope (doc TEXT PRIMARY KEY, region TEXT, scope TEXT)")   # what each digest records, read when it is indexed (scope.py decides what it means)
    con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS chunks USING fts5(text, title, kind UNINDEXED, ref UNINDEXED, doc UNINDEXED, "
                "path UNINDEXED, tokenize='porter unicode61 remove_diacritics 2')")
    # Added 2026-12-29 (M13, M7) as separate tables, so the chunks table, its ranking and every saved answer's evidence stay as they were:
    con.execute("CREATE TABLE IF NOT EXISTS docdates (doc TEXT PRIMARY KEY, docdate TEXT, processed TEXT)")   # a digest's document date and processed date
    con.execute("CREATE VIRTUAL TABLE IF NOT EXISTS owner USING fts5(text, path UNINDEXED, tokenize='porter unicode61 remove_diacritics 2')")   # user_knowledge.md
    return con


def chunks_of(text):
    """Bullets and paragraphs of a Markdown body, without References and Change Log."""
    body = re.split(r"(?m)^##\s+(?:References|Change Log)\s*$", text)[0]
    out, cur = [], []
    for line in body.splitlines():
        if line.startswith("## ") or not line.strip() or (line.lstrip().startswith("- ") and cur) or line.startswith("|---"):
            if cur:
                out.append(" ".join(cur))
            cur = [] if (line.startswith("## ") or not line.strip() or line.startswith("|---")) else [line.strip()]
        else:
            cur.append(line.strip())
    if cur:
        out.append(" ".join(cur))
    return [c for c in out if len(c) > 40]


def files():
    """Every file the index covers, as (path, kind)."""
    out = [(p, "source") for p in sorted((M / "02_digests").glob("MANTIS-DOC-*.md"))]
    for folder in ("features", "topics"):
        out += [(p, "card") for p in sorted((K / folder).glob("*.md")) if p.name != "README.md"]
    if (K / "user_knowledge.md").exists():   # the owner's own stated facts (M7): their own table, never ranked against sources
        out.append((K / "user_knowledge.md", "owner"))
    return out


def doc_dates_of(p):
    """(document date, processed date) from a digest's front matter, each "" when not recorded."""
    fm, _ = frontmatter.split(p.read_text(encoding="utf-8"))
    day = lambda v: str(v or "")[:10] if re.fullmatch(r"\d{4}-\d{2}-\d{2}.*", str(v or "")) else ""
    return day(fm.get("document_date")), day(fm.get("generated_on"))


def doc_dates(con, docs):
    """{doc: (document date, processed date)} from the index; a document it has no row for is missing."""
    docs = list(docs)
    out = {}
    for i in range(0, len(docs), 400):
        part = docs[i:i + 400]
        out.update({d: (a or "", b or "") for d, a, b in con.execute(
            f"SELECT doc, docdate, processed FROM docdates WHERE doc IN ({','.join('?' * len(part))})", part)})
    return out


def owner_lines(con, query, n=3):
    """The owner-stated facts (mantis/knowledge/user_knowledge.md) that best match an FTS query, best first."""
    try:
        return [r[0] for r in con.execute("SELECT text FROM owner WHERE owner MATCH ? ORDER BY bm25(owner) LIMIT ?", (query, n))]
    except sqlite3.OperationalError:   # an empty or odd query
        return []


def read(p, kind):
    """(ref, title, indexed text) of one file: a digest's body, or a card's curated part."""
    fm, body = frontmatter.split(p.read_text(encoding="utf-8"))
    if kind == "source":
        return p.stem, fm.get("original_title", ""), body
    return fm.get("feature") or p.stem, fm.get("title", p.stem), body.split("<!-- GENERATED")[0]


def scope_meta(p):
    """(region, scope field as JSON) of a digest: stored raw; scope.py interprets it when a question is asked."""
    fm, _ = frontmatter.split(p.read_text(encoding="utf-8"))
    return str(fm.get("region", "") or ""), json.dumps(fm.get("scope")) if fm.get("scope") else ""


def doc_scopes(con, docs, cfg):
    """{document: scope} for the given documents, from the index. A document the index has no row for is unknown."""
    import scope
    docs = list(docs)
    rows = {}
    for i in range(0, len(docs), 400):
        part = docs[i:i + 400]
        rows.update({d: (r, sf) for d, r, sf in con.execute(
            f"SELECT doc, region, scope FROM docscope WHERE doc IN ({','.join('?' * len(part))})", part)})
    return {d: scope.doc_scope(rows.get(d, ("", ""))[0], json.loads(rows[d][1]) if d in rows and rows[d][1] else None, cfg) for d in docs}


def relation_rows():
    """Cited relations from the entity graph, one row each: tiny, precise evidence."""
    mp = K / "map" / "entities.json"
    if not mp.exists():
        return []
    rows, seen = [], set()
    for e in json.loads(mp.read_text(encoding="utf-8")).get("entities", []):
        for r in e.get("relations", []):
            if r.get("dir") != "out":
                continue
            line = f"{e['name']} {r['rel']} {r['to']}"
            if line not in seen:
                seen.add(line)
                rows.append((line, r.get("source", "")))
    return rows


def update(con=None, quiet=True, full=False):
    """Re-index only what changed since the last update. Returns (files re-indexed, files removed)."""
    con = con or connect()
    if full or (con.execute("SELECT v FROM meta WHERE k='version'").fetchone() or [None])[0] != VERSION:
        con.execute("DELETE FROM chunks"); con.execute("DELETE FROM files"); con.execute("DELETE FROM docscope")
        con.execute("DELETE FROM docdates"); con.execute("DELETE FROM owner")
        con.execute("INSERT OR REPLACE INTO meta VALUES ('version', ?)", (VERSION,))
    known = dict(con.execute("SELECT path, hash FROM files").fetchall())
    seen, changed = set(), 0
    for p, kind in files():
        key = p.relative_to(M).as_posix()
        seen.add(key)
        st = p.stat()
        stamp = f"{st.st_size}:{st.st_mtime_ns}"
        if known.get(key, "").startswith(stamp + "|"):
            continue   # same size and time as when indexed: not read again
        if kind == "owner":   # its own table: the source passages and their ranking are not touched
            body = frontmatter.split(p.read_text(encoding="utf-8"))[1]
            body = body[body.find("\n## "):] if "\n## " in body else body   # without the title and the intro paragraph
            h = stamp + "|" + hashlib.sha1(body.encode("utf-8")).hexdigest()[:16]
            con.execute("DELETE FROM owner WHERE path = ?", (key,))
            con.executemany("INSERT INTO owner (text, path) VALUES (?, ?)", [(c, key) for c in chunks_of(body)])
            con.execute("INSERT OR REPLACE INTO files VALUES (?, ?)", (key, h))
            changed += 1
            continue
        ref, title, body = read(p, kind)
        meta = scope_meta(p) if kind == "source" else ("", "")
        if kind == "source":   # dates live apart from the passage hash, so a date fix alone updates them without re-indexing the text
            con.execute("INSERT OR REPLACE INTO docdates VALUES (?, ?, ?)", (ref, *doc_dates_of(p)))
        h = stamp + "|" + hashlib.sha1((body + "\0" + meta[0] + "\0" + meta[1]).encode("utf-8")).hexdigest()[:16]
        if known.get(key, "").split("|")[-1] == h.split("|")[-1]:
            con.execute("INSERT OR REPLACE INTO files VALUES (?, ?)", (key, h))   # touched, not changed: just note the new time
            continue
        con.execute("DELETE FROM chunks WHERE path = ?", (key,))
        if kind == "source":
            con.execute("INSERT OR REPLACE INTO docscope VALUES (?, ?, ?)", (ref, meta[0], meta[1]))
        con.executemany("INSERT INTO chunks (text, title, kind, ref, doc, path) VALUES (?, ?, ?, ?, ?, ?)",
                        [(c, title, kind, ref, ref if kind == "source" else "", key) for c in chunks_of(body)])
        con.execute("INSERT OR REPLACE INTO files VALUES (?, ?)", (key, h))
        changed += 1
    mp = K / "map" / "entities.json"
    rh = hashlib.sha1(mp.read_bytes()).hexdigest()[:16] if mp.exists() else ""
    if known.get("map/entities.json", "") != rh:
        con.execute("DELETE FROM chunks WHERE path = 'map/entities.json'")
        con.executemany("INSERT INTO chunks (text, title, kind, ref, doc, path) VALUES (?, '', 'relation', '', ?, 'map/entities.json')", relation_rows())
        con.execute("INSERT OR REPLACE INTO files VALUES ('map/entities.json', ?)", (rh,))
        changed += 1
    seen.add("map/entities.json")
    if con.execute("SELECT count(*) FROM docdates").fetchone()[0] == 0:   # an index made before the dates existed: fill them once, text untouched
        con.executemany("INSERT OR REPLACE INTO docdates VALUES (?, ?, ?)", [(p.stem, *doc_dates_of(p)) for p, kind in files() if kind == "source"])
    gone = [k for k in known if k not in seen]
    for k in gone:
        con.execute("DELETE FROM docscope WHERE doc = ?", (Path(k).stem,))
        con.execute("DELETE FROM docdates WHERE doc = ?", (Path(k).stem,))
        con.execute("DELETE FROM owner WHERE path = ?", (k,))
        con.execute("DELETE FROM chunks WHERE path = ?", (k,)); con.execute("DELETE FROM files WHERE path = ?", (k,))
    con.commit()
    if not quiet:
        print(f"Search index: {changed} file(s) re-indexed, {len(gone)} removed.")
    return changed, len(gone)


def entities_in(question):
    """People, systems and features the question names (by name or alias), skipping ones on most documents."""
    mp = K / "map" / "entities.json"
    if not mp.exists():
        return []
    ents = json.loads(mp.read_text(encoding="utf-8")).get("entities", [])
    n_docs = len(list((M / "02_digests").glob("MANTIS-DOC-*.md"))) or 1
    q = " " + re.sub(r"[^a-z0-9 ]", " ", question.lower()) + " "
    found = []
    for e in ents:
        names = [e["name"]] + e.get("aliases", [])
        if any(len(n) >= 3 and f" {re.sub(r'[^a-z0-9 ]', ' ', n.lower()).strip()} " in q for n in names) and len(e.get("docs", [])) <= n_docs * 0.25:
            found.append(e)
    return found


def card_docs(slug):
    """The documents linked to a card (map/features.json and topics.json)."""
    for f in ("features.json", "topics.json"):
        mp = K / "map" / f
        for c in (json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else []):
            if c["slug"] == slug:
                return set(c.get("docs", []))
    return set()


def fts_query(words):
    """An FTS5 OR query from plain words: each one quoted, so punctuation and keywords cannot break it."""
    terms = [w.replace('"', "") for w in dict.fromkeys(words) if len(w) > 1]
    return " OR ".join(f'"{t}"' for t in terms) or '""'


_PARTNERS = {}


def conflict_partners(folder=None):
    """{document: {other document it is in conflict with: the topics of those conflicts}}, from the conflict register
    ("Digests affected" and "Topic"). Cached until a file changes."""
    folder = Path(folder) if folder else K / "registers" / "conflicts"
    files = sorted(folder.glob("MANTIS-CFL-*.md")) if folder.is_dir() else []
    stamp = (str(folder), len(files), max((f.stat().st_mtime_ns for f in files), default=0))
    if _PARTNERS.get("stamp") == stamp:
        return _PARTNERS["map"]
    out = {}
    for f in files:
        text = f.read_text(encoding="utf-8")
        m = re.search(r"\*\*Digests affected:\*\*\s*(.*)", text)
        t = re.search(r"\*\*Topic:\*\*\s*(.*)", text)
        docs = list(dict.fromkeys(re.findall(r"MANTIS-DOC-\d{4}", m.group(1)))) if m else []
        for d in docs:
            for x in docs:
                if x != d:
                    out.setdefault(d, {})[x] = (out.get(d, {}).get(x, "") + " " + (t.group(1) if t else "")).strip()
    _PARTNERS.update(stamp=stamp, map=out)
    return out


def partner_passages(con, picked, query, words=(), partners=None, cap=2):
    """The best passage, for this question, of a source in conflict with one already picked and not itself picked; the best `cap`.
    A counterpart ranks first when the conflict's own topic shares words with the question (a source in many conflicts brings
    the one the question is about), then by how well its passage matches. A one-sided pack could not show a conflict at all
    (evaluation group "conflict", 2026-11-20)."""
    partners = conflict_partners() if partners is None else partners
    keys = {w[:5] for w in words if len(w) >= 4}
    have = {d for d, _, _ in picked}
    found = {}
    for doc in sorted(have):
        for other, topic in sorted(partners.get(doc, {}).items()):
            if other in have:
                continue
            r = con.execute("SELECT text, title, bm25(chunks, 1.0, 0.4) AS s FROM chunks WHERE chunks MATCH ? AND doc = ? AND kind = 'source' "
                            "ORDER BY s LIMIT 1", (query, other)).fetchone()
            if r:
                overlap = len(keys & {t[:5] for t in re.findall(r"[a-z0-9]+", topic.lower()) if len(t) >= 4})
                if other not in found or overlap > found[other][0]:
                    found[other] = (overlap, r[2], r[1], r[0])
    best = sorted(found.items(), key=lambda kv: (-kv[1][0], kv[1][1]))[:cap]
    return [(doc, title, text) for doc, (overlap, score, title, text) in best]


def topic_conflict_passages(con, picked, query, words=(), folder=None, cap=3):
    """The sources of the one recorded conflict whose Topic the question is about, each with its best passage for this question,
    for those not already picked. Newer same-topic digests can fill every slot and crowd out a conflict's own sources even though
    neither side is picked, so partner_passages (which needs one side picked) never fires (evaluation case K10, 2026-11-30).
    Only a conflict that shares at least 3 distinct question words (or all of them, for a short question) and at least 60% of them counts."""
    keys = list(dict.fromkeys(w[:5] for w in words if len(w) >= 4))
    folder = Path(folder) if folder else K / "registers" / "conflicts"
    if len(keys) < 2 or not folder.is_dir():
        return []
    need = max(min(3, len(keys)), -(-len(keys) * 3 // 5))
    best = None
    for f in sorted(folder.glob("MANTIS-CFL-*.md")):
        text = f.read_text(encoding="utf-8")
        m, t = re.search(r"\*\*Digests affected:\*\*\s*(.*)", text), re.search(r"\*\*Topic:\*\*\s*(.*)", text)
        if not (m and t):
            continue
        overlap = len(set(keys) & {x[:5] for x in re.findall(r"[a-z0-9]+", t.group(1).lower()) if len(x) >= 4})
        if overlap >= need and (best is None or overlap > best[0]):
            best = (overlap, list(dict.fromkeys(re.findall(r"MANTIS-DOC-\d{4}", m.group(1)))))
    have = {d for d, _, _ in picked}
    out = []
    for doc in (best[1] if best else []):
        if doc in have or len(out) >= cap:
            continue
        r = con.execute("SELECT text, title FROM chunks WHERE chunks MATCH ? AND doc = ? AND kind = 'source' "
                        "ORDER BY bm25(chunks, 1.0, 0.4) LIMIT 1", (query, doc)).fetchone()
        if r:
            out.append((doc, r[1], r[0]))
    return out


def search(question, words, n_passages=8, per_doc=3, n_card=4, n_rel=4, con=None):
    """Ranked evidence for a question: (passages, card lines, relations). words: the expanded question words."""
    con = con or connect()
    ents = entities_in(question)
    boost = {d for e in ents for d in e.get("docs", [])}
    q = fts_query(words + [w for e in ents for w in re.findall(r"[a-z0-9]+", e["name"].lower())])
    rows = con.execute("SELECT text, title, kind, ref, doc, bm25(chunks, 1.0, 0.4) AS s FROM chunks WHERE chunks MATCH ? ORDER BY s LIMIT 400",
                       (q,)).fetchall()
    cards = [r for r in rows if r[2] == "card"][:n_card]
    cited = set(re.findall(r"MANTIS-DOC-\d{4}", " ".join(c[0] for c in cards)))
    subject = card_docs(cards[0][3]) if cards else set()   # the sources of the card the question is most about
    keys = [w[:5] for w in dict.fromkeys(words) if len(w) >= 4]   # distinct content words, by stem-ish prefix
    import scope
    cfg = scope.load()
    named = scope.question_markets(question, cfg) if cfg else []
    cls = {}
    if named and not scope.is_cross(question, named):   # one market named: sources recorded only for other markets rank lower (never dropped)
        cls = {d: scope.classify(named, sc) for d, sc in doc_scopes(con, {r[4] for r in rows if r[2] == "source"}, cfg).items()}
    scored = []
    for text, title, kind, ref, doc, s in rows:
        if kind != "source":
            continue
        low = text.lower()
        coverage = sum(1 for k in keys if k in low) / len(keys) if keys else 1.0   # more of the question's words beats one word many times
        score = (-s * (1.3 if doc in boost else 1.0) * (1.2 if doc in cited else 1.0)   # bm25() is lower-is-better
                 * (1.6 if doc in subject else 1.0) * (0.5 + coverage) * scope.weight(cls.get(doc)))
        scored.append((score, text, title, doc))
    scored.sort(key=lambda x: -x[0])
    picked, per = [], {}
    for score, text, title, doc in scored:
        if per.get(doc, 0) < per_doc:
            picked.append((doc, title, text))
            per[doc] = per.get(doc, 0) + 1
        if len(picked) == n_passages:
            break
    picked += topic_conflict_passages(con, picked, q, words)   # the sources of the conflict the question is about, if crowded out
    picked += partner_passages(con, picked, q, words)   # a source in a known conflict brings its counterpart
    qset = set(words)
    rels = []
    for e in ents:   # relations of the named entities, those sharing most words with the question first
        for line, src in relation_rows():
            if line.lower().startswith(e["name"].lower() + " ") or f" {e['name'].lower()}" in line.lower():
                overlap = len(qset & set(re.findall(r"[a-z0-9]+", line.lower())))
                rels.append((overlap, line, src))
    rels = [(l, s) for o, l, s in sorted(set(rels), key=lambda x: -x[0])][:n_rel]
    return picked, [(r[3], r[0]) for r in cards], rels, [e["name"] for e in ents]


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if argv[:1] in (["update"], ["rebuild"]):
        update(quiet=False, full=argv[0] == "rebuild")
    elif argv[:1] == ["status"]:
        con = connect()
        n = dict(con.execute("SELECT kind, count(*) FROM chunks GROUP BY kind").fetchall())
        print(f"{DB}: {n.get('source', 0)} source passages, {n.get('card', 0)} card lines, {n.get('relation', 0)} relations, "
              f"{con.execute('SELECT count(*) FROM owner').fetchone()[0]} owner-stated facts, "
              f"{con.execute('SELECT count(*) FROM files').fetchone()[0]} files; {DB.stat().st_size // 1024} KB")
    elif argv:
        from knowledge import queryterms
        con = connect()
        update(con)
        q = " ".join(argv)
        picked, cards, rels, ents = search(q, queryterms.expand(q), con=con)
        print(f"Entities named: {', '.join(ents) or 'none'}")
        for slug, line in cards:
            print(f"[card {slug}] {line[:200]}")
        for line, src in rels:
            print(f"[relation, {src}] {line}")
        for doc, title, text in picked:
            print(f"[{doc} {title[:50]}] {text[:200]}")
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
