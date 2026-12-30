"""Cross-card freshness: a change that matters to something else is shown, not found by accident. Stdlib only, deterministic.

    python tools/freshness.py check                       compare every explicit dependency with its reviewed state; flag what changed
    python tools/freshness.py status                      the open flags with what changed
    python tools/freshness.py review ITEM no_change|updated ["why"]   you looked at ITEM: its dependencies become the reviewed state
    python tools/freshness.py list                        every tracked item and what it depends on
    (add --root DIR to run against another folder, as the tests do)

It extends tools/corefresh.py and tools/cardreview.py and adds no second knowledge system. It records an edge only where an
explicit link already exists:
    source -> card      a digest id in the card's `source_documents`
    source -> output    a digest id in an output's `sources:` or `source_documents:` front matter
    card -> output      an output's `feature:` (or `topic:`) naming the card
    card -> card        `related_cards: [slug]` in a card's front matter, and `parent:` (the parent depends on the cards that
                        name it as parent). `related_cards` is a DECLARED dependency: list a card there only when this card's
                        statements rely on that card's content. A card on a similar topic is not a reason to list it. An unknown
                        slug is reported as a gap, never guessed.
    file -> backlog     a line `**Depends on:** file:PATH, files:GLOB` in a backlog entry (corefresh syntax)
    file -> core file   the dependencies already listed for corefresh
Nothing is inferred from topic similarity or file names. A flag means "look at this": it never says the item is wrong, and a
commit or file change is never taken as proof that anything is done, accepted or implemented. Nothing here edits a card, digest,
output, backlog entry or core file; the only file written is mantis/knowledge/map/freshness.json (git-ignored).

A fingerprint is of normalised content (whitespace and markdown marks collapsed; `updated:`, timestamps and the generated part
ignored), so a formatting-only edit does not flag. Only direct dependents of a changed item are flagged; a flagged item that
did not itself change flags nobody, so cycles and cascades cannot happen. The first time an item is seen, its present
dependencies are recorded as a BASELINE ("baseline recorded; freshness not assessed"): nothing is flagged, and nothing is claimed
to be current. Only `review` marks an item reviewed, and only `review` clears a flag; `check` never does.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
import os
import re
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from knowledge import cards
import corefresh
from knowledge import frontmatter

ROOT = Path(__file__).resolve().parent.parent
STATE = "mantis/knowledge/map/freshness.json"
BACKLOG = "docs/project/IMPROVEMENT_BACKLOG.md"
DOC_RE = re.compile(r"MANTIS-DOC-\d+")
DEPENDS_RE = re.compile(r"(?m)^\*\*Depends on:\*\*[ \t]*(.+)$")
VOLATILE_KEYS = ("updated", "generated", "last_", "reviewed_documents", "date_modified", "modified")
SHOWN = 3   # items named in a one-line summary


def _read(p):
    try:
        return Path(p).read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return None


def _norm(text, keep_front=False):
    """Content only: no front matter (or its stable lines), no comments or generated part, no markdown marks, one space."""
    text = text.lstrip(chr(0xFEFF)).replace("\r\n", "\n").replace("\r", "\n")
    m = frontmatter.FRONT.match(text)
    head = ""
    if m:
        if keep_front:
            head = "\n".join(l for l in m.group(1).splitlines() if not l.lower().startswith(VOLATILE_KEYS))
        text = text[m.end():]
    text = text.split(cards.MARK)[0]
    text = re.sub(r"(?s)<!--.*?-->", " ", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"(?m)^\s*(?:[-+*]|\d+[.)])\s+", " ", text)
    text = re.sub(r"(?<![\w-])[-:|]{3,}(?![\w-])", " ", text)
    text = re.sub(r"[*_`#>|~]+", " ", text)
    return re.sub(r"\s+", " ", (head + "\n" + text) if head else text).strip().lower()


def _fp(text, keep_front=False):
    return cards.fingerprint(_norm(text, keep_front))


# ---------- the dependency graph, from explicit links only ----------

def _collect(root):
    """({item: {kind, label, link, own, deps: {dep: {fp, items, label, link}}}}, [gap lines])."""
    root = Path(root)
    k = root / "mantis" / "knowledge"
    gaps, items, cache = [], {}, {}

    def doc(d):
        if d not in cache:
            t = _read(root / "mantis" / "02_digests" / f"{d}.md")
            fm = frontmatter.parse(t) if t is not None else {}
            cache[d] = {"fp": "missing" if t is None else _fp(t, keep_front=True), "items": None,
                        "label": f"{d} {fm.get('original_title') or fm.get('title', '')}".strip(), "link": ""}
        return cache[d]

    # cards
    card = {}
    for folder in ("features", "topics"):
        for p in sorted((k / folder).glob("*.md")):
            t = _read(p)
            if p.name == "README.md" or t is None:
                continue
            fm = frontmatter.parse(t)
            slug = fm.get("feature", fm.get("topic", p.stem))
            if slug in card:
                continue
            card[slug] = {"fm": fm, "folder": folder, "title": fm.get("title", p.stem), "own": _fp(t)}
    for slug, c in card.items():
        c["link"] = f"{c['folder']}/{slug}.html"

    def card_dep(slug):
        c = card[slug]
        return {"fp": c["own"], "items": None, "label": c["title"], "link": c["link"]}

    def listed(v):
        v = [x.strip() for x in v.strip("[]").split(",")] if isinstance(v, str) else (v or [])
        return [x for x in v if x]

    no_sources = []
    kids = {}
    for slug, c in card.items():
        if c["fm"].get("parent") in card:
            kids.setdefault(c["fm"]["parent"], []).append(slug)
    for slug, c in sorted(card.items()):
        fm, deps = c["fm"], {}
        docs = [d for d in listed(fm.get("source_documents")) if DOC_RE.fullmatch(d)]
        for d in docs:
            deps[f"source:{d}"] = doc(d)
        for r in listed(fm.get("related_cards")) + sorted(kids.get(slug, [])):
            if r in card and r != slug:
                deps[f"card:{r}"] = card_dep(r)
            elif r != slug:
                gaps.append(f"Card {slug} declares related card '{r}', which does not exist, so that dependency is not tracked.")
        if not docs:
            no_sources.append(slug)
        if deps:
            items[f"card:{slug}"] = {"kind": "card", "label": c["title"], "link": c["link"], "own": c["own"], "deps": deps}
    if no_sources:
        gaps.append(f"{len(no_sources)} cards list no source_documents, so no source change reaches them: "
                    + ", ".join(sorted(no_sources)[:SHOWN]) + (" and more" if len(no_sources) > SHOWN else "") + ".")
    if not any(c["fm"].get("related_cards") or c["fm"].get("parent") for c in card.values()):
        gaps.append("No card links to another card (no related_cards or parent), so a change on one card reaches no other card.")

    # outputs
    unlinked = []
    out_dir = k.parent / "outputs"
    for p in sorted(out_dir.rglob("*.md")) if out_dir.is_dir() else []:
        t = _read(p)
        if t is None or p.name == "README.md":
            continue
        fm = frontmatter.parse(t)
        rel = p.relative_to(out_dir).as_posix()
        deps = {}
        for slug in (fm.get("feature"), fm.get("topic")):
            if slug in card:
                deps[f"card:{slug}"] = card_dep(slug)
        for key in ("sources", "source_documents"):
            for d in DOC_RE.findall(" ".join(listed(fm.get(key)))):
                deps[f"source:{d}"] = doc(d)
        if deps:
            items[f"output:{rel}"] = {"kind": "output", "label": rel, "link": "", "own": _fp(t), "deps": deps}
        else:
            unlinked.append(rel)
    if unlinked:
        gaps.append(f"{len(unlinked)} output files name no card or source (feature:, sources:), so nothing flags them: "
                    + ", ".join(unlinked[:SHOWN]) + (" and more" if len(unlinked) > SHOWN else "") + ".")

    # backlog entries with an explicit Depends on line, and core files
    def file_deps(deps_list, label_of=lambda d: d):
        out = {}
        for d in deps_list:
            fp, its, _ = corefresh.measure(root, d)
            out[d] = {"fp": fp, "items": its, "label": label_of(d), "link": ""}
        return out

    t = _read(root / BACKLOG)
    for block in re.split(r"(?m)^(?=### )", t or ""):
        m = re.match(r"### (\S+)[ \t]*-?[ \t]*(.*)", block)
        d = DEPENDS_RE.search(block)
        if not m or not d:
            continue
        deps = [x.strip().strip("`") for x in d.group(1).split(",") if ":" in x]
        if deps:
            items[f"backlog:{m.group(1)}"] = {"kind": "backlog", "label": f"{m.group(1)} {m.group(2)}".strip(), "link": "",
                                              "own": _fp(block), "deps": file_deps(deps)}
    for f, deps in sorted(corefresh.core_files(root).items()):
        if (root / f).exists() and deps:
            raw = (root / f).read_bytes()
            items[f"core:{f}"] = {"kind": "core", "label": f, "link": "", "own": corefresh._sha(raw)[:12], "deps": file_deps(deps)}
    return items, gaps


# ---------- state ----------

def _load(root):
    try:
        s = json.loads((Path(root) / STATE).read_text(encoding="utf-8"))
        if isinstance(s, dict):
            s.setdefault("items", {})
            s.setdefault("open", {})
            return s
    except (OSError, ValueError):
        pass
    return {"items": {}, "open": {}}


def _save(state, root):
    p = Path(root) / STATE
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_name(p.name + ".part")
    tmp.write_text(json.dumps(state, indent=1, ensure_ascii=False, sort_keys=True) + "\n", encoding="utf-8")
    os.replace(tmp, p)


def _snap(deps):
    return {d: {"fp": v["fp"], "items": v["items"]} for d, v in deps.items()}


def _evidence(dep, old, new):
    if dep.startswith(("file:", "files:", "names:", "fact:")):
        return corefresh._evidence(dep, {"sha": old["fp"], "items": old.get("items")}, {"sha": new["fp"], "items": new.get("items")})
    if new["fp"] == "missing":
        return "the source is gone"
    if old["fp"] == "missing":
        return "the source now exists"
    return f"content changed (fingerprint {old['fp'][:8]} to {new['fp'][:8]})"


def _root(root):
    return Path(root or ROOT)


# ---------- interface ----------

def check(root=None, today=None):
    """Compare each item's dependencies with its reviewed baseline; record new baselines and open findings. Never clears a finding."""
    root, today = _root(root), today or time.strftime("%Y-%m-%d")
    items, gaps = _collect(root)
    state = _load(root)
    before = json.dumps(state, sort_keys=True)
    baselined = 0
    for iid, it in items.items():
        rec = state["items"].get(iid)
        if rec is None:
            state["items"][iid] = {"baseline": _snap(it["deps"]), "own": it["own"], "review": "baseline", "date": today}
            baselined += 1
            continue
        base = rec["baseline"]
        for d, v in it["deps"].items():
            if d not in base:   # a new link is not a change of what it points at
                base[d] = {"fp": v["fp"], "items": v["items"]}
        changed = {d: {"label": v["label"], "link": v["link"], "old": base[d]["fp"], "new": v["fp"],
                       "evidence": _evidence(d, base[d], v)}
                   for d, v in it["deps"].items() if base[d]["fp"] != v["fp"]}
        if changed:
            o = state["open"].setdefault(iid, {"since": today, "changed": {}})
            o.update(label=it["label"], kind=it["kind"], link=it["link"])
            o["changed"].update(changed)
    for iid in [i for i in state["open"] if i not in items]:
        state["open"][iid].setdefault("gone", today)   # renamed, unlinked or deleted: the flag stays until review (L8, 2026-12-29: only review clears a flag)
    for iid in [i for i in state["open"] if i in items and "gone" in state["open"][i]]:
        del state["open"][iid]["gone"]   # back again: an ordinary open flag
    if json.dumps(state, sort_keys=True) != before:
        _save(state, root)
    unassessed = sum(1 for i in items if state["items"].get(i, {}).get("review") == "baseline")
    return {"findings": _findings(state), "gaps": gaps, "baselined": baselined, "checked": len(items), "unassessed": unassessed}


