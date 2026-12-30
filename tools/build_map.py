"""Build Mantis's navigation map and reference graph (stdlib only, deterministic).

Reads digest front matter, feature cards, outputs and the gap/assumption/conflict
registers, then writes compact lookup files to mantis/knowledge/map/, lints the
registers, and rebuilds the browser site (tools/build_site.py). Run from anywhere:
    python tools/build_map.py
Outputs are derived data. Never edit them by hand; rerun after any ingest or edit.

Importing this module runs nothing. main() runs the stages in one fixed order; each stage is a
function that takes what it reads as arguments and returns what it computes (MANTIS-IMP-111).
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import noconsole; noconsole.install()   # no console windows from background work (tools/noconsole.py)
import json, re, sys
from collections import defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

import os, sys as _sys
_sys.path.insert(0, str(Path(__file__).resolve().parent))
import buildlock   # one build at a time (tools/buildlock.py): the site server, a background job and a chat session can all start one
M = ROOT / "mantis"
OUT = M / "knowledge" / "map"
OUTP = M / "outputs"
ID_RE = re.compile(r"MANTIS-(?:DOC|GAP|ASM|CFL|DEC)-\d+")
sys.path.insert(0, str(Path(__file__).resolve().parent))
import textcache   # unchanged files are not reopened (MANTIS-IMP-016)
import time
_LAP0 = _LAP = time.perf_counter()
LAPS = {}   # stage -> seconds; printed at the end and saved as map/timings.json (MANTIS-IMP-106)
CONF = {"Very High": "VH", "High": "H", "Medium": "M", "Low": "L", "Very Low": "VL"}


def lap(stage):
    global _LAP
    now = time.perf_counter()
    LAPS[stage] = round(now - _LAP, 2)
    _LAP = now



def front_matter(text):
    from knowledge import frontmatter   # the one shared reader (MANTIS-IMP-063)
    return frontmatter.parse(text)


def registers(folder, prefix):
    """Read registers/<folder>/<ID>.md (one entry per file) into {id: {topic, status, docs}}."""
    out = {}
    for p in sorted((M / "knowledge" / "registers" / folder).glob(prefix + "*.md")):
        for blk in re.split(r"(?m)^### ", textcache.read(p))[1:]:
            rid = blk.split("\n", 1)[0].strip().split()[0]
            if not rid.startswith(prefix):
                continue
            def field(label):
                f = re.search(r"\*\*%s:\*\*\s*(.+?)(?=\n- \*\*|\n\n|\Z)" % label, blk, re.S)
                return " ".join(f.group(1).split()) if f else ""
            out[rid] = {
                "topic": field("Topic") or field("Claim") or field("Title"),
                "status": field("Status").split("(")[0].strip(),
                "status_raw": field("Status"),
                "raised": (field("Date raised") or field("Date") or "")[:10],
                "priority": next((p for p in PRIORITIES if field("Priority").lower().startswith(p.lower())), ""),
                "detail": [[k.strip(), " ".join(v.split())[:1500]] for k, v in re.findall(r"(?ms)^- \*\*(.+?):\*\*\s*(.*?)(?=^- \*\*|\Z)", blk)
                           if k.split(" (")[0].strip() not in ("Topic", "Status", "Priority", "Date raised", "Digests affected", "Digests referencing it", "Promoted to") and v.strip()],
                "docs": sorted(set(ID_RE.findall(field("Digests affected") or field("Documents") or blk)) - {rid}),
            }
    return dict(sorted(out.items()))


PRIORITIES = ("Critical", "High", "Medium", "Low")   # MANTIS-IMP-001; blank = not triaged yet
PRIO_RANK = {"Critical": 0, "High": 1, "": 2, "Medium": 3, "Low": 4}   # untriaged sits above Medium and Low


def short(i):
    return i.replace("MANTIS-DOC-", "D")


def is_open(status):
    # "Deferred": the owner said it is not decided yet (MANTIS-IMP-049); it leaves the queue and shows on its card
    return not status.lower().startswith(("closed", "promoted", "confirmed", "corrected", "resolved", "deferred"))


def invert(d, title):
    rows = [f"# {title}", "", "Generated. Format: name: documents (D0001 = MANTIS-DOC-0001).", ""]
    for k in sorted(d, key=lambda x: (-len(d[x]), x.lower())):
        rows.append(f"{k}: " + " ".join(short(i) for i in d[k]))
    return "\n".join(rows) + "\n"


def item(path, kind, cards, folder=None):
    fm = front_matter(path.read_text(encoding="utf-8"))
    feat = fm.get("feature", "").strip() or (folder if folder in cards else "none")
    if feat not in cards:
        feat = "none"
    epic = fm.get("epic", "").strip()
    return {"kind": kind, "id": path.stem if kind == "epic" else f"{path.parent.name}--{path.stem}", "anchor": path.stem,
            "file": path.relative_to(M).as_posix(), "feature": feat, "epic": "" if epic in ("", "none") else epic,
            "title": fm.get("title", "") or path.stem.replace("-", " ").capitalize(),
            "status": fm.get("status", "draft"), "jira": fm.get("jira", "none"), "updated": fm.get("updated", "")}


# ---- read ----

def read_digests():
    """Every digest's front matter and its Summary section: ({id: front matter}, {id: summary})."""
    docs, summaries = {}, {}
    for p in sorted((M / "02_digests").glob("MANTIS-DOC-*.md")):
        _text = textcache.read(p)
        docs[p.stem] = front_matter(_text)
        _m = re.search(r"(?ms)^## Summary\s*\n(.*?)(?=^## |\Z)", _text)
        summaries[p.stem] = _m.group(1).strip() if _m else ""
    return docs, summaries


