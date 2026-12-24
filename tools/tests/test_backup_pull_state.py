"""The daily copy holds the pull state from one moment, and restoring it brings the whole set back (tools/backup.py; round 8, 2026-12-24).

A pull writes its waiting list (atl_updates.save_state, state.lock), then its mirror files and index (atl_store.commit, index.lock), then each filter's
checkpoint (atl_updates.record_runs, state.lock). The copy read those files one by one while a pull could run, so it could hold a checkpoint or an
index newer than its waiting list: restored, the next fetch started after a change the list did not hold, and that change was lost. The copy now reads
them under the same locks. Real locks, the real pull writers and real processes; everything lives in a temporary folder."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
import os
import subprocess
import threading
import time
import unittest
import zipfile
from datetime import date
from pathlib import Path
from unittest import mock

import backup
from atlassian import atl_client, atl_store, atl_updates
from tests.test_backup import BackupCase, put

TOOLS = Path(__file__).resolve().parent.parent


class PullStateCase(BackupCase):
    def setUp(self):
        super().setUp()
        self.mirror = self.root / "mantis" / "mirror"
        self.cfg = put(self.root, "mantis/config/atlassian.json", json.dumps({"filters": [{"id": "f1", "value": "project = CUD", "last_run": "t0"}]}))
        for mod, name, value in ((atl_store, "MIRROR", self.mirror), (atl_client, "CONFIG", self.cfg)):
            p = mock.patch.object(mod, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.step(0)

    def step(self, i):
        """One pull step, in the pull's own order: queue the row, commit the index entry, record the checkpoint."""
        s = atl_updates.load_state()
        s["pending"]["jira"][f"CUD-{i}"] = {"updated": f"2026-12-24T10:{i:02d}", "changes": ["edited"]}
        atl_updates.save_state(s)
        atl_store.commit("jira", {f"jira/issues/CUD-{i}.md": f"# CUD-{i}"}, {f"CUD-{i}": {"updated": f"2026-12-24T10:{i:02d}:00.000+0000"}})
        atl_updates.record_runs({"f1": ("project = CUD", f"t{i}", {"jira": i})})

    def copy(self, path):
        with zipfile.ZipFile(path) as z:
            st = json.loads(z.read("mantis/mirror/state.json"))
            idx = json.loads(z.read("mantis/mirror/jira/index.json"))
            cfg = json.loads(z.read("mantis/config/atlassian.json"))
        return set(st["pending"]["jira"]), set(idx), cfg["filters"][0]["last_run"]

    def assert_one_moment(self, path):
        pending, index, run = self.copy(path)
        n = int(run[1:])
        self.assertLessEqual(index, pending, "the copy's index has a change its waiting list lacks")
        self.assertLessEqual({f"CUD-{i}" for i in range(n + 1)}, index, "the copy's checkpoint is past changes its index and list lack")


