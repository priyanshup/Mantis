"""Daily local copy of the owner's data, with a restore command (IMP-112 item 6).

    python tools/backup.py                       make today's copy if there is none yet, then copy new sources into the vault
                                                 (the session start runs this; the site server makes the zip)
    python tools/backup.py now [--allow-smaller]  make a copy now, replacing today's (--allow-smaller: accept a copy with under half the files of
                                                 the last one, after removing that much on purpose)
    python tools/backup.py list                  the copies kept
    python tools/backup.py restore <file> [--date YYYY-MM-DD]   put one file back from a copy (default: the newest
                                                 copy that holds it in a usable form; a copy from before the 2026-12-28 folder moves is read in today's layout)
    python tools/backup.py check                 exit 1 when there is no copy from the last 36 hours, a source has no vault copy, or the
                                                 vault's weekly deep check failed, did not finish or is overdue
    python tools/backup.py --help                this text; any other argument only prints it and copies nothing

What is copied: everything the owner writes or that cannot be fetched again: tasks, follow-ups, schedule, Growth, focus, briefs, the Atlassian and local
settings (not the .env credentials), the knowledge (cards, registers, glossary), the digests, the archive, the outputs and the evaluation cases, runs and
verdicts; the inbox (files and answers waiting for the next pull); the pull state (mirror/state.json with the waiting list, inventory.json, the two
mirror indexes and skip-undo.json, the record of what each skip on Sources cleared); the review state among the generated files (knowledge/map/freshness.json, health-state.json); the local project notes (docs/project,
without browser profiles or files over 25 MB), docs/system/DECISION_LOG.md and CLAUDE.local.md. Not copied: the sources (tools/vault.py keeps
those: each daily run adds new ones to the vault, which never removes a file), the rest of the Atlassian mirror (it can be fetched again) and the other
generated map files. One zip per day in %LOCALAPPDATA%/Mantis/backups, outside OneDrive so a sync mishap cannot touch it. Kept: the last 14 days, plus
one per week for 8 weeks.

The daily run's vault step compares each source's path and size only. The vault's weekly deep check (tools/vault.py) rehashes every vault copy and
every source and copies an edit that kept its file's size; the site server starts it, not this run, which the session start must finish within its
time limit. Health shows a failed, unfinished or overdue check (problem()).

The pull state is copied from one moment (pull_state_snapshot): the waiting list, both mirror indexes, the inventory and the filters' checkpoints in
config/atlassian.json are read while the copy holds the locks every pull writer takes (each index's index.lock, then state.lock), and nothing else
is read in that time. A pull that wants to write waits a few seconds; a copy that cannot get the locks in PULL_WAIT_S makes no zip (BackupBusy) and
the next try copies. Two writers of these files take none of these locks, so the copy holds whichever whole version was on disk when it read it,
not one tied to the waiting list: the inventory (atl.py reconcile writes it at the end of a reconcile; the pull reads only its search_gap list,
which a missing or older inventory narrows until the next reconcile), and every config/atlassian.json save other than the checkpoints (a mapping
or skip, a filter added or changed, atl.py filters, the cached cloud id). Those saves also do not exclude record_runs: one that lands between
its read and its save is overwritten, and one that reads before it and saves after it puts the older checkpoints back, so that filter fetches
part of a window again. That race is older than this copy and is not fixed here.
The rest of the copy (cards, digests, inbox) is read after that moment, on purpose: a card pass writes its digest before `pull.py done` clears the
rows, so a copy can hold a digest whose rows still wait (digested again once), never cleared rows without their digest. That relation rests on
this order, not on a lock: a digest and its clearing are two commands.

Restoring one file first saves the current one next to it as <name>.before-restore (an earlier one is renamed <name>.<time>.before-restore,
not overwritten), so a restore can itself be undone; the file is written beside its place and then replaced, so a restore that stops leaves it
whole. The mirror indexes, the inventory and skip-undo.json are refused on their own: they come back only with the waiting list. Restoring
mantis/mirror/state.json restores the whole pull state from that copy instead (restore_pull_state), under the same locks: the waiting list, both
indexes and the inventory, and each filter's checkpoint rolled back to the copy's (or removed, so that filter starts fresh), so the next fetch
finds again everything that changed since the copy. The record of what skips cleared (mirror/skip-undo.json) comes back with the list it belongs
to; a copy made before it was kept has none, so the live record is set aside and an Undo of such a skip puts no rows back and says so.
The live skip list is kept, so the restored list and record are matched to it (_match_skip_list): a skip taken back after the copy gets its
rows back on the restored list and loses its record; a skip made after the copy finds its rows waiting as they were then, with no record.
A row under an item skipped then or now loses its "shown" mark (_reshow_skipped), so nothing clears it until a packet shows it again. A journal an interrupted pull left is set aside, and the restored list is saved with a newer
_rev, so a pull still holding the old list is refused its save (atl_updates.StateConflict). The checkpoints, indexes and journals are put back
before the list: a restore that stops partway (RestoreStopped names what it put back) leaves a mix that fetches and queues changes again, never
one whose list is older than its checkpoints. A file that cannot be read when the zip is made is left out whole and named in the zip
(BACKUP-SKIPPED.txt); Health reports it.
Residual risk: the zips and the vault are on this laptop, the working folder is in OneDrive on the same account; nothing is kept off this one device and account.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import noconsole; noconsole.install()   # no console windows from background work (tools/noconsole.py)
import json, os, re, tempfile, threading, time, zipfile
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
M = ROOT / "mantis"
DIR = (Path(os.environ["LOCALAPPDATA"]) / "Mantis" / "backups") if os.environ.get("LOCALAPPDATA") else Path(tempfile.gettempdir()) / "Mantis" / "backups"
INCLUDE = ["tasks", "state", "transcripts", "growth", "config", "knowledge", "02_digests", "03_archive", "outputs", "eval", "00_inbox"]   # folders under mantis/
SKIP_NAMES = {".env", ".lock"}
SKIP_SUFFIX = (".tmp", ".lock", ".bak", ".before-restore")
SKIP_PARTS = {"map", "__pycache__"}   # knowledge/map is generated
EXTRA_FILES = ["mantis/knowledge/map/freshness.json", "mantis/knowledge/map/health-state.json",   # review state, relative to the repository
               "docs/system/DECISION_LOG.md", "CLAUDE.local.md"]
NOTES = "docs/project"                    # local project notes: plan, backlog, reviews
PROFILE = re.compile(r"(?i)profile")      # a headless browser's profile folder (2026-12-02 review) is never copied
NOTES_MAX = 25 * 2 ** 20
KEEP_DAYS, KEEP_WEEKS = 14, 8
STALE_HOURS = 36
PULL_LOCKS = ["mirror/jira/index.lock", "mirror/confluence/index.lock", "mirror/state.lock", "mirror/skip-undo.lock"]   # under mantis/, always taken in this order
# skip-undo.json: what each skip on Sources cleared, so its Undo can put those rows back (pullkit/skipundo.py). It belongs to the waiting list it
# was taken from, so it is copied and restored with it.
PULL_STATE = ["config/atlassian.json", "mirror/state.json", "mirror/jira/index.json", "mirror/confluence/index.json", "mirror/inventory.json",
              "mirror/skip-undo.json"]
PULL_WAIT_S = 30   # for all the locks together; a pull writer holds one for seconds at most
REFUSED = "last-refused.json"   # in DIR: the last refused copy {"at", "when", "root", "reason"}
SHRINK = 0.5        # a copy with fewer than this share of the newest earlier copy's files is refused (allow_smaller overrides)
SHRINK_MIN = 50     # ... when that copy held at least this many, so a new or tiny tree is never held back
REFUSED_WAIT = 3600
RETRY_WAIT = 3600   # a copy that left a file out (SKIPPED) is made again after this long
SKIPPED = "BACKUP-SKIPPED.txt"   # in a zip: the files that could not be read when it was made, one per line (absent when none)
# Restored only with the whole pull state (restore_pull_state, through mirror/state.json): on its own each would disagree with the waiting list.
SET_ONLY = {f"mantis/{rel}" for rel in PULL_STATE if rel.startswith("mirror/") and rel != "mirror/state.json"}


class BackupBusy(ValueError):
    """A pull kept its locks past PULL_WAIT_S: no copy was made, the last good zip stays."""


class BackupRefused(ValueError):
    """The tree looked hollow or far smaller than the last copy (H9): no copy was made, the last good zip stays, and the refusal is recorded
    (REFUSED) so Health says so and the next try waits an hour."""


class RestoreStopped(ValueError):
    """A pull-state restore could not replace a file (it says what it had put back). The order of the steps leaves a safe mix (restore_pull_state)."""


class _PullLocks:
    """Hold every pull writer's lock (PULL_LOCKS, in order) for one read or one restore. The one writer that holds two of them at once, a skip on
    Sources, takes state.lock and then skip-undo.lock, the same order as this list, so the fixed order cannot deadlock. A lock whose folder does not exist yet has no writer and is not taken."""

    def __enter__(self):
        import buildlock
        self.held, deadline = [], time.monotonic() + PULL_WAIT_S
        try:
            for rel in PULL_LOCKS:
                p = M / rel
                if not p.parent.is_dir():
                    continue
                lock = buildlock.Lock(p)
                lock.acquire(wait_seconds=max(0.1, deadline - time.monotonic()))
                self.held.append(lock)
        except buildlock.LockTimeout as e:
            self.__exit__()
            raise BackupBusy(f"A pull is writing its state ({e}). No copy was made; the last good one stays, and the next try copies.") from None
        return self

    def __exit__(self, *exc):
        for lock in reversed(self.held):
            lock.release()
        self.held = []


def _read(p):
    for attempt in range(6):
        try:
            return p.read_bytes(), p.stat().st_mtime
        except FileNotFoundError:
            return None
        except PermissionError:   # OneDrive or a scanner holds it for a moment
            if attempt == 5:
                raise
            time.sleep(0.2 * (attempt + 1))


def pull_state_snapshot():
    """{zip name: (bytes, mtime)} of PULL_STATE, read in one moment under the pull locks. Raises BackupBusy."""
    with _PullLocks():
        out = {}
        for rel in PULL_STATE:
            got = _read(M / rel)
            if got is not None:
                out[f"mantis/{rel}"] = got
        return out


def _kept(p, base):
    return p.is_file() and p.name not in SKIP_NAMES and not p.name.endswith(SKIP_SUFFIX) and not (SKIP_PARTS & set(p.relative_to(base).parts))


def files():
    for sub in INCLUDE:
        base = M / sub
        for p in sorted(base.rglob("*")):
            if _kept(p, base):
                yield p
    base = ROOT / NOTES
    for p in sorted(base.rglob("*")):
        if _kept(p, base) and not any(PROFILE.search(x) for x in p.relative_to(base).parts[:-1]) and p.stat().st_size <= NOTES_MAX:
            yield p
    for rel in EXTRA_FILES:
        p = ROOT / rel
        if p.is_file():
            yield p


def name_for(day):
    return DIR / f"mantis-{day}.zip"


def copies():
    """[(date, path)] newest first."""
    out = []
    for p in DIR.glob("mantis-*.zip") if DIR.exists() else []:
        m = re.fullmatch(r"mantis-(\d{4}-\d{2}-\d{2})\.zip", p.name)
        if m:
            out.append((m.group(1), p))
    return sorted(out, reverse=True)


def _hollow():
    """Why mantis/ looks hollow, or '': a git worktree or a fresh clone holds only mantis/README.md and TEMPLATES (.gitignore is an allow-list),
    and a copy of that would stand for the owner's data for the day."""
    base = M / "knowledge"
    for p in base.rglob("*.md") if base.is_dir() else []:
        if p.name != "README.md" and "map" not in p.relative_to(base).parts:
            return ""
    return f"{M} holds no knowledge card (a git worktree or a fresh clone, not the folder with the owner's data)"


