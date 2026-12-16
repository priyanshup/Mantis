"""The pending backlog in manageable batches, current work first, each item with the reason it is where it is (read only).

Nothing here digests, approves, skips or deletes: it reads the pull's pending queue and the noise set aside by the last run, sorts every
item into one of four groups and one of four tiers, and prints a page of them. Every item stays in the queue it came from.

Groups (an item is in exactly one, the first that fits):
  formatting    a page edit that changed formatting only, or a ticket whose only change is its parent or attachments (set aside as noise)
  status        a ticket whose only change is its status (set aside as noise); a change to Done, Cancelled, Blocked or In Progress, or on a Feature or Epic, is marked important
  unmapped      pending, but no card owns it: it cannot be digested until the owner maps it or skips it
  substantive   pending with a card: a new item, a new description or comments, a page that changed in content
  applied       text for this item was already written on a card by hand with the owner's approval (mantis/tasks/applied-by-hand.json);
                it stays pending, and a digest must not write it twice. A later change to the item shows as substantive again.

Tiers (the order inside each group): 0 current work (a card the owner follows, changed within 45 days, not closed), 1 followed card or recent and open,
2 other recent or open, 3 historic (closed or older than 45 days).
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
import os

from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GROUPS = ("substantive", "status", "formatting", "unmapped", "applied")
TIERS = {0: "current work", 1: "followed or recent", 2: "other", 3: "historic"}
CLOSED = {"Done", "Cancelled", "Duplicate", "Closed", "Rejected"}
IMPORTANT_STATUS = CLOSED | {"Blocked", "In Progress", "Ready For Deployment", "Code Review"}
RECENT_DAYS = 45
PAGE = 8


def _links():
    """(Jira site, Confluence site) from the local connection settings; blank when not set. No secret is read or printed."""
    try:
        sys.path.insert(0, str(ROOT / "tools"))
        from atlassian import atl_client
        atl_client.load_env()
    except Exception:
        pass
    j = (os.environ.get("JIRA_URL") or "").rstrip("/")
    c = (os.environ.get("CONFLUENCE_URL") or "").rstrip("/")
    if c and "atlassian.net" in c and not c.endswith("/wiki"):
        c += "/wiki"
    return j, c


def following():
    try:
        return set(json.loads((ROOT / "mantis" / "knowledge" / "focus.json").read_text(encoding="utf-8")).get("following", []))
    except (OSError, ValueError):
        return set()


def applied_ledger():
    try:
        return json.loads((ROOT / "mantis" / "tasks" / "applied-by-hand.json").read_text(encoding="utf-8")).get("items", {})
    except (OSError, ValueError):
        return {}


def _age(stamp, today):
    try:
        return (today - datetime.fromisoformat(stamp[:10] + "T00:00")).days
    except ValueError:
        return 9999


def _tier(card, followed, status, age):
    open_ = status not in CLOSED
    if card in followed and open_ and age <= RECENT_DAYS:
        return 0
    if (card in followed and age <= RECENT_DAYS) or (open_ and age <= RECENT_DAYS):
        return 1
    if open_ or age <= RECENT_DAYS:
        return 2
    return 3


def _jira(key, row, noise, followed, today, site):
    kinds, status, card = row.get("kinds") or [], row.get("status", ""), row.get("card")
    when, age = row.get("updated", ""), _age(row.get("updated", ""), today)
    typ = row.get("type", "")
    if noise:
        if "status" in kinds:
            group = "status"
            important = status in IMPORTANT_STATUS or typ in ("Feature", "Epic")
            why = f"only the status changed ({'; '.join(row.get('changes') or [])})" + (": potentially important, because " + ("it is a " + typ if typ in ("Feature", "Epic") else f"it is now {status}") if important else ": routine")
        else:
            group, important = "formatting", False
            why = f"only {' and '.join(kinds) or 'housekeeping fields'} changed: noise, no content"
    elif not card:
        group, important = "unmapped", False
        why = f"no card owns it ({'new item' if kinds == ['new'] else ', '.join(kinds)}); needs a mapping or a skip before it can be digested"
    else:
        group, important = "substantive", False
        why = ("a new item under card " + card) if kinds == ["new"] else (", ".join(k for k in kinds if k != "new") + " changed" + (f" ({row['new_comments']} new comment(s))" if row.get("new_comments") else "") + f", card {card}")
        if card in followed:
            why += " (a card you follow)"
    if status in CLOSED and kinds == ["new"]:
        why += "; already " + status.lower() + " when first seen (history, not current work)"
    tier = _tier(card, followed, status, age)
    return {"id": key, "product": "jira", "group": group, "tier": tier, "important": important, "when": when[:10], "updated": when, "title": row.get("summary", ""),
            "meta": f"{typ}, {status}", "card": card or "", "why": why, "link": f"{site}/browse/{key}" if site else key}


def _confluence(pid, row, noise, followed, today, site):
    cards, kind = row.get("cards") or [], row.get("kind", "")
    when = row.get("when", "")
    age = _age(when, today)
    card = next((c for c in cards if c in followed), cards[0] if cards else "")
    if noise:
        group, important = "formatting", False
        why = "the page was re-saved with no change to its words: noise, already counted in the brief"
    elif kind == "changed":
        size = row.get("added", 0) + row.get("removed", 0)
        group, important = "substantive", False
        why = f"{row.get('added', 0)} characters added, {row.get('removed', 0)} removed since digest {row.get('doc', '')} (version {row.get('held', '?')} to {row.get('version', '?')})"
        if row.get("sections"):
            why += "; sections: " + ", ".join(row["sections"][:4])
        if not cards:
            why += "; the digested page has no card in this row"
        if size == 0:
            group, why = "formatting", "changed with no added or removed text"
    elif not cards:
        group, important = "unmapped", False
        why = "a page not yet in Mantis, and no card matches its words: park or skip after a look"
    else:
        group, important = "substantive", False
        why = "a page not yet in Mantis; matched to " + ", ".join(cards[:3]) + (" (a card you follow)" if card in followed else "") + f" by its words (score {row.get('score', '?')})"
    tier = _tier(card, followed, "", age) if group != "formatting" else 3
    return {"id": pid, "product": "confluence", "group": group, "tier": tier, "important": important, "when": when[:10], "updated": when, "title": row.get("title", ""),
            "meta": f"{kind}, version {row.get('version', '?')}, by {row.get('by', '?')}", "card": card, "why": why,
            "link": f"{site}/spaces/CUD/pages/{pid}" if site else pid}


def gather(state, followed=None, today=None, sites=None, ledger=None):
    """Every pending item and every noise item of the last run as one list of dicts; nothing is dropped."""
    followed = following() if followed is None else followed
    today = today or datetime.now()
    jsite, csite = sites if sites is not None else _links()
    out = []
    for key, row in (state.get("pending", {}).get("jira") or {}).items():
        out.append(_jira(key, row, False, followed, today, jsite))
    for pid, row in (state.get("pending", {}).get("confluence") or {}).items():
        out.append(_confluence(pid, row, False, followed, today, csite))
    noise = (state.get("run", {}) or {}).get("noise", {}) or {}
    for key, row in (noise.get("jira") or {}).items():
        out.append(_jira(key, row, True, followed, today, jsite) | {"kept_as": "noise"})
    for pid, row in (noise.get("confluence") or {}).items():
        out.append(_confluence(pid, row, True, followed, today, csite) | {"kept_as": "noise"})
    ledger = applied_ledger() if ledger is None else ledger
    for it in out:
        it.setdefault("kept_as", "pending")
        e = ledger.get(it["id"])
        if e and it["group"] in ("substantive", "unmapped") and it["kept_as"] == "pending":
            if it["updated"] <= e["through"]:
                it["group"] = "applied"
                it["why"] = f"already written on {e['file']} ({e['section']}) by hand on {e['applied']}, approved by the owner; changed no later than {e['through']}. Do not write it again; clear it only when you approve."
            else:
                it["why"] += f"; changed after the hand edit of {e['applied']} on {e['file']}, so only the newer change is new"
    out.sort(key=lambda i: i["when"], reverse=True)   # newest first, then the stable sort below keeps that order inside a tier
    out.sort(key=lambda i: (i["tier"], not i["important"]))
    return out


def overview(items):
    """Counts per group and tier, and where to look next."""
    L = [f"Backlog: {len(items)} item(s) kept ({sum(1 for i in items if i['kept_as'] == 'pending')} pending, {sum(1 for i in items if i['kept_as'] == 'noise')} set aside as noise by the last run). Nothing is digested, approved or dropped by this view.", ""]
    L.append("   " + "group".ljust(13) + "".join(f"{t}: {n}".ljust(26) for t, n in TIERS.items()) + "total")
    for g in GROUPS:
        row = [sum(1 for i in items if i["group"] == g and i["tier"] == t) for t in TIERS]
        L.append("   " + g.ljust(13) + "".join(str(n).ljust(26) for n in row) + str(sum(row)))
    L += ["", "Read a batch: python tools/pull.py backlog GROUP [--page N]   (GROUP: " + ", ".join(GROUPS) + f"; {PAGE} an item batch, current work first)",
          "Tiers: " + "; ".join(f"{t} = {n}" for t, n in TIERS.items()) + f". Recent means within {RECENT_DAYS} days."]
    return L


def batch(items, group, page=1, size=PAGE):
    sel = [i for i in items if i["group"] == group]
    pages = max(1, -(-len(sel) // size))
    page = min(max(1, page), pages)
    L = [f"{group}: {len(sel)} item(s), batch {page} of {pages}", ""]
    for i in sel[(page - 1) * size: page * size]:
        L.append(f"[tier {i['tier']}: {TIERS[i['tier']]}]{' [IMPORTANT]' if i['important'] else ''} {i['id']}  {i['title']}")
        L.append(f"      {i['meta']}; changed {i['when']}; {'card ' + i['card'] if i['card'] else 'no card'}; kept as {i['kept_as']}")
        L.append(f"      why here: {i['why']}")
        L.append(f"      source: {i['link']}")
    if page < pages:
        L += ["", f"Next: python tools/pull.py backlog {group} --page {page + 1}"]
    return L


def main(args, state):
    items = gather(state)
    page = int(args[args.index("--page") + 1]) if "--page" in args else 1
    rest = [a for a in args if a != "--page" and not a.isdigit()]
    if not rest:
        print("\n".join(overview(items)))
        return 0
    if rest[0] not in GROUPS:
        print(f"Unknown group {rest[0]!r}; use one of: {', '.join(GROUPS)}")
        return 1
    print("\n".join(batch(items, rest[0], page)))
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "tools"))
    from atlassian import atl_updates
    sys.exit(main(sys.argv[1:], atl_updates.load_state()))