class OneMoment(PullStateCase):
    def test_a_pull_waits_while_the_copy_reads_its_state(self):
        real, started, finished = backup._read, [], []

        def pull():
            started.append(time.monotonic())
            self.step(1)
            finished.append(time.monotonic())

        def slow_read(p):
            if p.name == "state.json" and not started:
                t = threading.Thread(target=pull)
                t.start()
                time.sleep(0.6)   # the pull would have saved by now, were it not waiting
                self.assertEqual(finished, [])
                self.t = t
            return real(p)
        with mock.patch.object(backup, "_read", slow_read):
            path, _ = backup.make("2026-12-24")
        self.t.join(30)
        self.assertEqual(len(finished), 1)
        self.assertEqual(self.copy(path), ({"CUD-0"}, {"CUD-0"}, "t0"))
        self.assertEqual(set(atl_updates.load_state()["pending"]["jira"]), {"CUD-0", "CUD-1"})

    def test_pulls_running_during_many_copies_never_give_a_copy_out_of_step(self):
        stop, errors = threading.Event(), []

        def pulls():
            i = 1
            while not stop.is_set() and i < 60:
                try:
                    self.step(i)
                except Exception as e:
                    errors.append(repr(e))
                    return
                i += 1
        t = threading.Thread(target=pulls)
        t.start()
        try:
            for k in range(12):
                path, _ = backup.make(f"2026-12-{k + 1:02d}")
                self.assert_one_moment(path)
        finally:
            stop.set()
            t.join(60)
        self.assertEqual(errors, [])

    def test_a_digest_and_the_clearing_of_its_rows_are_never_both_missing(self):
        """A card pass writes its digest, then `pull.py done` clears the rows. The walk read the digests before the pull state, so a card pass between
        the two gave a copy with neither the digest nor its rows: restored, that change was gone from the knowledge and from the list."""
        put(self.root, "mantis/02_digests/older-digest.md", "# an older digest")
        put(self.root, "mantis/03_archive/old.md", "archived")
        original, done = backup.files, []

        def files():
            for p in original():
                if not done and "03_archive" in p.parts:   # the walk is past the digests: a card pass runs now
                    put(self.root, "mantis/02_digests/cud-0-digest.md", "# CUD-0 digested")
                    atl_updates.mark_digested(["CUD-0"])
                    done.append(1)
                yield p
        with mock.patch.object(backup, "files", files):
            path, _ = backup.make("2026-12-24")
        self.assertTrue(done)
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            waiting = json.loads(z.read("mantis/mirror/state.json"))["pending"]["jira"]
        self.assertTrue("CUD-0" in waiting or "mantis/02_digests/cud-0-digest.md" in names)

    def test_a_copy_that_cannot_get_the_locks_makes_no_zip_and_keeps_the_last_good_one(self):
        good = backup.make("2026-12-24")[0].read_bytes()
        import buildlock
        held = buildlock.Lock(self.mirror / "state.lock")
        held.acquire(wait_seconds=5)
        try:
            with mock.patch.object(backup, "PULL_WAIT_S", 0.5), self.assertRaises(backup.BackupBusy):
                backup.make("2026-12-24")
        finally:
            held.release()
        self.assertEqual(backup.name_for("2026-12-24").read_bytes(), good)
        self.assertEqual([p.name for p in self.dir.iterdir()], ["mantis-2026-12-24.zip"])