def _files_in(path):
    """The number of files in a copy (SKIPPED not counted), or None when it cannot be opened."""
    try:
        with zipfile.ZipFile(path) as z:
            return sum(1 for n in z.namelist() if n != SKIPPED)
    except (OSError, zipfile.BadZipFile):
        return None


def write_zip(final, allow_smaller=False):
    """Write a copy to `final` (a temporary file first, then a replace). Returns the number of files. Touches nothing else: no pruning.
    Two copies of one day can run at once (the site server's daily copy, the session start's, an in-app apply's): each writes a temporary file
    of its own, and the last replace wins whole. A copy that fails removes its temporary file and leaves the zip that was there.
    Each file is read whole (retried while another program holds it) before anything of it goes into the zip, so a file that cannot be read is
    left out whole, never stored cut short. Files left out that way are named in SKIPPED inside the zip, and Health reports them (problem()).
    Raises BackupRefused, leaving the zip that was there, when mantis/ holds no card (_hollow) or, unless allow_smaller, when the copy holds
    fewer than SHRINK of the files of the newest other copy (a tree OneDrive emptied, or another folder's code)."""
    final = Path(final)
    why = _hollow()
    if why:
        raise BackupRefused(f"{why}. No copy was made; the last good one stays.")
    final.parent.mkdir(parents=True, exist_ok=True)
    tmp = final.with_name(f"{final.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    snap = pull_state_snapshot()   # first, before the walk (module docstring); BackupBusy leaves the last good zip
    n, skipped = 0, []
    try:
        with zipfile.ZipFile(tmp, "w", zipfile.ZIP_DEFLATED) as z:
            def put(name, data, mtime):
                z.writestr(zipfile.ZipInfo(name, max(time.localtime(mtime)[:6], (1980, 1, 1, 0, 0, 0))), data, compress_type=zipfile.ZIP_DEFLATED)
            for name, (data, mtime) in snap.items():
                put(name, data, mtime)
                n += 1
            for p in files():
                if p.relative_to(ROOT).as_posix() in snap or (p.is_relative_to(M) and p.relative_to(M).as_posix() in PULL_STATE):
                    continue   # the snapshot's copy, from its one moment
                try:
                    got = _read(p)   # z.write streams the file and, when a read fails partway, leaves a short entry whose CRC still checks
                except OSError:      # held by another program past the retries: left out, and named
                    skipped.append(p.relative_to(ROOT).as_posix())
                    continue
                if got is None:      # removed during the walk
                    continue
                put(p.relative_to(ROOT).as_posix(), *got)
                n += 1
            if skipped:
                z.writestr(SKIPPED, "\n".join(skipped) + "\n")
        if not allow_smaller:
            last = next(((day, p) for day, p in copies() if p != final), None)
            had = _files_in(last[1]) if last else None
            if had is not None and had >= SHRINK_MIN and n < SHRINK * had:
                raise BackupRefused(f"this copy would hold {n} files against {had} in the {last[0]} copy, so part of {M} looks missing. No copy "
                                    "was made; the last good one stays. If you removed that much on purpose: python tools/backup.py now --allow-smaller")
        _replace(tmp, final)
    finally:
        tmp.unlink(missing_ok=True)   # gone after the replace (the usual case); after a failure, this copy's own temporary file
    return n


def _replace(src, dst):
    """os.replace, retried: Windows refuses for a moment while another process (OneDrive, a scanner, a reader of the zip) holds either file."""
    for attempt in range(6):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.2 * (attempt + 1))


