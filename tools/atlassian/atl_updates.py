"""What changed in Jira and Confluence since the last pull, per filter (MANTIS-IMP-092, MANTIS-IMP-094). Stdlib only.

Used by tools/pull.py. No AI: code asks each product only for what changed since each filter last
ran, mirrors those items, compares them with what Mantis holds, and keeps a list of what waits for
digesting until a card pass clears it.

Filters (mantis/config/atlassian.json, "filters"): what Mantis pulls. Each has an id, a label, a type
(jira or confluence), a value, an active flag, the time it last ran and what that run found.
  jira        value is JQL (or a saved filter ID). It picks the root issues, usually Features; their
              children are followed through the mirror's parent chain, at any depth.
  confluence  value is a page ID or URL (every page under it) or CQL.
Pages Mantis has digested are always checked, wherever they sit and whatever the filters say.

    mantis/mirror/state.json
        confluence / jira:  last_fetch   when updates were last fetched (local time, minutes)
                            last_digest  when a card pass last cleared something
        pending:            confluence {page id: row}, jira {key: row}, kept until a card pass clears them
        base:               {page id: version} the version Mantis has digested up to (diffs start here)
        roots:              {filter id: {"value", "keys"}} the root issues each Jira filter selects
        _rev:               how many times it was saved; a save over another writer's newer save is refused (save_state)

Safe against interruption and a second writer (2026-12-23 review): a state file that cannot be read raises instead of reading as
empty; rows are queued and saved before the mirror and index change, and those change together (atl_store.commit); a key already
waiting is merged with a new row, never overwritten; save_state refuses to write over a save it did not read.
"""
import hashlib, json, re, sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

from atlassian import atl_client, atl_store
from atlassian import atl_compare, atl_confluence, atl_jira
from atlassian import atl_convert

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent.parent
FEATURES = ROOT / "mantis" / "knowledge" / "features"
MARGIN = timedelta(minutes=10)      # overlap with the previous fetch, so nothing on the boundary is missed
MARGIN_MIN = 10                     # the same, in minutes, for the Jira window
FIRST_RUN = timedelta(days=14)      # how far back a filter that never ran looks (its older items come from the baseline, see check_jira)
RELEVANT = 3                        # roadmap-keyword hits needed before a new page is queued
NOISE = {"status", "parent", "attachments"}   # Jira changes code can report without AI


def now():
    return datetime.now().strftime("%Y-%m-%dT%H:%M")


class StateUnreadable(ValueError):
    """mantis/mirror/state.json exists but cannot be read. Nothing was written."""


class StateConflict(ValueError):
    """Another writer saved the state after this one read it. Nothing was written."""


def _state_text():
    """The state file's text, or None when there is none."""
    p = atl_store.MIRROR / "state.json"
    try:
        return atl_store.read_text(p)   # a refusal while another process saves is retried there
    except FileNotFoundError:
        return None
    except OSError as e:
        raise StateUnreadable(f"{atl_store.rel(p)} cannot be read now ({e}). Nothing was written; try again in a moment.") from None


def _parse_state(text):
    p = atl_store.rel(atl_store.MIRROR / "state.json")
    why = "the file is empty" if not text.strip() else ""
    s = None
    if not why:
        try:
            s = json.loads(text)
        except ValueError as e:
            why = str(e)
    if not why and not isinstance(s, dict):
        why = "it does not hold an object"
    if why:
        raise StateUnreadable(f"{p} cannot be read ({why}). Nothing was written. It holds the list of changes waiting for a pull: restore it with "
                              f"python tools/backup.py restore {p}. That puts back, together and from the last daily backup, the waiting list, both mirror "
                              "indexes and each filter's checkpoint, so the next pull fetches again everything that changed since that copy; a change "
                              "digested since then can come back once. Moving the file aside instead loses the whole list.")
    return s


def load_state():
    """The pull state. A missing file is a fresh start; one that exists but cannot be read, or is empty, raises StateUnreadable,
    so nothing saves an empty state over the waiting list."""
    text = _state_text()
    s = {} if text is None else _parse_state(text)
    for k in ("confluence", "jira", "base", "roots"):
        s.setdefault(k, {})
    s.setdefault("pending", {}).setdefault("confluence", {})
    s["pending"].setdefault("jira", {})
    return s


def save_state(s):
    """Write the state over the save it was read from, and only that one: when another writer saved in between, StateConflict is raised and
    nothing is written, so neither change is lost silently. A short lock (state.lock beside it, tools/buildlock.py) makes the check and the
    write one step between processes."""
    import buildlock
    lock = buildlock.Lock(atl_store.MIRROR / "state.lock")
    lock.acquire(wait_seconds=30)
    try:
        text = _state_text()
        on_disk = 0 if text is None else int(_parse_state(text).get("_rev") or 0)
        if on_disk != int(s.get("_rev") or 0):
            raise StateConflict("mantis/mirror/state.json was saved by another step while this one ran (a pull, the site or the weekly reconcile). "
                                "Nothing was written; run this step again.")
        atl_store.write("state.json", json.dumps(dict(s, _rev=on_disk + 1), indent=1, ensure_ascii=False))
        s["_rev"] = on_disk + 1
    finally:
        lock.release()


def query_time(stamp, margin=MARGIN):
    """A local stamp ('2026-10-11T13:00') minus the margin, as the 'yyyy/MM/dd HH:mm' string CQL accepts.

    CQL reads that string in the Confluence user's zone, which is UTC for this site (`atl.py reconcile` checks it), so the local stamp is
    converted to UTC first. Jira does not use this: JQL reads the string in the Jira user's zone (Europe/Amsterdam here, not this computer's),
    which moved the old window by hours; Jira windows use epoch milliseconds (atl_jira.epoch_ms)."""
    return (datetime.strptime(stamp, "%Y-%m-%dT%H:%M") - margin).astimezone(timezone.utc).strftime("%Y/%m/%d %H:%M")