def read_registers():
    """The gap, assumption and conflict registers: (gaps, asms, cfls)."""
    return registers("gaps", "MANTIS-GAP-"), registers("assumptions", "MANTIS-ASM-"), registers("conflicts", "MANTIS-CFL-")


def read_work_items(cards):
    """Epics and stories from outputs/ (warns about a story whose epic has no file): (epics, stories)."""
    epics = [item(p, "epic", cards) for p in sorted((OUTP / "epics").glob("*.md"))]
    stories = [item(p, "story", cards, p.parent.name) for p in sorted((OUTP / "user-stories").rglob("*.md"))]
    epic_ids = {e["id"] for e in epics}
    for s in stories:
        if s["epic"] and s["epic"] not in epic_ids:
            print(f"Warning: {s['file']} names epic '{s['epic']}', which has no file in outputs/epics/")
    return epics, stories


# ---- compute ----

def collect_edges(docs):
    """Topic and entity indexes and the document-to-document and document-to-register edges: (edges, by_topic, by_entity)."""
    edges = []  # (from, to, kind)
    by_topic, by_entity = defaultdict(list), defaultdict(list)
    for did, fm in docs.items():
        for t in fm.get("topics", []): by_topic[t].append(did)
        for e in fm.get("key_entities", []): by_entity[e].append(did)
        for r in fm.get("related_documents", []):
            for x in ID_RE.findall(r): edges.append((did, x, "related"))
        for key, kind in (("gaps_referenced", "gap"), ("assumptions_referenced", "assumption"), ("conflicts_referenced", "conflict")):
            for r in fm.get(key, []):
                for x in ID_RE.findall(r): edges.append((did, x, kind))
    return edges, by_topic, by_entity


def build_features(cards, card_of, epics, stories, gaps):
    """One record per roadmap feature (front matter "work": business, technical or both; features default to business)."""
    from knowledge import cards as cards_mod
    features = []
    for slug, (p, fm) in cards.items():
        page = OUTP / "confluence" / f"{slug}.md"
        fdocs = card_of[slug]["linked"]
        fgaps = [g for g in fm.get("gaps", []) if g in gaps and is_open(gaps[g]["status"])]
        prio = fm.get("priority", "")
        features.append({
            "slug": slug, "title": fm.get("title", slug), "type": fm.get("type", "feature"), "status": fm.get("status", "discovery"),
            "status_note": fm.get("status_note", ""), "priority": prio if prio in ("P1", "P2", "P3") else "",
            "jira": fm.get("jira", "none"), "estimate": fm.get("estimate_2027", ""), "updated": fm.get("updated", ""),
            "card": p.relative_to(M).as_posix(), "docs": fdocs, "open_gaps": fgaps, "kind": "feature",
            "work": cards_mod.work_of(fm.get("work"), "business"),
            "new_docs": card_of[slug]["new"], "covered": card_of[slug]["covered"],
            "page": page.relative_to(M).as_posix() if page.exists() else None,
            "epics": [e for e in epics if e["feature"] == slug],
            "stories": [s for s in stories if s["feature"] == slug],
        })
    features.sort(key=lambda f: (f["priority"] or "P9", f["title"]))
    return features


