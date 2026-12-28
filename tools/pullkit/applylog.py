"""Knowledge-history entries for the site's Apply (pullkit/apply.py): one per card written, with the proposal as the approval reference."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
from knowledge import knowledge_log


HISTORY = {   # result state: (outcome, action) for the knowledge history; a refusal or a repeat wrote nothing and is not logged
    "applied": ("ok", "applied the previewed digest section, card paragraph and source copy"),
    "written_not_marked": ("partial", "wrote the previewed files; the items could not be marked digested"),
    "failed_partial": ("partial", "a write failed; some files could not be put back"),
    "failed": ("failed", "a write failed; everything was put back"),
}


def record(p, pid, slug, r):
    """Log one card's result after it is written. When the history cannot be written, the card's result says so."""
    if r["state"] not in HISTORY:
        return
    outcome, action = HISTORY[r["state"]]
    if r.get("detail", "").startswith("Marks retried"):
        action = "marked the items digested on a retry"
    files = [f"mantis/{w['path']}" for w in p["cards"][slug].get("writes", [])]
    ok = knowledge_log.record("site.apply", action, files, approval=f"proposal {pid}", detail=f"card {slug}, preview of {p.get('day', '')}", outcome=outcome)
    r["history"] = bool(ok)
    if not ok:
        r["detail"] = r.get("detail", "") + (" This failure is not recorded in the history either." if outcome == "failed" else " Written, but not recorded in the history.")