def first_run():
    return (datetime.now() - FIRST_RUN).strftime("%Y-%m-%dT%H:%M")


# ------------------------------------------------------------------ filters
def slug(text):
    return re.sub(r"[^a-z0-9]+", "-", str(text).lower()).strip("-")[:40] or "filter"


def filters(conf):
    """The filter list, migrated on first use from the older confluence_roots and default_jira_query."""
    if "filters" not in conf:
        s, out = load_state(), []
        for name, r in conf.pop("confluence_roots", {}).items():
            out.append({"id": name, "label": r.get("note") or name, "type": "confluence", "value": str(r["id"]),
                        "active": True, "last_run": s["confluence"].get("last_fetch", ""), "last_counts": {}})
        q = conf.get("default_jira_query", "")
        jql = conf.get("jira_queries", {}).get(q, "")
        if jql:
            out.append({"id": slug(q), "label": q.replace("-", " ").capitalize(), "type": "jira",
                        "value": jql if isinstance(jql, str) else jql.get("jql", ""),
                        "active": True, "last_run": s["jira"].get("last_fetch", ""), "last_counts": {}})
            conf["jira_queries"].pop(q, None)
        conf.pop("default_jira_query", None)
        conf["filters"] = out
        atl_client.save_config(conf)
    return conf["filters"]


def tree_root(value):
    """The page ID of a Confluence filter that names a page tree, or '' when its value is CQL."""
    v = str(value).strip()
    return v if v.isdigit() else (atl_confluence.page_id(v) if "/pages/" in v or "pageId=" in v else "")


def without_order(jql):
    return re.split(r"(?i)\s+order\s+by\s+", str(jql).strip())[0].strip()


def projects_of(jql, conf):
    m = re.search(r"(?i)\bproject\s*(?:=\s*\"?([A-Z][A-Z0-9_]+)\"?|in\s*\(([^)]*)\))", jql)
    if m:
        return [m.group(1)] if m.group(1) else [p.strip(' "') for p in m.group(2).split(",") if p.strip()]
    return conf.get("scope", {}).get("jira_projects", [])


# ------------------------------------------------------------------ roadmap relevance (from the cards)
def roadmap_terms():
    """{card slug: [phrases]} from each roadmap card's match_topics and title."""
    from knowledge import frontmatter
    out = {}
    for p in FEATURES.glob("*.md"):
        if p.name == "README.md":
            continue
        fm = frontmatter.parse(p.read_text(encoding="utf-8"))
        terms = {t.replace("-", " ").lower() for t in fm.get("match_topics", []) if len(t) > 3}
        if fm.get("title"):
            terms.add(str(fm["title"]).lower())
        out[p.stem] = sorted(terms)
    return out


def relevance(text, title, terms):
    """[(card, hits)] best first; a title hit counts five times."""
    body, title = text.lower(), title.lower()
    rows = [(card, sum(body.count(t) for t in ts) + 5 * sum(title.count(t) for t in ts)) for card, ts in terms.items()]
    return sorted([r for r in rows if r[1]], key=lambda r: -r[1])


# ------------------------------------------------------------------ confluence
def _search(c, cql, expand="version"):
    """Every page the query matches, following the cursor to the last page (atl_confluence._all). A stalled or repeating cursor raises instead of returning a short list."""
    return atl_confluence._all(c, "/rest/api/content/search", {"cql": cql, "limit": 100, "expand": expand})


def queue(s, typ, rows):
    """Put fetched rows on the list that waits for digest approval. A key already waiting is merged with the new row, never doubled and never
    narrowed: a later pull, or the same change read again after an interruption, cannot drop a change the digest has not seen (_merge)."""
    pend = s.setdefault("pending", {}).setdefault(typ, {})
    for k, row in rows:
        if typ == "jira" or row["kind"] == "changed" or row.get("related"):
            pend[k] = _merge(pend[k], row) if k in pend else row


def _merge(old, new):
    """One waiting row from two: the newest details, every change kind, line and section of both, and comments counted from when the key first
    waited. Repeating a merge with the same row changes nothing."""
    out = dict(new)
    for f in ("kinds", "changes", "sections", "cards"):
        if old.get(f) or new.get(f):
            out[f] = list(dict.fromkeys(list(old.get(f) or []) + list(new.get(f) or [])))
    if "new_comments" in old or "new_comments" in new:   # Jira
        same = old.get("updated") == new.get("updated")   # the same change read again
        base = old.get("comments_base")
        if base is None:                                   # a row queued before comments_base was kept
            base = new.get("comments_base", 0) - (0 if same else old.get("new_comments", 0))
        out["comments_base"] = base
        out["new_comments"] = max(0, new.get("comments_base", 0) + new.get("new_comments", 0) - base)
    for f in ("added", "removed"):                         # Confluence: never fewer lines than an earlier read showed
        if f in old and f in new:
            out[f] = max(old[f], new[f])
    if old.get("related"):
        out["related"] = True
    if new.get("note") == "formatting only" and old.get("note", "formatting only") != "formatting only":
        out["note"] = old["note"]                          # an earlier real change is not formatting only
    return out


def page_cql(value):
    root = tree_root(value)
    return f"ancestor = {root} and type = page" if root else f"({value}) and type = page"


def _spaces(conf):
    return ", ".join(f'"{x}"' for x in conf.get("scope", {}).get("confluence_spaces", []))


