"""The weekly reconcile, as Windows Task Scheduler runs it: `atl.py reconcile --fetch`, once, with a lock and bounded retries.

    python tools/reconcile_weekly.py            run now (what the scheduled task runs, with pythonw.exe so no window opens)
    python tools/reconcile_weekly.py status     the last run in words
    python tools/reconcile_weekly.py install    create or replace the scheduled task (Monday 07:00 local), then print it
    python tools/reconcile_weekly.py uninstall  remove the scheduled task

It only discovers and fetches into the private mirror and the pending queue (read-only against Jira and Confluence). It never digests, maps,
edits knowledge or calls a paid model. A run counts as good only when the inventory it wrote says both products were listed to their last page
and nothing it tried to fetch failed; the exit code alone is not trusted.

One run at a time: a lock file in %LOCALAPPDATA%\\Mantis (a lock older than 3 hours, one whose process is gone, or one whose pid a process started after it now has, is taken over). A second start
while one runs is logged as skipped, not as a failure. Up to 3 attempts, 5 minutes apart. The result goes to mantis/state/reconcile-weekly.json
and the log to mantis/state/reconcile-weekly.log; maintain.py shows a failed or overdue run on the Health page (`problem()`), the one
place failures are already read.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import noconsole; noconsole.install()   # no console windows from background work (tools/noconsole.py)
import json
import os
import subprocess
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATUS = ROOT / "mantis" / "state" / "reconcile-weekly.json"
LOG = STATUS.with_suffix(".log")
LOCK = (Path(os.environ["LOCALAPPDATA"]) / "Mantis" if os.environ.get("LOCALAPPDATA") else ROOT) / "reconcile-weekly.lock"
TASK = "Mantis weekly reconcile"
ATTEMPTS, WAIT_SECONDS, RUN_TIMEOUT = 3, 300, 50 * 60
STALE_LOCK = 3 * 3600
OVERDUE_DAYS = 9          # a weekly run missing for 9 days is a problem the Health page shows
LOG_KEEP = 300_000        # characters of log kept


def now():
    return datetime.now().isoformat(timespec="seconds")


def log(text):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        old = LOG.read_text(encoding="utf-8") if LOG.exists() else ""
        LOG.write_text((old + f"[{now()}] {text}\n")[-LOG_KEEP:], encoding="utf-8")
    except OSError:
        pass


def save(**kw):
    s = status()
    s.update(kw)
    STATUS.parent.mkdir(parents=True, exist_ok=True)
    STATUS.write_text(json.dumps(s, indent=1, ensure_ascii=False), encoding="utf-8")


def status():
    try:
        return json.loads(STATUS.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def _alive(pid):
    try:
        out = subprocess.run(["tasklist", "/FI", f"PID eq {pid}", "/NH"], capture_output=True, text=True, timeout=20,
                             creationflags=noconsole.CREATE_NO_WINDOW).stdout
        return str(pid) in out
    except (OSError, subprocess.SubprocessError):
        return True   # cannot tell: treat as running, never take a lock over blindly


def _started(pid):
    """When the process with this pid started (epoch seconds), or None when that cannot be told (not Windows, no access, no such process).
    A process that started after a lock was written cannot be the run that wrote it: Windows reuses pids (2026-12-29 bug hunt, S2)."""
    if sys.platform != "win32":
        return None
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k32.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h:
            return None
        try:
            t = [wintypes.FILETIME() for _ in range(4)]
            if not k32.GetProcessTimes(h, *(ctypes.byref(x) for x in t)):
                return None
            ticks = (t[0].dwHighDateTime << 32) | t[0].dwLowDateTime   # 100 ns since 1601-01-01
            return ticks / 1e7 - 11644473600
        finally:
            k32.CloseHandle(h)
    except (OSError, AttributeError, ValueError):
        return None


def acquire():
    """True when this process now holds the lock; False when another run holds it."""
    LOCK.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            fd = os.open(str(LOCK), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
            os.write(fd, f"{os.getpid()} {time.time()}".encode())
            os.close(fd)
            return True
        except FileExistsError:
            try:
                pid, at = LOCK.read_text(encoding="utf-8").split()
                stale = time.time() - float(at) > STALE_LOCK or not _alive(int(pid)) or (_started(int(pid)) or 0) > float(at) + 1   # a newer process got the pid
            except (OSError, ValueError):
                stale = True
            if not stale:
                return False
            try:
                LOCK.unlink()
            except OSError:
                return False
    return False


def release():
    try:
        LOCK.unlink()
    except OSError:
        pass


def verdict(started):
    """(ok, sentence): read from the inventory the run wrote, not from the exit code."""
    sys.path.insert(0, str(ROOT / "tools"))
    from atlassian import atl_reconcile
    inv = atl_reconcile.load()
    if not inv or str(inv.get("at", "")) < started[:16]:   # the inventory stamp is to the minute
        return False, "no new inventory was written"
    bad = []
    for typ in ("jira", "confluence"):
        d = inv.get(typ) or {}
        if not d.get("complete"):
            bad.append(f"{typ} incomplete: {d.get('reason') or 'not reconciled'}")
        elif (d.get("counts") or {}).get("failed"):
            bad.append(f"{typ}: {d['counts']['failed']} item(s) could not be fetched")
    if bad:
        return False, "; ".join(bad)
    n = {t: inv[t]["counts"] for t in ("jira", "confluence")}
    return True, (f"Jira {n['jira']['discovered']} listed, {n['jira']['current']} current; Confluence {n['confluence']['discovered']} listed, "
                  f"{n['confluence']['current']} current; awaiting approval {n['jira'].get('awaiting_digest', 0)} + {n['confluence'].get('awaiting_digest', 0)}")


def attempt():
    started = now()
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "atl.py"), "reconcile", "--fetch"], cwd=ROOT, capture_output=True, text=True,
                       encoding="utf-8", errors="replace", timeout=RUN_TIMEOUT, creationflags=noconsole.CREATE_NO_WINDOW)
    log((r.stdout or "")[-6000:] + (("\nSTDERR:\n" + r.stderr[-3000:]) if r.stderr.strip() else ""))
    if r.returncode:
        return False, f"atl.py exited with {r.returncode}: " + ((r.stderr or r.stdout).strip().splitlines() or ["no output"])[-1][:200]
    return verdict(started)


def run(wait=WAIT_SECONDS, attempts=ATTEMPTS):
    if not acquire():
        log("skipped: another reconcile is running")
        save(last_skipped=now())
        return 2
    try:
        save(state="running", last_start=now(), attempts=0)
        ok, why = False, ""
        for n in range(1, attempts + 1):
            try:
                ok, why = attempt()
            except subprocess.TimeoutExpired:
                ok, why = False, f"stopped after {RUN_TIMEOUT // 60} minutes"
            except Exception as e:   # never leave the status as running
                ok, why = False, f"{type(e).__name__}: {e}"[:300]
            save(attempts=n)
            log(f"attempt {n} of {attempts}: {'ok' if ok else 'FAILED'}: {why}")
            if ok or n == attempts:
                break
            time.sleep(wait)
        save(state="ok" if ok else "failed", last_end=now(), summary=why, **({"last_ok": now()} if ok else {}))
        return 0 if ok else 1
    finally:
        release()


def problem():
    """A sentence for the Health page, or an empty string. Silent until the first run, so a machine without the task shows nothing."""
    s = status()
    if not s:
        return ""
    if s.get("state") == "failed":
        return f"The weekly reconcile failed on {s.get('last_end', '?')[:16]}: {s.get('summary', '')}. Log: mantis/state/reconcile-weekly.log. Run python tools/reconcile_weekly.py to retry."
    if s.get("last_ok"):
        days = (datetime.now() - datetime.fromisoformat(s["last_ok"])).days
        if days >= OVERDUE_DAYS:
            return f"The weekly reconcile last succeeded {days} days ago. Check the scheduled task '{TASK}' (python tools/reconcile_weekly.py status)."
    return ""


def site_status():
    """The last run for the site's pull status, read only: None before the first run. last_ok is the last run that compared both Jira and
    Confluence completely; state is the latest run's result (ok, failed, or running/skipped while one runs)."""
    s = status()
    if not s:
        return None
    return {"state": s.get("state", ""), "last_ok": s.get("last_ok", ""), "last_end": s.get("last_end", ""), "summary": str(s.get("summary", ""))[:300]}


