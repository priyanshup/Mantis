"""The Since-last-pull brief: what it holds, what closed by itself, and how it prints."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
from atlassian import atl_updates
import json
import re
from datetime import datetime
from pullkit.grouping import unmapped
from pullkit.state import BRIEF, K, deferred_files, inbox_files, say, state


def auto_closed(since_day):
    out = []
    for p in sorted((K / "registers" / "gaps").glob("MANTIS-GAP-*.md")):
        t = p.read_text(encoding="utf-8")
        m = re.search(r"(?m)^- \*\*Status:\*\* Closed \(auto, (\d{4}-\d{2}-\d{2})", t)
        if m and m.group(1) >= since_day:
            topic = re.search(r"(?m)^- \*\*Topic:\*\*\s*(.+)$", t)
            out.append({"id": p.stem, "topic": (topic.group(1) if topic else "")[:160]})
    return out


def load_brief():
    try:
        return json.loads(BRIEF.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"last": None, "history": []}


def pending_counts():
    """What waits for the next pull right now: Jira and Confluence items, and files in the inbox (for the site)."""
    s = atl_updates.load_state()
    loose = sum(len(e["keys"]) for e in unmapped())   # tickets no card owns wait for the owner, not for a pull
    return {"jira": len(s["pending"]["jira"]) - loose, "confluence": len(s["pending"]["confluence"]), "files": len(inbox_files()),
            "last_fetch": max(s["jira"].get("last_fetch", ""), s["confluence"].get("last_fetch", ""))}


def status():
    """The one pull status the site shows on Today and Sources. Read only: it writes nothing and calls nothing outside this machine.

    phase: never (no pull yet) | fetch_failed | fetch_partial | in_progress (a pull is open in chat: nothing is written until the owner says apply) |
           fetched (waiting items, no pull open: preview next) | attention (the last pull is applied; items need the owner) | applied (applied, nothing left).
    An unmapped-ticket count is attention, never a failed fetch: only a recorded fetch error makes a fetch failed."""
    s, b = state(), load_brief()
    last = b.get("last") or {}
    errs = {t: s[t].get("last_error") for t in ("jira", "confluence") if s.get(t, {}).get("last_error")}
    loose = sum(len(e["keys"]) for e in unmapped())
    pend = {"jira": len(s["pending"]["jira"]) - loose, "confluence": len(s["pending"]["confluence"])}
    run = s.get("run") or {}
    from pullkit import appview as app_route   # the limited in-app route (fetch, preview, apply): its run is marked via=app and is not "a pull open in chat"
    app = app_route.view()
    fe = (app.get("fetch") or {})
    if fe.get("state") == "failed":
        errs["app"] = {"at": fe.get("finished", ""), "message": fe.get("error", "The fetch failed.")}
    chat_open = bool(run and run.get("via") != "app" and (run.get("started") or run.get("headlines") or run.get("done") or run.get("needs")))
    in_progress = chat_open
    ready = any(c["can_apply"] for c in app.get("cards", []))
    needs = list(last.get("needs") or [])
    if fe.get("state") == "running":
        phase = "fetching"
    elif ready and not errs:
        phase = "preview_ready"
    elif len(errs) >= 2 or (errs and "app" in errs):
        phase = "fetch_failed"
    elif errs:
        phase = "fetch_partial"
    elif in_progress:
        phase = "in_progress"
    elif pend["jira"] + pend["confluence"] > 0 and (not last or max(s["jira"].get("last_fetch", ""), s["confluence"].get("last_fetch", "")) > last.get("at", "")):
        phase = "fetched"
    elif not last:
        phase = "never"
    elif needs or last.get("waiting") or loose:
        phase = "attention"
    else:
        phase = "applied"
    return {"phase": phase, "last": {"at": last.get("at", ""), "since": last.get("since", ""), "waiting": last.get("waiting", 0), "cards": len(last.get("cards", []))},
            "errors": errs, "fetched": {"at": max(s["jira"].get("last_fetch", ""), s["confluence"].get("last_fetch", "")), "jira": pend["jira"], "confluence": pend["confluence"]},
            "unmapped": loose, "needs": needs, "inbox": {"to_read": inbox_files(), "deferred": deferred_files()}, "run_open": in_progress,
            "app": {"fetch": fe, "cards": len(app.get("cards", [])), "ready": sum(1 for c in app.get("cards", []) if c["can_apply"]), "applied": sum(1 for c in app.get("cards", []) if c["state"] == "applied")}}


def when(stamp):
    try:
        return datetime.strptime(stamp, "%Y-%m-%dT%H:%M").strftime("%d %b %H:%M").lstrip("0")
    except ValueError:
        return stamp or "the start"


def print_brief(b):
    if not b:
        say("No pull has finished yet.")
        return
    say(f"Since last pull ({when(b['since'])} to {when(b['at'])})")
    for c in b["cards"]:
        say(f"\n{c['title']}")
        for line in c["lines"]:
            say(f"- {line}")
    extra = []
    if b["status_moves"]:
        extra.append(f"{len(b['status_moves'])} ticket(s) moved status or parent only")
    if b["formatting"]:
        extra.append(f"{len(b['formatting'])} page(s) had formatting-only edits")
    if extra:
        say("\nAlso: " + "; ".join(extra) + ".")
    if b["closed"]:
        say("\nClosed automatically (undo: python tools/entry.py reopen <ID>):")
        for x in b["closed"]:
            say(f"- {x['id']}: {x['topic']}")
    if b["needs"]:
        say("\nNeeds you:")
        for n in b["needs"]:
            say(f"- {n}")
    if b["waiting"]:
        say(f"\n{b['waiting']} item(s) still wait for the next pull.")
