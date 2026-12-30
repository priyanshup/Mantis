"""Append-only history of knowledge changes made through Mantis's own write routes (review B19).

Contract (fixed; other modules call it):
    record(route, action, files, approval=None, detail="", outcome="ok") -> bool
        route    which supported write route made the change, e.g. "pulldraft.apply", "site.apply", "entry.status", "inbox.decide"
        action   a short verb phrase, e.g. "wrote digest section", "marked digested", "undid apply"
        files    repo-relative paths written (no file contents)
        approval an approval reference when the route has one (proposal id, approval record time), else None
        detail   one short line, no source content
        outcome  "ok", "failed" or "partial"
    Returns True when the entry was appended, False when the history could not be written. It never raises: a caller that gets
    False must tell the owner the change was made but is not in the history (NOT_RECORDED, suffix()).

    read(limit=10) -> {"entries": newest first, "total", "unreadable", "failure", "started", "log"}   for Sources > History and Health

Where it lives: mantis/state/knowledge-history.jsonl, one JSON object per line. mantis/ is ignored by git except its README (the .gitignore
allow-list), and mantis/state/ is in the daily backup (backup.py INCLUDE), so the history stays on this machine and is restored with the rest.

What it is and is not (keep this true; the Sources > History widget says the same):
- It starts when this file was introduced. Nothing is backfilled: earlier changes are not in it.
- Only the routes that call record() are in it. A file edited by hand, or by an assistant editing files directly, bypasses it.
- "actor" is the kind of route ("via site", "via command line", "via unattended job"), never a person: nothing here verifies who acted.
- It stores no source content: paths, a short action, an approval reference and one short line, each capped.

Safety: every append takes a cross-process lock (buildlock.Lock on knowledge-history.lock) and a thread lock, and writes one whole line in one
call. If the file ends in a torn line (a crash mid-write), the next append starts on a new line, and readers skip and count any line they cannot
read. A failed append leaves knowledge-history-failed.json (time, route, action, error, how many so far); writing that marker never raises either.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, os, threading
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
LOG = Path(os.environ["MANTIS_KNOWLEDGE_LOG"]) if os.environ.get("MANTIS_KNOWLEDGE_LOG") else ROOT / "mantis" / "state" / "knowledge-history.jsonl"   # tests point it elsewhere
NOT_RECORDED = "written, but not recorded in the history"
# What the history records and what it does not, shown on Sources > History. tests/test_knowledge_log.py checks it against the code: every module
# that writes an entry is named under COVERED, and no module under NOT_COVERED writes one. (module, what it covers or leaves out)
COVERED = [
    ("pullkit/applylog.py", "Apply on Sources, one entry per card"), ("pullkit/appview.py", "Undo of an Apply on Sources"),
    ("pulldraft.py", "the chat pull writing a card's digest section and card paragraph"),
    ("entry.py", "register commands: add, status, close, reopen, priority, note, apply (reopen is also the site's Undo of an automatic close)"),
    ("cardreview.py", "marking a digest reviewed on a card"), ("meetingnotes.py", "saving a rolling meeting digest"),
    ("docdate.py", "adding document dates to digests"), ("entities.py", "changes to the entity register"),
    ("inbox_outcomes.py", "inbox decisions and their undo, on Sources or the command line"),
    ("webserver/routes.py", "Map, Skip and their Undo on Sources"),
    ("cardpass.py", "applying a card pass proposal, only as the bytes whose sha the owner gave"),
    ("folder_moves.py", "the one-off move of data files to state/, transcripts/ and outputs/files/ (names only)"),
]
NOT_COVERED = [
    (None, "files edited directly, by hand or by an assistant, including the steps of a chat ingest that edit files"),
    ("pull.py", "done, skip and finish in the chat pull, which clear waiting rows"),
    ("apply_edits.py", "page, epic and story edits saved from the site"), ("decisions.py", "marking a decision reviewed"),
    ("consolidate.py", "archiving digests"), ("estimates.py", "importing estimates onto cards"), ("prune_sources.py", "pruning source snapshots"),
    ("maintain.py", "automatic housekeeping"),
    ("freshness.py", "freshness review marks"), ("corefresh.py", "core-file review marks"),
    ("atl.py", "settings and mirror writes outside Map and Skip (filters, atl.py issue and page)"),
    ("webserver/focus.py", "follow, roadmap and archive choices on Features (the focus file)"),
    ("assets.py", "image ignore decisions and the image register"), ("support.py", "the source-support verdicts and their run log"),
    ("knowledge/cards.py", "the generated part of each card, rewritten by every rebuild"), ("index_gen.py", "the generated document index pages"),
    ("changes.py", "the change log and output sync files the rebuild keeps"), ("diagramdraft.py", "diagram drafts saved under outputs"),
    ("jobguard.py", "putting back files an unattended job changed, and its restore command"),
    ("backup.py", "restoring a file from a daily backup"),
]
OUTCOMES = ("ok", "failed", "partial")
WAIT_S = 10            # for the lock; an append holds it for milliseconds
MAX_FILES, MAX_PATH, MAX_ACTION, MAX_DETAIL, MAX_APPROVAL = 40, 200, 120, 200, 120
_THREAD = threading.Lock()
_LOCKS = {}   # one buildlock.Lock per lock file: each instance registers an exit hook once, so a long-running server does not pile them up
SITE_ROUTES = ("site.", "inbox.", "mapping.")   # routes the site server runs; everything else is a command


def _lock_path():
    return LOG.with_name(LOG.stem + ".lock")


def _fail_path():
    return LOG.with_name(LOG.stem + "-failed.json")


def _line(s, cap):
    s = " ".join(str(s if s is not None else "").split())
    return s if len(s) <= cap else s[:cap - 1] + "…"


def _rel(f):
    """A repo-relative path with forward slashes; an absolute path inside the repo is made relative, one outside keeps only its name."""
    p = str(f).replace("\\", "/")
    try:
        q = Path(f)
        if q.is_absolute():
            try:
                p = q.resolve().relative_to(ROOT.resolve()).as_posix()
            except ValueError:
                p = q.name
    except (TypeError, ValueError, OSError):
        pass
    return _line(p, MAX_PATH)


def actor(route):
    """The kind of route, said honestly: never a name, and nothing verified."""
    if os.environ.get("MANTIS_UNATTENDED"):
        return "via unattended job"
    if os.environ.get("MANTIS_VIA_SITE"):   # a command the site server runs as a child (the Undo of an automatic close, L14)
        return "via site"
    return "via site" if str(route).startswith(SITE_ROUTES) else "via command line"


def entry(route, action, files, approval=None, detail="", outcome="ok"):
    """The record() would append (pure apart from the clock and the environment)."""
    if isinstance(files, (str, Path)):
        files = [files]
    fl = [_rel(f) for f in list(files or [])[:MAX_FILES]]
    more = max(0, len(list(files or [])) - MAX_FILES)
    out = {"time": datetime.now().astimezone().isoformat(timespec="seconds"), "route": _line(route, 60), "action": _line(action, MAX_ACTION),
           "files": fl, "approval": _line(approval, MAX_APPROVAL) if approval not in (None, "") else None, "detail": _line(detail, MAX_DETAIL),
           "outcome": outcome if outcome in OUTCOMES else "failed", "actor": actor(route)}
    if more:
        out["more_files"] = more
    return out


def _append(data):
    LOG.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(LOG, os.O_WRONLY | os.O_CREAT | os.O_APPEND | getattr(os, "O_BINARY", 0))
    try:
        size = os.fstat(fd).st_size
        if size:   # a torn last line (crash mid-write): start on a fresh line so this one stays whole
            with open(LOG, "rb") as f:
                f.seek(size - 1)
                if f.read(1) != b"\n":
                    data = b"\n" + data
        if os.write(fd, data) != len(data):
            raise OSError("the line was not written whole")
        os.fsync(fd)
    finally:
        os.close(fd)


def _mark_failure(e_text, route, action):
    try:
        p = _fail_path()
        try:
            prev = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            prev = {}
        n = (prev.get("count") or 0) + 1 if isinstance(prev, dict) else 1
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps({"time": datetime.now().astimezone().isoformat(timespec="seconds"), "route": _line(route, 60),
                                 "action": _line(action, MAX_ACTION), "error": _line(e_text, 200), "count": n}, ensure_ascii=False), encoding="utf-8")
    except Exception:   # the failure note itself could not be written: record() still returns False, so the caller reports it
        pass


def record(route, action, files, approval=None, detail="", outcome="ok"):
    try:
        data = (json.dumps(entry(route, action, files, approval, detail, outcome), ensure_ascii=False) + "\n").encode("utf-8")
        import buildlock
        with _THREAD:
            lk = _LOCKS.get(_lock_path()) or _LOCKS.setdefault(_lock_path(), buildlock.Lock(_lock_path()))
            lk.acquire(wait_seconds=WAIT_S, poll=0.02)
            try:
                _append(data)
            finally:
                lk.release()
        return True
    except Exception as e:
        _mark_failure(f"{type(e).__name__}: {e}", route, action)
        return False


def suffix(ok):
    """What a route adds to its own report: "" when recorded, else the plain warning."""
    return "" if ok else f" ({NOT_RECORDED}.)"


def failure():
    """The last failed append, or None."""
    try:
        f = json.loads(_fail_path().read_text(encoding="utf-8"))
        return f if isinstance(f, dict) else None
    except (OSError, ValueError):
        return None


def _good(o):
    return isinstance(o, dict) and isinstance(o.get("time"), str) and isinstance(o.get("route"), str)


def read(limit=10):
    """The newest `limit` entries, newest first, with counts. Never raises: a log that cannot be read says so in "error"."""
    out = {"entries": [], "total": 0, "unreadable": 0, "failure": failure(), "started": None, "log": LOG.relative_to(ROOT).as_posix() if LOG.is_relative_to(ROOT) else LOG.name, "error": "",
           "covered": [w for _, w in COVERED], "not_covered": [w for _, w in NOT_COVERED]}
    try:
        raw = LOG.read_bytes() if LOG.exists() else b""
    except OSError as e:
        out["error"] = f"The history could not be read ({type(e).__name__})."
        return out
    good = []
    for ln in raw.split(b"\n"):
        if not ln.strip():
            continue
        try:
            o = json.loads(ln.decode("utf-8"))
        except (UnicodeDecodeError, ValueError):
            o = None
        if _good(o):
            good.append(o)
        else:
            out["unreadable"] += 1
    keys = ("time", "route", "action", "files", "approval", "detail", "outcome", "actor", "more_files")
    out["total"], out["started"] = len(good), (good[0]["time"] if good else None)
    out["entries"] = [{k: o.get(k) for k in keys if k in o} for o in reversed(good[-max(0, int(limit)):])] if limit else []
    return out