def _findings(state):
    out = []
    for iid, o in sorted(state["open"].items()):
        ch = [{"dep": d, "label": v["label"], "evidence": v["evidence"], "link": v["link"]} for d, v in sorted(o["changed"].items())]
        names = ", ".join(c["label"] for c in ch[:SHOWN]) + (" and more" if len(ch) > SHOWN else "")
        gone = "gone" in o
        reason = f"{o['label']} depends on {names}, which changed since it was last reviewed." + (
            " The item was renamed or no longer linked since: review or dismiss it (python tools/freshness.py review)." if gone else "")
        out.append({"key": f"freshness:{iid}", "item": iid, "label": o["label"], "kind": o["kind"], "changed": ch,
                    "reason": reason, "link": o["link"], "gone": gone})
    return out


def _resolve(items, state, item):
    pool = sorted(set(items) | set(state["items"]) | set(state["open"]))
    if item in pool:
        return item
    hits = [i for i in pool if i.split(":", 1)[-1] == item]
    if len(hits) == 1:
        return hits[0]
    raise KeyError(f"{item} is not a tracked item" if not hits else f"{item} is ambiguous: " + ", ".join(hits))


def review(item, how, root=None, today=None):
    """You looked at the item: its present dependencies become the reviewed baseline and its flag clears until one changes again."""
    if os.environ.get("MANTIS_UNATTENDED"):
        raise PermissionError("Refused: an unattended job cannot review a freshness flag. Only the owner does. Nothing was written.")
    if how not in ("no_change", "updated"):
        raise ValueError("how must be no_change or updated")
    root, today = _root(root), today or time.strftime("%Y-%m-%d")
    items, _ = _collect(root)
    state = _load(root)
    iid = _resolve(items, state, item)
    if iid not in items:
        if iid not in state["open"]:
            raise KeyError(f"{iid} no longer has any explicit dependency")
        cleared = len(state["open"].pop(iid).get("changed", {}))   # a renamed or unlinked item's flag: reviewing it dismisses it (L8)
        state["items"].pop(iid, None)
        _save(state, root)
        return {"item": iid, "how": how, "date": today, "cleared": cleared}
    cleared = len(state["open"].pop(iid, {}).get("changed", {}))
    prev = state["items"].get(iid, {})
    state["items"][iid] = {"baseline": _snap(items[iid]["deps"]), "date": today,
                           "own": items[iid]["own"] if how == "updated" else prev.get("own", items[iid]["own"]),
                           "review": "updated" if how == "updated" else "reviewed_no_change"}
    _save(state, root)
    return {"item": iid, "how": how, "date": today, "cleared": cleared}