def make(day=None, allow_smaller=False):
    day = day or date.today().isoformat()
    final = name_for(day)
    try:
        n = write_zip(final, allow_smaller)
    except BackupRefused as e:
        _record_refusal(day, str(e))
        raise
    prune()
    return final, n


def _record_refusal(day, reason):
    """Write REFUSED (atomic). A failure to write it never hides the refusal itself."""
    try:
        DIR.mkdir(parents=True, exist_ok=True)
        tmp = DIR / f"{REFUSED}.{os.getpid()}-{threading.get_ident()}.tmp"
        tmp.write_text(json.dumps({"at": time.time(), "when": day, "root": str(ROOT), "reason": reason}, ensure_ascii=False), encoding="utf-8")
        _replace(tmp, DIR / REFUSED)
    except OSError:
        pass


def _refusal():
    """The last refusal record ({} when none or unreadable)."""
    try:
        r = json.loads((DIR / REFUSED).read_text(encoding="utf-8"))
        return r if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


def sync_vault():
    """Copy sources the vault does not hold yet (tools/vault.py add; the vault never removes a file). Only this repository's own sources:
    a test's or another copy's files never go into the owner's vault. vault.add hashes every source and the session start waits for this
    run, so it runs only when the cheap check (vault.problem: path, size and stored copy, no hashing) finds a source without its copy,
    and it does not wait for the vault: while the weekly deep check holds it (and copies new sources itself), this run leaves it alone.
    Returns vault.add's counts, {"up_to_date": True}, {"skipped": why} or {"error": text}."""
    try:
        import vault
        if Path(vault.ROOT).resolve() != ROOT.resolve():
            return {"skipped": "not this repository's sources"}
        if not vault.problem(ROOT):
            return {"up_to_date": True}
        try:
            return vault.add(ROOT, wait=0)
        except vault.VaultBusy:
            return {"skipped": "the vault is busy with its weekly deep check, which copies new sources itself"}
    except Exception as e:   # the zip still counts; Health shows the gap (problem())
        return {"error": str(e)}


