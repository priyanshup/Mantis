"""One build at a time (MANTIS-IMP-063): the site server, a background job and a chat session can all start one.

    import buildlock; buildlock.acquire()     waits for the lock; raises buildlock.LockTimeout when it cannot get it in time
    buildlock.Lock(path)                      the same kind of lock on another file (the pull state uses one: atlassian/atl_updates.py)

The lock is the operating system's lock on the lock file, held while the process runs. When a holder ends in any way
(finished, crashed, killed), the system lets go of it, so a lock left by a dead process is taken over at once. A lock whose
holder still runs is never taken over, however long it has been held: a build that cannot get it within the wait raises
LockTimeout, says who holds it, and does not go on unlocked. The file also records the holder (process id, program, time) for
that message. A lock file without a record, as an earlier version of this file wrote it, counts as held for 3 minutes.

build_map.py takes it for the whole rebuild; build_site.py takes it when run on its own, so a site
build can never interleave with a full rebuild (on 2026-10-10 that left a half-written health file).
The lock is released when the process exits. Taking it twice in one process is a no-op.

build_map.py also records when each full rebuild finished (mark_done), so the site server's watcher
rebuilds only for edits made after the last rebuild, whoever ran it, never for a build's own writes.
A build that could not get the lock leaves build-lock-failed.json beside it; Health and the session start report it until a
rebuild finishes (failure()).
"""
import atexit, json, os, sys, time
from datetime import datetime
from pathlib import Path

LOCK = (Path(os.environ["LOCALAPPDATA"]) / "Mantis" if os.environ.get("LOCALAPPDATA") else Path(__file__).resolve().parent.parent) / "build.lock"
DONE = LOCK.with_name("last-build.txt")
FAILED = LOCK.with_name("build-lock-failed.json")
LEGACY_STALE_S = 180     # a lock file with no record (an earlier version's) is a holder's for this long
_SPOT = 1 << 30          # the byte the system lock covers, far past the record, so the record stays readable
_BINARY = getattr(os, "O_BINARY", 0)


class LockTimeout(RuntimeError):
    """The lock is held by a process that is still running."""


def _lock_byte(fd):
    """Try to take the system lock without waiting. True when taken."""
    os.lseek(fd, _SPOT, os.SEEK_SET)
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        return True
    except OSError:
        return False


def _unlock_byte(fd):
    try:
        os.lseek(fd, _SPOT, os.SEEK_SET)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(fd, msvcrt.LK_UNLCK, 1)
        else:
            import fcntl
            fcntl.flock(fd, fcntl.LOCK_UN)
    except OSError:
        pass


def _record(fd):
    """The holder record at the start of the file: {} when there is none."""
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        text = os.read(fd, 4096).decode("utf-8", "replace").strip()
        r = json.loads(text) if text else {}
        return r if isinstance(r, dict) else {}
    except (OSError, ValueError):
        return {}


