"""Background jobs started from the site's buttons (MANTIS-IMP-034, MANTIS-IMP-035).

Used by tools/serve.py. A job is one fixed, known piece of work. The page can only choose a job
type from JOBS below, never send a command. Free jobs run Python; Claude jobs run Claude Code
headless in this folder, so CLAUDE.md and every rule apply, on the owner's normal subscription
quota (no API key; see docs/system/SETUP.md). One Claude job runs at a time; others wait.

A Claude job never asks questions: when a rule needs the owner (an ambiguous document, a new
conflict, a weak assumption, an edit to an existing digest), it leaves that item, says so in its
final message under "NEEDS YOU:", and the job ends as "needs you" instead of guessing.

    python tools/jobs.py list            recent jobs
    python tools/jobs.py run TYPE [ARG]  run one job now, in this window (for testing)
"""
import glob, json, os, re, shutil, subprocess, sys, threading, time, uuid
import noconsole; noconsole.install()   # no console windows from background work (tools/noconsole.py)
from datetime import date, datetime
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
DIR = ROOT / "mantis" / "jobs"
INBOX = ROOT / "mantis" / "00_inbox"
TIMEOUT = 40 * 60            # a Claude job is stopped after 40 minutes
KEEP = 60                    # job records kept
ALLOWED_TOOLS = ["Read", "Glob", "Grep", "Edit", "Write", "Bash(python *)", "Bash(python3 *)", "Bash(mv *)",
                 "Bash(mkdir *)", "Bash(cp *)", "Bash(ls *)"]

UNATTENDED = """You are running unattended, started by the owner from a button on the Mantis site, as the job
described below. Do only this job, then stop. Ignore session-start suggestions about other work
(for example the daily brief) unless the job is that work. Never ask a question: nobody can answer.
Follow CLAUDE.md, docs/rules/workflow/README.md (a short index) and the workflow file named below exactly. Wherever a rule says to stop and ask the
owner (an ambiguous classification, a new conflict, a new assumption below Moderate evidence, an
edit to an existing digest, anything you are unsure about), do not guess and do not do that step:
leave the item where it is and list it at the end under a line starting "NEEDS YOU:" with one
plain sentence each. Run `python tools/build_map.py` after changing anything. Finish with a short
plain summary for the owner (what you did, item by item), at most 8 lines, no Mantis IDs or
paths, then the NEEDS YOU lines if any. Before saving anything a person reads, check it against
docs/rules/OUTPUTS_GUIDE.md "Quality bar and self-rating" and fix what you can. End with one line
starting "SELF-RATING:" (a score out of 10, the reason, any important uncertainty or blocker); it
goes only in this summary, never in the saved text. If the job did not finish, say so first.
Work in as few steps as you can: every step re-reads everything so far. Read many things with one
command (`entry.py show` takes several IDs; `answers.py check --all` shows every waiting answer
with its entry), and write registers in one batch (`entry.py apply FILE`, `entities.py apply FILE`)
instead of one call per change. Do not reread a file you already have."""

# The workflow file each job needs (MANTIS-IMP-058); jobs not listed need only the index.
RULES = {"pull": "docs/rules/workflow/pull.md", "refresh-card": "docs/rules/workflow/pull.md",
         "daily-brief": "docs/rules/workflow/day.md", "meeting-brief": "docs/rules/workflow/day.md",
         "status-update": "docs/rules/workflow/day.md", "handover": "docs/rules/workflow/day.md",
         "ask-deep": "docs/rules/workflow/questions.md"}
# Headless jobs get only the tools they use: no connectors, no skill list. Their fixed context drops from about
# 29k to 11k tokens per turn; CLAUDE.md and the project rules still load (measured 2026-10-10, MANTIS-IMP-057).
JOB_TOOLS = "Bash,Read,Edit,Write,Glob,Grep"

