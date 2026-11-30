"""How Mantis thinks: one read-only Health section that answers five questions from files that already exist.
(docs/rules approved spec, mantis/outputs/prep/mantis-phase3-specs.md.) Stdlib only. It makes no model call and writes nothing.

    python tools/thinking.py            print the five answers, each line with the file it came from
    python tools/thinking.py --json     the same as JSON (what the Health page builds from)

It never reads model reasoning, transcripts, job text or private memory. Cost is not shown: a list price is not what was paid.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RULES = ("docs/rules/MANTIS_CORE.md", "CLAUDE.md", "AGENTS.md")
QUESTIONS = ("Which rules is it following?", "What did it pick for me today, and why?", "Which model did what, and how much?",
             "Is quality holding?", "What is stale?")


def _line(text, source):
    return {"text": text, "source": source}


def _json(path, default=None):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def rules(root):
    out = []
    for rel in RULES:
        p = root / rel
        if p.exists():
            st = p.stat()
            out.append(_line(f"{rel}: {st.st_size:,} bytes, last changed {datetime.fromtimestamp(st.st_mtime):%Y-%m-%d}", rel))
        else:
            out.append(_line(f"{rel}: missing", rel))
    import corefresh
    flagged = corefresh.load(root).get("open", {})
    out.append(_line(f"{len(flagged)} core document(s) flagged \"needs review\"" + (": " + ", ".join(sorted(flagged)) if flagged else ""), "mantis/config/core_review.json"))
    return out


def _trial(t):
    """"Day 11 of 14; ends Dec 4; shadow mode." from the trial record, never the raw dictionary."""
    try:
        ends = datetime.fromisoformat(str(t["ends"])[:10])
        end = f"{ends:%b} {ends.day}"
    except (KeyError, ValueError):
        end = "not recorded"
    if not t.get("running"):
        return "Trial: not started; shadow mode."
    if t.get("over"):
        return f"Trial: over (ended {end}); shadow mode. Your decision."
    start = t.get("started")
    try:
        total = (datetime.fromisoformat(str(t["ends"])[:10]) - datetime.fromisoformat(str(start)[:10])).days
    except (KeyError, ValueError, TypeError):
        total = 14
    return f"Trial: Day {t.get('day', '?')} of {total}; ends {end}; shadow mode (it changes nothing)."


def picks(root):
    import focus_rank
    p = focus_rank.payload(root, limit=3)
    t = p["trial"]
    head = _line(f"Shadow focus ranking (a trial, it changes nothing): {p['ranked']} open task(s) ranked", focus_rank.TASKS)
    rows = [_line(f"{r['rank']}. {r['title']}: {r['reason']} ({r['label']})", focus_rank.TASKS) for r in p["rows"]]
    return [head] + rows + [_line(_trial(t), focus_rank.STATE)]


RECENT_DAYS = 7


def models(root):
    """Which model did what. Recent activity (the last RECENT_DAYS days) and all time are separate lines. A job with no usage record shows "not recorded", never 0."""
    from datetime import timedelta
    cut = (datetime.now() - timedelta(days=RECENT_DAYS)).isoformat(timespec="seconds")
    groups = {"recent": {}, "all": {}}
    for f in sorted((root / "mantis" / "jobs").glob("*.json")):
        j = _json(f)
        if not isinstance(j, dict) or j.get("kind") != "claude":
            continue
        u = j.get("usage") or {}
        k = (j.get("type", "?"), u.get("model") or "not recorded")
        scopes = ["all"] + (["recent"] if str(j.get("created", "")) >= cut else [])
        for sc in scopes:
            a = groups[sc].setdefault(k, {"n": 0, "tokens": 0, "seconds": 0, "has_tokens": False, "has_seconds": False})
            a["n"] += 1
            toks = [u.get(x) for x in ("input", "output", "cache_read", "cache_write") if u.get(x) is not None]
            a["has_tokens"] |= bool(toks)
            a["tokens"] += sum(toks)
            a["has_seconds"] |= u.get("seconds") is not None
            a["seconds"] += u.get("seconds", 0) or 0

    def say(label, g):
        return [_line(f"{label}: {t} on {m}: {a['n']} job(s), " + (f"{a['tokens']:,} tokens" if a["has_tokens"] else "tokens not recorded") + ", "
                      + (f"{a['seconds']:,} s" if a["has_seconds"] else "time not recorded"), "mantis/jobs/*.json") for (t, m), a in sorted(g.items())]
    out = say(f"Last {RECENT_DAYS} days", groups["recent"]) or [_line(f"Last {RECENT_DAYS} days: no model jobs", "mantis/jobs/*.json")]
    out += say("All time", groups["all"])
    import local_config
    s = local_config.load()
    out.append(_line("Paused jobs: " + (", ".join(s.get("paused_jobs", [])) or "none"), "mantis/config/settings.json"))
    pinned = s.get("job_models", {})
    out.append(_line("Model set in settings: " + (", ".join(f"{k}={v}" for k, v in sorted(pinned.items())) or "none (each job uses the default)"), "mantis/config/settings.json"))
    import jobs
    out.append(_line("Behind the tripwire: " + (", ".join(sorted(jobs.TRIPWIRE_JOBS)) or "none"), "tools/jobs.py"))
    out.append(_line("Cost is not shown: a list price is not what you paid.", "tools/thinking.py"))
    return out


def quality(root):
    r = _json(root / "mantis" / "eval" / "routine.json")
    if not r:
        return [_line("No evaluation run yet: python tools/evaluate.py routine", "mantis/eval/routine.json")]
    st = ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in sorted(r["status"].items()))
    import evaluate
    out = [_line(f"Last run {r['when'][:16]}: {evaluate.result_summary(r)}. Earlier runs counted artifacts as passes, so they are not compared with these counts.", "mantis/eval/routine.json"),
           _line(("Regressions: " + ", ".join(r["regressions"][:8])) if r["regressions"] else "No regressions since the run before.", "mantis/eval/routine.json"),
           _line(f"{len(r['unscored'])} case(s) have no current verifier verdict; they are not counted as passes.", "mantis/eval/routine.json")]
    note = evaluate.real_question_note(r)
    if note:
        out.append(_line(note, "mantis/eval/cases.json"))
    return out


def stale(root):
    import corefresh
    out = [_line(msg, "mantis/config/core_review.json") for _, msg in corefresh.problems(root)]
    import backup
    out.append(_line(backup.problem() or "Daily backup is current.", "tools/backup.py"))
    import skillscan
    bad = skillscan.problems()
    out.append(_line(f"{len(bad)} skill(s) not cleared by the skill scan" + (": " + ", ".join(f"{b['name']} ({b['state']})" for b in bad[:6]) if bad else ""), "skillscan.json (local)"))
    import vault
    d = _json(Path(vault.VAULT) / "last-drill.json")
    out.append(_line(f"Last restore drill: {d['when'][:10]}" if d else "No restore drill recorded yet: python tools/vault.py drill", "vault/last-drill.json"))
    return out


def gather(root=None):
    """[{question, lines: [{text, source}]}]: the five answers. A part that cannot be read says so; the section never fails the page."""
    root = Path(root or ROOT)
    sys.path.insert(0, str(Path(__file__).parent))
    out = []
    for q, fn in zip(QUESTIONS, (rules, picks, models, quality, stale)):
        try:
            lines = fn(root)
        except Exception as e:   # advice only
            lines = [_line(f"This part could not be read: {e}", "")]
        out.append({"question": q, "lines": lines})
    return out


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    data = gather()
    if argv[:1] == ["--json"]:
        print(json.dumps(data, indent=1, ensure_ascii=False))
        return 0
    for s in data:
        print(f"\n{s['question']}")
        for l in s["lines"]:
            print(f"  - {l['text']}" + (f"  [{l['source']}]" if l["source"] else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