def build_topics(all_cards):
    """One record per topic card."""
    from knowledge import cards as cards_mod
    topics = [{"slug": c["slug"], "title": c["title"], "type": "topic", "kind": "topic", "card": c["path"].relative_to(M).as_posix(),
               "docs": c["linked"], "new_docs": c["new"], "covered": c["covered"], "updated": c["fm"].get("updated", ""),
               "match": c["fm"].get("match_topics", []), "work": cards_mod.card_work(c)}
              for c in all_cards if c["folder"] == "topics"]
    topics.sort(key=lambda x: x["title"].lower())
    return topics


def compute_open_items(docs, gaps, asms, cfls, features, kg):
    """Every open or potentially resolved entry plus the name and term questions: (open_items, unapplied answer IDs).

    Who can answer (MANTIS-IMP-046): named in an "Ask" note (fact), else named in the question, else the person
    from people.md named in most of its sources (both shown as suggestions, never as fact)."""
    doc_feats = defaultdict(set)
    for f in features:
        for d in f["docs"]:
            doc_feats[d].add(f["slug"])
    card_gaps = {g: f["slug"] for f in features for g in f["open_gaps"]}
    open_items = []
    for kind, reg in (("gap", gaps), ("assumption", asms), ("conflict", cfls)):
        for rid, r in reg.items():
            if is_open(r["status"]):
                fs = sorted({card_gaps[rid]} if rid in card_gaps else set().union(*[doc_feats[d] for d in r["docs"]]) if r["docs"] else set())
                st = r.get("status_raw") or r["status"] or "Open"
                open_items.append({"id": rid, "kind": kind, "status": "Potential resolution" if st.lower().startswith("potential") else st.split()[0],
                                   "status_full": st, "topic": r["topic"], "raised": r["raised"], "detail": r.get("detail", []), "priority": r["priority"],
                                   "features": fs, "docs": [{"id": d, "title": docs.get(d, {}).get("original_title", "")} for d in r["docs"]]})
    import people as people_mod
    _people = people_mod.load()
    _pdocs = {e["name"].lower(): set(e["docs"]) for e in kg["entities"] if e["type"] == "person"}
    for o in open_items:
        _folder = {"gap": "gaps", "assumption": "assumptions", "conflict": "conflicts"}[o["kind"]]
        _p = M / "knowledge" / "registers" / _folder / f"{o['id']}.md"
        _asks = re.findall(r"(?m)^- \*\*Ask(?: \([\d-]+\))?:\*\*\s*(.+)", textcache.read(_p)) if _p.exists() else []
        ask = None
        if _asks:
            _hit = people_mod.mentioned(_asks[-1], _people)
            ask = {"name": _hit[0]["name"] if _hit else ID_RE.sub("", _asks[-1]).strip(" .")[:60], "how": "named", "why": "Named in a note on this question"}
        else:
            _hit = [p for p in people_mod.mentioned(o["topic"] + " " + " ".join(v for _, v in o["detail"]), _people) if not people_mod.is_owner(p["name"])]
            if _hit:
                ask = {"name": _hit[0]["name"], "how": "mentioned", "why": "Named in the question"}
            else:
                _ds = {d["id"] for d in o["docs"]}
                _best = max(((len(_pdocs.get(p["name"].lower(), set()) & _ds), p["name"]) for p in _people if not people_mod.is_owner(p["name"])), default=(0, ""))
                if _best[0]:
                    ask = {"name": _best[1], "how": "suggested", "why": f"Named in {_best[0]} of its {len(_ds)} source{'s' if len(_ds) != 1 else ''}"}
        o["ask"] = ask
    open_items.sort(key=lambda x: (x["raised"], x["id"]), reverse=True)
    open_items.sort(key=lambda x: PRIO_RANK[x.get("priority", "")])   # stable: newest first within each priority
    # Name questions for the owner (answered on the Open items page): possible duplicate names, and
    # frequently named things the sources never explain. IDs are stable hashes of the names.
    import hashlib
    _h = lambda s: hashlib.sha1(s.encode("utf-8")).hexdigest()[:8]
    _by = {e["name"]: e for e in kg["entities"]}
    _dt = lambda e: [{"id": d, "title": docs.get(d, {}).get("original_title", "")} for d in e["docs"][:3]]
    # A question the owner already answered is never asked again (MANTIS-IMP-088). If it comes back, the
    # answer was not applied to the register: say so on the health report instead of asking twice.
    import answered as _answered
    _done = _answered.answered_ids()
    _unapplied = []
    for c in kg["candidates"]:
        a, b = _by.get(c["a"]), _by.get(c["b"])
        if a and b and "NAME-" + _h(c["a"] + "|" + c["b"]) in _done:
            _unapplied.append("NAME-" + _h(c["a"] + "|" + c["b"]))
            continue
        if a and b:
            open_items.append({"id": "NAME-" + _h(c["a"] + "|" + c["b"]), "kind": "name", "status": "Open", "status_full": "Open",
                               "topic": f'Are "{c["a"]}" and "{c["b"]}" the same thing?', "raised": "", "features": [],
                               "docs": _dt(a) + _dt(b), "names": [c["a"], c["b"]]})
    for e in kg["entities"]:
        if e["type"] == "unknown" and len(e["docs"]) >= 5 and "TERM-" + _h(e["name"]) in _done:
            _unapplied.append("TERM-" + _h(e["name"]))
        elif e["type"] == "unknown" and len(e["docs"]) >= 5:
            open_items.append({"id": "TERM-" + _h(e["name"]), "kind": "term", "status": "Open", "status_full": "Open",
                               "topic": f'What is "{e["name"]}"? Named in {len(e["docs"])} documents; Mantis has no confirmed meaning or type for it yet.', "raised": "",
                               "features": [], "docs": _dt(e), "names": [e["name"]]})
    return open_items, _unapplied


