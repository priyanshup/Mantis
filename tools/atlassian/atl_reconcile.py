"""Full-inventory reconciliation: what Jira and Confluence hold within the approved scope, against what Mantis has fetched, queued and mapped. Read-only unless --fetch.

    python tools/atl.py reconcile                      list every item in scope from the start (no time window), compare, store the inventory; fetches nothing
    python tools/atl.py reconcile --fetch              also fetch what is missing or changed, in scope only, through the pull's own code; it waits for digest approval
    python tools/atl.py reconcile --list <flag> [--product jira|confluence] [--page N]     one flag's items, 25 a page, from the stored inventory (no network)

Scope. Jira: the active Jira filters (their query, then the children of what it selects, in the configured projects), the same set the daily pull reads.
Confluence: the pages under the active Confluence filters are in scope; the rest of each configured space is listed and counted as "outside the filters" and
is never fetched here: widening what the pull reads is the owner's decision. Nothing outside the configured projects and spaces is listed.

A run is "complete" only when every search was read to its last page. A failed or capped search makes the report incomplete and the stored inventory keeps
its earlier content. An item that stops appearing is flagged "not seen now", never treated as deleted: it can be a permission change or a search delay.

Three questions, answered separately (an item can carry several flags; totals are of unique items, never a sum of the filters):
    Inventory (is everything listed?)    searches read to their last page; discovered; never_discovered (not in the last inventory, not in the mirror);
                                         not_fetched (discovered earlier, still not in the mirror); not_seen_now (known before, absent now: access or
                                         deletion is uncertain, nothing is removed); outside_filters (in a configured space, under no active filter)
    Freshness (is what we hold current?) current = fetched and matching the remote; stale = the body differs (Jira `updated`, page version);
                                         stale_comments / stale_attachments = the comment or attachment list differs from the one fetched (compared on
                                         their own, not through the parent's timestamp); failed = could not be read; excluded = kept out on purpose
    Digestion (what does Mantis do with it?) awaiting_digest = fetched and waiting on the pull's list for the owner's approval; unmapped = no card owns
                                         it (Jira) or no card matches its text (Confluence). Nothing here digests or maps.
    inaccessible      pages known from Jira links that could not be read, or live in a space outside the configured scope (never counted as covered)
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
from datetime import datetime

from atlassian import atl_client, atl_compare, atl_confluence, atl_jira, atl_store, atl_updates

INVENTORY = "inventory.json"
PAGE = 25
FLAGS = ("never_discovered", "not_fetched", "stale", "stale_comments", "stale_attachments", "awaiting_digest", "unmapped", "excluded", "failed",
         "not_seen_now", "outside_filters", "inaccessible", "search_gap")
LIST_FIELDS = ["summary", "updated", "parent", "status", "issuetype", "comment", "attachment"]
GAPS = {"never_discovered", "not_fetched", "stale", "stale_comments", "stale_attachments"}


def load():
    try:
        return json.loads(atl_store.read(INVENTORY) or "{}")
    except ValueError:
        return {}


# ------------------------------------------------------------------ what the sites hold now
def jira_remote(c, conf, flts):
    """({key: {"updated", "summary", "type", "status", "parent", "comments", "attachments", "filters": [ids]}}, {filter id: unique keys it selects}). Every search is strict: a cap raises."""
    projects = sorted(conf.get("scope", {}).get("jira_projects", []))
    found, selected = {}, {}
    for f in flts:
        jql = atl_updates.without_order(atl_jira.jql_for(c, f["value"]))
        level = {}
        for i in atl_jira.search(c, jql, LIST_FIELDS, strict=True):
            level[i["key"]] = i
        mine = dict(level)
        while level and projects:   # children at any depth, in the configured projects (what the daily pull reads)
            nxt = {}
            keys = sorted(level)
            for k in range(0, len(keys), 50):
                for i in atl_jira.search(c, f'parent in ({",".join(keys[k:k + 50])}) AND project in ({",".join(projects)})', LIST_FIELDS, strict=True):
                    if i["key"] not in mine:
                        nxt[i["key"]] = mine[i["key"]] = i
            level = nxt
        selected[f["id"]] = sorted(mine)
        for key, i in mine.items():
            fl = i["fields"]
            row = found.setdefault(key, {"updated": fl.get("updated"), "summary": fl.get("summary"), "type": atl_jira._name(fl.get("issuetype")),
                                         "status": atl_jira._name(fl.get("status")), "parent": (fl.get("parent") or {}).get("key"), "filters": [],
                                         "comments": (fl.get("comment") or {}).get("total", len((fl.get("comment") or {}).get("comments", []))),
                                         "attachments": len(fl.get("attachment") or [])})
            row["filters"].append(f["id"])
    return found, selected


def _sigs(rows, kind):
    """{page id: sig} for the comments or attachments of pages, from the space-wide search (containers that are not pages are not covered)."""
    by = {}
    for x in rows:
        cont = x.get("container") or {}
        if cont.get("type") == "page":
            by.setdefault(cont["id"], []).append(x)
    return {pid: atl_confluence.sig(v) for pid, v in by.items()}


def confluence_remote(c, conf, flts):
    """({page id: {"title", "version", "when", "space", "comment_sig", "attachment_sig", "filters": [ids]}}, {filter id: ids it selects}).
    Whole configured spaces (pages, then every comment and every attachment, each read to its last page), then the filter selections."""
    spaces = conf.get("scope", {}).get("confluence_spaces", [])
    found, csig, asig = {}, {}, {}
    for sp in spaces:
        for x in atl_updates._search(c, f'space = "{sp}" and type = page'):
            found[x["id"]] = {"title": x.get("title", ""), "version": x.get("version", {}).get("number"),
                              "when": (x.get("version", {}).get("when") or "")[:16], "space": sp, "filters": []}
        csig.update(_sigs(atl_updates._search(c, f'space = "{sp}" and type = comment', "version,container"), "comment"))
        asig.update(_sigs(atl_updates._search(c, f'space = "{sp}" and type = attachment', "version,container"), "attachment"))
    selected = {}
    for f in flts:
        ids = [x["id"] for x in atl_updates._search(c, atl_updates.page_cql(f["value"]))]
        selected[f["id"]] = sorted(ids)
        for pid in ids:
            found.setdefault(pid, {"title": "", "version": None, "when": "", "space": "", "filters": []})["filters"].append(f["id"])
    for pid, r in found.items():
        r["comment_sig"], r["attachment_sig"] = csig.get(pid, ""), asig.get(pid, "")
    return found, selected


def clock_check(c):
    """True when the newest page's own UTC minute, used as a CQL window start, still selects it: the proof that the window string is read as UTC."""
    d = c.get("/rest/api/content/search", {"cql": "type = page order by lastmodified desc", "limit": 1, "expand": "version"})
    r = (d.get("results") or [None])[0]
    if not r:
        return True
    stamp = (r["version"]["when"] or "")[:16].replace("T", " ").replace("-", "/")
    got = c.get("/rest/api/content/search", {"cql": f'id = {r["id"]} and lastmodified >= "{stamp}"', "limit": 1})
    return bool(got.get("results"))