def _search_gap_pages():
    """Page ids the last reconcile found the space search omits items on (read from the stored inventory, so no import of reconcile)."""
    try:
        inv = json.loads(atl_store.read("inventory.json") or "{}")
        return set((inv.get("confluence", {}).get("lists") or {}).get("search_gap", []))
    except (ValueError, AttributeError):
        return set()


def _touched_pages(c, conf, index, since, upper):
    """Mirrored pages whose comments or attachments changed since `since`, found through the comment and attachment content of the configured spaces.
    A comment or an attachment is its own content with its own modified time; adding one does not change the page's version, so a page-version window never sees it."""
    sp, out = _spaces(conf), set()
    if not sp:
        return out
    for typ in ("comment", "attachment"):
        for x in _search(c, f'type = {typ} and space in ({sp}) and lastmodified > "{query_time(since)}"{upper}', "version,container"):
            cont = x.get("container") or {}
            if cont.get("type") == "page" and cont.get("id") in index:
                out.add(cont["id"])
    return out


def _extra_lines(prev, meta):
    """(lines, kinds): comments in this fetch whose text the mirror did not hold, and attachments it did not list or whose file was replaced."""
    new_c = [k for k in meta["comments"] if k["text"] not in prev]
    names = [a["name"] for a in meta["attachments"]]
    new_a = [n for n in names if n not in prev]
    lines, kinds = [], []
    if new_c:
        kinds.append("comments")
        lines += [f"New comment ({len(new_c)}): {k['by']}, {k['when']}: {k['text'][:600]}" for k in new_c[:12]]
    if new_a:
        kinds.append("attachments")
        lines.append("New attachment(s): " + ", ".join(new_a))
    return lines, kinds


