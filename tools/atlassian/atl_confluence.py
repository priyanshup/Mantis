"""Confluence reads: a folder or page tree, one page as Markdown, its old versions, and a mirror sync (MANTIS-IMP-087). Stdlib only.

Used by tools/atl.py. Every call is a GET through atl_client. The whole tree under a root comes from
/descendant (200 items a call, each with its ancestors), so listing 500 pages takes a few calls.
A page body is fetched only when its version differs from the mirror's.
"""
import re, sys

from atlassian import atl_client
from atlassian import atl_store
from atlassian import atl_convert

sys.dont_write_bytecode = True
CONTAINER_CHARS = 120     # a page with less text than this and child pages is a container


def page_id(value):
    """A page or folder ID from a URL (/pages/<id>, /folder/<id>, pageId=<id>) or a bare ID."""
    m = re.search(r"/(?:pages|folder|folders)/(\d+)", value) or re.search(r"pageId=(\d+)", value)
    return m.group(1) if m else value.strip()


def _all(c, path, params):
    """Every result of a listing, following the next link. Confluence Cloud pages by cursor and ignores `start`: counting on `start` returned the first page
    again and again (a listing over one page never ended). A next link whose page adds nothing new raises SearchIncomplete instead of repeating."""
    out, seen, data = [], set(), c.get(path, dict(params))
    while True:
        rows = data.get("results", [])
        keys = [str(r.get("id", r.get("number", id(r)))) for r in rows]
        fresh = [r for r, k in zip(rows, keys) if k not in seen]
        seen.update(keys)
        out += fresh
        nxt = data.get("_links", {}).get("next")
        if not nxt:
            return out
        if not fresh:
            raise atl_client.SearchIncomplete(f"{path}: a next link whose page added nothing new (a stalled or repeating cursor) after {len(out)} result(s)")
        data = c.get(nxt[len("/wiki"):] if nxt.startswith("/wiki/") else nxt)


def tree(c, root):
    """Every page and folder under root: {id: {title, type, parent, path, version, when}}."""
    head = c.get(f"/rest/api/content/{root}", {"expand": "version,ancestors"})
    nodes = {root: {"title": head["title"], "type": head["type"], "parent": None, "path": [],
                    "version": head.get("version", {}).get("number"), "when": head.get("version", {}).get("when", "")[:10]}}
    for kind in ("page", "folder"):
        for r in _all(c, f"/rest/api/content/{root}/descendant/{kind}", {"expand": "version,ancestors", "limit": 200}):
            anc = [a for a in r.get("ancestors", [])]
            ids = [a["id"] for a in anc]
            below = anc[ids.index(root) + 1:] if root in ids else anc
            nodes[r["id"]] = {"title": r["title"], "type": r["type"], "parent": anc[-1]["id"] if anc else None,
                              "path": [a["title"] for a in below], "version": r.get("version", {}).get("number"),
                              "when": r.get("version", {}).get("when", "")[:10]}
    for nid, n in nodes.items():
        n["children"] = sum(1 for m in nodes.values() if m["parent"] == nid)
    return nodes


def sig(rows):
    """A short fingerprint of a list of comments or attachments: each one's id and version number. A reply, an edit, a re-uploaded file or a deleted item changes it."""
    return atl_store.digest("|".join(sorted(f"{r.get('id')}:{(r.get('version') or {}).get('number', '')}" for r in rows))) if rows else ""


def fetch(c, pid):
    """One page with its comments and attachment list: (raw storage body, rendered Markdown, meta).

    Comments come from the child/comment listing with depth=all: the `children.comment` expand returns only top-level footer comments, which left replies and inline
    comments out of the mirror. Attachments are listed with their versions and read to the last page (the expand stops at 25).
    meta["read_at"] is taken before the first request: it orders two copies of the page at the same version (atl_store._stale)."""
    read_at = atl_store.read_time()
    p = c.get(f"/rest/api/content/{pid}", {"expand": "body.storage,version,space,ancestors,metadata.labels"})
    items = _all(c, f"/rest/api/content/{pid}/child/comment", {"expand": "body.storage,version", "depth": "all", "limit": 50})
    attach = _all(c, f"/rest/api/content/{pid}/child/attachment", {"expand": "version", "limit": 50})
    body = p.get("body", {}).get("storage", {}).get("value", "")
    meta = {"title": p["title"], "space": p.get("space", {}).get("key", ""), "version": p.get("version", {}).get("number"),
            "when": p.get("version", {}).get("when", "")[:10], "by": p.get("version", {}).get("by", {}).get("displayName", ""),
            "path": [a["title"] for a in p.get("ancestors", [])], "labels": [l["name"] for l in p.get("metadata", {}).get("labels", {}).get("results", [])],
            "comments": [{"by": k.get("version", {}).get("by", {}).get("displayName", ""), "when": k.get("version", {}).get("when", "")[:10],
                          "text": atl_convert.storage_to_md(k.get("body", {}).get("storage", {}).get("value", ""))} for k in items],
            "attachments": [{"name": a["title"], "type": a.get("extensions", {}).get("mediaType", ""), "size": a.get("extensions", {}).get("fileSize", 0)} for a in attach],
            "comment_sig": sig(items), "attachment_sig": sig(attach), "read_at": read_at,
            "links": atl_convert.links_in(body + "".join(k.get("body", {}).get("storage", {}).get("value", "") for k in items))}
    return body, atl_convert.storage_to_md(body), meta


