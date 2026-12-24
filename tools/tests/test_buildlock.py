"""The build lock between processes (tools/buildlock.py). Each test names what would go wrong without it.

Real child processes hold the lock, so the tests cover what one process cannot show: a holder that is still running, a holder
that was killed (no exit handler ran), and several writers competing at once."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, os, subprocess, tempfile, time, unittest
from pathlib import Path
from unittest import mock

import buildlock

TOOLS = Path(__file__).resolve().parent.parent
HOLD = """
import sys, time; sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
import buildlock
from pathlib import Path
lock = buildlock.Lock(sys.argv[2]); lock.acquire(wait_seconds=30)
Path(sys.argv[3]).write_text("ready")
time.sleep(float(sys.argv[4]))
"""
TURNS = """
import sys, os, time; sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
import buildlock
lock = buildlock.Lock(sys.argv[2])
for _ in range(int(sys.argv[4])):
    lock.acquire(wait_seconds=60)
    with open(sys.argv[3], "a") as f: f.write(f"start {os.getpid()}\\n")
    time.sleep(0.005)
    with open(sys.argv[3], "a") as f: f.write(f"end {os.getpid()}\\n")
    lock.release()
"""


class LockCase(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.d = Path(self.dir.name)
        self.path = self.d / "x.lock"
        self.kids = []
        self.addCleanup(self._reap)

    def _reap(self):
        for p in self.kids:
            if p.poll() is None:
                p.kill()
            p.wait(10)

    def holder(self, seconds):
        """A child process that takes the lock and keeps it for `seconds`; returns once it holds it."""
        ready = self.d / f"ready-{len(self.kids)}"
        p = subprocess.Popen([sys.executable, "-c", HOLD, str(TOOLS), str(self.path), str(ready), str(seconds)])
        self.kids.append(p)
        t = time.monotonic()
        while not ready.exists():
            if time.monotonic() - t > 20 or p.poll() is not None:
                self.fail("the child never took the lock")
            time.sleep(0.05)
        return p


class BetweenProcesses(LockCase):
    def test_a_lock_held_by_a_running_process_is_never_taken_and_the_wait_ends_in_LockTimeout(self):
        """Without it a long build lost its lock after 3 minutes and a second build ran beside it, unlocked."""
        p = self.holder(30)
        lock = buildlock.Lock(self.path, legacy_stale_s=0)
        self.assertTrue(lock.held())
        with self.assertRaises(buildlock.LockTimeout) as e:
            lock.acquire(wait_seconds=1)
        self.assertIn(f"process {p.pid}", str(e.exception))
        self.assertIsNone(lock.fd)

    def test_a_waiting_process_gets_the_lock_once_the_holder_finishes(self):
        self.holder(1.5)
        lock = buildlock.Lock(self.path)
        t = time.monotonic()
        lock.acquire(wait_seconds=20)
        self.addCleanup(lock.release)
        self.assertGreater(time.monotonic() - t, 0.5)
        self.assertEqual(lock.holder()["pid"], os.getpid())

    def test_a_killed_holder_leaves_a_file_that_is_taken_over_at_once(self):
        """Interruption: no exit handler runs, the file stays behind. Without it every later build waited, then went on unlocked."""
        p = self.holder(60)
        p.kill()
        p.wait(10)
        self.assertTrue(self.path.exists())
        lock = buildlock.Lock(self.path)
        self.assertFalse(lock.held())          # the watcher must not pause for a dead holder
        t = time.monotonic()
        lock.acquire(wait_seconds=10)
        self.addCleanup(lock.release)
        self.assertLess(time.monotonic() - t, 3)
        self.assertEqual(lock.holder()["pid"], os.getpid())

    def test_competing_processes_never_hold_the_lock_at_the_same_time(self):
        """Two (here four) writers at once: every start is followed by the same process's end, never by another start."""
        log = self.d / "turns.log"
        procs = [subprocess.Popen([sys.executable, "-c", TURNS, str(TOOLS), str(self.path), str(log), "15"]) for _ in range(4)]
        self.kids += procs
        for p in procs:
            self.assertEqual(p.wait(120), 0)
        lines = log.read_text().split()
        events = list(zip(lines[0::2], lines[1::2]))
        self.assertEqual(len(events), 4 * 15 * 2)
        for (a, pa), (b, pb) in zip(events[0::2], events[1::2]):
            self.assertEqual((a, b, pa), ("start", "end", pb))
        self.assertFalse(self.path.exists())