def problems(root=None):
    """[(level, text)] for session context; reads the state only."""
    f = _findings(_load(_root(root)))
    if not f:
        return []
    names = "; ".join(x["label"] for x in f[:SHOWN]) + (f" and {len(f) - SHOWN} more" if len(f) > SHOWN else "")
    return [("info", f"{len(f)} item{'s' if len(f) != 1 else ''} may be out of date after a change they depend on: {names}. "
                     "A flag means look at it, not that it is wrong: python tools/freshness.py status")]


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    root = None
    if "--root" in argv:
        i = argv.index("--root")
        root = argv[i + 1]
        argv = argv[:i] + argv[i + 2:]
    cmd = argv[:1]
    if cmd == ["check"] or cmd == ["status"]:
        r = check(root) if cmd == ["check"] else None
        f = r["findings"] if r else _findings(_load(_root(root)))
        if r:
            print(f"Freshness: {r['checked']} items checked, {r['baselined']} newly recorded as a baseline, {len(f)} to review. "
                  f"{r['unassessed']} item(s) are at baseline only: baseline recorded; freshness not assessed.")
        for x in f or []:
            print(f" - {x['item']}: {x['reason']}")
            for c in x["changed"]:
                print(f"     {c['label']}: {c['evidence']}")
        if r:
            for g in r["gaps"]:
                print(" - gap:", g)
        elif not f:
            print("Nothing to review.")
    elif cmd == ["review"] and len(argv) >= 3:
        try:
            r = review(argv[1], argv[2], root)
        except (KeyError, ValueError, PermissionError) as e:
            print(e.args[0] if e.args else e)
            return 1
        print(f"{r['item']} reviewed ({r['how']}); {r['cleared']} changes cleared.")
    elif cmd == ["list"]:
        items, _ = _collect(_root(root))
        for iid, it in sorted(items.items()):
            how = _load(_root(root))["items"].get(iid, {}).get("review", "")
            print(f"{iid}: {len(it['deps'])} dependencies; " + {"baseline": "baseline recorded; freshness not assessed",
                  "reviewed_no_change": "reviewed, no change", "updated": "reviewed, updated"}.get(how, "not yet recorded"))
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