def vault_gap():
    try:
        import vault
        return vault.problem(ROOT)
    except Exception as e:
        return f"The source vault could not be checked ({e})."


def vault_check():
    """The vault's weekly deep check, in a sentence for Health (vault.check_problem), or '' after a recent complete pass."""
    try:
        import vault
        return vault.check_problem()
    except Exception as e:
        return f"The source vault's weekly deep check could not be read ({e})."


def prune(today=None):
    today = today or date.today()
    keep_from = today - timedelta(days=KEEP_DAYS)
    weekly_from = today - timedelta(weeks=KEEP_WEEKS)
    weeks_kept = set()
    for day, p in copies():   # newest first, so the first copy seen in an old week is the one kept
        d = date.fromisoformat(day)
        if d >= keep_from:
            continue
        week = d.isocalendar()[:2]
        if d >= weekly_from and week not in weeks_kept:
            weeks_kept.add(week)
            continue
        p.unlink(missing_ok=True)
    for p in DIR.glob("mantis-*.zip*.tmp") if DIR.exists() else []:   # a copy that was stopped (the session start gives it 120 s); a running one is seconds old
        try:
            if time.time() - p.stat().st_mtime > 24 * 3600:
                p.unlink()
        except OSError:
            pass


def due():
    """True when today has no copy, unless this folder's copy was refused (BackupRefused) less than REFUSED_WAIT ago: the site server's watcher
    asks every 5 s, and each try walks the whole tree. Today's copy that left a file out (SKIPPED) is due again RETRY_WAIT after it was made."""
    today = name_for(date.today().isoformat())
    if today.exists():
        try:
            return bool(skipped_in(today)) and time.time() - today.stat().st_mtime >= RETRY_WAIT
        except (OSError, zipfile.BadZipFile):
            return True
    r = _refusal()
    return not (r.get("root") == str(ROOT) and time.time() - float(r.get("at") or 0) < REFUSED_WAIT)