# ------------------------------------------------------------------ comparing
def classify_jira(remote, prior_keys, index, state, conf):
    """({key: [flags]}, [keys known before and absent now]). Body freshness is Jira's `updated`; comments and attachments are also compared by count, independently of it."""
    pending = set(state.get("pending", {}).get("jira", {}))
    failed = set(state.get("jira", {}).get("failed") or {})
    skipped = set(conf.get("jira_skip", []))
    parents = {k: v.get("parent") for k, v in index.items()}
    parents.update({k: r["parent"] for k, r in remote.items()})
    out = {}
    for key, r in remote.items():
        fl, e = [], index.get(key)
        if key in failed:
            fl.append("failed")
        if e is None:
            fl.append("not_fetched" if key in prior_keys else "never_discovered")
        else:
            if e.get("updated") != r["updated"]:
                fl.append("stale")
            if "comments" in e and r.get("comments") is not None and e["comments"] != r["comments"]:
                fl.append("stale_comments")
            if "attachments" in e and r.get("attachments") is not None and e["attachments"] != r["attachments"]:
                fl.append("stale_attachments")
        if key in pending:
            fl.append("awaiting_digest")
        elif e is not None and not atl_updates.card_of(key, index, conf):
            fl.append("unmapped")
        if atl_updates.filter_of(key, parents, {"skip": skipped}):
            fl.append("excluded")
        out[key] = fl
    gone = sorted(k for k in prior_keys if k not in remote)
    return out, gone


def exclusion_reason(pid, title, conf, mine):
    skip = [t for t in conf.get("skip_titles", []) if t.lower() in (title or "").lower()]
    if skip:
        return f"title contains skip_titles '{skip[0]}'"
    if pid in mine:
        return "published from Mantis (the owner's own page)"
    return ""