def check_confluence(c, conf, flts, s, log=print, cutoff=None, persist=None, only_ids=None, retry=()):
    """[(page id, row)] for pages changed under the active Confluence filters, plus digested pages anywhere.

    Three kinds of change are read separately: the page body (its version), its comments and its attachment list (each its own content with its own modified
    time, read from the comment and attachment search of the configured spaces). Attachment files are not downloaded here: a replaced file shows as a new version.
    cutoff is the run's start: only changes up to it are read, and the next run starts from it, so a change made during the run is read next time.
    A page that cannot be fetched is listed in s["confluence"]["failed"] and left out of the index, so the next run tries it again.
    A page a digest already holds at its current version is refreshed in the mirror without a row; a row is queued only for a change the digest lacks.
    A filter that never ran also takes every page it selects that the mirror lacks or holds at another version.
    persist(rows) is called before anything is written: mirror pages, diffs and index entries are held until then and written together
    afterwards (atl_store.commit), so an interruption can neither lose a row nor leave a mirror that hides what changed.
    only_ids (reconcile): fetch exactly these pages (a list of ids, or {id: filter id}) and skip the time windows.
    retry: page ids that failed last run (check): read again by id whatever the window, so an item stuck past the checkpoint is still tried."""
    upper = f' and lastmodified <= "{query_time(cutoff, timedelta(0))}"' if cutoff else ""
    failed, files, touched = {}, {}, set()
    atl_store.recover("confluence")   # finish what an interrupted run left half written before reading the mirror
    index = atl_store.load_index("confluence")
    digests = atl_compare.load_digests()
    by_page = {pid: d for pid, (d, _) in atl_compare.page_owners(digests).items()}   # the digest that holds each page, alone or in a group (IMP-096)
    mine = atl_compare.ours()   # pages Mantis wrote and the owner published: not new, not digested from Confluence
    hits, touched = {}, set()
    ids = sorted(set(only_ids or []))
    for k in range(0, len(ids), 40):
        for x in _search(c, f'id in ({",".join(ids[k:k + 40])}) and type = page'):
            hits[x["id"]] = (only_ids.get(x["id"], "reconcile") if isinstance(only_ids, dict) else "reconcile", x)   # a dict names the filter each page belongs to
    touched |= set(ids)   # reconcile names exactly the pages to refresh: a page at its current version is still fetched (its comments or attachments are what differ)
    ordered = sorted(flts, key=lambda f: not tree_root(f["value"]))   # a page two filters select belongs to the more specific one (a tree), and is fetched once
    for f in ([] if only_ids is not None else ordered):
        q, since = page_cql(f["value"]), f.get("last_run") or first_run()
        for x in _search(c, f'{q} and lastmodified > "{query_time(since)}"{upper}'):
            hits.setdefault(x["id"], (f["id"], x))
        if not f.get("last_run"):   # never ran: what it selects, whatever its age
            for x in _search(c, q):
                e = index.get(x["id"], {})
                if e.get("version") != x.get("version", {}).get("number") or not atl_store.read(f"confluence/pages/{x['id']}.md"):
                    hits.setdefault(x["id"], (f["id"], x))
    if only_ids is None and flts:
        touched = _touched_pages(c, conf, index, min(f.get("last_run") or first_run() for f in flts), upper)
        touched |= {p for p in _search_gap_pages() if p in index}   # the space search omits their comments or attachments: read their own listing every run
        for pid in touched:
            e = index[pid]
            hits.setdefault(pid, (e.get("root", "touched"), {"id": pid, "title": e.get("title", ""), "version": {"number": e.get("version")}}))
    retry = set(retry or ()) if only_ids is None else set()
    ids_ = sorted(retry - set(hits))
    for k in range(0, len(ids_), 40):
        for x in _search(c, f'id in ({",".join(ids_[k:k + 40])}) and type = page'):
            hits.setdefault(x["id"], (index.get(x["id"], {}).get("root", "retry"), x))
    roots = {f["id"] for f in flts if tree_root(f["value"])}
    outside = [] if only_ids is not None else [p for p in by_page if p not in hits and index.get(p, {}).get("root") not in roots]
    since = s["confluence"].get("last_fetch") or first_run()
    for k in range(0, len(outside), 40):
        for x in _search(c, f'id in ({",".join(outside[k:k + 40])}) and lastmodified > "{query_time(since)}"{upper}'):
            hits[x["id"]] = ("digested", x)
    terms, found = roadmap_terms(), []
    for pid, (fid, x) in hits.items():
        new_v = x.get("version", {}).get("number")
        old = index.get(pid, {})
        have = bool(atl_store.read(f"confluence/pages/{pid}.md"))
        if old.get("version") == new_v and have and pid not in by_page and pid not in touched and pid not in retry:
            continue                                            # already mirrored at this version, comments and attachments unchanged
        if any(t.lower() in x["title"].lower() for t in conf.get("skip_titles", [])):
            index[pid] = dict(old, title=x["title"], version=new_v, kind="template", root=old.get("root", fid))   # excluded on purpose, and said so in the inventory
            touched.add(pid)
            continue
        if pid in mine:
            continue                                            # published from Mantis: the owner's own page
        doc = by_page.get(pid)
        held = max(atl_compare.page_owners(digests)[pid][1] or 0, s["base"].get(pid, 0)) if doc else s["base"].get(pid, 0)
        quiet = bool(held and held == new_v)                    # a digest or base already holds this version: refresh the mirror, queue only what it lacks
        if quiet and old.get("version") == new_v and have and pid not in touched and pid not in retry:
            continue
        prev = atl_store.read(f"confluence/pages/{pid}.md")
        try:
            body, md, meta = atl_confluence.fetch(c, pid)
            quiet = bool(held and held == meta["version"])   # the fetched version decides: a hit built from the index (comment search, search_gap) carries the stored one
            old_md = atl_confluence.body_at(c, pid, held) if held and not quiet else ""
        except atl_client.AtlassianError as exc:
            failed[pid] = str(exc)[:160]
            continue
        waiting = pid in ((s.get("pending") or {}).get("confluence") or {})   # comments and attachments count from the page as it was when it started waiting (diffs/base), until a digest clears it
        snap = (atl_store.read(f"diffs/base/{pid}.md") or prev) if waiting else prev
        files[f"confluence/pages/{pid}.md"] = atl_confluence.render(pid, md, meta)
        touched.add(pid)
        index[pid] = dict(old, title=meta["title"], path=meta["path"], space=meta["space"], version=meta["version"],
                          when=meta["when"], by=meta["by"], root=old.get("root", fid),
                          kind=atl_confluence.kind_of(meta["title"], md, old.get("children", 0)), chars=len(md),
                          hash=atl_store.digest(md), comments=len(meta["comments"]), attachments=len(meta["attachments"]),
                          comment_sig=meta["comment_sig"], attachment_sig=meta["attachment_sig"], read_at=meta.get("read_at"),
                          archived=any("archive" in p.lower() for p in meta["path"]))
        extra, kinds = _extra_lines(snap, meta) if snap else ([], [])
        row = {"title": meta["title"], "version": meta["version"], "when": meta["when"], "by": meta["by"], "filter": fid}
        tail = ("\n" + "\n".join(extra) + "\n") if extra else ""
        if quiet:
            if not extra or not (doc or held):
                continue                                        # the mirror is current; nothing the digest lacks
            files[f"diffs/{pid}.md"] = f"# {meta['title']}: comments or attachments since the digest (version {held})\n\n{tail}"
            row.update(kind="changed", doc=doc or "", held=held, added=len(extra), removed=0, sections=["Comments" if "comments" in kinds else "Attachments"],
                       note="", kinds=kinds)
        elif doc or held:
            text, add, rem, secs = atl_compare.section_diff(old_md, md)
            files[f"diffs/{pid}.md"] = (f"# {meta['title']}: version {held} to {meta['version']}\n\n"
                                        f"{meta['when']}, {meta['by']}. {add} line(s) added, {rem} removed.\n{text}\n{tail}")
            row.update(kind="changed", doc=doc or "", held=held, added=add + len(extra), removed=rem, sections=secs[:8] + (["Comments"] if "comments" in kinds else []),
                       note="formatting only" if not add and not rem and not extra else "", kinds=kinds)
        elif prev and old.get("version") == meta["version"]:
            continue                                            # only its comments or attachments moved, and no digest holds the page: the mirror is refreshed, nothing to queue
        elif index[pid]["kind"] != "content":
            continue                                            # a container or empty page: nothing to digest
        else:
            rel = relevance(md, meta["title"], terms)
            score = sum(h for _, h in rel)
            row.update(kind="new", cards=[c_ for c_, _ in rel[:3]], score=score, related=score >= RELEVANT or only_ids is not None)   # a page only reconcile found is queued whatever its score: nothing it finds is left unseen
        if prev and not waiting:
            files[f"diffs/base/{pid}.md"] = prev
        found.append((pid, row))
    s.setdefault("confluence", {})["failed"] = failed
    s["confluence"]["coverage"] = {"body": "page version window", "comments": "comment search window" if only_ids is None and flts else "not read in this mode",
                                   "attachments": "attachment list window (metadata and version; files are not downloaded)" if only_ids is None and flts else "not read in this mode"}
    if persist:
        persist(found)
    atl_store.commit("confluence", files, {p: index[p] for p in touched})
    return found


