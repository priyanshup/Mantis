"""Confluence attachments: download a page's images and diagram previews once, by content hash (MANTIS-IMP-087). Stdlib only.

    mantis/mirror/attachments/<hash>.<ext>     each file once, however many pages carry it
    mantis/mirror/attachments/index.json       hash -> names, pages, type, size; "_seen" -> attachment id@version -> hash

Rules, all code: only images (image/*), so draw.io diagrams come as their ".drawio.png" preview; no
temporary "~" files; nothing over MAX_BYTES; an attachment version already downloaded is never
fetched again. Downloading costs API calls, never AI tokens: an image is looked at only when a
digest or a decision needs it. Needs the token scope readonly:content.attachment:confluence.
"""
import hashlib, json, sys

from atlassian import atl_store

sys.dont_write_bytecode = True
MAX_BYTES = 5 * 1024 * 1024
EXT = {"image/png": "png", "image/jpeg": "jpg", "image/gif": "gif", "image/svg+xml": "svg", "image/webp": "webp"}


def load():
    """The attachment index, or {} when there is none. One that exists but cannot be read raises atl_store.Unreadable, so no save replaces it."""
    p = atl_store.MIRROR / "attachments" / "index.json"
    try:
        idx = json.loads(atl_store.read_text(p))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise atl_store.Unreadable(f"{atl_store.rel(p)} cannot be read ({type(e).__name__}: {str(e)[:120]}). Nothing was written. It is not in the daily backup: "
                                   "move it aside: the files stay, and the next download run lists them again.") from None
    if not isinstance(idx, dict):
        raise atl_store.Unreadable(f"{atl_store.rel(p)} does not hold an object. Nothing was written.")
    return idx


def _merge(into, mine):
    """Add one run's index (mine) to the index on disk (into): each hash's names and pages are joined, and every attachment version seen is kept."""
    into.setdefault("_seen", {}).update(mine.get("_seen") or {})
    for h, e in mine.items():
        if h == "_seen" or not isinstance(e, dict):
            continue
        there = into.get(h)
        if not isinstance(there, dict):
            into[h] = e
            continue
        for f in ("names", "pages"):
            there[f] = list(dict.fromkeys(list(there.get(f) or []) + list(e.get(f) or [])))
    return into


def save(idx):
    """Save one run's index into the index as it is on disk now, under attachments/index.lock: two runs at once keep each other's entries.
    Nothing is removed by a save (a file another run listed stays listed)."""
    with atl_store.index_lock("attachments"):
        merged = _merge(load(), idx)
        atl_store.write("attachments/index.json", json.dumps(merged, indent=1, ensure_ascii=False, sort_keys=True))
    idx.clear()
    idx.update(merged)


def listing(c, pid):
    """Every attachment of a page, following the next link to the last page. Confluence Cloud pages by cursor and ignores `start`: paging by
    `start` read the first page again and again. A next link that adds nothing raises SearchIncomplete (atl_confluence._all)."""
    from atlassian import atl_confluence
    return atl_confluence._all(c, f"/rest/api/content/{pid}/child/attachment", {"limit": 100, "expand": "version"})


def fetch_page(c, pid, idx):
    """Download a page's wanted attachments. Returns (downloaded, already had, skipped)."""
    seen = idx.setdefault("_seen", {})
    got = had = skipped = 0
    for a in listing(c, pid):
        name, ext = a["title"], a.get("extensions", {})
        mtype, size = ext.get("mediaType", ""), ext.get("fileSize", 0) or 0
        if name.startswith("~") or mtype not in EXT or size > MAX_BYTES:
            skipped += 1
            continue
        key = f"{a['id']}@{a.get('version', {}).get('number', 1)}"
        h = seen.get(key)
        if not h:
            data = c.get_bytes(a["_links"]["download"])
            h = hashlib.sha1(data).hexdigest()[:16]
            p = atl_store.path("attachments", f"{h}.{EXT[mtype]}")
            if not p.exists():
                p.write_bytes(data)
            seen[key] = h
            got += 1
        else:
            had += 1
        e = idx.setdefault(h, {"names": [], "pages": [], "type": mtype, "size": size, "file": f"{h}.{EXT[mtype]}"})
        if name not in e["names"]:
            e["names"].append(name)
        if pid not in e["pages"]:
            e["pages"].append(pid)
    return got, had, skipped

