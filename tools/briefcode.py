"""Code-first briefs: code writes the factual sections, one model call picks and words the top points (algorithms report, candidate 2).

    python tools/briefcode.py daily [--no-model] [--model M] [--date YYYY-MM-DD] [--out FILE]
    python tools/briefcode.py meeting "Sam" [--no-model] [--model M] [--out FILE]
    python tools/briefcode.py pack daily | pack meeting "Sam"      the facts and the pack the call would get (free, nothing written)

Off by default. Local settings {"code_first_briefs": true} make the site's "Prepare today's brief" and "Prepare a meeting brief" jobs
take this path instead of the agent (tools/jobs.py); without it nothing changes. The output files are the existing ones: the daily
brief's suggestions file (tasks.py suggest, with the factual sections added under "facts") and the meeting brief (brief.py save).

Code writes: today's meetings and the open questions for each, due, blocked and reminder tasks, what waits on others, and the changes
since the last brief (daily, from the task list, follow-ups, meetings, open items and What's new); for a meeting, the same lines
brief.py gather prints, sorted into sections. Each fact gets a reference (F1, F2 ...). One bare call (onecall.call, role "brief-points";
sonnet recommended in job_models, opus for a leadership summary) picks at most 5 points (daily) or 3 (meeting) and fills "Decide together"; a point whose references are not facts,
or that states a date its facts do not, is dropped. When the call fails or is not allowed, the brief is still written with its factual
sections and says the summary was not generated. --out writes the result to a file instead (a measurement run touches nothing live).
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import contextlib, io, json, re
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import onecall
from knowledge.cardpass_check import dates

ROOT = Path(__file__).resolve().parent.parent
K = ROOT / "mantis" / "knowledge"
JOB_TYPES = {"daily-brief": "daily", "meeting-brief": "meeting"}
LIMIT = {"daily": 5, "meeting": 3}   # points shown, so a brief stays readable; not a usage limit
ROLE = "brief-points"   # job_models role for the one call


def enabled(settings=None):
    if settings is None:
        import local_config
        settings = local_config.load()
    return settings.get("code_first_briefs") is True


def _json(p, default):
    try:
        return json.loads(Path(p).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _fact(text, detail="", source="", **kw):
    return {"text": str(text)[:400], "detail": str(detail)[:600], "source": str(source)[:200], **kw}


def number(sections):
    """Give every fact its reference, F1 upwards, in order."""
    n = 0
    for s in sections:
        for b in s["bullets"]:
            n += 1
            b["ref"] = f"F{n}"
    return sections


def daily_data(today):
    import followups, schedule; from daily import tasks_store
    last = (_json(tasks_store.SUGGEST, {}) or {}).get("date") or ""
    return {"tasks": tasks_store.load()["tasks"], "followups": followups.grouped(),
            "meetings": [m for m in schedule.meetings() if schedule.next_date(m, today) == today],
            "open_items": _json(K / "map" / "open-items.json", []), "changes": _json(K / "map" / "changes.json", {}).get("events", []),
            "missing": [what for what, f in (("open questions", "open-items.json"), ("changes", "changes.json")) if not (K / "map" / f).exists()],
            "last": last if last and last < today.isoformat() else (today - timedelta(days=1)).isoformat()}


def daily_facts(today=None, data=None):
    today = today or date.today()
    d = data if data is not None else daily_data(today)
    t = today.isoformat()
    meet, qs = [], []
    for m in d["meetings"]:
        meet.append(_fact(f"{m['name']}" + (f" at {m['time']}" if m.get("time") else "") + f" with {', '.join(m.get('attendees', [])) or 'no attendees set'}",
                          (m.get("agendas") or {}).get(t, "") or m.get("purpose", ""), "Meetings"))
        cards_, people_ = set(m.get("cards", [])), {a.lower() for a in m.get("attendees", [])}
        for o in [o for o in d["open_items"] if set(o.get("features", [])) & cards_
                  or str((o.get("ask") or {}).get("name", "")).lower() in people_][:4]:
            qs.append(_fact(f"For {m['name']}: {o['topic'][:200]}", f"{o.get('id', '')} [{o.get('status', '')}]", f"open item on {', '.join(o.get('features', []))}"))
    due = []
    for x in d["tasks"]:
        if x.get("status") not in ("todo", "doing", "blocked"):
            continue
        why = [w for w, hit in (("blocked", x.get("status") == "blocked"), (f"due {x.get('due')}", x.get("due") and x["due"] <= t),
                                ("reminder today", x.get("remind_on") == t)) if hit]
        if why:
            due.append(_fact(x["title"], ", ".join(why) + (f"; ask {x['contact']}" if x.get("contact") else ""), "Task list", task_id=x.get("id", "")))
    wait = []
    for person, g in d["followups"].items():
        for f in g.get("items", []):
            age = (today - date.fromisoformat(f["created"])).days if f.get("created") else 0
            chase = f.get("chase") and f["chase"] <= t
            wait.append(_fact(f"{person}: {f['topic']}", f"{f.get('kind', '')}, open {age} {'day' if age == 1 else 'days'}" + (", chase today" if chase else ""),
                              "Follow-ups", followup=f.get("id", ""), card=f.get("card", "")))
        for s in g.get("steps", []):
            wait.append(_fact(f"{person} owes a step on {s['card']}: {s['step']}", s.get("status") or "open", "Card steps", card=s.get("card", "")))
    ch = [_fact(f"{e['date']} {e['kind']}: {e['title']}", e.get("detail", ""), "What's new", card=e.get("card", ""))
          for e in d["changes"] if e.get("date", "") >= d["last"]][:15]
    return number([s for s in ({"name": "Today's meetings", "bullets": meet}, {"name": "Open questions per meeting", "bullets": qs},
                                {"name": "Due tasks", "bullets": due}, {"name": "Waiting on others", "bullets": wait},
                                {"name": f"Changes since the last brief ({d['last']})", "bullets": ch}) if s["bullets"]])


SORT = (("Meetings", ("Meeting:", "Regular meeting:", "OBJECTIVE:", "AGENDA FOR", "OWNER AWAY")),
        ("Due and waiting", ("FOLLOW-UP [", "WAITING ON THEM", "TASK naming them", "OWNER'S OWN STEP")),
        ("Open questions", ("QUESTION THEY CAN ANSWER", "OPEN QUESTION")),
        ("Changes since the last brief", ("DECISION ", "CHANGED ", "Closed since last brief", "DECIDED:", "OWNER'S ACTION [", "LAST TAKEAWAYS")))


def meeting_facts(who, gather=None):
    """(title, sections) from what brief.py gather prints for that person or meeting: the same facts, sorted, nothing re-derived."""
    if gather is None:
        import brief
        gather = brief.gather
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        gather(who)
    lines = buf.getvalue().splitlines()
    title = next((re.sub(r"^BRIEF for: (.*?)\. Today.*$", r"\1", l) for l in lines if l.startswith("BRIEF for:")), who)
    out = {name: [] for name, _ in SORT}
    person = ""
    for l in lines:
        s = l.strip()
        if s.startswith("PERSON "):
            person = s[7:].split(":")[0]
        for name, heads in SORT:
            if s.startswith(heads) or " OWES [" in s and name.startswith("Changes"):
                fu = re.search(r"\[([A-Za-z]*-?\d[\w-]*)\]", s) if s.startswith(("FOLLOW-UP", "OWES")) or " OWES [" in s else None
                card = re.search(r"\(card ([\w-]+)", s) or re.search(r"card ([\w-]+)\)", s)
                out[name].append(_fact(s, f"about {person}" if person and name == "Due and waiting" else "", "brief.py gather",
                                       followup=fu.group(1) if fu else "", card=card.group(1) if card else ""))
                break
    aside = next((int(x) for x in (re.findall(r"^OUTSIDE THIS MEETING'S SCOPE \((\d+)\)", l.strip()) for l in lines) for x in x), 0)
    secs = number([{"name": n, "bullets": b} for n, b in out.items() if b])
    if aside:   # code-only output says what it left out
        secs.append({"name": "Left out", "bullets": [_fact(f"{aside} item(s) outside this meeting's scope were left out, as brief.py gather sorts them.", "", "brief.py gather", ref="")]})
    return title, secs


ASK = """You prepare the {what} for a product owner, who may pass points on to their director. Below are facts that code collected
from the owner's own records, each with a reference (F1, F2 ...). Use ONLY these facts; you know nothing else about this company.