class Lock:
    """An exclusive lock on one file, safe between processes. acquire() waits or raises LockTimeout; release() lets go (also at exit)."""

    def __init__(self, path, legacy_stale_s=LEGACY_STALE_S):
        self.path, self.legacy = Path(path), legacy_stale_s
        self.fd, self._registered = None, False

    def _age(self):
        try:
            return time.time() - self.path.stat().st_mtime
        except OSError:
            return 0.0

    def holder(self):
        """The record of whoever holds or last held the lock ({} when the file has none), or None when there is no lock file."""
        try:
            fd = os.open(self.path, os.O_RDONLY | _BINARY)
        except FileNotFoundError:
            return None
        except OSError:
            return {}
        try:
            return _record(fd)
        finally:
            os.close(fd)

    def describe(self):
        r = self.holder() or {}
        who = f"process {r['pid']} ({r.get('program', '?')}) since {r.get('since', '?')}" if r.get("pid") else "an earlier version of Mantis"
        return f"{self.path.name} is held by {who}"

    def held(self):
        """True while a running process holds the lock. A lock file left by a process that ended does not count."""
        if self.fd is not None:
            return True
        try:
            fd = os.open(self.path, os.O_RDWR | _BINARY)
        except FileNotFoundError:
            return False
        except OSError:
            return True    # cannot even open it: someone has it
        try:
            if not _lock_byte(fd):
                return True
            _unlock_byte(fd)
            return not _record(fd) and self._age() < self.legacy
        finally:
            os.close(fd)

    def acquire(self, wait_seconds=150, poll=0.25):
        if self.fd is not None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        deadline = time.monotonic() + wait_seconds
        while True:
            fd, created, refused = None, False, None
            try:
                fd, created = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_RDWR | _BINARY), True
            except FileExistsError:
                try:
                    fd = os.open(self.path, os.O_RDWR | _BINARY)
                except OSError:          # released and removed between the two calls, or being removed
                    fd = None
            except PermissionError as e:   # Windows refuses the name for an instant while the last holder's removal of it completes
                refused = e                # (2026-12-23: two processes saving the pull state in turn met it); wait as for a held lock
            if fd is not None:
                got = _lock_byte(fd)
                for _ in range(20 if created and not got else 0):   # a waiter may hold it for an instant while it looks
                    time.sleep(0.05)
                    got = _lock_byte(fd)
                    if got:
                        break
                same = False
                try:
                    same = os.path.samestat(os.fstat(fd), os.stat(self.path))   # not a file someone removed meanwhile
                except OSError:
                    pass
                if got and same and (created or _record(fd) or self._age() > self.legacy):
                    rec = {"pid": os.getpid(), "program": Path(sys.argv[0] or "python").name, "since": datetime.now().isoformat(timespec="seconds")}
                    data = json.dumps(rec).encode("utf-8")
                    os.lseek(fd, 0, os.SEEK_SET)
                    os.write(fd, data + b" " * max(0, 400 - len(data)))   # overwrite an older record whole
                    self.fd = fd
                    if not self._registered:
                        atexit.register(self.release)
                        self._registered = True
                    return
                if got:
                    _unlock_byte(fd)     # an earlier version's lock, still young: wait for it
                os.close(fd)
            if time.monotonic() >= deadline:
                why = f"{self.path.name} could not be created ({refused})" if refused else self.describe()
                raise LockTimeout(f"{why}; waited {wait_seconds:.0f} s")
            time.sleep(poll)

    def release(self):
        if self.fd is None:
            return
        fd, self.fd = self.fd, None
        _unlock_byte(fd)
        os.close(fd)
        try:
            self.path.unlink()
        except OSError:      # gone already, or a waiter has it open: it is theirs now
            pass

    def __enter__(self):
        self.acquire()
        return self

    def __exit__(self, *exc):
        self.release()


_build = Lock(LOCK)


def mark_done():
    try:
        DONE.write_text(str(time.time()), encoding="utf-8")
        FAILED.unlink(missing_ok=True)
    except OSError:
        pass


def last_done():
    """When the last full rebuild finished (seconds since the epoch), or 0."""
    try:
        return float(DONE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return 0.0


def held():
    return _build.held()


def acquire(wait_seconds=150):
    """Take the build lock, waiting up to wait_seconds. Raises LockTimeout (and records it for Health) instead of going on unlocked."""
    try:
        _build.acquire(wait_seconds)
    except LockTimeout as e:
        try:
            FAILED.write_text(json.dumps({"at": time.time(), "program": Path(sys.argv[0] or "python").name, "reason": str(e)}), encoding="utf-8")
        except OSError:
            pass
        raise


def failure():
    """A sentence for Health and the session start when a build could not get the lock and no rebuild has finished since, else ''.
    Inside a rebuild (this process holds the lock) only what happened is said: the running rebuild brings the pages up to date."""
    try:
        r = json.loads(FAILED.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return ""
    if r.get("at", 0) <= last_done():
        return ""
    when = datetime.fromtimestamp(r["at"]).strftime("%Y-%m-%d %H:%M")
    said = f"A rebuild ({r.get('program', 'build')}) did not run at {when} because {r.get('reason', 'the build lock was held')}."
    return said if _build.fd is not None else said + " No rebuild has finished since, so the pages may be out of date: python tools/build_map.py"