class Interrupted(PullStateCase):
    def child(self, code):
        """A real Python process that holds the copy's locks or writes a zip until it is killed. Its setup points backup at this test's folders."""
        script = (f"import sys; sys.path.insert(0, {str(TOOLS)!r}); import time\nfrom pathlib import Path\nimport backup\n"
                  f"backup.ROOT, backup.M, backup.DIR = Path({str(self.root)!r}), Path({str(self.root / 'mantis')!r}), Path({str(self.dir)!r})\n" + code)
        p = subprocess.Popen([sys.executable, "-c", script], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        self.addCleanup(lambda: (p.poll() is None and p.kill(), p.wait(30), p.stdout.close(), p.stderr.close()))
        line = p.stdout.readline().strip()
        self.assertEqual(line, "ready", p.stderr.read() if p.poll() is not None else "")
        return p

    def test_a_copy_killed_while_it_holds_the_locks_lets_the_next_pull_write_at_once(self):
        p = self.child("with backup._PullLocks():\n    print('ready', flush=True)\n    time.sleep(120)\n")
        p.kill()
        p.wait(30)
        t0 = time.monotonic()
        self.step(1)
        self.assertLess(time.monotonic() - t0, 10)
        self.assertIn("CUD-1", atl_updates.load_state()["pending"]["jira"])

    def test_a_copy_killed_mid_zip_keeps_the_last_good_zip_and_its_part_goes_after_a_day(self):
        good = backup.make("2026-12-24")[0].read_bytes()
        for i in range(30):
            put(self.root, f"mantis/knowledge/features/card-{i}.md", "text " * 500)
        p = self.child("orig = backup.files\n"
                       "def files():\n    for i, f in enumerate(orig()):\n        if i == 3: print('ready', flush=True)\n        time.sleep(0.5)\n        yield f\n"
                       "backup.files = files\nbackup.write_zip(backup.name_for('2026-12-24'))\n")
        time.sleep(0.5)
        p.kill()
        p.wait(30)
        self.assertEqual(backup.name_for("2026-12-24").read_bytes(), good)
        parts = list(self.dir.glob("mantis-*.zip.*.tmp"))
        self.assertEqual(len(parts), 1)
        self.step(1)   # the locks are free again
        old = time.time() - 25 * 3600
        os.utime(parts[0], (old, old))
        backup.prune(date(2026, 12, 24))
        self.assertEqual([x.name for x in self.dir.iterdir()], ["mantis-2026-12-24.zip"])


class RestoringTheSet(PullStateCase):
    def test_the_list_indexes_and_checkpoints_come_back_together_and_the_next_fetch_finds_every_later_change(self):
        backup.make("2026-12-24")
        self.step(1)
        self.step(2)
        (self.mirror / "state.json").write_text("{ broken", encoding="utf-8")
        with self.assertRaises(atl_updates.StateUnreadable):
            atl_updates.load_state()
        when, done = backup.restore_pull_state()
        self.assertEqual(when, "2026-12-24")
        self.assertEqual(set(atl_updates.load_state()["pending"]["jira"]), {"CUD-0"})
        self.assertEqual(set(atl_store.load_index("jira")), {"CUD-0"})
        self.assertEqual(atl_client.load_config()["filters"][0]["last_run"], "t0")   # the next fetch's window starts at the copy's checkpoint
        self.assertTrue((self.mirror / "state.json.before-restore").exists())
        self.assertTrue((self.cfg.with_name("atlassian.json.before-restore")).exists())
        self.step(1)   # that fetch finds CUD-1 again: queued, and the index takes it as new
        self.assertIn("CUD-1", atl_updates.load_state()["pending"]["jira"])
        self.assertIn("CUD-1", atl_store.load_index("jira"))

    def test_a_filter_edited_since_the_copy_starts_fresh(self):
        backup.make("2026-12-24")
        cfg = json.loads(self.cfg.read_text(encoding="utf-8"))
        cfg["filters"][0].update(value="project = CUD AND type = Story", last_run="t9")
        self.cfg.write_text(json.dumps(cfg), encoding="utf-8")
        backup.restore_pull_state()
        f = atl_client.load_config()["filters"][0]
        self.assertEqual(f["value"], "project = CUD AND type = Story")
        self.assertNotIn("last_run", f)

    def test_a_pull_still_holding_the_old_list_is_refused_its_save(self):
        backup.make("2026-12-24")
        self.step(1)
        stale = atl_updates.load_state()
        backup.restore_pull_state()
        stale["pending"]["jira"]["CUD-7"] = {"updated": "x"}
        with self.assertRaises(atl_updates.StateConflict):
            atl_updates.save_state(stale)

    def test_an_interrupted_pull_s_journal_is_set_aside(self):
        backup.make("2026-12-24")
        atl_store.write("journal/jira.json", json.dumps({"files": {}, "index": {"CUD-5": {"updated": "2026-12-24T11:00:00.000+0000"}}}))
        _, done = backup.restore_pull_state()
        self.assertFalse((self.mirror / "journal" / "jira.json").exists())
        self.assertTrue((self.mirror / "journal" / "jira.json.before-restore").exists())
        self.assertIn("mirror/journal/jira.json (set aside)", done)
        self.step(1)   # the next commit finds no journal to finish
        self.assertNotIn("CUD-5", atl_store.load_index("jira"))

    def test_the_command_restores_the_set_for_the_state_file(self):
        backup.make("2026-12-24")
        self.step(1)
        with mock.patch("builtins.print"):
            self.assertEqual(backup.main(["restore", "mantis/mirror/state.json"]), 0)
        self.assertEqual(set(atl_store.load_index("jira")), {"CUD-0"})


if __name__ == "__main__":
    unittest.main()