# ------------------------------------------------------------------ jira
def _md_section(md, head):
    m = re.search(r"(?ms)^## %s\s*$(.*?)(?=^## |\Z)" % re.escape(head), md or "")
    return m.group(1).strip() if m else ""


def shared_features(conf):
    """{Jira Feature: [cards]} for every Feature two or more cards list as theirs (IMP-101): a ticket under it maps to a card only through an explicit item or a story's own card; otherwise it stays unmapped."""
    by = {}
    for slug_, v in conf.get("card_jira", {}).items():
        if v.get("feature"):
            by.setdefault(v["feature"], []).append(slug_)
    return {f: cards for f, cards in by.items() if len(cards) > 1}


def story_owners(folders=None):
    """{Jira key: card slug} for each Mantis epic or story whose front matter has both `jira:` and `feature:`: the story names its own card (IMP-101)."""
    from knowledge import frontmatter
    out = {}
    for d in folders if folders is not None else [ROOT / "mantis" / "outputs" / "epics", ROOT / "mantis" / "outputs" / "user-stories"]:
        for p in sorted(Path(d).glob("*.md")) if Path(d).exists() else []:
            fm = frontmatter.parse(p.read_text(encoding="utf-8"))
            if re.fullmatch(r"[A-Z][A-Z0-9]+-\d+", str(fm.get("jira", ""))) and fm.get("feature") and fm["feature"] != "none":   # a real key, and a real card
                out[str(fm["jira"])] = str(fm["feature"])
    return out


_STORY_OWNERS = None


def card_of(key, index, conf, extra=None):
    """The card whose Jira Feature or items cover this issue, walking up the parent chain. A Mantis story that names its card (extra) wins. A Feature two or more cards share owns nothing by itself: a ticket under it maps only through an explicit item, so an ambiguous one stays unmapped."""
    global _STORY_OWNERS
    if extra is None:
        if _STORY_OWNERS is None:
            _STORY_OWNERS = story_owners()
        extra = _STORY_OWNERS
    owners, shared = {}, shared_features(conf)
    for slug_, v in conf.get("card_jira", {}).items():
        for k in ([v.get("feature")] if v.get("feature") else []) + list(v.get("items", [])):
            if k in shared and k == v.get("feature"):
                continue   # a shared Feature is not an owner: no silent first-card-wins
            owners.setdefault(k, slug_)
    seen = set()
    while key and key not in seen:
        if key in extra:
            return extra[key]
        if key in owners:
            return owners[key]
        seen.add(key)
        key = index.get(key, {}).get("parent")
    return None


def filter_of(key, parents, roots):
    """The filter whose root issues include this issue or one of its ancestors."""
    seen = set()
    while key and key not in seen:
        for fid, keys in roots.items():
            if key in keys:
                return fid
        seen.add(key)
        key = parents.get(key)
    return None


def _chain_gap(key, parents):
    """The first ancestor of key that neither the mirror nor this run holds (so its own parent is unknown), or None when the chain is complete."""
    seen = set()
    while key and key not in seen:
        seen.add(key)
        if key not in parents:
            return key
        key = parents[key]
    return None


def _by_key(c, keys, fields):
    """The issues with these keys, 50 a query, every page read."""
    out = []
    for k in range(0, len(keys), 50):
        out += atl_jira.search(c, f"key in ({','.join(keys[k:k + 50])})", fields, strict=True)
    return out


