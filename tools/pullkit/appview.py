"""The limited in-app pull route, part two: Undo, the background fetch and what Sources shows (pullkit/apply.py holds preview and apply)."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import contextlib, io, json, os, threading, time
from datetime import datetime

from atlassian import atl_updates
from knowledge import knowledge_log
from pullkit import apply as core
from pullkit.apply import LOCK_STALE_S, M, _FETCH, _check_card, _load, _seal, _state, _t, _write, sha
from pullkit import applymarks


UNDOABLE = ("applied", "written_not_marked", "writing", "marking", "undo_marks_pending")


def undo(pid, slugs=None):
    """Put back what apply wrote, but only files still exactly as written; a file edited since is left alone and named.
    Safe to run again after it stopped part way: a file already holding its before-apply bytes counts as put back, then the marks are restored."""
    if not core._APPLY.acquire(blocking=False):
        raise ValueError("An apply or undo is running. Wait for it to finish.")
    lock = None
    try:
        lock = core._lock()
        if _FETCH.locked():
            raise ValueError("A fetch is running. Wait for it to finish, then undo.")
        return _undo(pid, slugs)
    finally:
        if lock:
            lock.unlink(missing_ok=True)
        core._APPLY.release()


def _undo(pid, slugs):
    p = _load(_t("pull-proposal.json"))
    if not p or p.get("id") != pid:
        raise ValueError("That is not the saved proposal.")
    out = {}
    for slug, a in list(p["applied"].items()):
        if (slugs and slug not in slugs) or a.get("state") not in UNDOABLE:
            continue
        c, kept, put = p["cards"][slug], [], []
        try:
            for i in reversed(range(len(c["writes"]))):
                w, path = c["writes"][i], M / c["writes"][i]["path"]
                before = _t("pull-undo") / pid / slug / f"{i}.before"
                cur = path.read_bytes() if path.exists() else None
                if cur is not None and sha(cur) == w["after_sha"]:
                    _write(path, before.read_bytes()) if before.exists() else path.unlink()
                elif (cur is None and w["before_sha"] is None) or (cur is not None and before.exists() and cur == before.read_bytes()) \
                        or (cur is not None and w["before_sha"] is not None and not before.exists() and sha(cur) == w["before_sha"]):
                    pass   # already as before the apply: put back by an Undo that stopped part way, or never written by an apply that did
                else:
                    kept.append(w["path"])
                    continue
                put.append(w["path"])
            if not kept:
                marks = dict(a.get("marks") or {})
                if a.get("state") in ("writing", "marking"):   # an apply that stopped part way: put back only what its mark had cleared
                    marks["cleared"] = applymarks.cleared_before(marks, _state())
                    marks["rows"] = {k: v for k, v in (marks.get("rows") or {}).items() if k in marks["cleared"]}
                    marks["base"] = {k: v for k, v in (marks.get("base") or {}).items() if k in marks["cleared"]}
                p["applied"][slug] = {**a, "state": "undo_marks_pending", "marks": marks,
                                      "detail": "Files put back; the digested marks are not restored yet. Undo again to finish."}
                _write(_t("pull-proposal.json"), json.dumps(p, indent=1, ensure_ascii=False).encode("utf-8"))
                _restore_marks(marks)
        except Exception as e:   # stopped part way: what was put back is logged, then the error goes to the site as before
            knowledge_log.record("site.undo", "undo stopped with an error", [f"mantis/{x}" for x in put], approval=f"proposal {pid}",
                                 detail=f"card {slug}: {type(e).__name__}", outcome="partial" if put else "failed")
            raise
        out[slug] = {"state": "undone" if not kept else "undo_partial",
                     "detail": "Put back." if not kept else f"Left as they are, edited since: {', '.join(kept)}. The items stay marked digested."}
        ok = True if kept and not put else knowledge_log.record("site.undo", "undid the apply and restored the digested marks" if not kept else "undid the apply for the files still as written",
                                  [f"mantis/{x}" for x in put], approval=f"proposal {pid}", detail=f"card {slug}" + (f", {len(kept)} file(s) left as edited" if kept else ""),
                                  outcome="ok" if not kept else "partial")
        out[slug]["history"] = bool(ok)
        if not ok:
            out[slug]["detail"] += " Written, but not recorded in the history."
        p["applied"][slug] = {**a, **{k: v for k, v in out[slug].items() if k != "history"}}
    _write(_t("pull-proposal.json"), json.dumps(p, indent=1, ensure_ascii=False).encode("utf-8"))
    return out


def _restore_marks(marks):
    """Put the rows this apply cleared back on the waiting list (only those: marks["cleared"]), with their pages' digested base.
    A save another step made meanwhile is read again and the rows put back on top of it (save_state refuses to write over it)."""
    cleared = marks.get("cleared")
    rows = {k: v for k, v in (marks.get("rows") or {}).items() if cleared is None or k in cleared}
    for attempt in range(3):
        s = _state()
        for k, row in rows.items():
            src = "confluence" if k in (marks.get("base") or {}) else "jira"
            s["pending"][src].setdefault(k, row)
            if src == "confluence":
                if marks["base"].get(k) is None:
                    s["base"].pop(k, None)
                else:
                    s["base"][k] = marks["base"][k]
        try:
            atl_updates.save_state(s)
            return
        except atl_updates.StateConflict:
            if attempt == 2:
                raise


# ------------------------------------------------------------------ fetch and the page's view
def start_fetch():
    """Fetch in the background, then preview. Refused while a fetch or an apply runs, or while a pull is open in chat."""
    run = _state().get("run") or {}
    if run.get("started") and run.get("via") != "app":
        raise ValueError("A pull is already open in chat. Finish it there (say apply, or stop) before fetching here.")
    if _t("pull-apply.lock").exists():
        raise ValueError("An apply is running. Wait for it to finish.")
    if not _FETCH.acquire(blocking=False):
        raise ValueError("A fetch is already running.")
    if _t("pull-apply.lock").exists():   # an apply started between the check above and taking the fetch lock
        _FETCH.release()
        raise ValueError("An apply is running. Wait for it to finish.")
    _write(_t("pull-fetch.json"), json.dumps({"state": "running", "started": datetime.now().isoformat(timespec="seconds")}).encode("utf-8"))

    def job():
        try:
            from pullkit.commands import cmd_fetch
            with contextlib.redirect_stdout(io.StringIO()):
                cmd_fetch(via="app")   # marks the run as the site's (pullkit/brief.py tells it from a pull open in chat)
            p = core.make_preview()
            res = {"state": "done", "cards": sum(1 for c in p["cards"].values() if c["eligible"])}
        except Exception as e:   # shown on Sources in these words
            res = {"state": "failed", "error": str(e)[:300]}
        finally:
            _FETCH.release()
        _write(_t("pull-fetch.json"), json.dumps({**res, "finished": datetime.now().isoformat(timespec="seconds")}).encode("utf-8"))
    threading.Thread(target=job, daemon=True).start()
    return {"state": "running"}


def view():
    """What Sources shows: the proposal without its bytes, each card's state, and the fetch."""
    p, f = _load(_t("pull-proposal.json")), _load(_t("pull-fetch.json")) or {}
    if f.get("state") == "running" and not _FETCH.locked() and time.time() - os.path.getmtime(_t("pull-fetch.json")) > LOCK_STALE_S:
        f = {"state": "failed", "error": "The fetch did not finish (the server restarted?). Fetch again."}
    if not p:
        return {"fetch": f, "proposal": None, "cards": []}
    state, expired = _state(), datetime.now() > datetime.fromisoformat(p["expires"])
    ok = _seal(p) == p.get("seal")
    cards = []
    for slug, c in p["cards"].items():
        a = p["applied"].get(slug, {})
        why = "" if a or not c.get("eligible") else _check_card(p, slug, state)
        cards.append({"slug": slug, "title": c["title"], "eligible": c["eligible"], "reason": c.get("reason", ""), "items": c.get("items", []), "diff": c.get("diff", {}),
                      "files": [w["path"] for w in c.get("writes", [])], "left_for_chat": c.get("left_for_chat", 0), "state": a.get("state", ""), "detail": a.get("detail", ""),
                      "stale": why, "can_apply": bool(c["eligible"] and not why and a.get("state") not in ("applied",) and ok and not expired)})
    return {"fetch": f, "proposal": {"id": p["id"], "created": p["created"], "expires": p["expires"], "expired": expired, "sealed": ok, "day": p["day"]}, "cards": cards}
