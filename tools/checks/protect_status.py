"""What protects the owner's data and catches engine breakage, as facts for Today and System health (read only).

The site reads it through api/pull-status (pullkit/brief.status, key "protection"), so the page shows the record as it is now, not as it was
at the last build. It reads the safety net's record (tools/guard.py), the daily backups (tools/backup.py), the vault's list and its two reports
(tools/vault.py). It runs no check, copies nothing and hashes nothing. Each part is None before its first record and carries "error" when it
could not be read, so "nothing recorded" is never shown as "all fine".
"""
import json
import re
import time
from datetime import datetime

_CACHE = {"at": 0.0, "value": None}
CACHE_SECONDS = 60   # the vault's cheap check walks the source folders; the page asks every 20 s while it is open


def guard_part(state, stale_hours):
    """The newest safety-net run (quick or full) from guard.json's content: when, which checks failed or were skipped, and when the last full run was."""
    runs = [dict(r, level=l) for l, r in (state or {}).items() if l in ("quick", "full") and isinstance(r, dict) and r.get("ran_at")]
    newest = max(runs, key=lambda r: r["ran_at"], default=None)
    if not newest:
        return None
    bad = [c for c in newest.get("checks") or [] if c.get("ok") is False]
    return {"level": newest["level"], "ran_at": newest["ran_at"], "failed": list(newest.get("failed") or [c.get("name", "") for c in bad]),
            "skipped": list(newest.get("skipped") or []), "checks": len(newest.get("checks") or []),
            "full_at": ((state or {}).get("full") or {}).get("ran_at", ""), "stale_hours": stale_hours,
            "detail": "; ".join(f"{c.get('name', '')}: {str(c.get('detail', ''))[:200]}" for c in bad)}


def drill_part(record):
    """The last restore drill from last-drill.json's content: when, whether it passed, and what it checked. vault.drill writes a "drill"
    report; a manual drill is recorded by hand with "result" ("passed: ..." or "failed: ...") and "details.passed" (manual: True, with the
    result as summary). Any other content is {"error"}, shown as unread: a record this cannot read is never reported as a failed drill."""
    if not record:
        return None
    if isinstance(record.get("drill"), dict):
        r = record["drill"]
        return {"when": record.get("when", ""), "passed": bool(r.get("passed")), "backup_day": r.get("backup_day", ""),
                "digests": int(r.get("digests_with_a_source") or 0), "unresolved": len(r.get("unresolved") or []),
                "differs": len(r.get("live_file_differs_from_vault") or []), "left_out": len(r.get("left_out") or [])}
    result = str(record.get("result") or "")
    flag = (record.get("details") or {}).get("passed") if isinstance(record.get("details"), dict) else None
    verdict = flag if isinstance(flag, bool) else (True if result.lower().startswith("passed") else False if result.lower().startswith("failed") else None)
    if verdict is None:
        return {"error": "last-drill.json is not in a drill format this reads; python tools/vault.py drill writes a new record"}
    return {"when": record.get("when", ""), "passed": verdict, "manual": True, "summary": result[:200], "backup_day": "",
            "digests": None, "unresolved": 0, "differs": 0, "left_out": 0}


def vault_part(gap):
    """The cheap check's sentence (vault.problem) as a count: 0 when every source has a stored copy, None when the count is not known."""
    m = re.match(r"(\d+) source file", gap or "")
    return {"missing": int(m.group(1)) if m else (0 if not gap else None), "problem": gap or ""}


def collect():
    out = {}
    try:
        import guard
        out["guard"] = guard_part(guard.load(), guard.STALE_HOURS)
    except Exception as e:   # advice only: the page says it could not be read
        out["guard"] = {"error": str(e)[:200]}
    try:
        import backup
        c = backup.copies()
        out["backup"] = None if not c else {"at": datetime.fromtimestamp(c[0][1].stat().st_mtime).isoformat(timespec="minutes"),
                                            "copies": len(c), "stale_hours": backup.STALE_HOURS}
    except Exception as e:
        out["backup"] = {"error": str(e)[:200]}
    try:
        import vault
        out["vault"] = vault_part(vault.problem())   # path, size and presence of the stored copy only
    except Exception as e:
        out["vault"] = {"error": str(e)[:200]}
    try:
        import vault
        d = vault.last_check()
        out["deep"] = None if d is None else {"status": d.get("status", ""), "finished": d.get("finished", ""), "started": d.get("started", ""),
                                              "problem": vault.check_problem(), "every_days": vault.CHECK_DAYS}
    except Exception as e:
        out["deep"] = {"error": str(e)[:200]}
    try:
        import vault
        p = vault.VAULT / "last-drill.json"
        out["drill"] = drill_part(json.loads(p.read_text(encoding="utf-8"))) if p.exists() else None
    except Exception as e:
        out["drill"] = {"error": str(e)[:200]}
    try:
        from knowledge import knowledge_log
        h = knowledge_log.read(1)   # times and counts only: no entry text reaches the page from here
        f = h.get("failure") or None
        out["history"] = {"failure": None if not f else {"time": f.get("time", ""), "count": f.get("count", 1)},
                          "last": (h["entries"][0]["time"] if h["entries"] else None), "total": h["total"], "error": h.get("error", "")}
    except Exception as e:   # advice only: the page says it could not be read
        out["history"] = {"error": str(e)[:200]}
    return out


def status(now=None):
    """collect(), at most once a minute."""
    t = time.time() if now is None else now
    if _CACHE["value"] is None or t - _CACHE["at"] > CACHE_SECONDS:
        _CACHE.update(at=t, value=collect())
    return _CACHE["value"]