def check_jira(c, conf, flts, s, log=print, cutoff=None, persist=None, only_keys=None, retry=()):
    """[(key, row)] for issues that changed under the active Jira filters, and their children at any depth.

    The window is epoch milliseconds from the filter's last completed run (less a margin) up to cutoff, the run's start; the next run starts from
    there, so an issue changed during the run is read next time. A filter that never ran (or whose query changed) also takes every issue it selects
    that the mirror lacks, so older items are not left behind. Every search is strict: a cap or a stalled cursor raises and the run is incomplete.
    An issue whose comments or links cannot be read is listed in s["jira"]["failed"] and left out of the index, so the next run tries it again.
    only_keys (reconcile): fetch exactly these issues and skip the time windows.
    retry: keys that failed last run (check): read again by key whatever the window, so an item stuck past the checkpoint is still tried.
    persist(rows) is called before anything is written: mirror files, diffs and index entries are held until then and written together
    afterwards (atl_store.commit), so an interruption can neither lose a row nor leave a mirror that hides a description change.
    A filter's selection (s["roots"]) is kept only after a run with no failure has saved its issues: a run that stops early, or an older issue
    that cannot be read, leaves the filter new, so the next run reads its selection and fetches the older issues the mirror still lacks."""
    atl_store.recover("jira")   # finish what an interrupted run left half written before reading the mirror
    index = atl_store.load_index("jira")
    failed, files, touched = {}, {}, set()
    upper = f" AND updated <= {atl_jira.epoch_ms(cutoff)}" if cutoff else ""
    names = atl_jira.field_map(c)
    wanted = {n.lower() for n in conf.get("jira_custom_fields", [])}
    custom = [fid for fid, n in names.items() if fid.startswith("customfield_") and n.lower() in wanted]
    fields = atl_jira.BASE_FIELDS + custom
    comps = {x.lower() for x in conf.get("jira_watch_components", [])}
    issues, roots, projects, oldest, learned = {}, {}, set(), None, {}
    for f in flts:
        jql = without_order(atl_jira.jql_for(c, f["value"]))
        r = s["roots"].get(f["id"], {})
        baseline = r.get("value") != jql or only_keys is not None
        if baseline:   # a new or edited filter, or a reconcile: learn which issues it selects
            r = {"value": jql, "keys": [i["key"] for i in atl_jira.search(c, jql, ["summary"], strict=True)]}
        since = f.get("last_run") or first_run()
        if only_keys is None:
            for i in atl_jira.search(c, f'({jql}) AND updated >= {atl_jira.epoch_ms(since, MARGIN_MIN)}{upper}', fields, strict=True):
                issues[i["key"]] = i
                r["keys"] = sorted(set(r["keys"]) | {i["key"]})
            if baseline:   # what the filter selects and the mirror lacks: the items older than the first window
                gap = [k for k in r["keys"] if k not in index and k not in issues]
                for i in _by_key(c, gap, fields):
                    issues[i["key"]] = i
        learned[f["id"]] = r   # saved only when the whole run completes (below): a baseline saved earlier skipped its older issues for good
        roots[f["id"]] = set(r["keys"])
        projects |= set(projects_of(jql, conf))
        oldest = min(oldest or since, since)
    if only_keys is not None:
        issues = {i["key"]: i for i in _by_key(c, sorted(set(only_keys)), fields)}
    elif projects:   # children of the roots, at any depth, found through the mirror's parent chain
        for i in atl_jira.search(c, f'project in ({",".join(sorted(projects))}) AND updated >= {atl_jira.epoch_ms(oldest, MARGIN_MIN)}{upper} '
                                    f'ORDER BY updated DESC', fields, strict=True):
            issues.setdefault(i["key"], i)
    if only_keys is None and retry:
        for i in _by_key(c, sorted(set(retry) - set(issues)), fields):
            issues.setdefault(i["key"], i)
    parents = {k: v.get("parent") for k, v in index.items()}
    parents.update({k: (i["fields"].get("parent") or {}).get("key") for k, i in issues.items()})
    for _ in range(5 if only_keys is None else 0):   # a parent chain that stops at an issue the mirror never held (an epic not updated in the
        missing = {g for k in issues if not filter_of(k, parents, roots) for g in [_chain_gap(k, parents)] if g}   # first window): fetch it, then match again
        if not missing:
            break
        for i in _by_key(c, sorted(missing), fields):
            issues.setdefault(i["key"], i)
            parents[i["key"]] = (i["fields"].get("parent") or {}).get("key")
        for k in missing - set(issues):   # not readable or gone: the chain ends here
            parents[k] = None
    skipped = {"skip": set(conf.get("jira_skip", []))}   # items the owner chose to skip (jira_skip), with everything under them
    found = []
    for key, i in issues.items():
        f = i["fields"]
        if filter_of(key, parents, skipped):
            continue
        fid = filter_of(key, parents, roots) or \
            ("component" if any(atl_jira._name(x).lower() in comps for x in (f.get("components") or [])) else None)
        if not fid:
            continue
        old = index.get(key, {})
        if old.get("updated") == f.get("updated"):
            continue
        is_feature = atl_jira._name(f.get("issuetype")) in conf.get("jira_epic_types", ["Feature"])
        try:
            atl_jira.full_comments(c, i)
            remote = atl_jira.remote_pages(c, key) if is_feature and not old else old.get("remote", [])
        except atl_client.AtlassianError as exc:
            failed[key] = str(exc)[:160]
            continue
        md = atl_jira.render(i, names, custom, remote)
        old_md = atl_store.read(f"jira/issues/{key}.md")
        changes, kinds = [], []
        if not old:
            changes.append("new issue")
            kinds.append("new")
        else:
            st = atl_jira._name(f.get("status"))
            parent = parents.get(key)
            if st != old.get("status"):
                changes.append(f"status {old.get('status')} → {st}")
                kinds.append("status")
            if f.get("summary") != old.get("summary"):
                changes.append("summary changed")
                kinds.append("summary")
            if parent != old.get("parent"):
                changes.append(f"parent {old.get('parent') or '-'} → {parent or '-'}")
                kinds.append("parent")
            if _md_section(md, "Description") != _md_section(old_md, "Description"):
                text, add, rem, _ = atl_compare.section_diff(_md_section(old_md, "Description"), _md_section(md, "Description"))
                if add or rem:
                    changes.append(f"description +{add}/-{rem} lines")
                    kinds.append("description")
                    # the diff the packet shows starts from the description as it was when the ticket started waiting with a description change, not
                    # from the last fetch, so a second edit before the card pass does not hide the first (diffs/base/<key>.md)
                    if "description" in ((((s.get("pending") or {}).get("jira") or {}).get(key) or {}).get("kinds") or []):
                        kept = (atl_store.MIRROR / "diffs" / "base" / f"{key}.md").exists()   # a row queued before baselines were kept has none: diff from the last fetch
                        start = atl_store.read(f"diffs/base/{key}.md") if kept else _md_section(old_md, "Description")
                    else:
                        start = _md_section(old_md, "Description")
                        files[f"diffs/base/{key}.md"] = start
                    text = atl_compare.section_diff(start, _md_section(md, "Description"))[0]
                    files[f"diffs/{key}.md"] = f"# {key}: description since it started waiting\n{text}\n"
            n_c = len((f.get("comment") or {}).get("comments", []))
            if n_c > old.get("comments", 0):
                changes.append(f"{n_c - old.get('comments', 0)} new comment(s)")
                kinds.append("comments")
            n_a = len(f.get("attachment") or [])
            if n_a != old.get("attachments", 0):
                changes.append(f"attachments {old.get('attachments', 0)} → {n_a}")
                kinds.append("attachments")
        files[f"jira/issues/{key}.md"] = md
        touched.add(key)
        links = atl_convert.links_in(atl_jira.raw_text(i) + " ".join(r["url"] for r in remote),
                                     conf.get("scope", {}).get("jira_projects", []) or sorted(projects))
        index[key] = {"summary": f.get("summary"), "type": atl_jira._name(f.get("issuetype")), "status": atl_jira._name(f.get("status")),
                      "parent": parents.get(key), "updated": f.get("updated"), "hash": atl_store.digest(md), "remote": remote,
                      "pages": sorted(links["pages"]), "tiny": sorted(links["tiny"]),
                      "comments": len((f.get("comment") or {}).get("comments", [])), "attachments": len(f.get("attachment") or []),
                      "read_at": i.get("_read_at")}
        if changes:   # an update that changed none of the watched fields (e.g. a rank or watcher change) is not queued
            found.append((key, {"summary": f.get("summary"), "type": index[key]["type"], "status": index[key]["status"],
                                "updated": (f.get("updated") or "")[:16], "card": card_of(key, index, conf), "filter": fid,
                                "changes": changes, "kinds": kinds,
                                "comments_base": old.get("comments", 0) if old else index[key]["comments"],   # new_comments counts from here (_merge)
                                "new_comments": max(0, index[key]["comments"] - old.get("comments", 0)) if old else 0}))
    s.setdefault("jira", {})["failed"] = failed
    s["jira"]["coverage"] = {"body": "issue `updated` window", "comments": "issue `updated` window (a comment moves it)", "attachments": "issue `updated` window (an attachment moves it; files are not downloaded)"}
    if persist:
        persist(found)
    atl_store.commit("jira", files, {k: index[k] for k in touched})
    if not failed:   # every search read to the end and every issue saved: the next run may trust these selections and skip the older-issue fetch
        s["roots"].update(learned)
    return found