def render(pid, md, meta):
    lines = [f"# {meta['title']}", "",
             f"Page {pid} · space {meta['space']} · version {meta['version']} · updated {meta['when']} by {meta['by']}",
             f"Path: {' / '.join(meta['path']) or '-'}"]
    if meta["labels"]:
        lines.append("Labels: " + ", ".join(meta["labels"]))
    if meta["attachments"]:
        lines.append("Attachments: " + "; ".join(f"{a['name']} ({a['type']}, {a['size'] // 1024} KB)" for a in meta["attachments"]))
    lines += ["", "---", "", md or "(empty page)"]
    if meta["comments"]:
        lines += ["", "---", "", f"## Comments ({len(meta['comments'])})"]
        lines += [f"\n**{k['by']}, {k['when']}:** {k['text']}" for k in meta["comments"]]
    return "\n".join(lines) + "\n"


def versions(c, pid):
    """[(number, date)] newest first."""
    return [(v["number"], v.get("when", "")[:10]) for v in _all(c, f"/rest/api/content/{pid}/version", {"limit": 200})]


def body_at(c, pid, number):
    p = c.get(f"/rest/api/content/{pid}", {"status": "historical", "version": number, "expand": "body.storage"})
    return atl_convert.storage_to_md(p.get("body", {}).get("storage", {}).get("value", ""))


def kind_of(title, md, children):
    if len(re.sub(r"\s+", "", md)) < CONTAINER_CHARS:
        return "container" if children else "empty"
    return "content"


def sync(c, root, label, skip_titles=(), log=print, refresh=False):
    """Mirror every page under root whose version changed (every page with refresh). Returns counts.
    Pages and entries are saved in batches through atl_store.commit with merge: each entry gets only the fields this run read (an unchanged
    page only its place in the tree), so what a pull saved meanwhile stays, and a page a pull saved at a later version is not replaced."""
    nodes = tree(c, root)
    index = atl_store.load_index("confluence")
    counts = {"pages": 0, "folders": 0, "fetched": 0, "unchanged": 0, "skipped": 0}
    pages = [(i, n) for i, n in nodes.items() if n["type"] == "page"]
    counts["folders"] = sum(1 for n in nodes.values() if n["type"] == "folder")
    files, batch = {}, {}
    for i, (pid, n) in enumerate(pages, 1):
        counts["pages"] += 1
        old = index.get(pid, {})
        entry = dict(title=n["title"], path=n["path"], parent=n["parent"], children=n["children"], root=label,
                     archived=any("archive" in t.lower() for t in n["path"]))
        if any(s.lower() in n["title"].lower() for s in skip_titles):
            entry.update(kind="template", version=n["version"], when=n["when"])
            counts["skipped"] += 1
        elif not refresh and old.get("version") == n["version"] and atl_store.read(f"confluence/pages/{pid}.md"):
            counts["unchanged"] += 1
        else:
            body, md, meta = fetch(c, pid)
            files[f"confluence/pages/{pid}.md"] = render(pid, md, meta)
            entry.update(version=meta["version"], when=meta["when"], by=meta["by"], space=meta["space"],
                         kind=kind_of(n["title"], md, n["children"]), chars=len(md), hash=atl_store.digest(md),
                         comments=len(meta["comments"]), attachments=len(meta["attachments"]),
                         comment_sig=meta["comment_sig"], attachment_sig=meta["attachment_sig"], read_at=meta.get("read_at"),
                         images=sum(1 for a in meta["attachments"] if a["type"].startswith("image/")),
                         links={k: sorted(map(str, v)) for k, v in meta["links"].items() if v})
            counts["fetched"] += 1
        if any(old.get(k) != v for k, v in entry.items()):
            batch[pid] = entry
        if len(files) >= 25:
            log(f"  {i}/{len(pages)} pages ({c.calls} calls)")
            atl_store.commit("confluence", files, batch, merge=True)
            files, batch = {}, {}
    folders = {fid: {"title": n["title"], "path": n["path"], "children": n["children"], "root": label} for fid, n in nodes.items() if n["type"] == "folder"}
    if folders:
        batch["_folders"] = folders   # merged with the folders other roots recorded
    atl_store.commit("confluence", files, batch, merge=True)
    return counts


def fetch_one(c, pid, scope_spaces):
    """Mirror a single page (one linked from Jira). Out-of-scope spaces keep only the title. Returns the page's entry as the index holds it
    afterwards: when another step saved a later version meanwhile, that one stays and is returned."""
    body, md, meta = fetch(c, pid)
    entry = {"title": meta["title"], "path": meta["path"], "space": meta["space"], "version": meta["version"],
             "when": meta["when"], "root": "linked from Jira", "read_at": meta.get("read_at")}
    files = {}
    if scope_spaces and meta["space"] not in scope_spaces:
        entry["kind"] = "out of scope"
    else:
        files[f"confluence/pages/{pid}.md"] = render(pid, md, meta)
        entry.update(kind=kind_of(meta["title"], md, 0), chars=len(md), hash=atl_store.digest(md), by=meta["by"],
                     archived=any("archive" in t.lower() for t in meta["path"]), comments=len(meta["comments"]),
                     attachments=len(meta["attachments"]), comment_sig=meta["comment_sig"], attachment_sig=meta["attachment_sig"])
    if pid in atl_store.commit("confluence", files, {pid: entry}):
        return atl_store.load_index("confluence").get(pid, entry)
    return entry
