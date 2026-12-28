"""Jira reads: JQL search, saved filters, a Feature with all its children, issues as Markdown, a mirror sync (MANTIS-IMP-087). Stdlib only.

Used by tools/atl.py. Every call is a GET through atl_client. Search uses /rest/api/2/search/jql,
which returns descriptions and comments as wiki text (far smaller than v3's document JSON). Only the
fields Mantis uses are requested; custom fields are named in mantis/config/atlassian.json.
Children are found level by level with `parent in (...)`, 50 keys a query, so a Feature holding
Features holding stories is walked to the bottom in a handful of calls.
"""
import json, sys

from atlassian import atl_store
from atlassian import atl_convert
from atlassian.atl_client import AtlassianError, SearchIncomplete   # SearchIncomplete is re-exported: callers say atl_jira.SearchIncomplete

sys.dont_write_bytecode = True
BASE_FIELDS = ["summary", "status", "issuetype", "priority", "assignee", "reporter", "parent", "labels", "components",
               "fixVersions", "created", "updated", "duedate", "resolution", "description", "comment", "issuelinks",
               "subtasks", "attachment"]
MAX_ISSUES = 3000


def field_map(c):
    """Custom field id -> name, fetched once and kept in the mirror."""
    cached = atl_store.read("jira/fields.json")
    if cached:
        return json.loads(cached)
    names = {f["id"]: f["name"] for f in c.get("/rest/api/2/field")}
    atl_store.write("jira/fields.json", json.dumps(names, indent=1, ensure_ascii=False))
    return names


def search(c, jql, fields, limit=MAX_ISSUES, strict=False):
    """Every issue the query matches, page by page. With strict=True a cap or a stalled cursor raises SearchIncomplete instead of returning a short list.
    Each issue gets "_read_at", taken before the request that returned it: the index entry's read_at (atl_store._stale).
    A page that adds no issue while the cursor stays open (an empty page, or a page read before) ends the search: strict raises SearchIncomplete,
    the others return what was read. Without that a stalled cursor was read for ever."""
    out, token, keys = [], None, set()
    while True:
        if len(out) >= limit:
            if strict and token:
                raise SearchIncomplete(f"search stopped at {limit} issues with more pages left: {jql[:120]}")
            break
        params = {"jql": jql, "fields": ",".join(fields), "maxResults": 100}
        if token:
            params["nextPageToken"] = token
        read_at = atl_store.read_time()
        data = c.get("/rest/api/2/search/jql", params)
        got = data.get("issues", [])
        for i in got:
            if isinstance(i, dict):
                i.setdefault("_read_at", read_at)
        fresh = [i for i in got if not (isinstance(i, dict) and i.get("key") in keys)]   # a repeated page adds no issue twice
        keys.update(i.get("key") for i in got if isinstance(i, dict))
        out += fresh
        token = data.get("nextPageToken")
        if not token or data.get("isLast"):
            break
        if not fresh:   # a stalled cursor: reading on would repeat pages for ever
            if strict:
                raise SearchIncomplete(f"the search returned {'an empty page' if not got else 'only issues it had already read'} with more pages announced: {jql[:120]}")
            break
    return out if strict else out[:limit]


def epoch_ms(stamp, margin_minutes=0):
    """A local stamp 'YYYY-MM-DDTHH:MM' as epoch milliseconds, minus a margin. JQL reads a plain date string in the Jira user's time zone, which is not this computer's; epoch milliseconds mean the same instant everywhere."""
    from datetime import datetime, timedelta
    return int((datetime.strptime(stamp, "%Y-%m-%dT%H:%M") - timedelta(minutes=margin_minutes)).astimezone().timestamp() * 1000)


def resolve(cfg, name_or_jql):
    """A saved query name (config 'jira_queries'), a filter ID, or JQL as given."""
    q = cfg.get("jira_queries", {}).get(name_or_jql, name_or_jql)
    return q


def jql_for(c, q):
    if isinstance(q, dict) and q.get("filter_id"):
        return c.get(f"/rest/api/2/filter/{q['filter_id']}")["jql"]
    if str(q).isdigit():
        return c.get(f"/rest/api/2/filter/{q}")["jql"]
    return q if isinstance(q, str) else q.get("jql", "")


def favourite_filters(c):
    return [{"id": f["id"], "name": f["name"], "jql": f.get("jql", "")} for f in c.get("/rest/api/2/filter/favourite")]


def _name(v):
    if isinstance(v, dict):
        return v.get("displayName") or v.get("name") or v.get("value") or v.get("key") or ""
    if isinstance(v, list):
        return ", ".join(filter(None, (_name(x) for x in v)))
    return "" if v is None else str(v)


def with_children(c, roots, fields):
    """The root issues plus every descendant, walked level by level."""
    seen = {i["key"]: i for i in roots}
    level = list(seen)
    while level and len(seen) < MAX_ISSUES:
        nxt = []
        for k in range(0, len(level), 50):
            batch = ",".join(level[k:k + 50])
            for i in search(c, f"parent in ({batch})", fields):
                if i["key"] not in seen:
                    seen[i["key"]] = i
                    nxt.append(i["key"])
        level = nxt
    return list(seen.values())