# ------------------------------------------------------------------ the check
def record_runs(runs):
    """Write each filter's last_run and last_counts into the settings. The file is read again first and only those two fields change, so an edit made while the pull ran is kept.
    A filter whose query was edited meanwhile is left alone: its next run starts fresh.
    Under the state's lock (state.lock): the daily backup reads these checkpoints, the waiting list and the indexes under the same locks, so a copy
    never holds a checkpoint newer than its waiting list (tools/backup.py, pull_state_snapshot)."""
    with atl_client.config_lock():
        cur = atl_client.load_config()
        byid = {f["id"]: f for f in cur.get("filters", [])}
        changed = False
        for fid, (value, stamp, counts) in runs.items():
            f = byid.get(fid)
            if f and f.get("value") == value:
                f["last_run"], f["last_counts"] = stamp, counts
                changed = True
        if changed:
            atl_client.save_config(cur)


STUCK_RUNS = 3   # an item that failed this many runs in a row stops holding the checkpoint (2026-12-29 bug hunt, S1); it is still named and retried every run
OWN = ("failed", "failing", "coverage", "calls", "status", "last_fetch", "last_error")   # the fields of s[product] a fetch writes; another step's (last_digest) are kept


def _save_merged(s, change, tries=3):
    """save_state(s); when another step saved meanwhile (StateConflict), read its save, apply this step's own change to it again and retry.
    s is updated in place, so the product functions holding it go on with the merged copy (2026-12-29 bug hunt, M2)."""
    for attempt in range(tries):
        try:
            return save_state(s)
        except StateConflict:
            if attempt == tries - 1:
                raise
            fresh = load_state()
            change(fresh)
            s.clear()
            s.update(fresh)


def _own(s, typ):
    """This fetch's own fields of one product, to put on top of another step's save (_save_merged)."""
    mine = {k: json.loads(json.dumps(s[typ][k])) for k in OWN if k in s.get(typ, {})}
    roots = json.loads(json.dumps(s.get("roots", {}))) if typ == "jira" else None

    def put(st):
        t = st.setdefault(typ, {})
        for k in OWN:
            if k in mine:
                t[k] = mine[k]
            else:
                t.pop(k, None)
        if roots is not None:
            st["roots"] = roots
    return put


