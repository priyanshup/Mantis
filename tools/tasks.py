"""Add to or read the owner's task list from the command line (Claude uses this on request).

    python tools/tasks.py list                          today's open tasks, carry-overs and reminders
    python tools/tasks.py add "Title" [--due D] [--remind D] [--day D] [--contact NAME] [--priority high|medium|low] [--estimate MIN] [--note TEXT]
    python tools/tasks.py suggest FILE [--add]          set today's brief suggestions from a JSON list (see docs/rules/workflow/day.md);
                                                        --add keeps today's and adds these (a pull's suggestions; 10 at most)
    python tools/tasks.py context                       compact input for writing today's suggestions

Dates are YYYY-MM-DD. --day plans it for that date (default: today; "backlog" for no date).
A task or suggestion that matches one already on the list (same words, or a suggestion's task_id) updates that
task instead of adding a copy; the owner's title, priority and day are kept.
"""
import json, sys
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, str(Path(__file__).parent))
from daily import tasks_store as T


def arg(name, default=""):
    a = sys.argv
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else default


def cmd_list():
    st, d = T.load(), T.today()
    open_ = [t for t in st["tasks"] if t["status"] not in ("done", "deleted")]
    rows = sorted(open_, key=lambda t: t["order"])
    print(f"Today {d}: {sum(1 for t in rows if t['day'] == d)} planned, {sum(1 for t in rows if t['day'] and t['day'] < d)} carried over, "
          f"{sum(1 for t in rows if t['remind_on'] == d)} reminders, {sum(1 for t in rows if t['status'] == 'doing')} in progress, {sum(1 for t in rows if t['status'] == 'blocked')} blocked")
    for t in rows:
        tag = "carried over" if t["day"] and t["day"] < d else (t["day"] or "backlog")
        print(f"- [{t['status']}] {t['title']} ({t['priority'] or '-'}, {t['estimate']} min, {tag}"
              + (f", due {t['due']}" if t["due"] else "") + (f", ask {t['contact']}" if t["contact"] else "")
              + (f", remind {t['remind_on']}" if t["remind_on"] else "") + ")")


def cmd_add(title):
    day = arg("--day", T.today())
    t = {"title": title, "due": arg("--due"), "remind_on": arg("--remind"), "day": "" if day == "backlog" else day,
         "contact": arg("--contact"), "priority": arg("--priority"), "estimate": arg("--estimate", "0"), "source": "Added by Mantis"}
    if arg("--note"):
        t["comments"] = [{"at": T.today(), "text": arg("--note")}]
    if t["remind_on"] and not arg("--day"):
        t["day"] = t["remind_on"]   # a reminder for a later day lands on that day

    def same(st):   # already on the list: update that one task instead of adding a copy
        hit = T.match(title, st["tasks"])
        if hit:
            T.merge(hit, t["contact"], [c["text"] for c in t.get("comments", [])])
            for k in ("due", "remind_on"):
                hit[k] = hit[k] or t[k]
        return hit
    hit = T.edit(same)
    print(f"Already on the list, updated: {hit['title']} ({hit['day'] or 'backlog'})" if hit else f"Added: {T.add(t)['title']}")


def added_today(current=None):
    """Today's suggestions that were added during the day (a pull's --add, an approved card pass). Every rewrite of the
    file keeps them: the daily brief (tasks.py suggest) and the skip-brief job (tools/jobs.py)."""
    cur = T.suggestions() if current is None else current
    return [s for s in cur.get("items", []) if s.get("added")]


def suggestion_id(title, day=None):
    """A suggestion's id from its day and title: the same suggestion keeps its id when the brief is made again, so a dismissal
    (tasks.json "dismissed") never hides a different one (bug hunt 2026-12-29, M15)."""
    import hashlib
    key = " ".join(str(title).split()).casefold()
    return f"{day or T.today()}-{hashlib.sha1(key.encode('utf-8')).hexdigest()[:8]}"


def cmd_suggest(path, add=False, extra=None, force=False):
    """extra: more keys for the suggestions file (the code-first brief's factual sections, tools/briefcode.py); none by default.
    add=False (the daily brief) replaces the brief's own suggestions but keeps those added during the day; add=True joins today's
    list and keeps the file's other keys (the code-first facts). Returns the suggestions saved, so a caller can tell what was dropped."""
    items = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    cur = T.suggestions()
    kept = list(cur["items"]) if add else added_today(cur)   # --add: a pull's suggestions join today's brief
    carried = {k: v for k, v in cur.items() if k not in ("date", "items", "stale")} if add and not cur.get("stale") else {}
    known = {str(s.get("title", "")).lower() for s in kept}
    items = [s for s in items if str(s.get("title", "")).lower() not in known]
    clean = list(kept)
    room = len(items) if force else max(0, 10 - len(kept)) if add else 8   # force: an owner-approved item (card pass apply) is never dropped (L29)
    for s in items[:room]:
        clean.append({"id": suggestion_id(s.get("title", "")), "title": str(s.get("title", ""))[:200], "why": str(s.get("why", ""))[:600],
                      "who": str(s.get("who", ""))[:120], "say": str(s.get("say", ""))[:1200],
                      "questions": [str(q)[:300] for q in s.get("questions", [])[:6]],
                      "estimate": int(s.get("estimate", 15) or 15), "priority": s.get("priority", "medium") if s.get("priority") in T.PRIO else "medium",
                      "source": str(s.get("source", ""))[:160], "task_id": str(s.get("task_id", ""))[:40], **({"added": True} if add else {})})

    def link(st):   # a suggestion for a task already on the list brings its new details into that task
        n = 0
        for s in clean:
            hit = T.match(s["title"], st["tasks"], s.get("task_id", ""))
            s["task_id"] = hit["id"] if hit else ""
            notes = [s.get("say") and "What to say: " + s["say"], s.get("questions") and "Questions: " + " / ".join(s["questions"])]
            n += bool(hit and hit["status"] != "done" and T.merge(hit, s.get("who", ""), notes))
        return n
    merged = T.edit(link)
    prev = T._read(T.SUGGEST, {})   # the brief's own time: set by a brief, carried by an added suggestion (L1)
    brief_at = (datetime.now().isoformat(timespec="seconds") if not add
                else str(prev.get("brief_at", "") if "brief_at" in prev else prev.get("date", "")))
    T._write(T.SUGGEST, {**carried, "date": T.today(), "items": clean, **(extra or {}), "brief_at": brief_at})
    linked = sum(1 for s in clean if s["task_id"])
    print(f"Saved {len(clean)} suggestion(s) for {T.today()}; {linked} already on the list ({merged} updated with new details).")
    return clean