class InOneProcess(LockCase):
    def test_release_removes_the_file_so_an_older_watcher_sees_the_lock_free(self):
        """The site server keeps its old copy of this module until it restarts; that copy calls a lock held while the file exists."""
        lock = buildlock.Lock(self.path)
        lock.acquire(wait_seconds=1)
        self.assertTrue(self.path.exists())
        rec = lock.holder()
        self.assertEqual((rec["pid"], bool(rec["since"])), (os.getpid(), True))
        lock.release()
        self.assertFalse(self.path.exists())
        self.assertFalse(lock.held())

    def test_taking_it_twice_in_one_process_is_a_no_op(self):
        lock = buildlock.Lock(self.path)
        lock.acquire(wait_seconds=1)
        self.addCleanup(lock.release)
        lock.acquire(wait_seconds=1)
        self.assertTrue(lock.held())

    def test_an_old_style_empty_lock_counts_as_held_for_three_minutes_then_is_taken(self):
        """An earlier version wrote an empty file and no system lock; it may still be building at the moment of the switch."""
        self.path.write_text("")
        lock = buildlock.Lock(self.path)
        self.assertTrue(lock.held())
        with self.assertRaises(buildlock.LockTimeout) as e:
            lock.acquire(wait_seconds=0.5)
        self.assertIn("earlier version", str(e.exception))
        old = time.time() - 200
        os.utime(self.path, (old, old))
        self.assertFalse(lock.held())
        lock.acquire(wait_seconds=1)
        self.addCleanup(lock.release)
        self.assertEqual(lock.holder()["pid"], os.getpid())


class RefusedName(LockCase):
    """Windows refuses to create the lock file for an instant while the last holder's removal of it completes. Two processes saving
    the pull state in turn met it on 2026-12-23 (tests/test_pull_crash_safety.py, inside the self-test): the lock gave up at once."""

    def refuse(self, times):
        real, refused = os.open, []

        def fake(path, flags, *a):
            if flags & os.O_CREAT and (times is None or len(refused) < times):
                refused.append(path)
                raise PermissionError(13, "Permission denied", str(path))
            return real(path, flags, *a)
        p = mock.patch.object(buildlock.os, "open", fake)
        p.start()
        self.addCleanup(p.stop)
        return refused

    def test_a_refusal_for_a_moment_is_waited_out(self):
        refused = self.refuse(3)
        lock = buildlock.Lock(self.path)
        lock.acquire(wait_seconds=5, poll=0.01)
        self.assertEqual(len(refused), 3)
        self.assertIsNotNone(lock.fd)
        lock.release()

    def test_a_refusal_that_lasts_ends_in_LockTimeout_naming_it(self):
        self.refuse(None)
        with self.assertRaises(buildlock.LockTimeout) as e:
            buildlock.Lock(self.path).acquire(wait_seconds=0.2, poll=0.01)
        self.assertIn("could not be created", str(e.exception))
        self.assertIn("Permission denied", str(e.exception))


class BuildRecord(LockCase):
    def setUp(self):
        super().setUp()
        for name, value in (("LOCK", self.path), ("DONE", self.d / "last-build.txt"), ("FAILED", self.d / "build-lock-failed.json"),
                            ("_build", buildlock.Lock(self.path))):
            p = mock.patch.object(buildlock, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_a_build_that_cannot_get_the_lock_raises_and_says_so_until_a_rebuild_finishes(self):
        """Without it the build went on unlocked after its wait and nobody knew."""
        self.holder(30)
        buildlock.mark_done()
        time.sleep(0.05)
        with self.assertRaises(buildlock.LockTimeout):
            buildlock.acquire(wait_seconds=0.5)
        msg = buildlock.failure()
        self.assertIn("did not run", msg)
        self.assertIn("may be out of date", msg)
        rec = json.loads(buildlock.FAILED.read_text())
        self.assertIn("held by process", rec["reason"])
        buildlock.mark_done()
        self.assertEqual(buildlock.failure(), "")
        self.assertFalse(buildlock.FAILED.exists())


if __name__ == "__main__":
    unittest.main()
