"""The library page, the single-document page and the search index."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import base64
import hashlib
import re
from pagebuild.decisions import page_decisions
from pagebuild.diagrams import page_diagrams
from pagebuild.frame import copy_bar, shell
from pagebuild.labels import STATUS, WORK, work_pill
from pagebuild.markup import plain, render
from pagebuild.paths import M
from pagebuild.registry import ASSETS, CHANGES, GRAPH, OPEN, TOPICS, on_roadmap
from pagebuild.text import ID, esc, n_


KIND_LABEL = {"Epic": "Epic", "Story": "Story", "Confluence page": "Confluence page", "Knowledge doc": "Notes and prep", "Mantis doc": "About Mantis",
              "Owner facts": "Owner-stated facts"}
DELIVERABLE = ("Epic", "Story", "Confluence page")   # reusable, written for the company
CATEGORY = {"Knowledge doc": "internal", "Mantis doc": "engine", "Owner facts": "internal"}   # the owner's own notes and prep; documents about Mantis itself (loaders.is_engine_doc)


def owner_facts_item(m=M):
    """The owner's own stated facts (knowledge/user_knowledge.md) as one Library document, opened as its own page; None when there is no file.
    Ask and search use the same file as owner-stated evidence (M7, 2026-12-29)."""
    p = m / "knowledge" / "user_knowledge.md"
    if not p.is_file():
        return None
    from datetime import date
    return {"kind": "Owner facts", "title": "Owner-stated facts", "status": "", "updated": date.fromtimestamp(p.stat().st_mtime).isoformat(),
            "where": "", "href": "pages/user-knowledge.html", "md": p.read_text(encoding="utf-8"), "file": "knowledge/user_knowledge.md"}


def fresh(it, behind):
    """Review state is separate from publication state. It comes from the card-sync check (changes.behind): a flag is not proof the content is wrong,
    and no flag does not prove it is current."""
    if it.get("file") in behind:
        return "review", behind[it["file"]]["why"] + ". A flag is not proof the content is wrong; nothing was changed for you."
    if it["kind"] in DELIVERABLE and it.get("where") and it.get("file"):
        return "none", "The card has not changed since this was last updated, as far as the last check could tell. That does not prove it is current."
    return "none", "Not checked: no card is linked to this."


def doc_row(it, behind):
    it["fresh"], why = fresh(it, behind)
    flagged = it["fresh"] == "review"
    kind, ctx = KIND_LABEL[it["kind"]], it.get("where") or ""
    cat = "deliverable" if it["kind"] in DELIVERABLE else CATEGORY.get(it["kind"], "internal")
    pub = work_pill(it["status"]) if it["status"] else ""
    q = f'{it["title"]} {kind} {ctx}'.lower()
    return (f'<details class="lib-row" data-view="documents" data-cat="{cat}" data-type="{esc(kind)}" data-feat="{esc(ctx)}" data-pub="{esc(it["status"] or "")}" data-rev="{it["fresh"]}" data-q="{esc(q)}">'
            f'<summary><span class="lib-t">{esc(it["title"])}</span><span class="lib-ctx muted">{esc(kind)}{" · " + esc(ctx) if ctx else ""}</span>'
            f'<span class="lib-st">{pub}{"<span class=\"warn-text\">May need review</span>" if flagged else ""}</span></summary>'
            f'<div class="lib-open"><dl class="lib-dl"><div><dt>Review check</dt><dd>{esc(why)}</dd></div>'
            + (f'<div><dt>Last updated</dt><dd>{esc(it["updated"])}</dd></div>' if it.get("updated") else "")
            + f'</dl><p class="muted small">Copying a page into Confluence or Jira does not mark it published here.</p>'
            f'<a class="act" href="{it["href"]}">Open {esc(kind.lower())}</a></div></details>')


def chip_group(key, label, values, view, labels=None):
    if not values:
        return ""
    btns = "".join(f'<button type="button" data-f="{key}" data-v="{esc(v)}" aria-pressed="false">{esc((labels or {}).get(v, v))}</button>' for v in values)
    return f'<div class="lib-fg" data-for="{view}"><span class="lib-fl">{label}</span><div class="chips" role="group" aria-label="{label}">{btns}</div></div>'


def page_library(items, built):
    behind = {b["file"]: b for b in CHANGES.get("behind", [])}
    deliver = [it for it in items if it["kind"] in DELIVERABLE]
    engine = [it for it in items if it["kind"] == "Mantis doc"]
    internal = [it for it in items if it["kind"] not in DELIVERABLE and it not in engine]

    def grp(cat, head, hint, rows):
        return (f'<section class="lib-grp" data-cat="{cat}"><h2 class="lib-h">{head} <span class="lib-n">{len(rows)}</span></h2><p class="muted small">{hint}</p>'
                f'<div class="lib-rows">{"".join(doc_row(it, behind) for it in rows)}</div></section>') if rows else ""
    docs = (grp("deliverable", "Company deliverables", "Pages, epics and stories written to be reused in Confluence and Jira.", deliver)
            + grp("internal", "Notes and prep", "Your meeting notes, prep and prompts kept in Mantis; not company deliverables.", internal)
            + grp("engine", "About Mantis", "How Mantis itself works and the plans for it; nothing here is about your work.", engine)) or '<p class="empty">Nothing written yet.</p>'
    kinds = [k for k in ("Confluence page", "Epic", "Story", "Knowledge doc", "Owner facts", "Mantis doc") if any(it["kind"] == k for it in items)]
    types = [KIND_LABEL[k] for k in kinds]
    pubs = [s for s in WORK if any(it["status"] == s for it in items)]
    feats = sorted({it["where"] for it in items if it.get("where")}, key=str.lower)
    dia_types = sorted({a["type"] for a in ASSETS if a["type"] and a["status"] != "Superseded"})
    feat_sel = ('<label class="lib-fg" data-for="documents"><span class="lib-fl">Feature or topic</span><select data-f="feat" aria-label="Feature or topic"><option value="">Any</option>'
                + "".join(f'<option value="{esc(f)}">{esc(f)}</option>' for f in feats) + "</select></label>") if feats else ""
    filt = (chip_group("type", "Type", types, "documents") + feat_sel
            + chip_group("pub", "Publication", pubs, "documents", {s: WORK[s][0] for s in WORK})
            + chip_group("rev", "Review", ["review"], "documents", {"review": "May need review"})
            + chip_group("type", "Type", dia_types, "diagrams", {t: t.replace("-", " ").capitalize() for t in dia_types}))
    views = (("documents", "Documents"), ("diagrams", "Diagrams"), ("decisions", "Decisions"))
    switch = "".join(f'<button type="button" data-v="{v}" aria-pressed="{"true" if v == "documents" else "false"}"{" class=\"on\"" if v == "documents" else ""}>{n}</button>' for v, n in views)
    body = f"""<div class="page-h"><div><h1>Library</h1><p class="lead">Pages, epics and stories to reuse, your notes, diagrams from the sources, and the decisions made along the way. Source summaries are not listed here; the search box (Ctrl K) lists them.</p></div></div>