# ---- write ----

def write_map_md(docs, gaps, asms, cfls):
    """MAP.md: one short line per document, newest first."""
    lines = ["# Mantis Map", "",
             "Generated by `tools/build_map.py`. For a subject, read its card first (`cards.md` lists them). Otherwise find",
             "the document here, then read its summary with `python tools/peek.py <id>`.",
             f"{len(docs)} documents, {len(gaps)} gaps, {len(asms)} assumptions, {len(cfls)} conflicts.", "",
             "id | title | conf | topics | open gaps", "---|---|---|---|---"]
    for did, fm in reversed(list(docs.items())):
        open_gaps = [x for r in fm.get("gaps_referenced", []) for x in ID_RE.findall(r) if is_open(gaps.get(x, {}).get("status", "Open"))]
        title = fm.get("original_title", "?")
        lines.append(" | ".join([short(did), title if len(title) <= 70 else title[:68] + "…",
                                CONF.get(fm.get("document_confidence", ""), "?"),
                                ",".join(fm.get("topics", [])[:3]), str(len(open_gaps))]))
    lines += ["", "D0001 means MANTIS-DOC-0001. conf: H high, M medium, L low."]
    textcache.write((OUT / "MAP.md"), "\n".join(lines) + "\n")


def write_topics_md(by_topic):
    """topics.md."""
    textcache.write((OUT / "topics.md"), invert(by_topic, "Topics"))


def write_features_and_topics(features, epics, stories, topics):
    """features.json, work.json and topics.json. (map/features.md was dropped on 2026-10-10, MANTIS-IMP-065: cards.md and features.json carry it, and nothing read it.)"""
    textcache.write((OUT / "features.json"), json.dumps(features, indent=1))
    textcache.write((OUT / "work.json"), json.dumps({"epics": epics, "stories": stories}, indent=1))
    textcache.write((OUT / "topics.json"), json.dumps(topics, indent=1))