Pick at most {n} points that most need the owner's attention or action now: work that is overdue or blocked, something a person has
waited on for long, a decision that is due, a meeting that needs preparing. Rank by consequence, not by the order of the list. Fewer
points are better than weak ones. For each point:
- "text": one line, verb first and specific: who, what, and by when if a fact gives a date. No vague verbs ("align", "touch base").
- "why": one sentence of evidence: the fact that makes it matter now (its age, its due date, who is waiting, what it blocks).
- "say": what to tell the person, two sentences at most, or empty.
- "refs": the references of every fact the point rests on.
"decide" lists a decision to take together only when a fact holds an open decision or question.
Keep uncertainty as the facts state it: an open question stays open and a planned item stays planned. Never say something is done,
decided or answered unless a fact says so. No date, number or name that the facts in refs do not hold.

Return JSON only:
{{"points": [{{"text": "...", "why": "...", "who": "a name from the facts, or empty", "say": "...", "questions": ["up to 3, ready to ask"],
  "priority": "high | medium | low", "refs": ["F1"]}}],
 "decide": [{{"text": "...", "refs": ["F2"]}}],
 "self_rating": {{"score": 0, "reason": "...", "uncertainty": "...", "blocker": "..."}}}}"""


def pack(kind, title, sections):
    what = "daily brief" if kind == "daily" else f"meeting brief for {title}"
    parts = [ASK.format(what=what, n=LIMIT[kind]) + "\n" + onecall.RATE, "", f"=== FACTS: {title} ==="]
    for s in sections:
        parts += ["", f"## {s['name']}"] + [f"{b['ref']}: {b['text']}" + (f" ({b['detail']})" if b["detail"] else "") for b in s["bullets"]]
    return "\n".join(parts)


def pick(reply, sections, kind):
    """(points, decide, dropped) from the reply: only points whose references are facts and whose dates those facts hold."""
    facts = {b["ref"]: b for s in sections for b in s["bullets"]}
    m = re.search(r"\{.*\}", reply or "", re.S)
    try:
        a = json.loads(m.group(0)) if m else {}
    except ValueError:
        a = {}
    a = a if isinstance(a, dict) else {}
    keep, dropped = {"points": [], "decide": []}, []
    for key in keep:
        for p in (a.get(key) or [])[:LIMIT[kind] if key == "points" else 3]:
            refs = [r for r in (p.get("refs") or []) if isinstance(r, str) and r] if isinstance(p, dict) else []
            if not refs or any(r not in facts for r in refs):
                dropped.append("a point with no references, or references that are not facts")
                continue
            said = " ".join(facts[r]["text"] + " " + facts[r]["detail"] for r in refs)
            words = " ".join(str(p.get(k, "")) for k in ("text", "why", "say"))
            if dates(words) - dates(said):
                dropped.append(f"a point stating a date its facts do not hold: {str(p.get('text', ''))[:60]}")
                continue
            keep[key].append(dict(p, facts=[facts[r] for r in refs]))
    return keep["points"], keep["decide"], dropped, onecall.rating(a)


def _summary(kind, title, sections, model, allowed):
    if not any(s["bullets"] for s in sections):
        return [], [], [], {"ok": False, "error": "there were no facts to summarise", "usage": None, "rating": None}, False
    r = onecall.call(pack(kind, title, sections), ROLE, model=model, allowed=allowed)
    pts, dec, dropped, rated = pick(r["text"], sections, kind) if r["ok"] else ([], [], [], None)
    r = dict(r, rating=rated)
    if r["ok"] and not pts:
        r = dict(r, ok=False, error="the reply held no usable point" + (f" ({len(dropped)} dropped)" if dropped else ""))
    return pts, dec, dropped, r, True


def daily(model=None, allowed=True, today=None, data=None, out=None):
    today = today or date.today()
    data = data if data is not None else daily_data(today)
    sections = daily_facts(today, data)
    pts, _, dropped, r, called = _summary("daily", "Daily brief", sections, model, allowed)
    src = lambda fs: "; ".join(dict.fromkeys(f["source"] for f in fs))[:160]
    if r["ok"]:
        items = [{"title": p.get("text", ""), "why": p.get("why", ""), "who": p.get("who", ""), "say": p.get("say", ""),
                  "questions": p.get("questions", []) if isinstance(p.get("questions"), list) else [], "priority": p.get("priority", "medium"),
                  "source": src(p["facts"]), "task_id": next((f.get("task_id") for f in p["facts"] if f.get("task_id")), "")} for p in pts]
        note = f"Summary written by one model call from {sum(len(s['bullets']) for s in sections)} facts listed by code."
    else:
        order = [b for n in ("Due tasks", "Waiting on others", "Today's meetings") for s in sections if s["name"] == n for b in s["bullets"]]
        items = [{"title": b["text"], "why": b["detail"], "source": b["source"], "task_id": b.get("task_id", ""), "priority": "medium"} for b in order[:5]]
        note = f"The summary was not generated ({r['error']}). The suggestions below were listed by code from due tasks, follow-ups and today's meetings."
    gaps = data.get("missing") or []
    if gaps:
        note += f" Incomplete: no {' and no '.join(gaps)} could be read (the map has not been built), so those sections are missing."
    extra = {"mode": "code first", "summary_generated": r["ok"], "summary_note": note, "facts": sections, "dropped": dropped, "usage": r.get("usage"),
             "self_rating": r.get("rating")}   # the model's rating, kept beside the suggestions and shown to the owner, never in their text
    if out:
        Path(out).write_text(json.dumps({"date": today.isoformat(), "items": items, **extra}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        import tasks; from daily import tasks_store
        tmp = tasks_store.DIR / ".briefcode-daily.json"
        tasks_store.DIR.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
        try:
            tasks.cmd_suggest(str(tmp), extra=extra)
        finally:
            tmp.unlink(missing_ok=True)
    return {"summary": note + ("\n" + onecall.rating_line(r.get("rating")) if r["ok"] else ""), "usage": r.get("usage"), "failed": False,
            "generated": r["ok"], "rating": r.get("rating"), "no_model_call": not (called and r.get("usage")),
            "items": items, "facts": sections}


def meeting(who, model=None, allowed=True, gather=None, out=None):
    title, sections = meeting_facts(who, gather)
    pts, dec, dropped, r, called = _summary("meeting", title, sections, model, allowed)
    bullet = lambda p: {"text": p.get("text", ""), "detail": p.get("why", ""), "source": "; ".join(dict.fromkeys(f["source"] for f in p["facts"])),
                        "card": next((f["card"] for f in p["facts"] if f.get("card")), ""), "followup": next((f["followup"] for f in p["facts"] if f.get("followup")), "")}
    if r["ok"]:
        top = [{"name": "Top points", "bullets": [bullet(p) for p in pts]}] + ([{"name": "Decide together", "bullets": [bullet(p) for p in dec]}] if dec else [])
        note = f"Top points written by one model call from {sum(len(s['bullets']) for s in sections)} facts listed by code."
    else:
        note = f"The summary was not generated ({r['error']}). The factual sections below were written by code."
        top = [{"name": "Summary", "bullets": [{"text": note, "detail": "", "source": "Mantis"}]}]
    keep = lambda b: {k: b.get(k, "") for k in ("text", "detail", "source", "card", "followup")}
    b = {"for": who, "kind": "meeting", "title": title, "sections": top + [{"name": s["name"], "bullets": [keep(x) for x in s["bullets"]]} for s in sections]}
    if out:
        Path(out).write_text(json.dumps(dict(b, usage=r.get("usage"), dropped=dropped, self_rating=r.get("rating")), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    else:
        import brief
        brief.DIR.mkdir(parents=True, exist_ok=True)
        tmp = brief.DIR / ".briefcode-meeting.tmp"
        tmp.write_text(json.dumps(b, ensure_ascii=False), encoding="utf-8")
        try:
            brief.save(tmp)
        finally:
            tmp.unlink(missing_ok=True)
    return {"summary": note + ("\n" + onecall.rating_line(r.get("rating")) if r["ok"] else ""), "usage": r.get("usage"), "failed": False,
            "generated": r["ok"], "rating": r.get("rating"), "no_model_call": not (called and r.get("usage")),
            "brief": b, "facts": sections}


def run_job(jtype, arg=""):
    """What jobs.run calls for a brief job when the setting is on: one call at most, in-process, no agent."""
    if JOB_TYPES[jtype] == "daily":
        return daily()
    return meeting(arg)


def _opt(a, name):
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else None


def main(a):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    kw = {"model": _opt(a, "--model"), "allowed": "--no-model" not in a, "out": _opt(a, "--out")}
    rest = [x for i, x in enumerate(a) if not x.startswith("--") and not (i and a[i - 1] in ("--model", "--out", "--date"))]
    if rest[:2] == ["pack", "daily"]:
        p = pack("daily", "Daily brief", daily_facts(date.fromisoformat(_opt(a, "--date")) if _opt(a, "--date") else None))
        print(p + f"\n\n({len(p)} characters, about {len(p) // 4} tokens)")
    elif rest[:2] == ["pack", "meeting"] and len(rest) >= 3:
        t, s = meeting_facts(" ".join(rest[2:]))
        p = pack("meeting", t, s)
        print(p + f"\n\n({len(p)} characters, about {len(p) // 4} tokens)")
    elif rest[:1] == ["daily"]:
        print(daily(today=date.fromisoformat(_opt(a, "--date")) if _opt(a, "--date") else None, **kw)["summary"])
    elif rest[:1] == ["meeting"] and len(rest) >= 2:
        print(meeting(" ".join(rest[1:]), **kw)["summary"])
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
