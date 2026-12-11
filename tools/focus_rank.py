"""Focus ranking in shadow mode (improvement plan, IMP-121 step 6). Stdlib only. Read-only: it changes no task and no list.

    python tools/focus_rank.py run                 rank the open tasks and write the shadow page (mantis/outputs/prep/focus-shadow.md)
    python tools/focus_rank.py status              the trial: which day of 14, how many corrections so far
    python tools/focus_rank.py correct TASK KIND ["why"]   record a correction: KIND is too_high, too_low or wrong_reason
    python tools/focus_rank.py corrections         the corrections recorded so far
    The same corrections can be made on the Today screen (the "Focus ranking" card): the site calls payload(), correct() and undo().

For each open task it looks for five inputs: the outcome it serves (a card you follow or have on the roadmap), the cost of delay (a
due date), who is waiting (a named contact), a commitment already made (explicit only: the task names you, you added it, or a
meeting recorded it as yours; nothing is guessed from its title), and the effort (an estimate). Each is optional. The result is a rank, a one-line reason, and an "inputs known" label:
how many of the five inputs were available for that task. The label counts what was known. It does not say how likely the rank is to be right.

Rules (approved 2026-11-20): it never creates or changes a deadline, never reorders or edits a commitment, and never replaces the Today
list, which it leaves exactly as it is. It runs beside it for two full weeks (the trial clock starts on the first run), however the
corrections look, and only you decide afterwards whether it becomes the default, is adjusted, or is dropped. Corrections are kept in
mantis/tasks/focus_corrections.json and are used only to review the ranking.
"""
import json, os, re, sys, time, uuid
from datetime import date, datetime, timedelta
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
TASKS = "mantis/tasks/tasks.json"
FOCUS = "mantis/knowledge/focus.json"
CORRECTIONS = "mantis/tasks/focus_corrections.json"
STATE = "mantis/tasks/focus_state.json"
PAGE = "mantis/outputs/prep/focus-shadow.md"
INPUTS = ("outcome", "cost of delay", "who is waiting", "commitment", "effort")
KINDS = ("too_high", "too_low", "wrong_reason")
TRIAL_DAYS = 14