JOBS = {
    "rebuild": {"label": "Rebuild the site and cards", "kind": "free"},
    "skip-brief": {"label": "Skip today's brief", "kind": "free"},
    "pull": {"label": "Pull: what changed", "kind": "claude", "prompt": (
        "Job: run a pull per the workflow file, all the way to `python tools/pull.py finish`. End with the brief "
        "it prints, as it prints it.")},
    # One way to update a card (MANTIS-IMP-094): the pull's card pass, for this one card
    "refresh-card": {"label": "Refresh card summary", "kind": "claude", "arg": "card", "prompt": (
        "Job: one card pass for '{arg}' per the workflow file: section 3 for this card only, starting with "
        "`python tools/pull.py packet {arg}` (skip the headline; do run `python tools/pull.py done {arg}`), then "
        "section 4 items 1 and 2 for this card, then `python tools/build_map.py`. Do not run finish. If the "
        "packet shows nothing new, say so and stop.")},
    "daily-brief": {"label": "Prepare today's brief", "kind": "claude", "prompt": (
        "Job: prepare today's daily brief per workflow/day.md 'Daily brief and the owner's tasks': run "
        "`python tools/tasks.py context`, write up to 5 suggestions and save them with "
        "`python tools/tasks.py suggest <file>`.")},
    "meeting-brief": {"label": "Prepare a meeting brief", "kind": "claude", "arg": "who", "prompt": (
        "Job: prepare a meeting brief for '{arg}' per workflow/day.md 'Meeting briefs': run "
        "`python tools/brief.py gather \"{arg}\"`, write the brief as JSON and save it with "
        "`python tools/brief.py save <file>`.")},
    "status-update": {"label": "Weekly status update", "kind": "claude", "prompt": (
        "Job: write this week's status update per workflow/day.md 'Meeting briefs' (the status kind): run "
        "`python tools/brief.py status`, write the update as JSON and save it with `python tools/brief.py save <file>`.")},
    "handover": {"label": "Prepare a handover", "kind": "claude", "arg": "who", "prompt": (
        "Job: prepare the handover for '{arg}' for the owner's next away period, per workflow/day.md 'Away "
        "planner and handover': run `python tools/away.py gather \"{arg}\"`, write the handover and save it "
        "with `python tools/away.py save <file>`.")},
    # One step (MANTIS-IMP-085): code picks the passages and calls the model once, in-process; no agent, no prompt here
    "ask": {"label": "Ask Mantis", "kind": "claude", "arg": "question"},
    "ask-deep": {"label": "Ask Mantis (dig deeper)", "kind": "claude", "arg": "question", "prompt": (
        "Job: answer the owner's question \"{arg}\" from the knowledge base, per the workflow file: gather with "
        "`python tools/ask.py gather`, open the exact sections the answer rests on, write the answer JSON and save it "
        "with `python tools/ask.py save <file>` (fix or drop any point whose quote is not found). Change no knowledge. "
        "End with the answer in two or three sentences.")},
}

def quiet():
    """subprocess options for work started in the background on Windows: no console window and no busy
    cursor (STARTF_FORCEOFFFEEDBACK; without it every rebuild shows the spinning pointer)."""
    if os.name != "nt":
        return {}
    si = subprocess.STARTUPINFO()
    si.dwFlags |= 0x00000080   # STARTF_FORCEOFFFEEDBACK
    return {"creationflags": subprocess.CREATE_NO_WINDOW, "startupinfo": si}


_lock = threading.Lock()
_queue = []          # job ids waiting
_current = threading.local()   # the job this thread is running, for note_model_call()


def note_model_call():
    """Called just before the CLI starts (the agent here, support.run_model_text for Ask and the code-first brief): the job is marked
    spent and saved at once, so a timeout, a crash or a killed server still counts against the daily cap (M11). No-op outside a job."""
    job = getattr(_current, "job", None)
    if job is not None and not job.get("spent"):
        job["spent"] = True
        try:
            _write(job)
        except OSError:   # still locked after retries: the final write records it
            pass
_running = set()     # job ids this process is running now
_worker = None
_me = None


def _owner():
    """This process as a job's owner: its pid and creation time (a pid alone may be another program's later)."""
    global _me
    if _me is None:
        import proctree
        _me = {"pid": os.getpid(), "created": proctree.created(os.getpid())}
    return _me


def _alive(job):
    """Is someone still going to run or finish this queued or running record? This process, if it holds it; another process (a
    `jobs.py run` from chat, a second server) if that process still runs. A record whose owner is gone, or that names none, is dead (M26)."""
    o = job.get("owner") or {}
    if not o.get("pid"):
        return False
    if o == _owner():
        return job["id"] in _queue or job["id"] in _running
    import proctree
    return proctree.same_process(o["pid"], o.get("created"))


