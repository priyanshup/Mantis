"""What happened to each file in mantis/00_inbox: an explicit outcome, remembered by name and content hash (stdlib only).

    python tools/inbox_outcomes.py list                       what needs a decision, what is hidden, and the history
    python tools/inbox_outcomes.py reference NAME [--link "meeting: Pri-CK 1-1"] [--reason ...]
    python tools/inbox_outcomes.py dismiss NAME [--reason ...]
    python tools/inbox_outcomes.py snooze NAME YYYY-MM-DD
    python tools/inbox_outcomes.py digest NAME                it is read, with the rest, on the next pull
    python tools/inbox_outcomes.py undo NAME
    python tools/inbox_outcomes.py rules [add|remove PATTERN] | stale-days N

Outcomes: pending (needs a decision), digest (read on the next pull), reference (used, knowledge unchanged, linked to where it was used),
dismissed (not relevant, with an optional reason), snoozed (hidden until a date), digested (the file left the inbox, a byte-for-byte copy of it
is kept under mantis/01_sources or mantis/03_archive, where ingest puts the original, and a digest names that copy as its source), unknown (the file
left the inbox and that evidence is not there: a copy no digest names, or no copy at all, which is also what a file converted before reading or a
meeting note taken in through the lighter flow leaves, so it is not known whether a pull read it; it comes back as pending if the file returns).
A dismissed, reference or snoozed file comes back as pending only if its content changes; the same content under another name stays put.
Nothing here deletes, moves or digests a file: it only decides what the inbox list, the counts and the next pull show. Never auto-digests.
Viewing writes nothing: `list`, payload() and the counts only read. What the scan notices (a new file, a vanished one, a snooze that ended) is saved
with the next explicit decision or undo, and each decision or undo is also recorded in the knowledge history (tools/knowledge/knowledge_log.py).
The rules and the decisions live in this instance's mantis/config/inbox.json, never in the engine. Ignore rules keep files out of the inbox for good
(a pattern on the file name such as `mantis-design-*`; folder rules are refused because subfolders are never read).
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import fnmatch
import hashlib
import json
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INBOX = ROOT / "mantis" / "00_inbox"
CONFIG = ROOT / "mantis" / "config" / "inbox.json"
STATES = ("pending", "digest", "reference", "dismissed", "snoozed", "digested", "unknown", "gone")   # gone: an earlier name of unknown, read only
# Where ingest keeps the original of a digested file (workflow/ingest.md steps 3-4, meeting transcripts in transcripts/): the only evidence
# this module trusts that a vanished inbox file was digested. Its name is not evidence (ingest renames it); its content hash is.
KEPT_COPIES = (ROOT / "mantis" / "01_sources", ROOT / "mantis" / "03_archive", ROOT / "mantis" / "transcripts")
UNKNOWN_REASON = "left the inbox; no kept copy named by a digest shows that a pull read it"
UNCITED_REASON = "left the inbox; a copy is kept at {path}, but no digest names it, so it is not known whether a pull read it"
DIGESTED_REASON = "left the inbox; a copy is kept at {path} and a digest names it as its source"
LEFT = ("unknown", "gone")   # left the inbox without evidence of a pull
_SRC_PATH = re.compile(r"(?:01_sources|03_archive|transcripts)/[^\s\"',\]]+")
HIDDEN = ("reference", "dismissed", "snoozed")   # not read by a pull, not counted
KINDS = ("meeting", "task", "decision", "chat", "other")


def _now():
    return datetime.now().replace(microsecond=0).isoformat()


def _today():
    return date.today().isoformat()


def load():
    if CONFIG.exists():
        try:
            d = json.loads(CONFIG.read_text(encoding="utf-8"))
            if isinstance(d, dict):
                d.setdefault("ignore", []); d.setdefault("stale_days", 0); d.setdefault("items", {}); d.setdefault("log", [])
                return d
        except (OSError, ValueError):
            pass
    return {"ignore": [], "stale_days": 0, "items": {}, "log": []}


def save(d):
    CONFIG.parent.mkdir(parents=True, exist_ok=True)
    tmp = CONFIG.with_suffix(f".{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(d, indent=1, ensure_ascii=False), encoding="utf-8")
        for attempt in range(6):   # Windows refuses a replace for a moment while a scanner or the sync client holds the file
            try:
                os.replace(tmp, CONFIG)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        if tmp.exists():
            tmp.unlink()


def _is_ignored(name, patterns):
    low = name.lower()
    for pat in patterns:
        p = pat.strip().lower()
        if not p:
            continue
        if p.endswith("/"):
            if low.startswith(p):
                return True
        elif fnmatch.fnmatch(low, p):
            return True
    return False


def _disk_names():
    if not INBOX.exists():
        return []
    return sorted(p.name for p in INBOX.iterdir() if p.is_file() and not p.name.startswith(("answers-", "edit-", ".")))


def _hash(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _first_seen(st):
    """When the file arrived: its creation time where the system keeps one (a copy or a download gets a new one), never later than now."""
    bt = getattr(st, "st_birthtime", None)
    if not bt:
        return _now()
    try:
        return min(datetime.fromtimestamp(bt).replace(microsecond=0), datetime.now().replace(microsecond=0)).isoformat()
    except (OverflowError, OSError, ValueError):
        return _now()


_copy_hash = {}   # (path, mtime_ns, size) -> sha256, for this process


def _copies_by_size():
    by = {}
    for root in KEPT_COPIES:
        if not root.exists():
            continue
        for p in root.rglob("*"):
            try:
                if p.is_file():
                    st = p.stat(); by.setdefault(st.st_size, []).append((p, st))
            except OSError:
                continue
    return by


def _cited_sources():
    """The kept-copy paths (relative to mantis/) that a digest names in its front matter (source_file and the like)."""
    out, m = set(), KEPT_COPIES[0].parent   # mantis/: the digests sit beside the kept copies
    files = list((m / "02_digests").glob("*.md")) + list((m / "03_archive").rglob("MANTIS-DOC-*.md")) if m.exists() else []
    for p in files:
        try:
            t = p.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        if t.startswith("---"):
            out |= set(_SRC_PATH.findall(t[:t.find("\n---", 3) if t.find("\n---", 3) > 0 else 4000]))
    return out


def _evidence(r, index, cited):
    """(state, reason, evidence) for a file that left the inbox: digested only when a same-content copy is kept and a digest names it."""
    path = _kept_copy(r, index)
    rel = path.relative_to(KEPT_COPIES[0].parent).as_posix() if path else None
    if rel and rel in cited:
        return "digested", DIGESTED_REASON.format(path=rel), "kept copy named by a digest"
    return "unknown", (UNCITED_REASON.format(path=rel) if rel else UNKNOWN_REASON), ""


def _kept_copy(r, index):
    """The kept file with the same size and content hash under KEPT_COPIES, or None. Only same-size files are hashed."""
    if not r.get("hash") or r.get("size") is None:
        return None
    for p, st in index.get(r["size"], []):
        k = (str(p), st.st_mtime_ns, st.st_size)
        if k not in _copy_hash:
            try:
                _copy_hash[k] = _hash(p)
            except OSError:
                continue
        if _copy_hash[k] == r["hash"]:
            return p
    return None


def _log(d, name, was, now, reason=""):
    d["log"].append({"at": _now(), "name": name, "from": was, "to": now, "reason": reason})
    del d["log"][:-500]


# (mtime, size) cannot prove a file is unchanged: a same-length edit, a restored timestamp or a sync tool leaves both as they were.
# So the content hash is the check. Files up to SMALL_FILE are always hashed (microseconds). Larger files are hashed on every normal scan
# (the pull, session start, the Inbox page, a decision); only the cheap repeated poll that feeds counts passes fast=True and trusts the
# metadata for them, but only until VERIFY_EVERY seconds have passed since that file's content was last confirmed in this process: then the
# poll hashes it again, so a changed large file shows in the counter within that time without a manual full scan. A file found changed is
# not marked confirmed, so every poll keeps hashing it until a normal scan records the change.
SMALL_FILE = 1 << 20
VERIFY_EVERY = 300   # seconds
_confirmed = {}      # name -> (mtime_ns, size, monotonic time of the last clean hash); lives only in this process


def _trusted(name, st):
    c = _confirmed.get(name)
    return bool(c) and c[0] == st.st_mtime_ns and c[1] == st.st_size and time.monotonic() - c[2] < VERIFY_EVERY


def refresh(d=None, write=True, fast=False):
    """Reconcile the record with the folder. New files are pending; a changed file is pending again; a snooze that has run out is pending;
    a pending or digest file that left the inbox is digested only when a copy of its content is kept with the sources and a digest names it,
    otherwise unknown (it is not known whether a pull read it); an unknown file that comes back is pending. write=False reconciles in memory only. Never changes a file."""
    d = d or load()
    items, changed, index, cited = d["items"], False, None, None
    names = [n for n in _disk_names() if not _is_ignored(n, d["ignore"])]
    for n in names:
        p = INBOX / n; st = p.stat(); r = items.get(n)
        if r and r.get("mtime") == st.st_mtime_ns and r.get("size") == st.st_size and fast and st.st_size > SMALL_FILE and _trusted(n, st):
            pass
        else:
            h = _hash(p)
            if r and r.get("hash") == h:
                _confirmed[n] = (st.st_mtime_ns, st.st_size, time.monotonic())
                if r.get("mtime") != st.st_mtime_ns or r.get("size") != st.st_size:   # only metadata moved: record it, nothing else changed
                    r.update(mtime=st.st_mtime_ns, size=st.st_size); changed = True
            else:
                if r and r.get("state") in HIDDEN + ("digest",):
                    _log(d, n, r["state"], "pending", "the content changed"); r.update(hash=h, state="pending", at=_now(), mtime=st.st_mtime_ns, size=st.st_size, note="changed since you decided"); r.pop("until", None)
                elif r:
                    r.update(hash=h, mtime=st.st_mtime_ns, size=st.st_size)
                else:
                    same = next((o for o in items.values() if o.get("hash") == h and o.get("state") in ("dismissed", "reference")), None)
                    items[n] = r = {"hash": h, "state": same["state"] if same else "pending", "first_seen": _first_seen(st), "at": _now(), "mtime": st.st_mtime_ns, "size": st.st_size}
                    if same:
                        r.update(reason=same.get("reason", ""), link=same.get("link"), links=list(same.get("links") or []), note="same content as a file you already decided")
                changed = True
        r = items[n]
        if r["state"] in LEFT:
            _log(d, n, r["state"], "pending", "back in the inbox"); r.update(state="pending", at=_now(), note="back in the inbox"); changed = True
        if r["state"] == "snoozed" and r.get("until", "") <= _today():
            _log(d, n, "snoozed", "pending", "the snooze ended"); r.update(state="pending", at=_now()); r.pop("until", None); changed = True
    for n, r in list(items.items()):
        if n not in names and r["state"] in ("pending", "digest") and not _is_ignored(n, d["ignore"]):
            if index is None:
                index, cited = _copies_by_size(), _cited_sources()
            state, reason, ev = _evidence(r, index, cited)
            _log(d, n, r["state"], state, reason); r.update(state=state, at=_now(), note=reason if state == "unknown" else "")
            if ev:
                r["evidence"] = ev
            changed = True
    if changed and write:
        save(d)
    return d


def waiting_names(d=None, write=True, fast=False):
    """File names a pull reads: pending (undecided, so the default) and digest. write=False only reads: the pull, the counts and the session hook never write."""
    d = refresh(d, write, fast)
    return sorted(n for n in _disk_names() if n in d["items"] and d["items"][n]["state"] in ("pending", "digest") and not _is_ignored(n, d["ignore"]))


def _deferred():
    """File names the owner set aside in settings ("deferred_inbox"): not read by a pull and not waiting for a decision, so never counted."""
    try:
        import local_config
        v = local_config.load().get("deferred_inbox", [])
        return {str(x) for x in v} if isinstance(v, list) else set()
    except Exception:   # unreadable settings (local_config already warns on stderr): nothing is deferred, so a file errs toward being shown, never hidden
        return set()


def needs_decision(d=None, write=True, fast=False):
    d = refresh(d, write, fast); skip = _deferred()
    return sorted(n for n, r in d["items"].items() if r["state"] == "pending" and n not in skip and (INBOX / n).exists() and not _is_ignored(n, d["ignore"]))


def payload(d=None):
    """Everything the Sources > Inbox view shows. Read-only: it never saves the record, whatever the scan noticed."""
    d = refresh(d, write=False); today = date.today(); stale_days = int(d.get("stale_days") or 0); rows, hist = [], []; skip = _deferred(); index = cited = None
    for n, r in sorted(d["items"].items(), key=lambda kv: kv[1].get("first_seen", "")):
        if _is_ignored(n, d["ignore"]):
            continue
        exists = (INBOX / n).exists()
        base = {"name": n, "state": r["state"], "at": r.get("at", ""), "reason": r.get("reason", ""), "link": r.get("link"), "links": r.get("links") or ([r["link"]] if r.get("link") else []), "until": r.get("until", ""), "note": r.get("note", ""), "exists": exists}
        if r["state"] in ("pending", "digest") and exists:
            age = (today - datetime.fromisoformat(r.get("first_seen", _now())).date()).days
            rows.append({**base, "age_days": age, "stale": bool(stale_days and r["state"] == "pending" and age >= stale_days and n not in skip),
                         "note": ("deferred in settings: not read by a pull, not counted" if n in skip else base["note"]), "deferred": n in skip})
        else:
            if r["state"] == "digested" and not r.get("evidence"):   # recorded before the evidence check: kept as it was, shown with what the check finds now
                if index is None:
                    index, cited = _copies_by_size(), _cited_sources()
                if _evidence(r, index, cited)[0] != "digested":
                    base["note"] = (base["note"] + " · " if base["note"] else "") + "recorded as digested before Mantis checked; not verified: no kept copy named by a digest was found"
            if r["state"] == "gone":   # an earlier name of unknown
                base["state"] = "unknown"
            hist.append(base)
    hist.sort(key=lambda x: x["at"], reverse=True)
    return {"items": rows, "history": hist[:200], "ignore": list(d["ignore"]), "stale_days": stale_days, "pending": sum(1 for x in rows if x["state"] == "pending" and not x["deferred"])}


def _check_names(d, names):
    out = []
    for n in names:
        n = str(n)
        if n not in d["items"] or not (INBOX / n).exists() and d["items"][n]["state"] not in HIDDEN:
            raise ValueError(f"{n} is not in the inbox")
        out.append(n)
    if not out:
        raise ValueError("choose at least one file")
    return out


NOT_RECORDED = "Saved, but not recorded in the knowledge history."
IBX_SAY = {"digest": "queued for the next pull", "reference": "used as reference", "dismissed": "not relevant", "snoozed": "snoozed"}
SAID = {"digest": "queued for the next pull", "reference": "marked used as reference", "dismissed": "marked not relevant",
        "snoozed": "snoozed", "pending": "marked as needing a decision"}


def _history(route, action, names, detail, outcome="ok"):
    """One entry in the shared knowledge history (tools/knowledge/knowledge_log.py). True when it was recorded; never raises.
    Only the record file and the inbox file paths are named: no file content and no typed reason."""
    files = ["mantis/config/inbox.json"] + [f"mantis/00_inbox/{n}" for n in names]
    try:
        from knowledge import knowledge_log
        return knowledge_log.record(route, action, files, approval=None, detail=detail, outcome=outcome) is True
    except Exception:   # the history must never break a saved choice: False makes the caller say the change was not recorded
        return False


def _save_logged(d, route, action, names, detail):
    """Save the record, then record the change in the history. A failed save is recorded as failed and raised. Returns whether the history has it."""
    try:
        save(d)
    except Exception:
        _history(route, action, names, detail, "failed")
        raise
    return _history(route, action, names, detail)


def decide(names, outcome, reason="", link=None, until=""):
    """Set one outcome for several files. `link` is {"kind", "label", "ref"} for a reference. Returns the names changed."""
    return decide_logged(names, outcome, reason, link, until)[0]


def decide_logged(names, outcome, reason="", link=None, until=""):
    """decide(), and whether the knowledge history recorded it: (names, recorded)."""
    if outcome not in ("digest", "reference", "dismissed", "snoozed", "pending"):
        raise ValueError("unknown outcome")
    d = refresh(write=False); names = _check_names(d, names)
    reason = " ".join(str(reason or "").split())[:300]
    if outcome == "snoozed":
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(until or "")) or str(until) <= _today():
            raise ValueError("choose a date after today")
    lnk = None
    if outcome == "reference":
        kind = str((link or {}).get("kind", "other")); kind = kind if kind in KINDS else "other"
        label = " ".join(str((link or {}).get("label", "")).split())[:200]
        if not label:
            raise ValueError("say where it was used (a meeting, task, decision or chat)")
        lnk = {"kind": kind, "label": label, "ref": " ".join(str((link or {}).get("ref", "")).split())[:200]}
    for n in names:
        r = d["items"][n]; was = r["state"]
        r.update(prev=was, state=outcome, at=_now(), reason=reason, note="")
        if outcome == "reference" and was == "reference" and lnk:   # used again somewhere else: the earlier places are kept
            r["links"] = (r.get("links") or ([r["link"]] if r.get("link") else [])) + [lnk]
        else:
            r["links"] = [lnk] if lnk else []
        r["link"] = lnk
        if outcome == "snoozed":
            r["until"] = str(until)
        else:
            r.pop("until", None)
        _log(d, n, was, outcome, reason)
    detail = f"{len(names)} file{'' if len(names) == 1 else 's'} {SAID[outcome]}" + (f" until {until}" if outcome == "snoozed" else "") + (f", used in a {lnk['kind']}" if lnk else "")
    return names, _save_logged(d, "inbox.decide", SAID[outcome], names, detail)


def undo(name):
    """Put a decided file back to needing a decision (a digested file cannot be undone here: use the pull's Undo)."""
    return undo_logged(name)[0]


def undo_logged(name):
    """undo(), and whether the knowledge history recorded it: (name, recorded)."""
    name = str(name)
    d = refresh(write=False); r = d["items"].get(name)
    if not r or r["state"] not in HIDDEN + ("digest",) or not (INBOX / name).exists():
        raise ValueError("only a decision about a file still in the inbox can be undone")
    was = r["state"]
    _log(d, name, was, "pending", "undone"); r.update(state="pending", at=_now(), reason="", note="")
    r["link"] = None; r["links"] = []; r.pop("until", None)
    return name, _save_logged(d, "inbox.undo", "put back to needing a decision", [name], f"undid {IBX_SAY.get(was, was)}")


def add_rule(pattern):
    p = " ".join(str(pattern).split())[:120]
    if not p or p in ("*", "*.*", "/"):
        raise ValueError("that pattern would hide every file")
    if "/" in p or "\\" in p:
        raise ValueError("folder rules are not supported yet: the inbox lists only the files directly in mantis/00_inbox and never reads subfolders, so a folder rule could not match anything. Use a file-name pattern such as mantis-design-*")
    d = load()
    if p not in d["ignore"]:
        d["ignore"].append(p); save(d)
    return d["ignore"]


def remove_rule(pattern):
    d = load(); d["ignore"] = [x for x in d["ignore"] if x != pattern]; save(d)
    return d["ignore"]


def set_stale_days(n):
    n = int(n)
    if n < 0 or n > 365:
        raise ValueError("choose 0 (off) to 365 days")
    d = load(); d["stale_days"] = n; save(d)
    return n


def act(b):
    """One call for the site: {"action": "list"|"decide"|"undo"|"rule-add"|"rule-remove"|"stale-days", ...} -> the new payload.
    "list" only reads. After a decision or undo the payload carries "recorded" (the knowledge history has it) and, when it does not, "warning"."""
    a = str(b.get("action", "list")); recorded = None
    if a == "decide":
        recorded = decide_logged(b.get("names") or [], str(b.get("outcome", "")), b.get("reason", ""), b.get("link"), b.get("until", ""))[1]
    elif a == "undo":
        recorded = undo_logged(b.get("name", ""))[1]
    elif a == "rule-add":
        add_rule(b.get("pattern", ""))
    elif a == "rule-remove":
        remove_rule(str(b.get("pattern", "")))
    elif a == "stale-days":
        set_stale_days(b.get("days", 0))
    elif a != "list":
        raise ValueError("unknown action")
    out = payload()
    if recorded is not None:
        out["recorded"] = recorded
        if not recorded:
            out["warning"] = NOT_RECORDED
    return out


def main(argv):
    if not argv or argv[0] == "list":
        p = payload()
        print(f"Needs a decision: {p['pending']}")
        for x in p["items"]:
            print(f"  {x['state']:8s} {x['name']}  ({x['age_days']} days{', stale' if x['stale'] else ''})")
        print("History:")
        for x in p["history"][:20]:
            print(f"  {x['state']:10s} {x['name']}  {x['reason']}")
        print("Ignore rules:", p["ignore"] or "none")
        return 0
    cmd, rest = argv[0], argv[1:]
    opt = lambda k: (rest[rest.index(k) + 1] if k in rest and rest.index(k) + 1 < len(rest) else "")
    try:
        def said(head, res):
            print(head, res[0])
            if not res[1]:
                print(NOT_RECORDED)
        if cmd == "reference":
            lab = opt("--link"); kind, _, label = lab.partition(":"); link = {"kind": kind.strip().lower() if label else "other", "label": (label or lab).strip()}
            said("Marked used as reference:", decide_logged([rest[0]], "reference", opt("--reason"), link))
        elif cmd == "dismiss":
            said("Dismissed:", decide_logged([rest[0]], "dismissed", opt("--reason")))
        elif cmd == "snooze":
            said("Snoozed:", decide_logged([rest[0]], "snoozed", until=rest[1]))
        elif cmd == "digest":
            said("Queued for the next pull:", decide_logged([rest[0]], "digest"))
        elif cmd == "undo":
            said("Back in the inbox:", undo_logged(rest[0]))
        elif cmd == "rules":
            if rest[:1] == ["add"]:
                print(add_rule(rest[1]))
            elif rest[:1] == ["remove"]:
                print(remove_rule(rest[1]))
            else:
                print(load()["ignore"])
        elif cmd == "stale-days":
            print("Stale after days:", set_stale_days(rest[0]))
        else:
            print(__doc__); return 2
    except (ValueError, IndexError) as e:
        print("Not done:", e); return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