def remote_pages(c, key):
    """Confluence pages linked to an issue (the 'mentioned in' and 'linked pages' panel)."""
    out = []
    for r in c.get(f"/rest/api/2/issue/{key}/remotelink"):
        url, title = r.get("object", {}).get("url", ""), r.get("object", {}).get("title", "")
        if "confluence" in (r.get("application", {}).get("type") or "") or "/wiki/" in url:
            out.append({"title": title, "url": url})
    return out


def index_entry(issue, md, remote, projects):
    """What the local index keeps about one issue: enough for the Jira tab and for finding what changed. Used by the sync and by `atl.py issue`."""
    from atlassian import atl_store
    f = issue["fields"]
    links = atl_convert.links_in(raw_text(issue) + " ".join(r["url"] for r in remote), projects)
    return {"summary": f.get("summary"), "type": _name(f.get("issuetype")), "status": _name(f.get("status")),
            "parent": (f.get("parent") or {}).get("key"), "updated": f.get("updated"), "hash": atl_store.digest(md),
            "remote": remote, "pages": sorted(links["pages"]), "tiny": sorted(links["tiny"]),
            "comments": len((f.get("comment") or {}).get("comments", [])), "attachments": len(f.get("attachment") or []),
            "read_at": issue.get("_read_at")}


def render(issue, names, custom, remote=()):
    f = issue["fields"]
    parent = f.get("parent") or {}
    head = [f"# {issue['key']}: {f.get('summary', '')}", ""]
    rows = [("Type", _name(f.get("issuetype"))), ("Status", _name(f.get("status"))), ("Priority", _name(f.get("priority"))),
            ("Assignee", _name(f.get("assignee")) or "Unassigned"), ("Reporter", _name(f.get("reporter"))),
            ("Parent", f"{parent.get('key')} {parent.get('fields', {}).get('summary', '')}" if parent else ""),
            ("Labels", _name(f.get("labels"))), ("Components", _name(f.get("components"))), ("Fix versions", _name(f.get("fixVersions"))),
            ("Created", (f.get("created") or "")[:10]), ("Updated", (f.get("updated") or "")[:10]), ("Due", f.get("duedate") or ""),
            ("Resolution", _name(f.get("resolution")))]
    rows += [(names.get(fid, fid), _name(f.get(fid))) for fid in custom]
    head += [f"- {k}: {v}" for k, v in rows if v]
    body = ["", "## Description", "", atl_convert.jira_to_md(f.get("description")) or "(none)"]
    links = f.get("issuelinks") or []
    if links:
        body += ["", "## Linked issues"]
        for l in links:
            other = l.get("outwardIssue") or l.get("inwardIssue") or {}
            rel = l["type"]["outward"] if "outwardIssue" in l else l["type"]["inward"]
            body.append(f"- {rel} {other.get('key')}: {other.get('fields', {}).get('summary', '')} [{_name(other.get('fields', {}).get('status'))}]")
    if remote:
        body += ["", "## Confluence pages"] + [f"- {r['title']}: {r['url']}" for r in remote]
    att = f.get("attachment") or []
    if att:
        body += ["", "## Attachments"] + [f"- {a['filename']} ({a.get('mimeType', '')}, {a.get('size', 0) // 1024} KB)" for a in att]
    comments = (f.get("comment") or {}).get("comments", [])
    if comments:
        body += ["", f"## Comments ({len(comments)})"]
        body += [f"\n**{_name(k.get('author'))}, {k.get('created', '')[:10]}:** {atl_convert.jira_to_md(k.get('body'))}" for k in comments]
    return "\n".join(head + body) + "\n"


def raw_text(issue):
    f = issue["fields"]
    return (f.get("description") or "") + "\n" + "\n".join(k.get("body", "") for k in (f.get("comment") or {}).get("comments", []))


def full_comments(c, issue):
    """Search returns a capped comment list; fetch every comment, page by page, when there are more. A page that adds nothing before the
    total is reached raises SearchIncomplete (the issue is then listed as failed and read again next run), never a short list: the newest
    comments come last, so a cut list would hide exactly those."""
    cm = issue["fields"].get("comment") or {}
    if cm.get("total", 0) > len(cm.get("comments", [])):
        got, total = [], None
        while total is None or len(got) < total:
            data = c.get(f"/rest/api/2/issue/{issue['key']}/comment", {"startAt": len(got), "maxResults": 100})
            page, total = data.get("comments", []), int(data.get("total", 0))
            if not page and len(got) < total:
                raise SearchIncomplete(f"comments of {issue['key']}: {len(got)} of {total} read, then an empty page")
            got += page
        issue["fields"]["comment"] = {"comments": got, "total": total}
