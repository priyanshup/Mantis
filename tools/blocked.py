"""Blocked tickets for the daily brief (MANTIS-IMP-116), read from the local Jira mirror. No model, no call to Jira, nothing written.

    python tools/blocked.py            print the blocked tickets of the cards you follow, with the evidence for each and the date the mirror was fetched
    python tools/blocked.py --json     the same as JSON (what the site's Today widget and `tasks.py context` use)

What counts as blocked, and only this:
  status   the ticket's Jira status is "Blocked".
  linked   its status is open and it carries an explicit "is blocked by <ticket>" link to a ticket that is not closed.
A ticket is never called blocked because it has been quiet: the last update is shown as a date and nothing is concluded from it. Jira has no reason field, so the
evidence is what the mirror holds: the linked blocking tickets with their status, and the last comment with its author and date. When there is neither, the
reason is "not recorded". The next action is not in Jira; it is yours, or a follow-up (`followups.py`).
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
M = ROOT / "mantis"
CLOSED = {"Done", "Cancelled", "Duplicate", "Closed", "Rejected", "Won't do"}
LINK = re.compile(r"(?m)^- is blocked by ([A-Z][A-Z0-9]+-\d+): (.*?) \[([^\]]*)\]\s*$")
FIELD = re.compile(r"(?m)^- (Assignee|Priority): (.*)$")
COMMENT = re.compile(r"(?m)^\*\*(.+?), (\d{4}-\d{2}-\d{2}):\*\* (.*)$")


def _issue(key):
    p = M / "mirror" / "jira" / "issues" / f"{key}.md"
    try:
        from atlassian import atl_store   # a share-delete read: never makes a pull's replace of this file wait
        return atl_store.read_text(p)
    except OSError:
        return ""


def _evidence(key):
    md = _issue(key)
    fields = dict(FIELD.findall(md))
    comments = COMMENT.findall(md)
    last = comments[-1] if comments else None
    return {"assignee": fields.get("Assignee", ""), "priority": fields.get("Priority", ""),
            "blockers": [{"key": k, "summary": s[:120], "status": st} for k, s, st in LINK.findall(md)],
            "last_comment": {"who": last[0], "date": last[1], "text": last[2][:200]} if last else None}


def _followed():
    try:
        return set(json.loads((M / "knowledge" / "focus.json").read_text(encoding="utf-8")).get("following", []))
    except (OSError, ValueError):
        return set()


def compute(followed_only=True):
    """{"as_of", "items": [...], "elsewhere": n}. as_of is when the mirror was last fetched from Jira, so the owner can judge how current the list is."""
    sys.path.insert(0, str(ROOT / "tools"))
    from atlassian import atl_client, atl_store, atl_updates
    idx, conf = atl_store.load_index("jira"), atl_client.load_config()
    state = atl_updates.load_state()
    follow = _followed()
    titles = {}
    try:
        for f in json.loads((M / "knowledge" / "map" / "features.json").read_text(encoding="utf-8")) + json.loads((M / "knowledge" / "map" / "topics.json").read_text(encoding="utf-8")):
            titles[f["slug"]] = f["title"]
    except (OSError, ValueError, KeyError):
        pass
    items, elsewhere = [], 0
    for key, row in idx.items():
        status = row.get("status", "")
        if status in CLOSED:
            continue
        ev = None
        if status == "Blocked":
            ev, kind = _evidence(key), "status"
        elif status != "Blocked":
            ev = _evidence(key)
            ev["blockers"] = [b for b in ev["blockers"] if b["status"] not in CLOSED]
            kind = "linked"
            if not ev["blockers"]:
                continue
        card = atl_updates.card_of(key, idx, conf) or ""
        if followed_only and card not in follow:
            elsewhere += 1
            continue
        items.append({"key": key, "summary": row.get("summary", ""), "status": status, "kind": kind, "card": card, "card_title": titles.get(card, card or "No card"),
                      "updated": (row.get("updated") or "")[:10], **ev,
                      "reason": "Linked to an open blocking ticket." if ev["blockers"] else "Not recorded in Jira (the status is Blocked; there is no reason field and no blocking link)."})
    items.sort(key=lambda i: (i["kind"] != "status", i["card_title"], i["key"]))
    fetched = max(state.get("jira", {}).get("last_fetch", ""), "")
    return {"as_of": fetched, "items": items, "elsewhere": elsewhere}


def split(data):
    """(blocked by status, linked to a ticket that is itself Blocked, other linked). The last group is a dependency chain, not a problem to raise today: it is only counted."""
    st = [i for i in data["items"] if i["kind"] == "status"]
    chain = [i for i in data["items"] if i["kind"] == "linked" and any(b["status"] == "Blocked" for b in i["blockers"])]
    rest = [i for i in data["items"] if i["kind"] == "linked" and i not in chain]
    return st, chain, rest


def lines(data, limit=None):
    """Plain lines for the brief: a heading with the mirror date, then one line per ticket with its evidence."""
    out = [f"Blocked tickets on cards you follow, from the Jira mirror fetched {data['as_of'] or 'at an unknown time'} "
           f"(evidence only; a ticket is not called blocked because it has been quiet)."]
    st, chain, rest = split(data)
    for i in (st + chain)[:limit]:
        why = "; ".join([f"blocked by {b['key']} [{b['status']}]" for b in i["blockers"]] + ([f"last comment {i['last_comment']['who']}, {i['last_comment']['date']}"] if i["last_comment"] else [])) or "no reason recorded"
        label = "Blocked" if i["kind"] == "status" else "Open, waits on a ticket that is itself Blocked"
        out.append(f"{label}: {i['key']} {i['summary'][:90]} ({i['card_title']}; {i['assignee'] or 'unassigned'}; {i['priority'] or 'no priority'}; last updated {i['updated']}): {why}")
    if rest:
        out.append(f"{len(rest)} more open tickets carry an \"is blocked by\" link to a ticket that is not closed. That is a dependency, not a blocker; they are not listed.")
    if not data["items"]:
        out.append("None found on the cards you follow.")
    if data["elsewhere"]:
        out.append(f"{data['elsewhere']} more on cards you do not follow or with no card.")
    return out


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    data = compute()
    print(json.dumps(data, indent=1, ensure_ascii=False) if argv[:1] == ["--json"] else "\n".join(lines(data)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