def age_hours():
    c = copies()
    if not c:
        return None
    return (datetime.now() - datetime.fromtimestamp(c[0][1].stat().st_mtime)).total_seconds() / 3600


def skipped_in(path):
    """The files a copy left out because they could not be read (SKIPPED); [] when none. Raises OSError or BadZipFile for a zip that cannot be opened."""
    with zipfile.ZipFile(path) as z:
        return z.read(SKIPPED).decode("utf-8").splitlines() if SKIPPED in z.namelist() else []


def problem():
    """A sentence for the Health page, or an empty string when the newest copy is recent enough, every source has its vault copy and the
    vault's weekly deep check passed recently."""
    h = age_hours()
    out = []
    if h is None:
        out.append("There is no backup of your data yet. Run python tools/backup.py (the site server makes one daily while it is up).")
    elif h > STALE_HOURS:
        out.append(f"The newest backup of your data is {h / 24:.1f} days old. Run python tools/backup.py, or keep the site server running.")
    if h is not None and copies():
        newest = copies()[0][1]
        try:
            gone = skipped_in(newest)
        except (OSError, zipfile.BadZipFile) as e:
            gone = []
            out.append(f"The newest backup, {newest.name}, cannot be opened ({e}). Run python tools/backup.py now.")
        if gone:
            out.append(f"The newest backup left out {len(gone)} file(s) another program held, for example {gone[0]}; "
                       "the next copy tries again within the hour (or python tools/backup.py now).")
    r = _refusal()
    if r.get("when") == date.today().isoformat() and not name_for(r["when"]).exists():
        out.append(f"Today's backup was refused ({r.get('reason', '')}; run from {r.get('root', '?')}). The newest copy is the last good one.")
    for msg in (vault_gap(), vault_check()):
        if msg:
            out.append(msg)
    return " ".join(out)


def _copy_for(day):
    c = copies()
    if day:
        c = [x for x in c if x[0] == day]
    if not c:
        raise ValueError("no backup copy" + (f" for {day}" if day else ""))
    return c[0]


def _keep_earlier(target):
    """Before a new <name>.before-restore is made, move an existing one to <name>.<time>.before-restore, so a second restore cannot overwrite the
    only copy of what the file held before the first."""
    bk = target.with_name(target.name + ".before-restore")
    if bk.exists():
        stamp = datetime.fromtimestamp(bk.stat().st_mtime).strftime("%Y%m%d-%H%M%S")
        for i in range(1000):
            old = target.with_name(f"{target.name}.{stamp}{f'-{i}' if i else ''}.before-restore")
            if not old.exists():
                _replace(bk, old)
                break
    return bk


def _put(target, data):
    """Replace target with data, keeping the current file as <name>.before-restore (an earlier one stays: _keep_earlier). data None: set the
    current file aside only. Returns the kept copy's path, or None when there was no file to keep."""
    bk = None
    if target.exists():
        bk = _keep_earlier(target)
        _replace(target, bk) if data is None else bk.write_bytes(target.read_bytes())
    if data is not None:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_name(target.name + ".restore.tmp")
        try:
            tmp.write_bytes(data)
            _replace(tmp, target)
        finally:
            tmp.unlink(missing_ok=True)   # gone after the replace; after a failure, the target is as it was
    return bk