def stage_assets(docs):
    """Knowledge assets (tools/assets.py, MANTIS-IMP-008): pull images out of new sources, read the
    asset register, note which digests and pages use each asset, write assets.md and assets.json. Returns asset_list."""
    import assets as assets_mod
    try:
        _n = assets_mod.scan(quiet=True)
        if _n:
            print(f"Assets: {_n} source file(s) scanned for images")
        _h = assets_mod.heal_registered()   # a registered diagram's file is restored from its source if missing
        if _h:
            print(f"Assets: {_h} registered image(s) restored from their sources")
        _tiers = defaultdict(int)
        for _g in assets_mod.groups():
            _tiers[_g["tier"]] += 1
    except Exception as e:   # pypdf or Pillow missing: the register still works
        print(f"Assets: scan skipped ({e})")
        _tiers = {}
    _texts = {f"02_digests/{p.stem}.md": textcache.read(p) for p in (M / "02_digests").glob("MANTIS-DOC-*.md")}
    _texts.update({p.relative_to(M).as_posix(): p.read_text(encoding="utf-8") for p in OUTP.rglob("*.md")})
    asset_list = assets_mod.referenced_by(assets_mod.registry(), _texts)
    rows = ["# Knowledge assets", "", "Generated from `registers/assets/`. Reuse one before drawing a new diagram",
            "(docs/rules/OUTPUTS_GUIDE.md). Full entry: `python tools/entry.py show <ID>`; candidates: `python tools/assets.py review`.",
            f"{len(asset_list)} registered; {_tiers.get('candidate', 0)} candidate(s) waiting; {_tiers.get('decorative', 0)} decorative and {_tiers.get('ignored', 0)} ignored image(s) left out.", "",
            "id | type | title | sources | used by", "---|---|---|---|---"]
    rows += [" | ".join([a["id"], a["type"] or "-", a["title"][:90], ",".join(short(d) for d in a["docs"]), str(len(a["referenced_by"]))]) for a in asset_list]
    textcache.write((OUT / "assets.md"), "\n".join(rows) + "\n")
    textcache.write((OUT / "assets.json"), json.dumps({"assets": asset_list, "tiers": dict(_tiers)}, indent=1, ensure_ascii=False))
    return asset_list


def stage_cards_and_changes(docs, summaries, gaps, asms, cfls, all_cards, cards, epics, stories, features, kg, asset_list):
    """Regenerate the cards, the card-citation record, the topic and digest-health files and changes.json."""
    from knowledge import cards as cards_mod
    _deferred = {rid: r for reg in (gaps, asms, cfls) for rid, r in reg.items() if r["status"].lower().startswith("deferred")}
    _c = cards_mod.write(all_cards, docs, summaries, gaps, kg["entities"], is_open, asset_list, _deferred)
    # A citation a card had last build and no longer has (a lost edit), or a source listed but never cited, is recorded for the Health page (IMP-093)
    _cc = OUT / "cards-cited.json"
    import topicmap   # the file-to-topic map (IMP-109)
    topicmap.write(OUT, M)
    import cardkeys   # the Jira keys and page IDs each card stands on (IMP-113)
    cardkeys.write(OUT, M)
    import digesthealth   # size budgets, roll-up and archive candidates (IMP-109)
    digesthealth.write(OUT / "digest-health.json", M)
    _alerts, _cstate = cards_mod.citation_changes(all_cards, json.loads(textcache.read(_cc)) if _cc.exists() else {}, time.strftime("%Y-%m-%d"))
    textcache.write(_cc, json.dumps(_cstate, indent=1, ensure_ascii=False))
    for _a in _alerts:
        print(f"Card {_a['slug']}: {_a['what']}")

    # What's new and cards to refresh (tools/changes.py, MANTIS-IMP-043 and 044)
    import changes as changes_mod
    _work = [dict(x, href=(f"features/{x['feature']}.html#{x['kind']}-{x['anchor']}" if x["feature"] != "none" else f"pages/work-{x['id']}.html"))
             for x in epics + stories]
    for _p in sorted((OUTP / "confluence").glob("*.md")):
        _fm = front_matter(_p.read_text(encoding="utf-8"))
        _work.append({"kind": "page", "file": _p.relative_to(M).as_posix(), "feature": _p.stem if _p.stem in cards else "none",
                      "title": _fm.get("title", _p.stem.replace("-", " ").capitalize()), "status": _fm.get("status", "draft"),
                      "updated": _fm.get("updated", ""), "href": f"features/{_p.stem}.html#page" if _p.stem in cards else f"pages/{_p.stem}.html"})
    _focus = json.loads((M / "knowledge" / "focus.json").read_text(encoding="utf-8")) if (M / "knowledge" / "focus.json").exists() else {}
    _changes = changes_mod.build(docs, all_cards, features, {"gap": gaps, "assumption": asms, "conflict": cfls}, _work, asset_list, _focus)
    textcache.write((OUT / "changes.json"), json.dumps(_changes, indent=1, ensure_ascii=False))
    if _c:
        print(f"Cards: {_c} regenerated")


