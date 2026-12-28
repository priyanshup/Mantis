"""The owner's task list (MANTIS-IMP-018): storage, validation and the daily rollover.

Shared by tools/serve.py (the site's Today page) and tools/tasks.py (Claude adds tasks and
reminders on request). Data lives in mantis/tasks/:
    tasks.json        {"rev": n, "rollover": "YYYY-MM-DD", "dismissed": [...], "tasks": [...], "groups": [...]}
    archive.json      done tasks from earlier days, deleted 7 days after archiving
    suggestions.json  Claude's daily nudges for the brief (written by Claude, read by the page)

A task: id, title, status (todo | doing | blocked | done | parked | deleted), priority (high | medium | low | ""),
estimate (minutes), day (the date it is planned for, "" for the backlog), due, remind_on,
contact (who to reach out to), comments [{at, text}], created, done_at, order (rank, low = top),
was (the status before deletion), deleted_at, group and pin. Deleted tasks stay restorable for 7 days.

Status (2026-12-01) is the owner's own call, never inferred: todo = New (not started), doing = In progress, blocked = the owner
marked it blocked, done = the owner completed it. These are Mantis task statuses: no Jira ticket, question or knowledge changes with
them, and age, inactivity or a Jira dependency never sets "blocked". A task with no valid status is read as done when it has a
done_at date and as todo otherwise (`migrate_status`); a richer status is never overwritten.

Groups (2026-10-31) are the owner's own: {id, name, card, pin, collapsed}, card being a feature or topic slug
when the group is that feature's tasks, "" for a custom group. Mantis never assigns a group, and a group is
only a label on the task list: no card or knowledge is created, and the daily rollover drops a group once it
has no open or parked task left.

Today's ranking: groups and ungrouped tasks rank together by priority, then the sooner due date, then the
shorter estimate; a group ranks as its best open task. `pin` (null or a slot, 0 = top) is where the owner
dragged a task or group; it outranks priority, due date and estimate, and holds until the task leaves Today
(done, parked, deleted, moved to another day) or changes group. A task's pin counts within its group, a group's and an ungrouped task's within the list.
"""
from daily import datafile
import os, re, time, uuid
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
DIR = ROOT / "mantis" / "tasks"
TASKS, ARCHIVE, SUGGEST = DIR / "tasks.json", DIR / "archive.json", DIR / "suggestions.json"
LOCK = DIR / ".lock"
STATUS = {"todo", "doing", "blocked", "done", "parked", "deleted"}
OPEN = ("todo", "doing", "blocked")   # on the owner's plan: every reader that means "not finished" uses this, never its own list
LABEL = {"todo": "New", "doing": "In progress", "blocked": "Blocked", "done": "Done", "parked": "Parked", "deleted": "Deleted"}
PRIO = {"high", "medium", "low", ""}
DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
KEEP_DAYS = 7


def _pin(v):
    """A dragged-to slot, or None when Mantis ranks the item."""
    return int(v) if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 10000 else None


def today():
    return date.today().isoformat()


def _read(p, default):
    return datafile.read(p, default)   # a file that cannot be read stops the action; it is never replaced by an empty one


def _write(p, data):
    datafile.write(p, data)


