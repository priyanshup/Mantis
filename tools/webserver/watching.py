"""Rebuild the site when a hand edit changes a source; Claude and the site's buttons rebuild themselves."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import buildlock
import jobs
import subprocess
import sys
import threading
import time
from webserver.config import FILES, ROOT, WATCH


def stamp():
    newest = 0.0
    for d in WATCH:
        for p in d.rglob("*"):
            if p.suffix in (".md", ".py", ".css", ".js", ".json") and "map" not in p.parts and "__pycache__" not in p.parts:
                newest = max(newest, p.stat().st_mtime)
    return max([newest] + [f.stat().st_mtime for f in FILES if f.exists()])


def rebuild():
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "build_map.py")], capture_output=True, text=True,
                       encoding="utf-8", errors="replace", **jobs.quiet())   # build_map writes UTF-8 (H10)
    last = (r.stdout.strip().splitlines() or [""])[-1]
    print(time.strftime("%H:%M:%S"), last if r.returncode == 0 else "Build failed:\n" + r.stderr[-1500:], flush=True)


def _guard_then_refresh(level):
    """Run the checks; if what the Health page would say changed, rebuild so the page shows it (the rebuild does not trigger another run)."""
    import guard
    before = guard.problems()
    guard.run(level)
    if guard.problems() != before:
        rebuild()


def backup_if_due():
    """The owner's data is copied once a day while the site is up (tools/backup.py); a failure shows on the Health page (a stale copy).
    Any error is caught: one escaping here would end the watcher, and with it every later rebuild, backup and check."""
    try:
        import backup
        if backup.due():
            backup.make()
    except Exception as e:
        print(time.strftime("%H:%M:%S"), f"Backup not made: {e}", flush=True)


_VAULT_CHECK = threading.Lock()
_vault_next_try = 0.0


def vault_check_if_due():
    """The source vault's weekly deep check (tools/vault.py deep_check), started beside the daily backup when it is due, in its own thread so
    the watcher keeps watching. After a busy vault or an error it waits a minute before trying again."""
    try:
        import vault
        if time.time() >= _vault_next_try and not _VAULT_CHECK.locked() and vault.check_due():
            threading.Thread(target=_vault_check, daemon=True).start()
    except Exception as e:   # the check must never stop the server; Health shows an overdue check
        print(time.strftime("%H:%M:%S"), f"Vault check not started: {e}", flush=True)


def _vault_check():
    """One deep check. When what Health would say about it changes (a first pass, a failure), rebuild so the page shows it."""
    global _vault_next_try
    if not _VAULT_CHECK.acquire(blocking=False):
        return
    try:
        import vault
        before = vault.check_problem()
        r = vault.deep_check()
        print(time.strftime("%H:%M:%S"), f"Vault check: {r.get('status')}", flush=True)
        if r.get("status") == "busy":
            _vault_next_try = time.time() + 60
        elif vault.check_problem() != before:
            rebuild()
    except Exception as e:
        _vault_next_try = time.time() + 60
        print(time.strftime("%H:%M:%S"), f"Vault check stopped: {e}", flush=True)
    finally:
        _VAULT_CHECK.release()


def guard_if_due(newest_edit):
    """The safety net (tools/guard.py): the quick checks after any edit has settled, the full run once a day. One run at a time."""
    try:
        import guard
        if guard.running() or buildlock.held():
            return
        level = "full" if guard.due_full() else ("quick" if newest_edit > guard.last_epoch() and time.time() - newest_edit > 8 else None)
        if level:
            threading.Thread(target=_guard_then_refresh, args=(level,), daemon=True).start()
    except Exception as e:   # the safety net must never stop the server; the Health page shows a stale run
        print(time.strftime("%H:%M:%S"), f"Safety net not started: {e}", flush=True)


def watch():
    """Rebuild for hand edits only. Claude and the site's buttons rebuild themselves when they finish, so an
    edit older than the last rebuild's end is already in, and a build's own writes never trigger another."""
    seen = 0.0
    while True:
        time.sleep(5)
        try:
            now = stamp()
        except OSError:
            continue
        if now != seen and now > buildlock.last_done() and not buildlock.held():
            time.sleep(1)  # let the editor finish writing
            rebuild()
        seen = now
        guard_if_due(now)
        backup_if_due()
        vault_check_if_due()