def _json(root, rel, default):
    try:
        return json.loads((Path(root) / rel).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _tasks(root):
    t = _json(root, TASKS, {"tasks": []})
    return [x for x in (t["tasks"] if isinstance(t, dict) else t) if x.get("status") in ("todo", "doing") and not x.get("deleted_at")]


def _cards(root):
    f = _json(root, FOCUS, {})
    return set(f.get("following", [])) | set(f.get("on_roadmap", []))


def _people(root):
    """Names from the shared people register: a task that names one of them has someone waiting."""
    p = Path(root) / "mantis/knowledge/people.md"
    try:
        text = p.read_text(encoding="utf-8")
    except OSError:
        return []
    return sorted({m.group(1).strip() for m in re.finditer(r"(?m)^(?:#{2,4}\s+|\|\s*|-\s+\*\*)([A-Z][a-z]+(?: [A-Z][a-z]+)+)", text)})


def _mine(root):
    """Ids of tasks a meeting recorded as the owner's own ('mine' in the saved takeaways). Read only."""
    ids = set()
    for p in sorted((Path(root) / "mantis/tasks/briefs").glob("*-takeaways.json")):
        try:
            ids |= {m.get("task") for m in json.loads(p.read_text(encoding="utf-8")).get("mine", []) if isinstance(m, dict)}
        except (OSError, ValueError, AttributeError):
            pass
    return ids


def _owner_says(task):
    """True/False when the task names its owner or assignee explicitly (fields owner, assignee), None when it does not."""
    who = str(task.get("owner") or task.get("assignee") or "").strip()
    if not who:
        return None
    return who.lower() in ("owner", "the owner", "me", "you") or _is_owner(who)


def _is_owner(text):
    try:
        import people
        return people.is_owner(text)
    except Exception:   # the people module is unavailable: treat the name as not the owner, so no boost is given
        return False


def _links(tasks):
    """Explicit dependencies only: a task field depends_on / blocked_by (list of task ids). Nothing is inferred from titles."""
    blocks, waits = {}, {}
    open_ids = {t["id"] for t in tasks}
    for t in tasks:
        for d in (t.get("depends_on") or t.get("blocked_by") or []):
            if d in open_ids:
                blocks.setdefault(d, []).append(t["id"])
                waits.setdefault(t["id"], []).append(d)
    return blocks, waits


def score(task, cards, people, today, mine=frozenset(), blocks=None, waits=None):
    """(points, reasons, known) for one task. Points only order the shadow list; they are never written anywhere else."""
    pts, why, known = 0.0, [], {}
    title = task.get("title", "")
    low = title.lower()
    slug = re.sub(r"^[a-z]-", "", task.get("group") or "")
    hit = next((c for c in sorted(cards) if c == slug or c.replace("-", " ") in low), None)
    if hit:
        pts += 3
        why.append(f"serves {hit.replace('-', ' ')}, which you follow (+3)")
        known["outcome"] = True
    due = task.get("due") or ""
    if due:
        try:
            days = (datetime.strptime(due, "%Y-%m-%d").date() - today).days
            before = pts
            pts += (4 + min(-days, 30) // 10) if days < 0 else 3 if days <= 2 else 2 if days <= 7 else 1   # overdue: 4, plus 1 per 10 days, at most 7
            gain = pts - before
            why.append((f"overdue {-days} day{'s' if days != -1 else ''}" if days < 0 else "due today" if days == 0 else f"due in {days} day{'s' if days != 1 else ''}") + f" (+{gain:g})")
            known["cost of delay"] = True
        except ValueError:
            pass
    who = task.get("contact") or next((n for n in people if n.lower() in low), "")
    if who:
        pts += 2
        why.append(f"{who} is waiting (+2)")
        known["who is waiting"] = True
    src = task.get("source") or ""
    says = _owner_says(task)
    if says is not False:   # a task that names someone else as its owner is not the owner's commitment
        mark = ("it is marked as yours" if says     # "Added by you" alone is not proof of a commitment
                else "a commitment you made in a meeting" if src.startswith("Takeaway:") and task.get("id") in mine else "")
        if mark:
            pts += 2
            why.append(mark + " (+2)")
            known["commitment"] = True
    pr = (task.get("priority") or "").lower()
    if pr in ("high", "medium", "low"):
        step = {"high": 3, "medium": 0, "low": -1}[pr]
        pts += step
        why.append(f"{pr} priority ({step:+d})")
    if blocks and blocks.get(task.get("id")):
        pts += 1
        why.append(f"{len(blocks[task['id']])} open task{'s' if len(blocks[task['id']]) != 1 else ''} wait on it (+1)")
    if waits and waits.get(task.get("id")):
        pts -= 1
        why.append("waits on an open task (-1)")
    est = task.get("estimate") or 0
    if est:
        pts += 1 if est <= 30 else 0
        why.append(f"about {est} minutes ({'+1' if est <= 30 else '+0'})")
        known["effort"] = True
    return pts, why, known


def rank(root=None, today=None):
    """The shadow list, best first. Ties keep the Today list's own order, so the shadow never invents a difference."""
    root = Path(root or ROOT)
    today = today or date.today()
    cards, people, mine = _cards(root), _people(root), _mine(root)
    tasks = _tasks(root)
    blocks, waits = _links(tasks)
    rows = []
    for n, t in enumerate(sorted(tasks, key=lambda x: x.get("order", 0))):
        pts, why, known = score(t, cards, people, today, mine, blocks, waits)
        rows.append({"id": t["id"], "title": t["title"], "points": pts, "n": n, "known": sorted(known, key=INPUTS.index),
                     "label": f"{len(known)} of 5 inputs known", "reason": "; ".join(([] if known else ["none of the five inputs is known for this task"]) + why),
                     "today_position": n + 1, "due": t.get("due", "")})
    rows.sort(key=lambda r: (-r["points"], r["n"]))
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def trial(root=None, today=None):
    """The trial clock: starts the first time the ranking runs and is never reset or shortened."""
    root = Path(root or ROOT)
    today = today or date.today()
    p = root / STATE
    st = _json(root, STATE, {})
    if not st.get("started"):
        st = {"started": today.isoformat(), "ends": (today + timedelta(days=TRIAL_DAYS)).isoformat()}
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(st, indent=1) + "\n", encoding="utf-8")
    day = (today - date.fromisoformat(st["started"])).days + 1
    return {"started": st["started"], "ends": st["ends"], "day": min(day, TRIAL_DAYS), "over": today.isoformat() >= st["ends"]}


def corrections(root=None):
    return _json(root or ROOT, CORRECTIONS, [])


def correct(task, kind, why="", root=None, today=None):
    """Record a correction. TASK is the task id or a unique part of its title. Changes nothing but the corrections file."""
    root = Path(root or ROOT)
    if kind not in KINDS:
        raise ValueError(f"KIND must be one of {', '.join(KINDS)}")
    rows = rank(root, today)
    m = [r for r in rows if r["id"] == task] or [r for r in rows if task.lower() in r["title"].lower()]
    if len(m) != 1:
        raise LookupError(f"'{task}' matches {len(m)} open tasks; use the task id")
    r = m[0]
    log = corrections(root)
    log.append({"id": uuid.uuid4().hex[:10], "when": (today or date.today()).isoformat(), "task_id": r["id"], "task": r["title"], "kind": kind,
                "rank_then": r["rank"], "today_position_then": r["today_position"], "reason_shown": r["reason"], "label_shown": r["label"], "note": why})
    _save_corrections(root, log)
    return log[-1]


def _save_corrections(root, log):
    """Write the whole file to a side file, then swap it in: a reader never sees half a file."""
    p = Path(root) / CORRECTIONS
    p.parent.mkdir(parents=True, exist_ok=True)
    part = p.with_name(p.name + ".part")
    part.write_text(json.dumps(log, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    os.replace(part, p)


def undo(correction_id, root=None):
    """Take one correction back (the Undo on the Today screen). Raises LookupError if there is no such correction."""
    root = Path(root or ROOT)
    log = corrections(root)
    keep = [c for c in log if c.get("id") != correction_id]
    if len(keep) == len(log):
        raise LookupError("that correction is not there any more")
    _save_corrections(root, keep)
    return {"removed": correction_id, "left": len(keep)}


def trial_status(root=None, today=None):
    """Where the trial stands, WITHOUT starting it: reading the screen must not start the clock."""
    root = Path(root or ROOT)
    today = today or date.today()
    st = _json(root, STATE, {})
    if not st.get("started"):
        return {"started": "", "ends": "", "day": 0, "over": False, "running": False}
    day = (today - date.fromisoformat(st["started"])).days + 1
    return {"started": st["started"], "ends": st["ends"], "day": min(max(day, 1), TRIAL_DAYS), "over": today.isoformat() >= st["ends"], "running": True}


def payload(root=None, today=None, limit=None):
    """What the Today screen shows: the trial, the shadow list (every ranked task unless a limit is given: a task that ranks too low is not near the
    top, so the screen must be able to show it), and which tasks already carry a correction. Read-only."""
    root = Path(root or ROOT)
    rows = rank(root, today)
    log = corrections(root)
    marked = {}
    for c in log:
        marked.setdefault(c.get("task_id"), []).append({"id": c.get("id", ""), "kind": c.get("kind", "")})
    top = [{"id": r["id"], "title": r["title"], "rank": r["rank"], "today_position": r["today_position"], "reason": r["reason"], "label": r["label"],
            "corrections": marked.get(r["id"], [])} for r in (rows[:limit] if limit else rows)]
    return {"trial": trial_status(root, today), "rows": top, "ranked": len(rows), "corrections": len(log), "kinds": list(KINDS)}


def page(root=None, today=None):
    root = Path(root or ROOT)
    today = today or date.today()
    rows, t, log = rank(root, today), trial(root, today), corrections(root)
    out = ["# Focus ranking: shadow trial", "",
           f"Day {t['day']} of {TRIAL_DAYS} (started {t['started']}, ends {t['ends']}). "
           + ("The two weeks are over: it is your decision whether this becomes the default, is adjusted, or is dropped." if t["over"]
              else "It stays in shadow mode until the two weeks are over, whatever the corrections show."),
           "", "This runs beside your Today list and changes nothing: no deadline, no order, no task. "
           "\"Inputs known\" counts how many of five inputs (outcome, cost of delay, who is waiting, a commitment, effort) were available for a task. "
           "It is not a measure of how likely the rank is to be right.", "",
           f"Corrections so far: {len(log)}. To record one: `python tools/focus_rank.py correct <task> too_high|too_low|wrong_reason \"why\"`, or tell Claude.", "",
           "| Rank | Today | Task | Reason | Inputs known |", "|---|---|---|---|---|"]
    for r in rows:
        out.append(f"| {r['rank']} | {r['today_position']} | {r['title'][:90].replace('|', '/')} | {r['reason'].replace('|', '/')} | {r['label']} |")
    return "\n".join(out) + "\n"


def write_page(root=None, today=None):
    root = Path(root or ROOT)
    text = page(root, today)
    p = root / PAGE
    if p.exists() and p.read_text(encoding="utf-8") == text:
        return False
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return True


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if argv[:1] == ["run"]:
        changed = write_page()
        t = trial()
        print(f"Shadow ranking written ({'changed' if changed else 'unchanged'}): day {t['day']} of {TRIAL_DAYS}, {len(rank())} open tasks.")
    elif argv[:1] == ["status"]:
        t = trial()
        print(f"Day {t['day']} of {TRIAL_DAYS} (ends {t['ends']}); corrections so far: {len(corrections())}. " + ("The trial is over: your decision." if t["over"] else "Shadow mode continues."))
    elif argv[:1] == ["correct"] and len(argv) >= 3:
        print(json.dumps(correct(argv[1], argv[2], argv[3] if len(argv) > 3 else ""), ensure_ascii=False, indent=1))
    elif argv[:1] == ["corrections"]:
        for c in corrections():
            print(f"{c['when']} {c['kind']}: {c['task'][:70]} (shadow rank {c['rank_then']}, Today {c['today_position_then']}) {c['note']}")
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