def _locked(fn):
    DIR.mkdir(parents=True, exist_ok=True)
    for _ in range(100):
        try:
            fd = os.open(LOCK, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            break
        except FileExistsError:
            if time.time() - LOCK.stat().st_mtime > 30:
                LOCK.unlink(missing_ok=True)
            time.sleep(0.05)
    else:
        raise OSError("task list is busy; try again")
    try:
        return fn()
    finally:
        os.close(fd)
        LOCK.unlink(missing_ok=True)


def migrate_status(t):
    """The status a stored task stands for. A valid status is kept as it is (nothing richer is overwritten); a missing or
    unknown one becomes done when the task has a completion date and todo (New) otherwise. Pure: it changes nothing on disk,
    so opening a page never rewrites the list, and running it again gives the same answer."""
    s = t.get("status")
    if s in STATUS:
        return s
    return "done" if DATE.match(str(t.get("done_at") or "")) else "todo"


def clean_task(t):
    """Validate one task coming from the page or the CLI; drop anything unexpected."""
    s = lambda v, n: " ".join(str(v or "").split())[:n]
    d = lambda v: str(v) if DATE.match(str(v or "")) else ""
    out = {"id": s(t.get("id"), 40) or uuid.uuid4().hex[:10], "title": s(t.get("title"), 300),
           "status": migrate_status(t),
           "priority": t.get("priority") if t.get("priority") in PRIO else "",
           "estimate": max(0, min(int(t.get("estimate") or 0), 24 * 60)) if str(t.get("estimate") or "0").isdigit() else 0,
           "day": d(t.get("day")), "due": d(t.get("due")), "remind_on": d(t.get("remind_on")),
           "contact": s(t.get("contact"), 120), "created": d(t.get("created")) or today(),
           "done_at": d(t.get("done_at")), "order": float(t.get("order") or 0),
           "source": s(t.get("source"), 120), "deleted_at": d(t.get("deleted_at")),
           "was": t.get("was") if t.get("was") in STATUS - {"deleted"} else "", "group": s(t.get("group"), 40),
           "pin": _pin(t.get("pin")),
           "comments": [{"at": s(c.get("at"), 20), "text": str(c.get("text") or "")[:2000]} for c in (t.get("comments") or [])[:100] if isinstance(c, dict)]}
    if not out["title"]:
        raise ValueError("a task needs a title")
    return out


def clean_groups(groups):
    """The owner's groups. The old placeholder entry with id "" (tasks in no group) is dropped: ranking is
    computed now, not kept as the list's order."""
    s = lambda v, n: " ".join(str(v or "").split())[:n]
    out, seen = [], set()
    for g in (groups or [])[:200]:
        if not isinstance(g, dict):
            continue
        gid = s(g.get("id"), 40)
        if not gid or gid in seen or not s(g.get("name"), 80):
            continue
        seen.add(gid)
        out.append({"id": gid, "name": s(g.get("name"), 80), "card": s(g.get("card"), 80),
                    "pin": _pin(g.get("pin")), "collapsed": g.get("collapsed") is True})
    return out


def rollover(state):
    """Once a day: archive tasks done before today, drop archive entries older than 7 days, purge tasks
    deleted more than 7 days ago, and forget groups with no open or parked task left."""
    if state.get("rollover") == today():
        return state
    keep, moved = [], []
    cutoff = (date.today() - timedelta(days=KEEP_DAYS)).isoformat()
    for t in state["tasks"]:
        if t["status"] == "deleted" and (t.get("deleted_at") or "") <= cutoff:   # a week after deletion, to the day
            continue
        (moved if t["status"] == "done" and (t.get("done_at") or "") < today() else keep).append(t)
    arch = _read(ARCHIVE, [])
    arch += [dict(t, archived=today()) for t in moved]
    arch = [a for a in arch if a.get("archived", "") >= cutoff]
    _write(ARCHIVE, arch)
    # A group lives only while it has open or parked work: once its last task is done or deleted, the next
    # day's rollover forgets the name (a feature group points at its card, which stays; picking it again
    # brings the group back). A task restored later simply comes back ungrouped.
    used = {t.get("group") for t in keep if t["status"] in OPEN + ("parked",)}
    groups = [g for g in state.get("groups", []) if g.get("id") and g["id"] in used]
    state.update(tasks=keep, rollover=today(), groups=groups)
    return state


def load():
    def go():
        st = _read(TASKS, {"rev": 0, "rollover": "", "dismissed": [], "tasks": []})
        before = st.get("rollover")
        for t in st["tasks"]:
            t["status"] = migrate_status(t)   # in memory: a page that only reads never rewrites the list
        st = rollover(st)
        if st.get("rollover") != before:
            st["rev"] = st.get("rev", 0) + 1
            _write(TASKS, st)
        return st
    return _locked(go)


def save(tasks, rev, dismissed=None, groups=None):
    """Replace the list if `rev` matches (another tab may have saved meanwhile). Returns the new state."""
    def go():
        st = _read(TASKS, {"rev": 0, "rollover": today(), "dismissed": [], "tasks": []})
        if int(rev) != st.get("rev", 0):
            raise RuntimeError("conflict")
        clean = []
        for t in tasks[:2000]:
            try:
                clean.append(clean_task(t))
            except (ValueError, TypeError, AttributeError):
                pass   # a blank or broken row is dropped, never the whole list
        st.update(tasks=clean, rev=st.get("rev", 0) + 1)
        if dismissed is not None:
            st["dismissed"] = [str(x)[:60] for x in dismissed][-500:]
        if groups is not None:
            st["groups"] = clean_groups(groups)
        _write(TASKS, rollover(st))
        return st
    return _locked(go)


def add(task):
    """Append one task at the top of its day (used by tools/tasks.py)."""
    def go():
        st = _read(TASKS, {"rev": 0, "rollover": today(), "dismissed": [], "tasks": []})
        t = clean_task(task)
        t["order"] = min([x["order"] for x in st["tasks"]] + [1]) - 1
        st["tasks"].append(t)
        st["rev"] = st.get("rev", 0) + 1
        _write(TASKS, st)
        return t
    return _locked(go)


def edit(fn):
    """Change the stored list in place under the lock; fn changes the state and returns something truthy
    when it did (only then is the list saved). Returns fn's result."""
    def go():
        st = _read(TASKS, {"rev": 0, "rollover": today(), "dismissed": [], "tasks": []})
        out = fn(st)
        if out:
            st["rev"] = st.get("rev", 0) + 1
            _write(TASKS, st)
        return out
    return _locked(go)


# Same task, different wording (2026-11-03): a suggestion or a new task matches a task already on the list
# when, leaving out filler words, at least 60% of their words are shared (and at least two). Code only, no AI.
FILLER = {"a", "an", "the", "and", "or", "to", "with", "for", "of", "on", "in", "at", "by", "about", "from",
          "whether", "if", "is", "be", "can", "it", "this", "that"}
SAME = 0.6


def _words(title):
    return set(re.findall(r"[a-z0-9]+", str(title).lower())) - FILLER


def match(title, tasks, task_id=""):
    """The task already on the list that `title` (or `task_id`) stands for, or None. Deleted tasks never match;
    an open or parked one wins over one done today."""
    live = [t for t in tasks if t.get("status") != "deleted"]
    if task_id:
        hit = next((t for t in live if t["id"] == task_id), None)
        if hit:
            return hit
    w, best = _words(title), (0, 0, None)
    for t in live:
        o = _words(t["title"])
        shared = len(w & o)
        if shared < 2:
            continue
        score = shared / len(w | o)
        if score >= SAME and (t["status"] != "done", score) > best[:2]:
            best = (t["status"] != "done", score, t)
    return best[2]


def merge(t, contact="", notes=()):
    """Bring a newer source's details into the existing task: notes it lacks, and a contact if it has none.
    The owner's title, priority and day are kept. Returns True when something changed."""
    changed = False
    if contact and not t.get("contact"):
        t["contact"], changed = " ".join(str(contact).split())[:120], True
    have = {c.get("text", "") for c in t.get("comments", [])}
    for n in notes:
        if n and n not in have:
            t.setdefault("comments", []).append({"at": today(), "text": str(n)[:2000]})
            changed = True
    return changed


def suggestions(tasks=None):
    """Today's suggestions; with `tasks`, each one carries task_id when it stands for a task already on the list."""
    s = _read(SUGGEST, {"date": "", "items": []})
    if s.get("date") != today():
        return {"date": s.get("date", ""), "items": [], "stale": True}
    for x in s["items"] if tasks is not None else []:
        hit = match(x.get("title", ""), tasks, x.get("task_id", ""))
        x["task_id"] = hit["id"] if hit else ""
    return s


def archived():
    return _read(ARCHIVE, [])
