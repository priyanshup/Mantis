"""Health history: what is wrong now, what stopped being wrong, what could not be checked. Stdlib only.

maintain.py builds the health report from scratch on every run, so a finding that disappears used to leave no trace and a
check that did not run looked the same as a check that found nothing. This module keeps a small record in
mantis/knowledge/map/health-state.json and reconciles each run against it:

    current     reported by this run
    resolved    was current, its check RAN and no longer reports it (kept in history, never deleted)
    unverified  was current, but its area's check failed, was skipped or was not run (kept visible, last_seen unchanged)

A resolved finding that returns is current again (its `reopened` count goes up). Nothing here decides for the owner:
a finding leaves "current" only when its own check stops reporting it.
"""
import json, re, shutil
from pathlib import Path

VERSION = 1
PATHISH = re.compile(r"[\w./\\-]+\.\w{1,5}\b")
DOC_ID = re.compile(r"MANTIS-[A-Z0-9][\w-]*")


def _norm(text):
    """Message text without dates, digits and extra spaces, so 'waiting 3 day(s)' and 'waiting 4 day(s)' are one finding."""
    text = re.sub(r"\d{4}-\d{2}-\d{2}", "", text or "")
    text = re.sub(r"\d+", "", text)
    return re.sub(r"\s+", " ", text).strip().lower()


def identity(item):
    """A stable id for a finding: area plus subject. An item may carry an explicit `key`."""
    area = item.get("area", "")
    if item.get("key"):
        return f"{area}|{item['key']}"
    msg = item.get("msg", "")
    if area == "Core files":
        m = PATHISH.search(msg)
        if m:
            return f"{area}|{m.group(0).replace(chr(92), '/')}"
    if area == "Inbox":
        return f"{area}|{msg.split(' (')[0].strip()}"
    return f"{area}|{_norm(msg)[:160]}"


def alert_key(slug, what):
    """Identity subject of a card-citation alert: the card and the document IDs named (not the day count or wording)."""
    ids = sorted(set(DOC_ID.findall(what or "")))
    return f"{slug}:{','.join(ids) if ids else _norm(what)[:80]}"


def alert_still_holds(what, uncited):
    """True when a listed document named in the alert is still uncited by the card now (`uncited` = cards.uncited_sources(card))."""
    return any(d in (what or "") for d in uncited or [])


def empty_state():
    return {"version": VERSION, "updated": "", "findings": {}}


def load_state(path):
    """(state, status): status is 'ok', 'missing' or 'corrupt'. Never raises."""
    p = Path(path)
    if not p.exists():
        return empty_state(), "missing"
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("findings"), dict):
            data.setdefault("version", VERSION)
            return data, "ok"
    except (OSError, ValueError):
        pass
    return empty_state(), "corrupt"


def save_state(path, state, writer=None):
    """Write the state; the old file is kept beside it first (.prev if it parsed, .corrupt if it did not). Returns True when it wrote.
    `writer(path, text)` defaults to textcache.write. The copies are not *.bak: maintain.py's cleanup deletes those."""
    p = Path(path)
    text = json.dumps(state, indent=1, ensure_ascii=False, sort_keys=True) + "\n"
    if writer is None:
        import textcache
        writer = textcache.write
    if p.exists():
        try:
            if p.read_text(encoding="utf-8") == text:
                return False
        except OSError:
            pass
        _, status = load_state(p)
        try:
            shutil.copy2(p, p.with_name(p.name + (".prev" if status == "ok" else ".corrupt")))
        except OSError:
            pass
    p.parent.mkdir(parents=True, exist_ok=True)
    writer(p, text)
    return True


def reconcile(previous_state, items, unverified_areas, today):
    """Returns (new_state, split). split = {current, resolved, unverified, reopened}.

    current: this run's items, each with its `id`. resolved: records resolved in this run. unverified: records of earlier
    current findings in areas whose check did not run. reopened: how many resolved findings came back this run."""
    prev = (previous_state or {}).get("findings", {}) if isinstance(previous_state, dict) else {}
    unverified_areas = set(unverified_areas or [])
    found, current = {}, []
    for it in items:
        fid = identity(it)
        current.append({**it, "id": fid})
        found.setdefault(fid, it)
    new, resolved, unverified, reopened = {}, [], [], 0
    for fid, it in found.items():
        old = prev.get(fid, {})
        rec = {"id": fid, "area": it.get("area", ""), "level": it.get("level", "info"), "msg": it.get("msg", ""),
               "first_seen": old.get("first_seen", today), "last_seen": today, "status": "current",
               "reopened": old.get("reopened", 0)}
        if old.get("status") == "resolved":
            rec["reopened"] += 1
            rec["last_resolved_on"] = old.get("resolved_on", "")
            reopened += 1
        elif old.get("last_resolved_on"):
            rec["last_resolved_on"] = old["last_resolved_on"]
        new[fid] = rec
    for fid, old in prev.items():
        if fid in new or not isinstance(old, dict):
            continue
        rec = dict(old)
        if old.get("status") in ("current", "unverified"):
            if old.get("area") in unverified_areas:
                rec["status"] = "unverified"      # last_seen stays: it was not seen this run
                unverified.append(rec)
            else:
                rec.update(status="resolved", resolved_on=today)
                resolved.append(rec)
        new[fid] = rec
    state = {"version": VERSION, "updated": today, "findings": new}
    return state, {"current": current, "resolved": resolved, "unverified": unverified, "reopened": reopened}


def history(state, limit=20):
    """Resolved findings in the state, latest first."""
    rs = [r for r in (state or {}).get("findings", {}).values() if r.get("status") == "resolved"]
    return sorted(rs, key=lambda r: (r.get("resolved_on", ""), r.get("id", "")), reverse=True)[:limit]


def stale(state):
    """All findings the state holds as unverified, oldest last_seen first."""
    rs = [r for r in (state or {}).get("findings", {}).values() if r.get("status") == "unverified"]
    return sorted(rs, key=lambda r: (r.get("last_seen", ""), r.get("id", "")))