def write_cards_md(docs, all_cards):
    """cards.md: one line per card, suggested new cards and cards to split."""
    from knowledge import cards as cards_mod
    suggest = cards_mod.uncovered_tags(all_cards, docs)
    rows = ["# Cards", "", "Generated. Read a subject's card before any digest: `mantis/knowledge/features/<slug>.md` or",
            "`mantis/knowledge/topics/<slug>.md`. new = linked sources the curated summary does not cover yet;",
            "sources = those listed on the card itself (a parent lists only what its narrower cards do not); KB = size of the generated part.", "",
            "card | kind | work | parent | sources | new | KB | match tags", "---|---|---|---|---|---|---|---"]
    for c in sorted(all_cards, key=lambda c: (c["folder"], c["slug"])):
        work = cards_mod.card_work(c) or "-"
        rows.append(f"{c['slug']} | {c['folder'][:-1]} | {work} | {c['fm'].get('parent', '') or '-'} | {len(c['shown'])} | {len(c['new'])} | "
                    f"{c.get('gen_size', 0) / 1024:.1f} | {', '.join(c['fm'].get('match_topics', []))}")
    linked_any = {d for c in all_cards for d in c["linked"]}
    rows += ["", f"{len(linked_any)} of {len(docs)} documents are linked to at least one card.",
             "", "## Suggested new cards (tags on 3+ documents that no card links)", ""]
    rows += [f"- {t}: {n} documents" for t, n in suggest[:20]] or ["None."]
    near = cards_mod.near_tags(all_cards, docs)   # a digest a card misses only because its tag differs slightly: listed, never linked automatically
    rows += ["", "## Near-miss tags (a source's tag is close to a card's match tag but not equal; add the tag or the document id if it belongs)", ""]
    rows += [f"- {x['slug']}: matches `{x['card_tag']}`, but {len(x['docs'])} document(s) carry `{x['doc_tag']}`: {', '.join(x['docs'][:6])}"
             + (" ..." if len(x["docs"]) > 6 else "") for x in near] or ["None."]
    # MANTIS-IMP-017: a card past 60 sources or 20 KB of generated text is split into narrower cards
    # (new cards with `parent: <slug>` and more specific match tags).
    rows += ["", f"## Cards to split (over {cards_mod.SPLIT_SOURCES} sources or {cards_mod.SPLIT_BYTES // 1000} KB)", ""]
    rows += [f"- {x['slug']}: {x['sources']} sources, {x['bytes'] / 1024:.0f} KB. Tags its sources share: "
             + (", ".join(f"{t} ({n})" for t, n in x["tags"]) or "none on 3+ sources") for x in cards_mod.too_large(all_cards, docs)] or ["None."]
    textcache.write((OUT / "cards.md"), "\n".join(rows) + "\n")


def write_open_items(open_items, unapplied):
    """open-items.json and answers-unapplied.json."""
    textcache.write((OUT / "open-items.json"), json.dumps(open_items, indent=1, ensure_ascii=False))
    textcache.write((OUT / "answers-unapplied.json"), json.dumps(sorted(unapplied)))


def write_registers_md(gaps, asms, cfls):
    """registers.md: one line per entry that is still open."""
    rows = ["# Registers (compact)", "",
            "Generated. One line per open or potentially resolved entry. Full text:",
            "`python tools/entry.py show <ID>`. One file per entry in `mantis/knowledge/registers/`.", "",
            "Sorted by priority (Critical, High, not set, Medium, Low), then ID.", "",
            "id | priority | status | topic | docs"]
    for reg in (gaps, asms, cfls):
        for rid, r in sorted(reg.items(), key=lambda kv: PRIO_RANK[kv[1]["priority"]]):
            if is_open(r["status"]):
                rows.append(" | ".join([rid, r["priority"] or "-", r["status"], r["topic"][:110], ",".join(short(x) for x in r["docs"])]))
    textcache.write((OUT / "registers.md"), "\n".join(rows) + "\n")


def write_titles(docs, gaps, asms, cfls, edges):
    """titles.json: document titles for the site (replaced the 274 KB graph.json, MANTIS-IMP-065; the entity graph is entities.json).
    Adds the register-to-document edges and returns the final sorted edge list."""
    for typ, reg in (("gap", gaps), ("assumption", asms), ("conflict", cfls)):
        for i, r in reg.items():
            for d in r["docs"]: edges.append((d, i, typ))
    edges = sorted(set(edges))
    textcache.write((OUT / "titles.json"), json.dumps({d: f.get("original_title", "") for d, f in docs.items()}, ensure_ascii=False, indent=0))
    return edges