def cmd_context():
    """Everything needed to write the daily suggestions, in one short read."""
    st, d = T.load(), T.today()
    root = Path(__file__).resolve().parent.parent / "mantis" / "knowledge"
    focus = json.loads((root / "focus.json").read_text(encoding="utf-8")) if (root / "focus.json").exists() else {}
    items = json.loads((root / "map" / "open-items.json").read_text(encoding="utf-8")) if (root / "map" / "open-items.json").exists() else []
    follow = set(focus.get("following", []))
    print(f"Date {d}. Followed cards: {', '.join(sorted(follow)) or 'none'}.")
    open_ = [x for x in st["tasks"] if x["status"] in T.OPEN]
    for label, rows in (("Blocked", [x for x in open_ if x["status"] == "blocked"]),
                        ("Due or overdue", [x for x in open_ if x["due"] and x["due"] <= d]),
                        ("Reminders today", [x for x in open_ if x["remind_on"] == d]),
                        ("Carried over", [x for x in open_ if x["day"] and x["day"] < d])):
        for x in rows:
            note = x["comments"][-1]["text"][:160] if x["comments"] else ""
            print(f"{label}: {x['title']}" + (f" (ask {x['contact']})" if x["contact"] else "") + (f" - last note: {note}" if note else ""))
    mine = [o for o in items if o["kind"] in ("gap", "conflict", "assumption") and (set(o["features"]) & follow)]
    waiting = [o for o in mine if o["status"] != "Open"]
    for o in (waiting + [o for o in mine if o["status"] == "Open"])[:15]:
        print(f"Open item {o['id']} [{o['status']}] on {', '.join(o['features'])}: {o['topic'][:150]}")
    # Follow-ups, away nudges and undated tasks (MANTIS-IMP-020, 038, 041)
    import followups, away, deadlines
    from datetime import date as _date
    for person, g in followups.grouped().items():
        for f in g["items"]:
            age = (_date.today() - _date.fromisoformat(f["created"])).days
            due_chase = f["chase"] and f["chase"] <= d
            print(f"Follow-up with {person} ({f['kind']}, open {age} days{', CHASE TODAY' if due_chase else ''}): {f['topic']}")
        for s in g["steps"]:
            print(f"Waiting on {person} ({s['card']}): {s['step']} - {s['status'] or 'open'}")
    sc = away.scan(quiet=True)
    if sc and sc["nudge"]:
        p = sc["period"]
        print(f"AWAY SOON: {p['start']} to {p['end']}, cover {', '.join(p['cover']) or 'NOT SET'}, {sc['working_days']} working day(s) left.")
        for k, dd, t in sc["before"]:
            print(f"  Before you go ({k}): {t}" + (f" (due {dd})" if dd else ""))
        for k, dd, t in sc["within"]:
            print(f"  While away {dd} ({k}): {t}")
    import readiness   # launch reviews due, and features heading into build without evidence (MANTIS-IMP-074 to 076)
    readiness.main(["due"])
    undated = [x for x in open_ if not x["due"]]
    if undated:
        print("Undated open tasks (if a source states a date for one, save it: python tools/deadlines.py add TASK_ID YYYY-MM-DD \"why\"):")
        for x in undated[:15]:
            print(f"  {x['id']}: {x['title']}")
    for s in deadlines.compute():
        print(f"Suggested deadline (shown on Today): {s['title']} -> {s['date']} ({s['why']})")
    print("Write up to 5 suggestions (who to contact, what to say, questions to ask) and save them with: python tools/tasks.py suggest <file>")
    import growth   # opportunities to step up (Growth tab): proposed apart from the suggestions, never as tasks
    print()
    import blocked   # IMP-116: from the Jira mirror, by code; the heading carries the date the mirror was fetched
    try:
        for line in blocked.lines(blocked.compute(), limit=12):
            print(line)
    except Exception as e:   # advice only: the brief never fails because the mirror could not be read
        print(f"Blocked tickets could not be read from the mirror: {e}")
    growth.context()
    print("Then propose up to 3 growth opportunities (docs/rules/workflow/growth.md) with: python tools/growth.py propose <file>")
    try:   # a drafting skill that fits today is offered as one more suggestion line, never run (docs/rules/workflow/drafting.md); peek leaves it still due at session start
        import skill_suggest
        for s in skill_suggest.due(mark=False):
            print(f"Skill worth offering (do not run it): {s['say']}")
    except Exception as e:
        print(f"Skill suggestions could not be read: {e}")


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "list":
        cmd_list()
    elif a[0] == "add" and len(a) > 1:
        cmd_add(a[1])
    elif a[0] == "context":
        cmd_context()
    elif a[0] == "suggest" and len(a) > 1:
        cmd_suggest(a[1], add="--add" in a)
    else:
        sys.exit(__doc__)