<div class="toolbar lib-bar"><div class="chips" id="f-lib" role="group" aria-label="Library view">{switch}</div>
<input type="search" id="lib-q" placeholder="Search the library…" aria-label="Search the library">
<details class="lib-filter" id="lib-filter"><summary class="mini">Filter<span class="lib-fn" hidden></span></summary><div class="lib-fbody">{filt}</div></details>
<button type="button" class="linkish small" id="lib-clear" hidden>Clear search and filters</button></div>
<section class="lib-view" data-view="documents">{docs}</section>
<section class="lib-view" data-view="diagrams" id="diagrams" hidden>{page_diagrams(built)}</section>
<section class="lib-view" data-view="decisions" id="decisions" hidden>{page_decisions(built)}</section>
<div class="empty lib-empty" id="lib-empty" role="status" hidden><p id="lib-why"></p><button type="button" class="act" id="lib-clear2">Clear search and filters</button></div>"""
    return shell("Library", body, active="library", built=built, kind="library")


IMAGE_TYPES = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml"}
IMAGE_MAX = 2 * 1024 * 1024   # bytes per picture; a larger one stays a link that will not load, rather than a huge page


def inline_images(html_, rel):
    """A document's own pictures (Markdown beside it, "![x](name-images/d1.png)") inside the page as data addresses. The page is written to
    pages/<name>.html in the site folder, where a path relative to the Markdown file does not exist, and the build copies only registered diagrams.
    Only files under the document's own folder in mantis/outputs are read; a web address, a site path or a missing file is left as it is."""
    if not rel:
        return html_
    here = (M / rel).parent
    root = (M / "outputs").resolve()

    def swap(m):
        src = m.group(2)
        if re.match(r"(?i)^(?:[a-z][a-z0-9+.-]*:|/|#)", src):
            return m.group(0)
        f = (here / src).resolve()
        kind = IMAGE_TYPES.get(f.suffix.lower())
        if not kind or not f.is_relative_to(root) or not f.is_file() or f.stat().st_size > IMAGE_MAX:
            return m.group(0)
        return f'{m.group(1)}data:{kind};base64,{base64.b64encode(f.read_bytes()).decode("ascii")}{m.group(3)}'
    return re.sub(r'(<img\b[^>]*?\ssrc=")([^"]+)(")', swap, html_)