def stage_search_index():
    """The search index for questions (MANTIS-IMP-086): only digests, cards and relations that changed are re-indexed; no AI."""
    try:
        import search
        search.update(quiet=False)
    except Exception as e:   # the index is a convenience: Ask still works by scanning if it cannot be written
        print(f"Search index skipped: {e}")


def stage_lint():
    """Print the summary line and file sizes, lint the registers, prune the text cache."""
    import entry
    problems = entry.check()
    textcache.prune()
    if problems:
        print(f"\nLint: {len(problems)} problem(s). Run `python tools/entry.py check` for the list.")


def stage_corefresh():
    """Flag core documents whose dependencies changed since they were last reviewed (IMP-121 step 5). Never blocks a build."""
    try:
        import corefresh
        s = corefresh.check()
        print(f"Core files: {len(s['reviewed'])} tracked, {len(s['open'])} need review.")
    except Exception as e:   # a check that cannot run is reported; the build goes on
        print(f"Core-file check skipped: {e}")


def stage_freshness():
    """Flag cards, drafts and backlog entries whose explicit dependencies changed since they were reviewed (tools/freshness.py).
    Deterministic, no model call; changes no knowledge. Never blocks a build."""
    try:
        import freshness
        s = freshness.check()
        print(f"Freshness: {s['checked']} item(s) checked, {len(s['findings'])} need review, {len(s['gaps'])} dependency gap(s).")
    except Exception as e:   # a check that cannot run is reported (Health shows it as unverified); the build goes on
        print(f"Freshness check skipped: {e}")


def stage_focus_shadow():
    """Refresh the focus-ranking shadow page (tools/focus_rank.py). Read-only on the owner's tasks; never blocks a build."""
    try:
        import focus_rank
        focus_rank.write_page()
    except Exception as e:   # the shadow trial is advice; the build goes on
        print(f"Focus shadow page skipped: {e}")


def stage_health_and_codemap():
    """Health report and code map, each skipped when nothing it reads changed (--full forces it)."""
    import sitecache
    _today = time.strftime("%Y-%m-%d")
    import backup, guard
    _sig = sitecache.stage_signature([ROOT / "mantis", ROOT / "docs", ROOT / "tools"], _today + "|" + repr(guard.problems()) + "|" + backup.problem())   # and the date, and the safety net's result
    if sitecache.stage_unchanged("health", _sig, OUT / "health.json"):
        print("Health report: nothing changed, kept.")
    else:
        try:
            import maintain  # health report only (no cleanup) so the site's Home and Health pages are current
            maintain.report()
            sitecache.stage_done("health", _sig)
        except Exception as e:
            print(f"Health report skipped: {e}")

    _sig = sitecache.stage_signature([ROOT / "tools"])
    if sitecache.stage_unchanged("codemap", _sig, ROOT / "docs" / "system" / "generated" / "CODEMAP.md"):
        print("Code map: nothing changed, kept.")
    else:
        try:
            import codemap   # docs/system/generated/CODEMAP.md: which file does what (MANTIS-IMP-106)
            codemap.main()
            import archgraph   # docs/system/generated/MODULE_GRAPH.md: the same imports, drawn by layer
            archgraph.main()
            sitecache.stage_done("codemap", _sig)
        except Exception as e:
            print(f"Code map skipped: {e}")


def stage_folder_guide():
    """The folder guide, the folder tree in README.md and the README web page, all from their one source each. Cheap: they write only what changed."""
    try:
        import folderguide, readme_html   # docs/system/generated/FOLDER_GUIDE.md and the tree come from docs/system/FOLDERS.json; docs/mantis-readme.html from README.md
        for p in folderguide.write():
            print(f"Folder guide: {p}")
        if readme_html.stale():
            readme_html.write()
            print("README page: rewritten from README.md")
    except Exception as e:
        print(f"Folder guide skipped: {e}")


def stage_site():
    try:
        import build_site
        build_site.build()
    except ImportError as e:
        print(f"\nSite not rebuilt: {e}")


# ---- orchestrate ----

def _utf8_output():
    """On a pipe or a file Python here writes cp1252, and one printed name outside it (an arrow in an epic name) crashed the whole
    build (H10, 2026-12-29). Write UTF-8, replacing anything unwritable, whoever runs the script."""
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError, OSError):   # not a text stream that can change (a test's capture): leave it
            pass


