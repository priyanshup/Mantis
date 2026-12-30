"""The site's POST routes as plain functions: body in, (status, answer) out. IMP-112 item 10.

The handler only checks the origin, reads the body up to a limit, calls `post`, and replies. Each route here can be called in a test without a
server. A route may raise: the exceptions listed for it become the status and message the site has always answered with.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
from sitebuild import edit_common
from daily import extra
import growth
import inbox_outcomes
import jobs
import json
import pull
import re
from daily import tasks_store
import threading
import time
from webserver.config import OUTPUTS, ROOT
from webserver.focus import set_focus
from webserver.inbox import pending_answers, pending_edits, reopen, save_answers, save_edit, save_inbox
from webserver.watching import rebuild


def _log(msg):
    print(time.strftime("%H:%M:%S"), msg, flush=True)


def _short(e):
    return {"error": str(e)[:300]}


def _plain(e):
    return {"error": str(e)}


def growth_act(b):   # {"action", "id", ...}: one change on the Growth tab
    return 200, {"result": growth.act(b), **growth.payload()}


def focus_rank_act(b):   # {"action": "correct", "task", "kind", "note"} or {"action": "undo", "id"}: the shadow focus ranking's corrections (tools/focus_rank.py)
    import focus_rank
    a = str(b.get("action", ""))
    if a == "correct":
        entry = focus_rank.correct(str(b.get("task", "")), str(b.get("kind", "")), str(b.get("note", ""))[:300])
        return 200, {"ok": True, "entry": {"id": entry["id"], "kind": entry["kind"], "task": entry["task"]}, "focus_rank": focus_rank.payload()}
    if a == "undo":
        return 200, {"ok": True, **focus_rank.undo(str(b.get("id", ""))), "focus_rank": focus_rank.payload()}
    raise ValueError("unknown action")


MAPPING_FILES = ["mantis/config/atlassian.json"]


def _record_mapping(route, action, detail, files, outcome="ok"):
    """The shared knowledge history (tools/knowledge/knowledge_log.py). False when it could not be written: the answer then says so."""
    try:
        from knowledge import knowledge_log
        return bool(knowledge_log.record(route, action, files=files, approval=None, detail=detail, outcome=outcome))
    except Exception:   # the contract says record never raises; a broken import must not turn a made change into an error
        return False


def mapping(b):   # {"root": "<Jira key>", "card": "<slug>" or "skip", "undo": true?}: the owner's map, skip or undo from Sources (pullkit/grouping.py)
    from pullkit import grouping
    if not isinstance(b, dict):
        raise ValueError("Send the Jira item and the card. Nothing was changed.")
    root, card = str(b.get("root", "")), str(b.get("card", ""))
    if b.get("undo") is True:
        out = grouping.undo_mapping(root, card)
        route, action = "mapping.undo", "took back a skip" if out["card"] == "skip" else "took back a mapping"
        detail = f"{out['root']} no longer " + ("skipped" if out["card"] == "skip" else f"mapped to {out['card']}")
        if out["card"] == "skip":
            detail += f": {len(out['restored'])} row(s) put back, {len(out['kept_newer'])} left as newer" + ("" if out.get("had_record") else " (no record of the skip)")
        files = MAPPING_FILES + (["mantis/mirror/state.json"] if out.get("restored") else [])
    else:
        out = grouping.apply_mapping(root, card)
        skip = out["action"] == "skip"
        route, action = ("mapping.skip", "skipped a Jira item") if skip else ("mapping.map", "mapped a Jira item to a card")
        detail = f"{out['root']} skipped: {len(out['cleared'])} row(s) cleared, {len(out['kept'])} kept waiting" if skip else f"{out['root']} to {out['card']}"
        files = MAPPING_FILES + (["mantis/mirror/state.json"] if out["cleared"] else [])
        if not out["changed"] and not out["cleared"]:   # already skipped and nothing newly cleared: nothing was written, so nothing to record
            files = []
    out["logged"] = _record_mapping(route, action, detail, files, "partial" if out.get("note") else "ok") if files else None
    if out["logged"] is False:
        out["log_note"] = "The change was made but is not recorded in the history (the history could not be written)."
    _log(f"Mapping: {detail}" + ("" if out["logged"] is not False else " (not in the history)"))
    return 200, out


def inbox(b):   # a note, transcript or file dropped on the site: {"name", "text" or base64 "data", "meeting"}
    name = save_inbox(b)
    _log(f"Saved mantis/00_inbox/{name}")
    return 200, {"file": name, **jobs.status()}


def inbox_outcome(b):   # {"action": "list"|"decide"|"undo"|"rule-add"|"rule-remove"|"stale-days", ...}: what happened to each inbox file (tools/inbox_outcomes.py)
    out = inbox_outcomes.act(b)
    if b.get("action") not in (None, "list"):
        _log(f"Inbox: {b.get('action')} {', '.join(map(str, b.get('names') or [b.get('name') or b.get('pattern') or '']))[:120]}")
    return 200, out


def reopen_route(b):   # Undo of an automatic close: {"id"}
    reopen(str(b.get("id", "")))
    _log(f"Reopened {b.get('id')} (the owner undid an automatic close)")
    return 200, {"ok": True}


def filters(b):   # {"action": add|set|remove|test, "id", "label", "type", "value", "active"}
    act = str(b.get("action", ""))
    if act == "test":
        return 200, pull.test_filter(str(b.get("id", "")), b.get("type"), b.get("value"))
    active = b.get("active") if isinstance(b.get("active"), bool) else None
    text = lambda k: str(b[k])[:2000] if b.get(k) is not None else None
    return 200, {"filters": pull.set_filter(act, str(b.get("id", "")), text("label"), text("value"), active, b.get("type"))}


PUBLISHABLE = ("mantis/outputs/confluence/", "mantis/outputs/epics/", "mantis/outputs/user-stories/")


def published(b):   # Confluence sync (MANTIS-IMP-019): remember the version now in Confluence
    rel = str(b.get("path", ""))
    target = (ROOT / rel).resolve()
    if not rel.startswith(PUBLISHABLE) or not rel.endswith(".md") or OUTPUTS not in target.parents or not target.exists():
        raise ValueError("only pages, epics and stories under mantis/outputs/ can be marked as copied")
    front, _, md = edit_common.split(target.read_text(encoding="utf-8"))
    rec = {"date": time.strftime("%Y-%m-%d"), "body": md}
    if not rel.startswith("mantis/outputs/confluence/"):   # Jira (MANTIS-IMP-045): remember each field
        t = re.search(r'(?m)^title:\s*"?(.*?)"?\s*$', front)
        rec["fields"] = edit_common.jira_fields(md, t.group(1) if t else target.stem)
    snap = OUTPUTS / ".published" / (str(target.relative_to(OUTPUTS)) + ".json")
    snap.parent.mkdir(parents=True, exist_ok=True)
    snap.write_text(json.dumps(rec, ensure_ascii=False, indent=1), encoding="utf-8")
    threading.Thread(target=rebuild, daemon=True).start()
    return 200, {"ok": True, "date": time.strftime("%Y-%m-%d")}


def _extra(fn):
    return lambda b: (200, {"result": fn(b), **extra.payload()})


def jobs_submit(b):
    job = jobs.submit(str(b.get("type", "")), str(b.get("arg", "")))
    _log(f"Job queued: {job['label']}")
    return 200, {"job": job, **jobs.status()}


def pull_fetch(b):   # fetch and preview only: writes the mirror, the pull state and the proposal file, never knowledge (pullkit/apply.py)
    from pullkit import appview
    _log("Fetch and preview started")
    return 200, appview.start_fetch()


def pull_apply(b):   # {"proposal": id, "cards": [slug]}: apply exactly the saved proposal for the approved cards. The origin check and the saved proposal's id are the proof; no field says "clicked".
    from pullkit import apply
    res = apply.apply_proposal(str(b.get("proposal", "")), [str(x) for x in (b.get("cards") or [])][:40])
    changed = any(r["state"] in ("applied", "written_not_marked", "failed_partial") for r in res.values())
    _log("Apply: " + ", ".join(f"{k} {v['state']}" for k, v in res.items()))
    if changed:
        rebuild()   # once, after all the cards
    return 200, {"results": res, "rebuilt": changed}


def pull_undo(b):   # {"proposal": id, "cards": [slug]?}: put back what apply wrote, only files still exactly as written
    from pullkit import appview
    res = appview.undo(str(b.get("proposal", "")), [str(x) for x in (b.get("cards") or [])] or None)
    if res:
        rebuild()
    return 200, {"results": res, "rebuilt": bool(res)}


def tasks(b):
    try:
        st = tasks_store.save(b.get("tasks", []), b.get("rev", -1), b.get("dismissed"), b.get("groups"))
        return 200, {"rev": st["rev"], "tasks": st["tasks"], "groups": st.get("groups", []), "dismissed": st.get("dismissed", [])}
    except RuntimeError:   # the list changed elsewhere: send the current one back
        st = tasks_store.load()
        return 409, {"error": "changed elsewhere", "rev": st["rev"], "tasks": st["tasks"], "groups": st.get("groups", []), "dismissed": st.get("dismissed", [])}


def focus(b):
    order = b.get("order") if isinstance(b.get("order"), list) else None
    return 200, set_focus(str(b.get("slug", "")), str(b.get("action", "")), [str(s)[:80] for s in (order or [])][:200])


def edits(b):
    name = save_edit(b)
    _log(f"Saved an edit to mantis/00_inbox/{name}")
    return 200, {"file": f"mantis/00_inbox/{name}", "pending": pending_edits()}


def answers(b):
    n, name = save_answers(b.get("answers", []))
    if not n:
        return 400, {"error": "Nothing to save: add a short answer (or who to ask) to each question before submitting."}
    _log(f"Saved {n} answer(s) to mantis/00_inbox/{name}")
    return 200, {"saved": n, "file": f"mantis/00_inbox/{name}", "pending": pending_answers()}


class Route:
    """fn: body -> (status, answer). limit: bytes read (a longer body is cut). too_large: (bytes, status, message) refuses a longer body instead.
    errors: [(exceptions, status, message function)] in order; the first that matches turns an exception into the answer."""
    def __init__(self, fn, limit=50_000, too_large=None, errors=()):
        self.fn, self.limit, self.too_large, self.errors = fn, limit, too_large, errors


_VK = (ValueError, OSError, TypeError, KeyError)
ROUTES = {
    "/api/growth": Route(growth_act, 50_000, errors=[(_VK, 400, _short)]),
    "/api/focus-rank": Route(focus_rank_act, 5_000, errors=[((ValueError, LookupError, OSError, TypeError), 400, _plain)]),
    "/api/mapping": Route(mapping, 5_000, errors=[((ValueError, OSError, TypeError), 400, _short)]),
    "/api/inbox": Route(inbox, 21_000_000, too_large=(21_000_000, 413, "too large: 15 MB at most"), errors=[((ValueError, OSError, TypeError), 400, _short)]),
    "/api/inbox-outcome": Route(inbox_outcome, 20_000, errors=[((ValueError, OSError, TypeError, KeyError), 400, _plain)]),
    "/api/reopen": Route(reopen_route, 21_000_000, too_large=(21_000_000, 413, "too large: 15 MB at most"), errors=[((ValueError, OSError, TypeError), 400, _short)]),
    "/api/filters": Route(filters, 20_000, errors=[((ValueError, OSError, TypeError), 400, _plain), ((Exception,), 502, _short)]),   # a Jira error while testing is a 502
    "/api/published": Route(published, 10_000, errors=[((ValueError, OSError), 400, _plain)]),
    "/api/followups": Route(_extra(extra.act_followup), 50_000, errors=[(_VK, 400, _plain)]),
    "/api/deadlines": Route(_extra(extra.act_deadline), 50_000, errors=[(_VK, 400, _plain)]),
    "/api/schedule": Route(_extra(extra.act_schedule), 50_000, errors=[(_VK, 400, _plain)]),
    "/api/jobs": Route(jobs_submit, 10_000, errors=[((ValueError,), 400, _plain)]),
    "/api/pull-fetch": Route(pull_fetch, 2_000, errors=[((ValueError,), 409, _plain)]),
    "/api/pull-apply": Route(pull_apply, 10_000, errors=[((ValueError, OSError), 409, _plain)]),   # OSError: a file another program held (its message names it)
    "/api/pull-undo": Route(pull_undo, 10_000, errors=[((ValueError, OSError), 409, _plain)]),
    "/api/tasks": Route(tasks, 3_000_000, errors=[((ValueError, OSError, TypeError), 400, _plain)]),
    "/api/focus": Route(focus, 10_000, errors=[((ValueError, OSError), 400, _plain)]),
    "/api/edits": Route(edits, 2_000_000, too_large=(2_000_000, 413, "too large"), errors=[((ValueError, OSError), 400, _plain)]),
    "/api/answers": Route(answers, 2_000_000, too_large=(2_000_000, 413, "too large"), errors=[((ValueError, OSError), 400, _plain)]),
}


def post(path, raw):
    """(status, answer) for a POST to `path` with the (already length-limited) body bytes. An unknown path is the caller's 403."""
    route = ROUTES[path]
    try:
        return route.fn(json.loads(raw.decode("utf-8")))
    except Exception as e:   # turned into the answer the route lists for it; anything unlisted is raised again
        for excs, status, message in route.errors:
            if isinstance(e, excs):
                return status, message(e)
        raise