INTERRUPTED = "Interrupted: the process running it stopped. Run it again."


def agent_command():
    """The headless agent command as a list, or None. MANTIS_AGENT_CMD overrides (another AI tool)."""
    if os.environ.get("MANTIS_AGENT_CMD"):
        return os.environ["MANTIS_AGENT_CMD"].split()
    exe = shutil.which("claude")
    if not exe:
        home = Path(os.environ.get("USERPROFILE") or Path.home())
        found = sorted(glob.glob(str(home / ".vscode" / "extensions" / "anthropic.claude-code-*" / "resources" / "native-binary" / "claude*")),
                       key=os.path.getmtime)
        exe = found[-1] if found else None
    return [exe] if exe else None


def _clean_env():
    """Run the agent as a fresh session: drop the variables of any Claude session that started the server."""
    env = {k: v for k, v in os.environ.items() if not (k.startswith("CLAUDE") or k in ("AI_AGENT",))}
    env.pop("ANTHROPIC_API_KEY", None)   # never bill an API key by accident; use the signed-in subscription
    env["MANTIS_UNATTENDED"] = "1"       # entry.py refuses to close, resolve or confirm anything while this is set
    return env


def _path(jid):
    return DIR / f"{jid}.json"


def _write(job):
    """Windows refuses to replace a file another program has open (OneDrive syncing it, the site reading
    it), so a locked file is retried for about two seconds before giving up."""
    DIR.mkdir(parents=True, exist_ok=True)
    tmp = _path(job["id"]).with_suffix(".tmp")
    for attempt in range(20):
        try:
            tmp.write_text(json.dumps(job, indent=1, ensure_ascii=False), encoding="utf-8")
            os.replace(tmp, _path(job["id"]))
            return
        except PermissionError:
            if attempt == 19:
                raise
            time.sleep(0.1)