def classify_confluence(remote, prior_ids, index, state, conf, digests, known_gap=()):
    """({page id: [flags]}, [ids known before and absent now], {page id: reason it is excluded}). Freshness compares the page version and the comment and attachment fingerprints
    with the ones stored when the page was last fetched; a page a digest holds is still compared with the mirror, so present never means current.
    known_gap: pages where the space-wide comment or attachment search omits items the page's own listing returns (found when a fetch could not close the difference). Their
    fingerprints cannot be compared with the search, so they are flagged search_gap, not stale, and every fetching reconcile reads them from the page listing again."""
    pending = set(state.get("pending", {}).get("confluence", {}))
    failed = set(state.get("confluence", {}).get("failed") or {})
    owners = atl_compare.page_owners(digests)
    mine = atl_compare.ours()
    terms = atl_updates.roadmap_terms()
    out, reasons = {}, {}
    for pid, r in remote.items():
        fl, e = [], index.get(pid, {})
        title = (r["title"] or e.get("title") or "")
        if not r["filters"]:
            fl.append("outside_filters")
        if pid in failed or e.get("kind") in ("no access", "unreadable"):
            fl.append("failed")
        why = exclusion_reason(pid, title, conf, mine)
        if why:
            fl.append("excluded")
            reasons[pid] = why
        elif r["filters"]:
            if pid not in index or not atl_store.read(f"confluence/pages/{pid}.md"):
                if e.get("kind") not in ("no access", "unreadable", "out of scope"):
                    fl.append("not_fetched" if pid in prior_ids else "never_discovered")
            else:
                if e.get("version") != r["version"]:
                    fl.append("stale")
                differs = [k for k, f in (("comment_sig", "stale_comments"), ("attachment_sig", "stale_attachments")) if e.get(k, "") != r.get(k, "")]
                if pid in known_gap and differs:
                    fl.append("search_gap")
                else:
                    fl += [{"comment_sig": "stale_comments", "attachment_sig": "stale_attachments"}[k] for k in differs]
        if pid in pending:
            fl.append("awaiting_digest")
        elif r["filters"] and not why and e.get("kind") == "content" and pid not in owners and \
                not atl_updates.relevance(atl_store.read(f"confluence/pages/{pid}.md"), title, terms):
            fl.append("unmapped")
        out[pid] = fl
    gone = sorted(p for p in prior_ids if p not in remote)
    return out, gone, reasons


def inaccessible(index, remote):
    """{page id: why} for pages known from Jira links that could not be read, or sit outside the configured spaces. Never counted as covered."""
    return {p: f"{e.get('kind')}: {e.get('title') or p}" for p, e in index.items()
            if not p.startswith("_") and p not in remote and e.get("kind") in ("no access", "unreadable", "out of scope")}


def counts(flags, remote, selected, gone, index=None):
    """Unique totals. The filters overlap, so `by_filter` is shown beside the unique total and never added up."""
    n = {f: sum(1 for v in flags.values() if f in v) for f in FLAGS if f not in ("not_seen_now", "inaccessible")}
    n["not_seen_now"] = len(gone)
    n["discovered"] = len(remote)
    n["fetched"] = sum(1 for k in remote if k in (index or {}))
    n["current"] = sum(1 for k, v in flags.items() if k in (index or {}) and not set(v) & (GAPS | {"failed", "excluded", "outside_filters"}))
    n["by_filter"] = {fid: len(keys) for fid, keys in selected.items()}
    n["sum_of_filters"] = sum(len(k) for k in selected.values())
    return n


# ------------------------------------------------------------------ the run
def _classify(typ, remote, prior, index, state, conf, digests, gap=()):
    if typ == "jira":
        flags, gone = classify_jira(remote, prior, index, state, conf)
        return flags, gone, {}
    return classify_confluence(remote, prior, index, state, conf, digests, gap)