def describe():
    s = status()
    if not s:
        return "The weekly reconcile has not run yet."
    return (f"State: {s.get('state', '?')}. Last start {s.get('last_start', '-')}, last end {s.get('last_end', '-')}, last success {s.get('last_ok', '-')}, "
            f"attempts {s.get('attempts', 0)}. {s.get('summary', '')}")


def _ps(script):
    return subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-Command", script], capture_output=True, text=True, timeout=120,
                          creationflags=noconsole.CREATE_NO_WINDOW)


def install():
    """Register the task for the current user: Monday 07:00, no window, catch up a missed start, one instance, 1 hour limit."""
    pyw = Path(sys.executable).with_name("pythonw.exe")
    exe = str(pyw if pyw.exists() else sys.executable)
    script = f"""
$a = New-ScheduledTaskAction -Execute '{exe}' -Argument '"{ROOT / 'tools' / 'reconcile_weekly.py'}"' -WorkingDirectory '{ROOT}'
$t = New-ScheduledTaskTrigger -Weekly -DaysOfWeek Monday -At 7:00AM
$s = New-ScheduledTaskSettingsSet -StartWhenAvailable -MultipleInstances IgnoreNew -ExecutionTimeLimit (New-TimeSpan -Hours 1) -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries
$p = New-ScheduledTaskPrincipal -UserId $env:USERNAME -LogonType Interactive -RunLevel Limited
Register-ScheduledTask -TaskName '{TASK}' -Action $a -Trigger $t -Settings $s -Principal $p -Description 'Mantis: weekly atl.py reconcile --fetch into the private mirror and pending queue. No digestion, no knowledge edits, no paid calls.' -Force | Out-Null
Get-ScheduledTask -TaskName '{TASK}' | Get-ScheduledTaskInfo | Format-List TaskName,NextRunTime,LastRunTime,LastTaskResult
"""
    r = _ps(script)
    return (r.stdout + r.stderr).strip()


def uninstall():
    r = _ps(f"Unregister-ScheduledTask -TaskName '{TASK}' -Confirm:$false; 'removed'")
    return (r.stdout + r.stderr).strip()


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["status"]:
        print(describe())
    elif a[:1] == ["install"]:
        print(install())
    elif a[:1] == ["uninstall"]:
        print(uninstall())
    else:
        sys.exit(run())