def restore_pull_state(day=None):
    """Put the whole pull state back from one copy, under the pull locks (module docstring). Returns (day, [what was put back or set aside])."""
    from daily import datafile
    when, path = _copy_for(day)
    with zipfile.ZipFile(path) as z:
        names = set(z.namelist())
        if "mantis/mirror/state.json" not in names:
            raise ValueError(f"the {when} copy has no pull state")
        got = {rel: z.read(f"mantis/{rel}") for rel in PULL_STATE if f"mantis/{rel}" in names}
    done = []
    with _PullLocks():
        live = M / "mirror" / "state.json"
        try:
            live_rev = int(json.loads(live.read_text(encoding="utf-8")).get("_rev") or 0)
        except (OSError, ValueError, AttributeError):
            live_rev = 0   # unreadable: the reason to restore
        st = json.loads(got["mirror/state.json"].decode("utf-8"))
        st["_rev"] = max(int(st.get("_rev") or 0), live_rev) + 1   # a pull holding the old list is refused its save
        undone = _match_skip_list(st, got, datafile.read(M / "config" / "atlassian.json", {}) if (M / "config" / "atlassian.json").exists() else {})
        # Order: what makes the next fetch look further back goes first (checkpoints, indexes, journals), the waiting list after them. A restore
        # that stops partway then leaves older checkpoints and indexes beside a newer list, which only fetches and queues changes again; the
        # other way round, a restored list beside the live checkpoints and index, would lose every change made since the copy.
        try:
            cfg_path = M / "config" / "atlassian.json"
            if cfg_path.exists():
                cur = datafile.read(cfg_path, {})
                old = {f.get("id"): f for f in json.loads(got["config/atlassian.json"].decode("utf-8")).get("filters", [])} if "config/atlassian.json" in got else {}
                for f in cur.get("filters", []):
                    o = old.get(f.get("id"))
                    for field in ("last_run", "last_counts"):
                        if o and o.get("value") == f.get("value") and field in o:
                            f[field] = o[field]
                        else:
                            f.pop(field, None)   # no checkpoint from the copy for this filter as it is now: it starts fresh
                _keep_earlier(cfg_path).write_bytes(cfg_path.read_bytes())
                datafile.write(cfg_path, cur, indent=2)
                done.append("config/atlassian.json (filter checkpoints)")
            for rel in ("mirror/jira/index.json", "mirror/confluence/index.json", "mirror/inventory.json"):
                if rel in got or (M / rel).exists():
                    _put(M / rel, got.get(rel))   # absent from the copy: set aside (an index the next fetch rebuilds)
                    done.append(rel if rel in got else f"{rel} (set aside)")
            for kind in ("jira", "confluence"):
                j = M / "mirror" / "journal" / f"{kind}.json"
                if j.exists():   # an interrupted pull's newer writes: applied over the restored index they would hide changes the list lacks
                    _put(j, None)
                    done.append(f"mirror/journal/{kind}.json (set aside)")
            _put(live, json.dumps(st, indent=1, ensure_ascii=False).encode("utf-8"))
            done.append("mirror/state.json")
            rel = "mirror/skip-undo.json"
            if rel in got or (M / rel).exists():
                _put(M / rel, got.get(rel))   # absent from the copy: set aside (a skip record that does not match this list)
                done.append(rel if rel in got else f"{rel} (set aside)")
        except OSError as e:
            raise RestoreStopped(f"The restore from the {when} copy stopped ({type(e).__name__}: {e}). Put back so far: {', '.join(done) or 'nothing'}; "
                                 "each file it replaced is kept as <name>.before-restore. What was put back only makes the next fetch look further back "
                                 "(changes since the copy are fetched and queued again); run the restore again to finish it.") from e
    if undone:
        done.append(f"skips taken back since the copy ({', '.join(undone)}): the rows they cleared put back on the restored list")
    return when, done


def _reshow_skipped(st, got, live_skips):
    """A row under an item skipped now or in the copy must be shown again before anything clears it: its mark from a packet shown before the
    copy (run.shown) is dropped. Without this, `pull.py skip` or a skip right after a restore clears a row that came back from the copy without
    the owner seeing it again (a skip made after the copy, or rows put back for a skip taken back since)."""
    shown = (st.get("run") or {}).get("shown") or {}
    if not shown:
        return
    try:
        copy_skips = set(json.loads(got["config/atlassian.json"].decode("utf-8")).get("jira_skip", []) or []) if "config/atlassian.json" in got else set()
        idx = json.loads(got["mirror/jira/index.json"].decode("utf-8")) if "mirror/jira/index.json" in got else {}
    except ValueError:
        copy_skips, idx = set(), {}
    roots = live_skips | copy_skips
    for k in list(shown):
        key, seen = k, set()
        while key not in roots and (idx.get(key) or {}).get("parent") and key not in seen:   # walk up to the top item, as grouping.top does
            seen.add(key)
            key = idx[key]["parent"]
        if key in roots:
            del shown[k]


