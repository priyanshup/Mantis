"""The weekly reconcile wrapper: lock, bounded retries, a verdict read from the inventory, and the Health sentence."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, tempfile, unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import reconcile_weekly as rw


class Weekly(unittest.TestCase):
    def setUp(self):
        d = Path(tempfile.mkdtemp())
        for name, val in (("STATUS", d / "s.json"), ("LOG", d / "s.log"), ("LOCK", d / "lock")):
            p = mock.patch.object(rw, name, val)
            p.start()
            self.addCleanup(p.stop)

    def test_a_second_start_is_skipped_while_one_holds_the_lock(self):
        self.assertTrue(rw.acquire())
        self.assertEqual(rw.run(wait=0), 2)
        self.assertNotEqual(rw.status().get("state"), "failed")
        rw.release()
        self.assertTrue(rw.acquire())

    def test_a_lock_whose_process_is_gone_is_taken_over(self):
        rw.LOCK.write_text("999999 %s" % (datetime.now().timestamp()), encoding="utf-8")
        with mock.patch.object(rw, "_alive", lambda pid: False):
            self.assertTrue(rw.acquire())

    @unittest.skipUnless(sys.platform == "win32", "process start times are read through the Windows API")
    def test_a_lock_whose_pid_now_belongs_to_a_newer_process_is_taken_over(self):   # S2 (2026-12-29 bug hunt)
        import subprocess, time
        at = time.time()   # a run wrote its lock here, then died without releasing it
        time.sleep(1.3)    # acquire allows a second for clock rounding
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])   # any process that got the dead run's pid
        try:
            time.sleep(0.3)
            rw.LOCK.write_text(f"{other.pid} {at}", encoding="utf-8")
            self.assertTrue(rw.acquire(), "an unrelated process with the lock's pid kept the reconcile skipped for up to 3 hours")
        finally:
            other.kill()
            other.wait()

    def test_a_lock_held_by_a_live_older_process_is_respected(self):
        rw.LOCK.write_text(f"{__import__('os').getpid()} {datetime.now().timestamp()}", encoding="utf-8")   # this process started before it wrote the lock
        self.assertFalse(rw.acquire())

    def test_failures_retry_a_bounded_number_of_times_then_report_failed(self):
        calls = []
        with mock.patch.object(rw, "attempt", lambda: (calls.append(1) or (False, "jira incomplete: stalled"))):
            self.assertEqual(rw.run(wait=0, attempts=3), 1)
        self.assertEqual(len(calls), 3)
        self.assertEqual(rw.status()["state"], "failed")
        self.assertIn("stalled", rw.problem())
        self.assertFalse(rw.LOCK.exists(), "the lock is released after a failure")

    def test_a_later_success_stops_retrying_and_clears_the_problem(self):
        results = iter([(False, "x"), (True, "fine")])
        with mock.patch.object(rw, "attempt", lambda: next(results)):
            self.assertEqual(rw.run(wait=0, attempts=3), 0)
        self.assertEqual((rw.status()["state"], rw.status()["attempts"]), ("ok", 2))
        self.assertEqual(rw.problem(), "")

    def test_an_exception_never_leaves_the_status_running(self):
        def boom():
            raise OSError("disk")
        with mock.patch.object(rw, "attempt", boom):
            rw.run(wait=0, attempts=1)
        self.assertEqual(rw.status()["state"], "failed")

    def test_no_run_yet_is_silent_and_an_old_success_is_overdue(self):
        self.assertEqual(rw.problem(), "")
        old = (datetime.now() - timedelta(days=12)).isoformat(timespec="seconds")
        rw.save(state="ok", last_ok=old)
        self.assertIn("12 days ago", rw.problem())

    def test_the_verdict_reads_the_inventory_not_the_exit_code(self):
        inv = {"at": "2026-12-16T09:00", "jira": {"complete": True, "counts": {"discovered": 5, "current": 5, "failed": 0}},
               "confluence": {"complete": False, "reason": "search stalled"}}
        with mock.patch("atlassian.atl_reconcile.load", lambda: inv):
            ok, why = rw.verdict("2026-12-16T08:00")
            self.assertFalse(ok)
            self.assertIn("confluence incomplete", why)
            self.assertFalse(rw.verdict("2026-12-16T10:00")[0], "an inventory older than the run is not this run's")
        inv["confluence"] = {"complete": True, "counts": {"discovered": 1, "current": 1, "failed": 0}}
        with mock.patch("atlassian.atl_reconcile.load", lambda: inv):
            self.assertTrue(rw.verdict("2026-12-16T09:00:41")[0], "the stamp is to the minute: a run started at 09:00:41 wrote 09:00")


if __name__ == "__main__":
    unittest.main()
