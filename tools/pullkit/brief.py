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


def per_source(s, loose_keys, reconcile=None):
    """One line's facts per source for Sources > Updates and the Today strip. Pure: s is the pull state (mirror/state.json), loose_keys the
    Jira keys no card owns, reconcile the weekly reconcile's site_status() or None. What waiting and unmapped count is written once, in COUNTS
    at the top of tools/site_assets/app/live-data.js; this is where they are computed.
      last_ok   when the last complete fetch of this source started: the checkpoint the next fetch reads from.
      run       the last fetch run: at, complete (True only when every search was read to its last page), reason, found (items it fetched),
                stuck (keys that failed several runs in a row and no longer hold the checkpoint; still retried every run).
      verified  when the weekly reconcile last compared the whole mirror completely, or "" when it never did.
    Nothing here calls coverage complete: a complete run says only that the window from its checkpoint was read in full."""
    loose = set(loose_keys or ())
    rec_ok = (reconcile or {}).get("last_ok", "")
    out = {}
    for t in ("jira", "confluence"):
        st = s.get(t) or {}
        queued = set((s.get("pending") or {}).get(t) or {})
        lone = len(queued & loose) if t == "jira" else 0
        run = st.get("status") or None
        out[t] = {"last_ok": st.get("last_fetch", ""), "waiting": len(queued) - lone, "unmapped": lone,
                  "run": None if not run else {"at": run.get("at", ""), "complete": bool(run.get("complete")), "reason": run.get("reason", ""), "found": run.get("found", 0),
                                               "stuck": sorted(run.get("stuck") or {})},   # items that failed atl_updates.STUCK_RUNS runs in a row: not holding the checkpoint, retried every run
                  "error": st.get("last_error") or None, "verified": rec_ok}
    return out


def status():
    """The one pull status the site shows on Today and Sources. Read only: it writes nothing and calls nothing outside this machine.

    phase: never (no pull yet) | fetch_failed | fetch_partial | in_progress (a pull is open in chat: nothing is written until the owner says apply) |
           fetched (waiting items, no pull open: preview next) | attention (the last pull is applied; items need the owner) | applied (applied, nothing left).
    An unmapped-ticket count is attention, never a failed fetch: only a recorded fetch error makes a fetch failed.
    sources: per_source() for each of Jira and Confluence; reconcile: the weekly reconcile's last run; protection: protect_status.status()."""
    s, b = state(), load_brief()
    last = b.get("last") or {}
    errs = {t: s[t].get("last_error") for t in ("jira", "confluence") if s.get(t, {}).get("last_error")}
    loose_keys = [k for e in unmapped() for k in e["keys"]]
    loose = len(loose_keys)
    rec = _reconcile()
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
            "unmapped": loose, "needs": needs, "sources": per_source(s, loose_keys, rec), "by_card": by_card(s), "reconcile": rec, "protection": _protection(), "inbox": {"to_read": inbox_files(), "deferred": deferred_files()}, "run_open": in_progress,
            "app": {"fetch": fe, "cards": len(app.get("cards", [])), "ready": sum(1 for c in app.get("cards", []) if c["can_apply"]), "applied": sum(1 for c in app.get("cards", []) if c["state"] == "applied")}}


def by_card(s):
    """The waiting changes grouped by the card that owns them, for Sources > Updates and each card's banner: [{"slug", "title", "jira", "confluence",
    "keys"}], in card order. Tickets no card owns are not here (they are the unmapped list). Read only; [] when the cards cannot be read."""
    try:
        from pullkit.grouping import grouped
        from pullkit.state import cards
        cs = cards()
        return [{"slug": k, "title": cs[k]["title"], "jira": len(v["jira"]), "confluence": len(v["confluence"]),
                 "keys": [key for key, _ in v["jira"]][:6] + [str((row or {}).get("title") or pid) for pid, row in v["confluence"]][:6]}
                for k, v in grouped(s, cs).items() if k in cs]
    except (OSError, ValueError, KeyError):
        return []


def _reconcile():
    try:
        import reconcile_weekly
        return reconcile_weekly.site_status()
    except Exception as e:   # the page then says the weekly check could not be read
        return {"state": "unreadable", "last_ok": "", "last_end": "", "summary": str(e)[:200]}


def _protection():
    try:
        from checks import protect_status
        return protect_status.status()
    except Exception as e:   # the page says it could not be read; the pull status itself still answers
        return {"error": str(e)[:200]}


def when(stamp):
    try:
        return datetime.strptime(stamp, "%Y-%m-%dT%H:%M").strftime("%d %b %H:%M").lstrip("0")
    except ValueError:
        return stamp or "the start"


def print_brief(b):
    """The pull report: decisions first, what changed, what happens next, maintenance apart (pullkit/report.py)."""
    if not b:
        say("No pull has finished yet.")
        return
    from pullkit import report
    for line in report.render(b, when):
        say(line)