def _match_skip_list(st, got, live_cfg):
    """Make the restored waiting list and skip record agree with the live skip list, which a restore keeps (only the checkpoints roll back).
    A skip in the copy's record that the live list no longer holds was taken back after the copy: its Undo had put its rows back, so they are
    put back on the restored list too (a row already waiting is left as it is), and its record is dropped. Changes got["mirror/skip-undo.json"]
    and st in place; returns the items so handled. A skip made after the copy has no record in it: the restored list holds its rows as they
    waited then, which is the state "skipped, rows still waiting until a pull has shown them", and its Undo says it has no record."""
    skipped = set(live_cfg.get("jira_skip", []) or [])
    pend = st.setdefault("pending", {}).setdefault("jira", {})
    _reshow_skipped(st, got, skipped)
    raw = got.get("mirror/skip-undo.json")
    if not raw:
        return []
    try:
        rec = json.loads(raw.decode("utf-8"))
    except ValueError:
        return []   # an unreadable record is put back as it is; skipundo.load() then refuses it and says so
    undone = sorted(r for r in rec if r not in skipped)
    for r in undone:
        x = rec.pop(r)
        if x.get("complete"):
            for k, row in (x.get("rows") or {}).items():
                pend.setdefault(k, row)
    if undone:
        got["mirror/skip-undo.json"] = json.dumps(rec, indent=1, ensure_ascii=False, sort_keys=True).encode("utf-8")
    return undone


def _moves():
    """(old, new) zip names of the 2026-12-28 folder moves (folder_moves.py): a copy made before them stores files at their old paths, which
    nothing reads now. Each pair is a file or a folder (pull-undo, 03_archive/transcripts). The *.bak moves are left out: no copy holds a .bak.
    Loose outputs moved into outputs/files/<month>/ cannot be mapped back and keep their old path."""
    import folder_moves
    pairs = [(f"mantis/{o}", f"mantis/{n}") for o, n in folder_moves.static_pairs() if not o.endswith(".bak")]
    return pairs + [("mantis/03_archive/transcripts", "mantis/transcripts")]


def _moved(name, pairs):
    """The path today's layout gives a zip name (the name itself when it did not move)."""
    for old, new in pairs:
        if name == old:
            return new
        if name.startswith(old + "/"):
            return new + name[len(old):]
    return name


def _unusable(name, data):
    """Why a copy's bytes would not repair the file, or '': a .json/.jsonl that does not parse (the damage was copied in before the backup
    was made, or by a copy made later the same day). Other files cannot be judged; a copy equal to the file now is put back as it is."""
    if name.endswith((".json", ".jsonl")):
        try:
            text = data.decode("utf-8-sig")
            if name.endswith(".jsonl"):
                for line in text.splitlines():
                    if line.strip():
                        json.loads(line)
            else:
                json.loads(text)
        except ValueError:
            return "cannot be read either"
    return ""


def restore_one(rel, day=None):
    """Put one file back from a copy. rel is a path relative to the repository, or a bare file name that is unique in the copy; a copy made
    before the folder moves is read in today's layout (_moves). Without a day, the newest copy that holds a usable version is used: a copy
    that lacks the file (left out, or made before it existed) or holds a data file that cannot be read either is passed over and
    named. With a day, that copy only, refused when its version is unusable. mantis/mirror/state.json brings back
    the whole pull state (restore_pull_state). Returns {"hit", "when", "stored_as" (the old path, or ''), "passed_over": [...], "kept" (the
    .before-restore path, or None when there was no file to keep)}."""
    cands = [c for c in copies() if not day or c[0] == day]
    if not cands:
        raise ValueError("no backup copy" + (f" for {day}" if day else ""))
    want, pairs, passed = rel.replace("\\", "/"), _moves(), []
    for when, path in cands:
        with zipfile.ZipFile(path) as z:
            names = [n for n in z.namelist() if n != SKIPPED]
            now = {n: _moved(n, pairs) for n in names}
            hits = ([n for n in names if now[n] == want] or [n for n in names if n == want]
                    or [n for n in names if now[n].endswith("/" + want) or n.endswith("/" + want)])
            if len({now[n] for n in hits}) > 1:
                raise ValueError(f"{rel} matches {len(hits)} files in the {when} copy; give more of the path: " + ", ".join(now[n] for n in hits[:4]))
            if not hits:
                passed.append(f"{when}: not in it")
                continue
            stored = min(hits, key=lambda n: n != now[n])   # the copy's own name for it; the new-layout one when it holds both
            name = now[stored]
            if name == "mantis/mirror/state.json":
                return {"hit": name, "when": restore_pull_state(when)[0], "stored_as": "", "passed_over": passed, "kept": None}
            if name in SET_ONLY:
                raise ValueError(f"{name} belongs to the pull state and comes back only with its waiting list: "
                                 "python tools/backup.py restore mantis/mirror/state.json" + (f" --date {day}" if day else ""))
            data = z.read(stored)
        target = ROOT / name
        why = _unusable(name, data)
        if why:
            if day:
                raise ValueError(f"The {when} copy of {name} {why}. Nothing was changed. Leave out --date to use the newest copy that can.")
            passed.append(f"{when}: {why}")
            continue
        if name == "mantis/config/atlassian.json":   # the filters' checkpoints in it are written under the pull locks (record_runs)
            with _PullLocks():
                kept = _put(target, data)
        else:
            kept = _put(target, data)   # written beside it and then replaced: a restore that stops leaves the file whole
        return {"hit": name, "when": when, "stored_as": stored if stored != name else "", "passed_over": passed, "kept": kept}
    if all(p.endswith("not in it") for p in passed):
        raise ValueError(f"{rel} is not in the {day} copy" if day else f"{rel} is not in any of the {len(cands)} copies")
    raise ValueError(f"No copy holds a version of {rel} that would repair it ({'; '.join(passed)}). Nothing was changed.")