def page_single(it, built):
    body = f"""<div class="crumbs"><a href="../library.html">Library</a><span>›</span><span>{esc(it["title"])}</span></div>
<div class="tab-panel">{copy_bar("Copy page", "" if it.get("kind") == "Owner facts" else it.get("file"))}<article class="doc">{inline_images(render(it["md"]), it.get("file"))}</article></div>"""
    return shell(it["title"], body, base="../", active="library", built=built, kind="document")


def search_index(features, work, items, entries):
    """One record per thing worth finding (IMP-006). Built at no token cost; searched in the browser."""
    idx = []
    add = lambda kind, title, url, text="", where="": idx.append({"k": kind, "t": title, "u": url, "w": where, "x": text})
    for t in TOPICS:
        add("Idea" if not on_roadmap(t, False) else "Feature", t["title"], f"topics/{t['slug']}.html", plain(t["card_md"]), n_(len(t['docs']), "source"))
    for f in features:
        u = f"features/{f['slug']}.html"
        add("Feature", f["title"], u + "#overview", plain(f["card_md"]), STATUS[f["status"]][0])
        if f["page_md"]:
            add("Confluence page", f["title"], u + "#page", plain(f["page_md"]), f["title"])
    for x in work:
        add("Epic" if x["kind"] == "epic" else "Story", x["title"], x["href"], plain(x["md"]), x["feature_title"] or "No topic")
    for it in items:
        if it.get("md"):
            add(it["kind"], it["title"], it["href"], plain(it["md"]))
    import people as people_mod   # a person opens their side panel (the link is a fallback to the People page)
    for p in people_mod.load():
        add("Person", p["name"], f"people.html#{p['slug']}", " ".join(x for x in (p["role"], p["team"]) if x), plain(p["role"], 80))
        idx[-1]["a"] = "|".join(p["aliases"])
        idx[-1]["p"] = p["name"]
    titles = GRAPH.get("titles", {})
    for p in sorted((M / "02_digests").glob("MANTIS-DOC-*.md"), reverse=True):
        m = re.search(r"(?ms)^## Summary\s*\n(.*?)(?=^## |\Z)", p.read_text(encoding="utf-8"))
        title = re.sub(ID, "", titles.get(p.stem, "")).strip()
        if title:
            add("Source", title, "", plain(m.group(1), 900) if m else "")
    for e in entries:
        add("Mantis backlog", e["title"], "sources.html#backlog", plain(e["body"], 1500), e["id"].replace("MANTIS-", ""))
    for o in OPEN:
        add("Question", plain(o["topic"], 140), f"questions.html#k={hashlib.sha1(o['id'].encode('utf-8')).hexdigest()[:10]}", plain(o["status_full"]), o["id"].replace("MANTIS-", ""))
    return idx