def check(conf, log=print):
    """Fetch what changed under the active filters; queue it. Returns {"confluence": [...], "jira": [...]} rows found.

    A product's checkpoint (each filter's last_run and the product's last_fetch) moves to this run's start only when the whole run completed: every
    search read to its last page, no page or issue failed. Otherwise the checkpoint stays, the items that were fetched are kept and queued, and
    s[product]["status"] says "incomplete" with the reason, so the next run covers the same window again. Nothing is reported up to date after a cap or failure.
    One exception, so one bad item cannot hold a product for good: an item that failed STUCK_RUNS runs in a row is "stuck". It no longer holds the
    checkpoint, it is named in status["stuck"] and in coverage_lines, and it is fetched again by its key on every run until it reads.
    Another step saving the state meanwhile (a skip, a done, the site's marks) is merged, not a failure (_save_merged); a conflict that keeps
    coming, or a lock that is not released, makes this product's run incomplete and the next product still runs."""
    import buildlock
    s = load_state()
    start = now()
    fl = filters(conf)
    active = {t: [f for f in fl if f.get("active") and f["type"] == t] for t in ("confluence", "jira")}
    got = {"confluence": [], "jira": []}
    runs = {}
    for typ, fn in (("confluence", check_confluence), ("jira", check_jira)):
        s.setdefault(typ, {})
        before = s[typ].get("failing") or {}
        retry = sorted(before)   # failed last run: read again by key, so a stuck item is retried after the window has moved past it

        def persist(rows, typ=typ):
            queue(s, typ, rows)
            put = _own(s, typ)
            _save_merged(s, lambda st: (put(st), queue(st, typ, rows)))
        try:
            c = atl_client.connect(typ)
            got[typ] = fn(c, conf, active[typ], s, log, cutoff=start, persist=persist, retry=retry)
            s[typ]["calls"] = c.calls
            failed = s[typ].get("failed") or {}
            failing = {k: {"runs": before.get(k, {}).get("runs", 0) + 1, "first": before.get(k, {}).get("first", start), "error": failed[k]} for k in failed}
            s[typ]["failing"] = failing
            holding = sorted(k for k in failed if failing[k]["runs"] < STUCK_RUNS)
            stuck = {k: failing[k] for k in sorted(failed) if failing[k]["runs"] >= STUCK_RUNS}
            reason = f"{len(holding)} item(s) could not be read: {', '.join(holding[:5])}" if holding else ""
        except atl_client.AtlassianError as exc:
            log(f"{typ.title()} incomplete: {exc}")
            got[typ], reason, stuck = [], str(exc)[:300], {}
        except (StateConflict, buildlock.LockTimeout) as exc:   # another step kept saving, or held the state lock: this product only
            log(f"{typ.title()} incomplete: {exc}")
            s.clear()
            s.update(load_state())
            got[typ], reason, stuck = [], f"another step kept saving the pull state meanwhile ({exc})"[:300], {}
        queue(s, typ, got[typ])
        s[typ]["status"] = {"at": start, "complete": not reason, "reason": reason, "cutoff": start,
                            "since": min([f.get("last_run") or "" for f in active[typ]] or [""]), "found": len(got[typ]), "stuck": stuck}
        if stuck:
            log(f"{typ.title()}: {len(stuck)} item(s) failed {STUCK_RUNS} runs in a row and no longer hold the checkpoint; each is tried again every run: "
                + ", ".join(f"{k} ({v['error'][:60]})" for k, v in list(stuck.items())[:5]))
        if reason:
            s[typ]["last_error"] = {"at": start, "message": reason}   # the site tells a failed or partial fetch from a finished pull
            log(f"{typ.title()}: INCOMPLETE ({reason}). The checkpoint did not move; the next pull covers the same window again.")
        else:
            s[typ]["last_fetch"] = start
            s[typ].pop("last_error", None)
            for f in active[typ]:
                mine = [r for _, r in got[typ] if r.get("filter") == f["id"]]
                runs[f["id"]] = (f["value"], start,
                                 {"new": sum(1 for r in mine if r.get("kind") == "new" or "new" in r.get("kinds", [])),
                                  "changed": sum(1 for r in mine if r.get("kind") == "changed" or (r.get("kinds") and "new" not in r["kinds"]))})
        put, rows = _own(s, typ), got[typ]
        try:
            _save_merged(s, lambda st: (put(st), queue(st, typ, rows)))   # fetched rows are durable before the next product or the settings are touched
        except (StateConflict, buildlock.LockTimeout) as exc:
            log(f"{typ.title()}: the result could not be saved ({exc}). The checkpoint did not move; the next pull covers the same window again.")
            runs = {k: v for k, v in runs.items() if k not in {f["id"] for f in active[typ]}}
            s.clear()
            s.update(load_state())
    if runs:
        record_runs(runs)
    return got


def coverage_lines(s):
    """Per product: complete up to what cutoff, or incomplete and why; then what each kind of change was checked by. After an incomplete run nothing is called checked."""
    out = []
    for typ in ("jira", "confluence"):
        st = s.get(typ, {}).get("status")
        cov = s.get(typ, {}).get("coverage") or {}
        if not st:
            out.append(f"{typ.title()}: no run recorded yet")
        elif st["complete"]:
            out.append(f"{typ.title()}: complete, read {st.get('since', '').replace('T', ' ') or 'the first window'} to {st['cutoff'].replace('T', ' ')} ({st['found']} item(s) found)")
            out.append("   checked by: " + "; ".join(f"{k} {v}" for k, v in cov.items()))
        else:
            out.append(f"{typ.title()}: INCOMPLETE at {st['at'].replace('T', ' ')}: {st['reason']}")
            out.append("   body, comments and attachments: not established by this run")
        if st and st.get("stuck"):
            out.append(f"   stuck: {len(st['stuck'])} item(s) failed {STUCK_RUNS} runs in a row; they no longer hold the checkpoint and are tried again every run: "
                       + ", ".join(f"{k} ({v.get('error', '')[:80]})" for k, v in list(st["stuck"].items())[:5]))
    return out


def row_sig(row):
    """A short fingerprint of one waiting row as it is now. A later change merged into the row (queue, _merge) gives another one."""
    return hashlib.sha256(json.dumps(row, sort_keys=True, ensure_ascii=False, default=str).encode("utf-8")).hexdigest()[:16]


def mark_digested(ids, source=None, expect=None):
    """Clear items from the waiting list; a page's digested version becomes the base its next diff starts from. Returns the keys cleared.
    expect ({key: row_sig(row)}): the rows as a packet, a preview or a review showed them. With it, a row that expect does not name, or that
    is different now (a later fetch merged a newer change into it), stays waiting. Reading, checking and saving are one step: save_state
    refuses a save over one this step did not read (StateConflict), so a change merged in between is never cleared unseen."""
    s = load_state()
    done = []
    for src in ("confluence", "jira"):
        if source and source != src:
            continue
        before = len(done)
        for k in list(s["pending"][src]):
            if ids == ["--all"] or k in ids:
                if expect is not None and expect.get(k) != row_sig(s["pending"][src][k]):
                    continue
                row = s["pending"][src].pop(k)
                if src == "confluence" and row.get("version"):
                    s["base"][k] = row["version"]
                done.append(k)
        if len(done) > before:   # this product's rows were cleared (not only the other product's)
            s[src]["last_digest"] = now()
    save_state(s)
    return done