def load(jid):
    try:
        return json.loads(_path(jid).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def recent(n=20):
    out = []
    for p in sorted(DIR.glob("*.json"), key=os.path.getmtime, reverse=True)[:n]:
        try:
            out.append(json.loads(p.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    return out


def claude_today():
    """Claude jobs started today that used the model. A job that failed before the CLI started, or whose CLI reply says it produced
    nothing (for example at the subscription's session limit), cost nothing and does not count against the daily cap, nor does an
    Ask answered from a saved answer (no model call). A job whose CLI started and never reported (timed out, crashed, killed) counts. _prune never removes today's Claude jobs, so this count is complete."""
    today = date.today().isoformat()
    def spent(j):   # a failed job counts if the CLI reported output, or if the CLI was started and reported nothing (M11): a timeout,
        if j.get("reused"):   # a crash after the call, a server killed mid-job; a CLI reply that says it produced nothing stays free
            return False
        if j.get("state") != "failed":
            return True
        usage = j.get("usage") or {}
        return (usage.get("output", 0) or 0) > 0 or (bool(j.get("spent")) and not usage)
    return sum(1 for j in recent(10_000) if JOBS.get(j.get("type"), {}).get("kind") == "claude"
               and str(j.get("created", "")).startswith(today) and spent(j))


def daily_cap():
    """The owner's cap. Raises local_config.SettingsUnreadable when the settings file exists but cannot be read (never the default)."""
    import local_config
    settings = local_config.load_strict()
    try:
        return int(settings.get("max_claude_jobs_per_day", 25))
    except (TypeError, ValueError):   # a setting that is not a number: the default
        return 25



TRIPWIRE_JOBS = {"daily-brief", "meeting-brief", "status-update", "handover", "ask-deep"}   # they write briefs, never knowledge


def tripwire_on():
    """The tripwire is on unless local settings say {"tripwire": false} (improvement plan IMP-120, step 3)."""
    import local_config
    try:
        return local_config.load_strict().get("tripwire", True) is not False
    except local_config.SettingsUnreadable:   # fail closed: the tripwire stays on
        return True


def _code_first():
    """The code-first brief path (tools/briefcode.py) is on only when local settings say {"code_first_briefs": true}."""
    import briefcode
    return briefcode.enabled()


def paused_jobs():
    """Job types the owner has paused: "paused_jobs" in mantis/config/settings.json (improvement plan IMP-120, step 2).
    A setting that is not a list pauses nothing. Empty the list to bring the jobs back. Raises local_config.SettingsUnreadable
    when the settings file exists but cannot be read (H1: never "nothing paused")."""
    import local_config
    value = local_config.load_strict().get("paused_jobs", [])
    return {str(x) for x in value} if isinstance(value, list) else set()


def inbox_counts():
    if not INBOX.exists():
        return {"answers": 0, "edits": 0, "files": 0}
    import local_config
    _d = local_config.load().get("deferred_inbox", [])
    skip = {str(x) for x in _d} if isinstance(_d, list) else set()   # deferred on purpose: not counted as waiting for a pull
    files = [p for p in INBOX.iterdir() if p.is_file() and p.name not in skip]
    a = sum(1 for p in files if p.name.startswith("answers-"))
    e = sum(1 for p in files if p.name.startswith("edit-"))
    import inbox_outcomes   # only files that need a decision count: dismissed, used as reference, snoozed, queued for a pull and ignored ones do not
    return {"answers": a, "edits": e, "files": sum(1 for n in inbox_outcomes.needs_decision(write=False, fast=True) if n not in skip)}


def status():
    import local_config
    with _lock:
        running = [j for j in recent(10) if j["state"] in ("queued", "running")]
    try:
        cap, paused, problem = daily_cap(), sorted(paused_jobs()), ""
    except local_config.SettingsUnreadable as e:   # every Claude job is refused (submit), so the status says so
        cap, paused, problem = 0, sorted(k for k, v in JOBS.items() if v["kind"] == "claude" or k in ("pull", "refresh-card")), str(e)
    return {"jobs": recent(12), "active": running, "inbox": inbox_counts(),
            "agent": bool(agent_command()), "claude_today": claude_today(), "cap": cap, "paused": paused,
            "types": {k: {"label": v["label"], "kind": v["kind"]} for k, v in JOBS.items()}, "ask_model": ask_model(), "settings_error": problem}


def ask_model():
    """The model the one-step Ask runs, as local settings name it ({"job_models": {"ask": "..."}}), or "" when none is set and the CLI's default runs.
    The search boxes say it before a paid call starts."""
    import local_config
    try:
        return str((local_config.load().get("job_models") or {}).get("ask") or "")
    except (AttributeError, OSError, ValueError):
        return ""


def submit(jtype, arg=""):
    """Queue a job. Returns the job record. Raises ValueError for an unknown type or a refused job."""
    if jtype not in JOBS:
        raise ValueError("unknown job")
    spec = JOBS[jtype]
    import local_config
    try:
        paused = paused_jobs()
    except local_config.SettingsUnreadable:   # fail closed (H1): no Claude job and no pull while the settings cannot be read
        if spec["kind"] == "claude" or jtype in ("pull", "refresh-card"):
            raise
        paused = set()
    if jtype in paused:
        raise ValueError(f"{spec['label']} is paused by your decision of 20 Nov 2026, until changes to knowledge are shown as a diff "
                         "and applied only with your approval. Run it in chat instead, where the changes are shown first.")
    if jtype in ("pull", "refresh-card"):   # a pull already open in chat, or running here: a second one would write over the first
        import pull
        if pull.pull_status().get("run_open"):
            raise ValueError("A pull is already open (started in chat or here). Finish it, or say apply or stop in chat, before starting another.")
    if jtype in ("ask", "ask-deep"):   # a question keeps its punctuation and length; double quotes stay out (it sits inside the prompt)
        arg = re.sub(r"[^\w .,'&()?:;%/+-]", "", str(arg or ""))[:300].strip()
    else:
        arg = re.sub(r"[^\w .,'&()-]", "", str(arg or ""))[:80].strip()
    if spec.get("arg") and not arg:
        raise ValueError("this job needs a " + spec["arg"])
    if spec["kind"] == "claude" and not agent_command():
        raise ValueError("Claude Code was not found on this machine (see docs/system/SETUP.md)")
    with _lock:   # the same job already waiting or running: return it instead of queuing a twin
        for j in recent(10):
            if j["type"] == jtype and j.get("arg", "") == arg and j["state"] in ("queued", "running"):
                if _alive(j):
                    return j
                j.update(state="failed", summary=INTERRUPTED, ended=datetime.now().isoformat(timespec="seconds"))   # a dead record never blocks a new job
                _write(j)
        # the cap is checked under the same lock as the queuing, so two clicks at once cannot both pass it at one below the limit
        if spec["kind"] == "claude" and claude_today() >= daily_cap():
            raise ValueError(f"today's limit of {daily_cap()} Claude jobs is reached (mantis/config/settings.json)")
        label = spec["label"] + (f": {arg}" if arg else "")
        job = {"id": datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:4], "type": jtype, "arg": arg,
               "label": label, "kind": spec["kind"], "state": "queued", "created": datetime.now().isoformat(timespec="seconds"),
               "started": "", "ended": "", "summary": "", "needs_you": [], "turns": 0, "owner": _owner()}
        _write(job)
        _queue.append(job["id"])
    _ensure_worker()
    return job


def _ensure_worker():
    global _worker
    with _lock:
        if _worker and _worker.is_alive():
            return
        _worker = threading.Thread(target=_work, daemon=True)
        _worker.start()


def _work():
    while True:
        with _lock:
            if not _queue:
                return
            jid = _queue.pop(0)
            _running.add(jid)
        try:
            job = load(jid)
            if job:
                try:
                    run(job)
                except Exception:   # one job's failure must never stop the jobs queued after it
                    pass
        finally:
            with _lock:
                _running.discard(jid)


def run(job, on_done=None):
    job.update(state="running", started=datetime.now().isoformat(timespec="seconds"), owner=_owner())
    _running.add(job["id"])
    _current.job = job
    try:
        _write(job)
        if job["type"] == "rebuild":
            r = subprocess.run([sys.executable, str(ROOT / "tools" / "build_map.py")], cwd=ROOT, capture_output=True, text=True,
                               encoding="utf-8", errors="replace", timeout=600, **quiet())   # build_map writes UTF-8 (H10)
            ok = r.returncode == 0
            last = ((r.stderr or "").strip().splitlines() or [f"exit code {r.returncode}"])[-1]   # a killed build writes nothing (L23)
            job.update(state="done" if ok else "failed",
                       summary="Site, map and cards rebuilt." if ok else "The rebuild failed: " + last[:300])
        elif job["type"] == "skip-brief":
            sys.path.insert(0, str(ROOT / "tools"))
            from daily import tasks_store
            import tasks   # suggestions added today (a pull, an approved card pass) stay: only the brief is skipped (M29)
            kept = tasks.added_today()
            tasks_store._write(tasks_store.SUGGEST, {"date": date.today().isoformat(), "items": kept, "skipped": True,
                                                     "brief_at": datetime.now().isoformat(timespec="seconds")})   # skipped counts as today's brief (L1)
            job.update(state="done", summary="Today's brief is skipped. It comes back tomorrow."
                       + (f" The {len(kept)} suggestion(s) added during the day stay." if kept else ""))
        elif job["type"] == "ask":
            sys.path.insert(0, str(ROOT / "tools"))
            import ask
            r = ask.answer(job.get("arg", ""))
            u = r["usage"] or {}
            job.update(state="failed" if r.get("failed") else "done", summary=r["summary"][:3000], turns=1 if u else 0)
            if r.get("reused"):
                job["reused"] = True   # answered from a saved answer: no model call, not counted against the daily cap
            if u:
                job["usage"] = {"turns": 1, "input": u["input"], "output": u["output"], "cache_read": u["cache_read"],
                                "cache_write": u["cache_write"], "cost_usd": u["cost_usd"], "seconds": u["wall"], "model": u["model"]}
        elif job["type"] in ("daily-brief", "meeting-brief") and _code_first():
            import briefcode   # {"code_first_briefs": true} in local settings: code writes the facts, one call the top points (off by default)
            r = briefcode.run_job(job["type"], job.get("arg", ""))
            u = r["usage"] or {}
            job.update(state="done", summary=r["summary"][:3000], turns=1 if u else 0)
            if r.get("no_model_call"):
                job["no_model_call"] = True   # the model was not reached; the summary says the brief has no summary
            if u:
                job["usage"] = {"turns": 1, "input": u.get("input", 0), "output": u.get("output", 0), "cache_read": u.get("cache_read", 0),
                                "cache_write": u.get("cache_write", 0), "cost_usd": u.get("cost_usd", 0), "seconds": u.get("wall", 0), "model": u.get("model", "")}
        else:
            _run_agent(job)
    except PermissionError as e:   # name the file: a locked answer or brief after the model call is not the job's own record (L5)
        f = Path(e.filename) if getattr(e, "filename", None) else None
        if f is None or f.parent.resolve() == DIR.resolve():
            job.update(state="failed", summary="Could not save the job's status: another program (often OneDrive syncing) held the file. Run it again.")
        else:
            try:
                name = f.resolve().relative_to(ROOT.resolve()).as_posix()
            except ValueError:
                name = str(f)
            job.update(state="failed", summary=(f"Could not write {name}: another program (often OneDrive syncing) held it. "
                                                "The model may already have run, so check before running it again.")[:400])
    except subprocess.TimeoutExpired:
        job.update(state="failed", summary="Stopped after 40 minutes. Nothing half-done is lost: run it again or finish in chat.")
    except (Exception, SystemExit) as e:   # never leave a job stuck as running; support.run_model_text stops with SystemExit when the model gives no reply
        job.update(state="failed", summary=f"Failed: {e}"[:400])
    job["ended"] = datetime.now().isoformat(timespec="seconds")
    try:
        _write(job)
    except OSError:   # still locked after retries: the record stays "running" until the next server start marks it interrupted
        pass
    _running.discard(job["id"])
    _current.job = None
    _prune()
    return job


def _run_agent(job):
    spec = JOBS[job["type"]]
    prompt = spec["prompt"].replace("{arg}", job.get("arg", ""))
    if job["type"] in RULES:
        prompt += f"\n\nThe workflow file for this job: {RULES[job['type']]}."
    cmd = agent_command() + ["-p", prompt, "--output-format", "json", "--permission-mode", "acceptEdits",
                             "--append-system-prompt", UNATTENDED, "--allowedTools", *ALLOWED_TOOLS,
                             "--tools", JOB_TOOLS, "--strict-mcp-config", "--disable-slash-commands"]
    import local_config   # optional, per job type, in local settings: {"job_models": {"daily-brief": "sonnet"}}; default is unchanged
    model = (local_config.load_strict().get("job_models") or {}).get(job["type"])   # unreadable settings: refused, never an unpinned run
    if model:
        cmd += ["--model", model]
    if os.environ.get("MANTIS_AGENT_CMD"):   # another tool: pass the prompt only
        cmd = agent_command() + [UNATTENDED + "\n\n" + prompt]
    guard = guard_mod = None
    if job["type"] in TRIPWIRE_JOBS and tripwire_on():   # the tripwire (tools/jobguard.py): fails closed, the job does not start without it
        import jobguard as guard_mod
        try:
            guard = guard_mod.take(keep=job["id"])   # kept outside TEMP: a server killed mid-job leaves it for recover() to check (H8)
        except guard_mod.Unguardable as e:   # already says why and that the job did not start
            raise RuntimeError(f"The tripwire stopped this job before it started: {e}.")
        except Exception as e:
            raise RuntimeError(f"the tripwire could not take its snapshot ({e}), so the job did not start")
    if guard:
        job["tripwire_snap"] = guard["tmp"]
        _write(job)
    import proctree   # the agent and everything it starts die together: at the timeout and with the server (H8, S3)
    note_model_call()
    try:
        r = proctree.run(cmd, TIMEOUT, heartbeat=(lambda: guard_mod.beat(guard)) if guard else None, cwd=ROOT, text=True, encoding="utf-8",
                         errors="replace", env=_clean_env(), stdin=subprocess.DEVNULL, **quiet())
    finally:   # also after a timeout or a crash: whatever changed is put back before the next job
        verdict = guard_mod.finish(guard, job["id"]) if guard else None
        if verdict:
            job["tripwire"] = verdict["status"]
    text, turns, err = r.stdout.strip(), 0, r.returncode != 0
    try:
        out = json.loads(text)
        text, turns, err = out.get("result", "") or "", out.get("num_turns", 0), bool(out.get("is_error"))
        sub = str(out.get("subtype", ""))
        if sub.startswith("error"):   # the CLI stopped before the job finished: say so, even when its own reply is empty or sounds finished
            err, text = True, f"Stopped before finishing ({sub.replace('_', ' ')}). " + text
        u = out.get("usage") or {}
        job["usage"] = {"turns": turns, "input": u.get("input_tokens", 0), "output": u.get("output_tokens", 0),   # MANTIS-IMP-056
                        "cache_read": u.get("cache_read_input_tokens", 0), "cache_write": u.get("cache_creation_input_tokens", 0),
                        "cost_usd": round(out.get("total_cost_usd", 0) or 0, 4), "seconds": round((out.get("duration_ms", 0) or 0) / 1000),
                        "model": ",".join((out.get("modelUsage") or {}).keys())}
    except ValueError:
        text = text or r.stderr.strip()
    needs = [re.sub(r"^NEEDS YOU:\s*", "", l).strip() for l in text.splitlines() if l.strip().upper().startswith("NEEDS YOU")]
    needs = [n for n in needs if n]
    summary = "\n".join(l for l in text.splitlines() if not l.strip().upper().startswith("NEEDS YOU")).strip()
    job.update(summary=summary[:3000] or ("Finished." if not err else "It stopped with an error."), needs_you=needs[:10], turns=turns,
               state="failed" if err else ("needs-you" if needs else "done"))
    if verdict and verdict["status"] != "clean":
        job.update(state="failed", summary=verdict["sentence"])


def _prune():
    """Keep the newest KEEP records, and every Claude job created today whatever its place, so the daily cap never loses count
    (more than KEEP free jobs in one day, rebuilds for example, used to push the day's Claude jobs out)."""
    today = date.today().isoformat()
    files = sorted(DIR.glob("*.json"), key=os.path.getmtime, reverse=True)
    for p in files[KEEP:]:
        try:
            j = json.loads(p.read_text(encoding="utf-8"))
            if JOBS.get(j.get("type"), {}).get("kind") == "claude" and str(j.get("created", "")).startswith(today):
                continue
        except (OSError, ValueError, AttributeError):
            pass
        p.unlink(missing_ok=True)


def recover():
    """At server start: a job left 'running' or 'queued' by a stopped server is marked as interrupted. A brief job's tripwire snapshot
    kept for it is checked now, as its own run would have done after the job (H8): changes are put back and kept in quarantine, and the
    record says so. Snapshots no running job owns are removed (L28)."""
    import jobguard
    for j in recent(KEEP):
        if j["state"] in ("running", "queued"):
            if (j.get("owner") or {}).get("pid") not in (None, os.getpid()) and _alive(j):
                continue   # another live process runs it (a `jobs.py run` from chat): not interrupted
            summary = "Interrupted: the site server stopped while this ran. Run it again."
            snap = jobguard.load_pending(j["id"]) if j.get("tripwire_snap") else None
            if snap:
                verdict = jobguard.finish(snap, j["id"], ended=snap["heartbeat"] + 10)   # 10 s: the heartbeat interval
                j["tripwire"] = verdict["status"]
                if verdict["status"] != "clean":
                    summary += " The tripwire checked it at this start. " + verdict["sentence"]
            elif j.get("tripwire_snap"):
                j["tripwire"] = "unverified"
                summary += (" Its tripwire snapshot was missing at this start, so its changes to protected files were not checked: "
                            "compare them with the daily backup.")
            j.update(state="failed", summary=summary[:3000], ended=datetime.now().isoformat(timespec="seconds"))
            _write(j)
    running = {j["id"] for j in recent(KEEP) if j["state"] in ("running", "queued")}
    for jid in jobguard.pending_ids():
        if jid not in running:
            shutil.rmtree(jobguard.pending_dir() / jid, ignore_errors=True)


if __name__ == "__main__":
    a = sys.argv[1:]
    if not a or a[0] == "list":
        for j in recent(20):
            print(f'{j["created"]}  {j["state"]:<9}  {j["label"]}')
    elif a[0] == "run" and len(a) >= 2:
        j = submit(a[1], a[2] if len(a) > 2 else "")
        _queue.remove(j["id"]) if j["id"] in _queue else None
        j = run(j)
        print(j["state"], "\n" + j["summary"], *(["NEEDS YOU:"] + j["needs_you"] if j["needs_you"] else []), sep="\n")