def restore(rel, day=None):
    """restore_one, as (the file's path, the day of the copy used)."""
    r = restore_one(rel, day)
    return r["hit"], r["when"]


def main(argv):
    cmd = argv[0] if argv else "daily"
    if cmd in ("-h", "--help", "help"):
        print(__doc__)
        return 0
    if cmd not in ("daily", "now", "list", "check", "restore") or (cmd != "restore" and len(argv) > 1 and argv[1:] != ["--allow-smaller"]):
        print(f"Unknown command: {' '.join(argv)}. Nothing was copied.\n{__doc__}", file=sys.stderr)
        return 2
    if cmd == "list":
        for day, p in copies():
            print(f"{day}  {p.stat().st_size / 1e6:.1f} MB  {p}")
        return 0
    if cmd == "check":
        msg = problem()
        print(msg or f"Backup: ok (newest {age_hours():.0f} h old)")
        return 1 if msg else 0
    if cmd == "restore":
        if len(argv) < 2:
            print("usage: python tools/backup.py restore <file> [--date YYYY-MM-DD]")
            return 2
        rest, day = argv[1:], None
        if "--date" in rest:
            i = rest.index("--date")
            day = rest[i + 1] if i + 1 < len(rest) else ""
            del rest[i:i + 2]
            try:
                date.fromisoformat(day)
            except ValueError:
                day = None
        if day is None and "--date" in argv or len(rest) != 1:
            print("usage: python tools/backup.py restore <file> [--date YYYY-MM-DD]")
            return 2
        want = rest[0]
        try:
            if want.replace("\\", "/").endswith("mirror/state.json") or want == "state.json":
                when, done = restore_pull_state(day)
                print(f"Restored the pull state from the {when} copy: {', '.join(done)}. Each file it replaced is kept as <name>.before-restore. "
                      "The next fetch finds again everything that changed since that copy; a change digested since then can come back once.")
                return 0
            r = restore_one(want, day)
        except (ValueError, OSError) as e:   # BackupBusy and RestoreStopped included; an OSError leaves each replaced file whole
            print(e)
            return 1
        print(f"Restored {r['hit']} from the {r['when']} copy"
              + (f" (stored there under its old path {r['stored_as']})" if r["stored_as"] else "")
              + (f"; passed over {', '.join(r['passed_over'])}" if r["passed_over"] else "") + ". "
              + (f"The file it replaced is kept as {r['kept'].name}." if r["kept"] else "There was no file there before, so none was kept."))
        return 0
    gone = []   # files today's new copy left out: exit 1 so the caller knows the copy is not whole
    if cmd == "now" or due():
        try:
            final, n = make(allow_smaller="--allow-smaller" in argv[1:])
        except (BackupBusy, BackupRefused) as e:
            print(f"Backup: {e}")
            return 1
        print(f"Backup: {n} files -> {final} ({final.stat().st_size / 1e6:.1f} MB)")
        gone = skipped_in(final)
        if gone:
            print(f"Backup: left out {len(gone)} file(s) another program held: {', '.join(gone[:5])}{' ...' if len(gone) > 5 else ''}. "
                  "The next try is within the hour (or python tools/backup.py now).")
    elif name_for(date.today().isoformat()).exists():
        print("Backup: today's copy exists.")
    else:
        print(f"Backup: not tried; the last try was refused less than an hour ago ({_refusal().get('reason', '')}).")
        return 1
    r = sync_vault()   # every run, zip or not: a source added today gets its second copy today
    if "error" in r or "skipped" in r:
        print(f"Vault: not updated ({r.get('error') or r['skipped']}).")
    elif r.get("up_to_date"):
        print("Vault: every source already has its second copy.")
    else:
        print(f"Vault: {r['new_objects']} new source file(s) copied, {r['new_versions_recorded']} new version(s) recorded"
              + (f"; could not read {len(r['unreadable'])}: {', '.join(r['unreadable'][:3])}" if r["unreadable"] else "") + ".")
    return 1 if "error" in r or r.get("unreadable") or r.get("bad_copy") or gone else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