def run(conf, fetch=False, log=print):
    """Reconcile both products. Returns the inventory dict that was stored. fetch=True fetches in-scope missing or changed items (queued for digest approval)."""
    inv, started = load(), atl_updates.now()
    state = atl_updates.load_state()
    flts = atl_updates.filters(conf)
    act = {t: [f for f in flts if f.get("active") and f["type"] == t] for t in ("jira", "confluence")}
    out = {"at": started, "scope": {"jira_projects": conf.get("scope", {}).get("jira_projects", []),
                                    "confluence_spaces": conf.get("scope", {}).get("confluence_spaces", []),
                                    "jira_filters": {f["id"]: f["value"] for f in act["jira"]},
                                    "confluence_filters": {f["id"]: f["value"] for f in act["confluence"]}}}
    digests = atl_compare.load_digests()
    for typ in ("jira", "confluence"):
        prior = inv.get(typ, {})
        try:
            c = atl_client.connect(typ)
            remote, selected = (jira_remote if typ == "jira" else confluence_remote)(c, conf, act[typ])
            if typ == "confluence":
                out["confluence_clock_ok"] = clock_check(c)
            index = atl_store.load_index(typ)
            gap = set((prior.get("lists") or {}).get("search_gap", []))
            flags, gone, reasons = _classify(typ, remote, set(prior.get("seen", {})), index, state, conf, digests, gap)
            seen = {k: (r["updated"] if typ == "jira" else r["version"]) for k, r in remote.items()}
            todo = sorted(k for k, v in flags.items() if set(v) & GAPS and not set(v) & {"excluded", "outside_filters", "failed"})
            if fetch:
                todo = sorted(set(todo) | {k for k in gap if k in flags and "excluded" not in flags[k]})   # a known search gap is read from the page listing every time
            this_run = {"fetch": bool(fetch), "new": sum(1 for k in todo if set(flags[k]) & {"never_discovered", "not_fetched"}),
                        "refresh": sum(1 for k in todo if set(flags[k]) & {"stale", "stale_comments", "stale_attachments"}), "fetched": 0}
            if fetch and todo:
                log(f"{typ.title()}: fetching {len(todo)} missing or out-of-date item(s) in scope.")
                fetch_missing(typ, c, conf, act[typ], state, todo, remote, log)
                index, state = atl_store.load_index(typ), atl_updates.load_state()
                flags, gone, reasons = _classify(typ, remote, set(seen), index, state, conf, digests, gap)
                gap |= {k for k in todo if set(flags[k]) & {"stale_comments", "stale_attachments"}}   # fetched from the page's own listing and still different: the search is what is incomplete
                flags, gone, reasons = _classify(typ, remote, set(seen), index, state, conf, digests, gap)
                this_run["fetched"] = sum(1 for k in todo if not set(flags[k]) & GAPS)
            out[typ] = {"complete": True, "reason": "", "calls": c.calls, "seen": seen, "counts": counts(flags, remote, selected, gone, index), "this_run": this_run,
                        "lists": {f: sorted(k for k, v in flags.items() if f in v) for f in FLAGS if f not in ("not_seen_now", "inaccessible")} | {"not_seen_now": gone},
                        "titles": {k: (r.get("summary") or r.get("title") or "")[:90] for k, r in remote.items()}, "reasons": reasons}
            if typ == "confluence":
                dead = inaccessible(index, remote)
                out[typ]["lists"]["inaccessible"] = sorted(dead)
                out[typ]["counts"]["inaccessible"] = len(dead)
                out[typ]["titles"].update({p: why[:90] for p, why in dead.items()})
        except atl_client.AtlassianError as exc:   # SearchIncomplete is one: the report says incomplete and the earlier inventory stays
            out[typ] = dict(prior, complete=False, reason=str(exc)[:300], attempted=started)
            log(f"{typ.title()}: INCOMPLETE ({exc}). The stored inventory is kept as it was.")
    atl_store.write(INVENTORY, json.dumps(out, indent=1, ensure_ascii=False))
    return out


def fetch_missing(typ, c, conf, flts, state, todo, remote, log):
    """Fetch through the pull's own functions, so rows are queued and indexed exactly as a pull would; checkpoints are not touched."""
    persist = lambda rows: (atl_updates.queue(state, typ, rows), atl_updates.save_state(state))
    if typ == "jira":
        atl_updates.check_jira(c, conf, flts, state, log, persist=persist, only_keys=todo)
    else:
        member = {p: remote[p]["filters"][0] for p in todo if remote[p]["filters"]}
        atl_updates.check_confluence(c, conf, flts, state, log, persist=persist, only_ids=member)
    atl_updates.save_state(state)


# ------------------------------------------------------------------ reading it back
COVERAGE = {"jira": ("body", "Jira `updated` (a comment or an attachment moves it: no counter-example in 1,213 issues checked on 2026-12-16); reconcile also compares the stored fields"),
            "confluence": ("body", "page version")}