def main():
    """Run every stage in order; returns the names the index migration reads (docs, gaps, asms, cfls)."""
    buildlock.acquire()
    docs, summaries = read_digests()
    gaps, asms, cfls = read_registers()

    lap("read registers and digests")

    # Index entries (registers/documents/<ID>.md) are generated from the digests; only their Notes are hand-kept.
    import index_gen
    if __name__ != "index_migrate":
        _n = index_gen.build(docs, gaps, asms, cfls)
        if _n:
            print(f"Index: {_n} entries regenerated")

    lap("index entries")

    edges, by_topic, by_entity = collect_edges(docs)

    OUT.mkdir(parents=True, exist_ok=True)
    write_map_md(docs, gaps, asms, cfls)
    write_topics_md(by_topic)

    # Features and work items: card front matter + outputs (pages, epics, stories)
    # Cards (tools/knowledge/cards.py): roadmap features in knowledge/features/, other subjects in knowledge/topics/.
    from knowledge import cards as cards_mod
    all_cards = cards_mod.link(cards_mod.load(front_matter), docs, summaries)
    if cards_mod.UNREADABLE:   # left out of this build, never written over; `entry.py check` and Health name them too (S5)
        print(f"Cards: {len(cards_mod.UNREADABLE)} could not be read and were left out: "
              + "; ".join(f"{p.name} ({why})" for p, why in cards_mod.UNREADABLE[:5]))
    import steps as steps_mod   # "Next steps" tables on cards -> map/steps.json (MANTIS-IMP-023)
    steps_mod.build()
    import readiness   # problem, measurement and launch review per feature -> map/readiness.json (MANTIS-IMP-074 to 076)
    readiness.build()
    import decisions as decisions_mod   # decisions whose basis changed -> map/decision-watch.json (MANTIS-IMP-080)
    decisions_mod.build()
    cards = {c["slug"]: (c["path"], c["fm"]) for c in all_cards if c["folder"] == "features"}
    card_of = {c["slug"]: c for c in all_cards}

    epics, stories = read_work_items(cards)
    features = build_features(cards, card_of, epics, stories, gaps)
    topics = build_topics(all_cards)
    write_features_and_topics(features, epics, stories, topics)
    # Entity graph (tools/knowledge/kgraph.py): writes entities.json, entities.md, entity-graph.md, entity-candidates.md
    from knowledge import kgraph
    kg = kgraph.build(docs, features + topics)

    lap("graph and entities")
    asset_list = stage_assets(docs)

    lap("assets")
    stage_cards_and_changes(docs, summaries, gaps, asms, cfls, all_cards, cards, epics, stories, features, kg, asset_list)

    lap("cards and changes")
    write_cards_md(docs, all_cards)
    open_items, unapplied = compute_open_items(docs, gaps, asms, cfls, features, kg)
    write_open_items(open_items, unapplied)
    write_registers_md(gaps, asms, cfls)
    edges = write_titles(docs, gaps, asms, cfls, edges)

    lap("map files")
    stage_search_index()

    lap("search index")
    print(f"docs={len(docs)} gaps={len(gaps)} asm={len(asms)} cfl={len(cfls)} features={len(features)} entities={len(kg['entities'])} edges={len(edges)}")
    for msg in kg["problems"]: print("Graph:", msg)
    for f in sorted(OUT.iterdir()): print(f"{f.name}: {f.stat().st_size} bytes")

    stage_lint()

    lap("lint")
    stage_corefresh()
    stage_freshness()
    stage_focus_shadow()
    stage_health_and_codemap()
    stage_folder_guide()
    lap("health report and code map")
    stage_site()
    lap("site")
    LAPS["total"] = round(time.perf_counter() - _LAP0, 2)
    print("Timings (s): " + ", ".join(f"{k} {v}" for k, v in LAPS.items()))
    textcache.write(OUT / "timings.json", json.dumps(LAPS, indent=1))
    buildlock.mark_done()   # the server's watcher skips edits older than this, including this build's own writes
    return docs, gaps, asms, cfls


if __name__ in ("__main__", "index_migrate"):
    _utf8_output()
    try:
        docs, gaps, asms, cfls = main()
    except buildlock.LockTimeout as e:   # never build unlocked; the watcher and the job log show this, Health and the session start report it
        sys.exit(f"Build not started: {e}")