def summary_lines(inv):
    """The report, in three parts per product (inventory, freshness, digestion), then what each kind of change is checked by. Read from the stored inventory."""
    L = [f"Reconciliation at {inv.get('at', '?').replace('T', ' ')}. Scope: Jira projects {inv['scope']['jira_projects']}, Confluence spaces {inv['scope']['confluence_spaces']}."]
    for typ in ("jira", "confluence"):
        d = inv.get(typ)
        if not d:
            L.append(f"{typ.title()}: not reconciled")
            continue
        if not d.get("complete"):
            L.append(f"{typ.title()}: INCOMPLETE: {d.get('reason')}. Earlier inventory kept; nothing below is current.")
        n = d.get("counts")
        if not n:
            continue
        filt = ", ".join(f"{k} {v}" for k, v in n["by_filter"].items())
        t = d.get("this_run") or {}
        L.append(f"{typ.title()}")
        L.append(f"   Inventory: {'complete, every search read to its last page' if d.get('complete') else 'INCOMPLETE'}; {n['discovered']} unique item(s) listed at {inv['at'].replace('T', ' ')}; "
                 f"filters select {filt} (sum {n['sum_of_filters']} counts overlaps twice); never discovered {n.get('never_discovered', 0)}, not fetched {n.get('not_fetched', 0)}, "
                 f"not seen now {n.get('not_seen_now', 0)}" + (f", outside the filters {n.get('outside_filters', 0)}" if typ == "confluence" else ""))
        L.append(f"   Freshness: current {n['current']}; stale body {n.get('stale', 0)}, stale comments {n.get('stale_comments', 0)}, stale attachments {n.get('stale_attachments', 0)}; "
                 f"failed {n.get('failed', 0)}; excluded {n.get('excluded', 0)}" + (f"; inaccessible links {n.get('inaccessible', 0)}; search omits items on {n.get('search_gap', 0)} page(s) (read from the page listing instead)" if typ == "confluence" else ""))
        L.append(f"   This run: {t.get('new', 0)} missing and {t.get('refresh', 0)} out of date found; "
                 + (f"{t.get('fetched', 0)} fetched, {max(0, t.get('new', 0) + t.get('refresh', 0) - t.get('fetched', 0))} still open (search-gap pages are re-read on every fetch, so fetched can exceed found)" if t.get("fetch") else "nothing fetched (run with --fetch)"))
        L.append(f"   Digestion: awaiting approval {n.get('awaiting_digest', 0)}; no card {n.get('unmapped', 0)} (nothing was digested or mapped)")
    L += coverage_lines(inv)
    if "confluence_clock_ok" in inv and not inv["confluence_clock_ok"]:
        L.append("WARNING: the Confluence time check failed: its window string is not read as UTC, so the daily Confluence window can miss changes. Reconcile covers them.")
    return L


def coverage_lines(inv=None):
    """What each kind of change is checked by, and what is not covered. Said every time so a body-only check is never read as full coverage."""
    return ["Change coverage:",
            "   Jira body, comments, attachment metadata: read through the issue's `updated` (moved by all three; no counter-example for comments, two 3-5 ms edge cases for attachments in 1,213 issues on 2026-12-16), plus the stored comment and attachment counts compared in reconcile.",
            "   Confluence body: page version. Comments, replies included (checked by container: replies belong to their page): the comment search of the space by modified time, plus a fingerprint of every comment's id and version compared in reconcile (catches deletions). Attachment metadata (name, size, version): the attachment search by modified time, plus a fingerprint of id and version (a replaced file).",
            "   Attachment CONTENT is not covered: files are never downloaded or read by a pull (only metadata and version are held), so a diagram or document inside an attachment is not in Mantis.",
            "   Not supported, as counted in the CUD space on 2026-12-16: 12 comments on whiteboards, 5 attachments on comments, 1 global attachment. Not covered: items the API user cannot read (listed as inaccessible), and edits made inside the search-index delay until the next fetching reconcile (the delay is not covered, reconcile is the net). A search result never proves nothing else exists.",
            "   Search gap: on a few pages the space-wide search omits comments or attachments that the page's own listing returns. Those pages are flagged `search_gap`, and every fetching reconcile re-reads them from the page listing."]


def list_lines(inv, flag, product=None, page=1):
    """One flag's items, PAGE a page, for the product(s) that have any. Excluded items show why."""
    L = []
    for typ in ([product] if product else ["jira", "confluence"]):
        d = inv.get(typ) or {}
        items = (d.get("lists") or {}).get(flag, [])
        if not items:
            continue
        pages = max(1, -(-len(items) // PAGE))
        page = min(max(1, page), pages)
        L.append(f"{typ.title()}: {flag.replace('_', ' ')}, {len(items)} item(s), page {page} of {pages}")
        L += [f"  {k}  {(d.get('titles') or {}).get(k, '')}" + (f"  [{d['reasons'][k]}]" if flag == "excluded" and k in (d.get("reasons") or {}) else "")
              for k in items[(page - 1) * PAGE: page * PAGE]]
    return L or [f"Nothing flagged '{flag}'."]
