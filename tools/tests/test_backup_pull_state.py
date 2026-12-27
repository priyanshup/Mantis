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


class SkipRecord(PullStateCase):
    """mirror/skip-undo.json (pullkit/skipundo.py) is copied with the waiting list it belongs to and comes back with it."""
    def write_record(self, rows):
        from pullkit import skipundo
        skipundo._update(lambda d: d.update({"CUD-0": {"complete": True, "rows": rows, "added_to_run": [], "at": "2026-12-24T10:00:00+05:30"}}))
        return self.mirror / "skip-undo.json"

    def test_the_copy_holds_the_record_and_a_restore_brings_it_back_with_the_list(self):
        cfg = json.loads(self.cfg.read_text(encoding="utf-8")); cfg["jira_skip"] = ["CUD-0"]; self.cfg.write_text(json.dumps(cfg), encoding="utf-8")   # still skipped
        rec = self.write_record({"CUD-0": {"updated": "2026-12-24T10:00"}})
        saved = rec.read_bytes()
        backup.make("2026-12-24")
        with zipfile.ZipFile(next(self.dir.glob("*.zip"))) as z:
            self.assertEqual(z.read("mantis/mirror/skip-undo.json"), saved)
        self.write_record({"CUD-9": {"updated": "later"}})
        _, done = backup.restore_pull_state()
        self.assertIn("mirror/skip-undo.json", done)
        self.assertEqual(rec.read_bytes(), saved)
        self.assertTrue(rec.with_name("skip-undo.json.before-restore").exists(), "the record it replaced is kept beside it")

    def test_a_copy_made_without_a_record_sets_the_live_one_aside(self):
        backup.make("2026-12-24")
        rec = self.write_record({"CUD-9": {"updated": "later"}})
        _, done = backup.restore_pull_state()
        self.assertIn("mirror/skip-undo.json (set aside)", done)
        self.assertFalse(rec.exists())
        self.assertTrue(rec.with_name("skip-undo.json.before-restore").exists())

    def test_a_skip_record_write_waits_while_the_copy_reads(self):
        import buildlock
        from pullkit import skipundo
        self.write_record({})
        with backup._PullLocks():
            t = threading.Thread(target=self.write_record, args=({"CUD-1": {}},)); t.start(); t.join(0.5)
            self.assertTrue(t.is_alive(), "the record is not written while the copy holds the locks")
        t.join(10)
        self.assertIn("CUD-1", json.loads((self.mirror / "skip-undo.json").read_text(encoding="utf-8"))["CUD-0"]["rows"])


class SkipHelpers(PullStateCase):
    """A skip on Sources and its Undo, as their files show them (helpers only, no tests)."""
    def skip_now(self, key="CUD-0"):
        """What a skip on Sources leaves: the item on the skip list, its row cleared, the row kept in the record."""
        from pullkit import skipundo
        s = atl_updates.load_state(); row = s["pending"]["jira"].pop(key); atl_updates.save_state(s)
        cfg = json.loads(self.cfg.read_text(encoding="utf-8")); cfg.setdefault("jira_skip", []).append(key); self.cfg.write_text(json.dumps(cfg), encoding="utf-8")
        skipundo._update(lambda d: d.update({key: {"complete": True, "rows": {key: row}, "added_to_run": [], "at": "t"}}))
        return row

    def take_back(self, key="CUD-0"):
        from pullkit import skipundo
        out = skipundo.restore(key, atl_updates.load_state)
        cfg = json.loads(self.cfg.read_text(encoding="utf-8")); cfg["jira_skip"].remove(key); self.cfg.write_text(json.dumps(cfg), encoding="utf-8")
        skipundo.forget(key)
        return out

    def skip_list(self):
        return json.loads(self.cfg.read_text(encoding="utf-8")).get("jira_skip", [])

    def record(self):
        p = self.mirror / "skip-undo.json"
        return json.loads(p.read_text(encoding="utf-8")) if p.exists() else None


class SkipListKept(SkipHelpers):
    """A restore keeps the live skip list (config/atlassian.json beyond the checkpoints). The restored waiting list and skip record must agree
    with it (backup._match_skip_list)."""
    def test_a_skip_taken_back_after_the_copy_gets_its_rows_back_on_the_restored_list(self):
        row = self.skip_now()
        backup.make("2026-12-24")            # the copy: CUD-0 skipped, its row cleared, the record holds it
        self.take_back()                     # later, the owner undoes the skip: the row waits again, the skip list is empty
        _, done = backup.restore_pull_state()
        self.assertEqual(self.skip_list(), [], "the live skip list is kept")
        self.assertEqual(atl_updates.load_state()["pending"]["jira"].get("CUD-0"), row, "the row waits, as the kept skip list says it should")
        self.assertEqual(self.record(), {}, "no record is left for an item that is not skipped")
        self.assertTrue(any("skips taken back since the copy (CUD-0)" in x for x in done), done)

    def test_a_skip_still_in_force_keeps_its_row_cleared_and_its_record(self):
        row = self.skip_now()
        backup.make("2026-12-24")
        backup.restore_pull_state()
        self.assertEqual(self.skip_list(), ["CUD-0"])
        self.assertNotIn("CUD-0", atl_updates.load_state()["pending"]["jira"])
        self.assertEqual(self.record()["CUD-0"]["rows"], {"CUD-0": row}, "its Undo can still put the row back")

    def test_a_skip_made_after_the_copy_leaves_its_rows_waiting_and_its_undo_says_there_is_no_record(self):
        from pullkit import skipundo
        backup.make("2026-12-24")            # the copy: CUD-0 waiting, no skip
        row = self.skip_now()                # skipped after the copy
        backup.restore_pull_state()
        self.assertEqual(self.skip_list(), ["CUD-0"], "the live skip list is kept")
        self.assertEqual(atl_updates.load_state()["pending"]["jira"].get("CUD-0"), row, "the row is back as it waited in the copy")
        self.assertIsNone(self.record(), "the live record does not match the restored list, so it is set aside")
        self.assertFalse(skipundo.restore("CUD-0", atl_updates.load_state)["had_record"])


class RestoredRowsStayReviewable(SkipHelpers):
    """Regression (2026-12-24): a row the copy held waiting, under an item skipped after the copy, came back still marked as shown by a packet
    from before the copy, so `pull.py skip` cleared it at once without the owner seeing it again. Now it must be shown again first."""
    def mark_shown(self, key="CUD-0"):
        s = atl_updates.load_state(); s.setdefault("run", {}).setdefault("shown", {})[key] = atl_updates.row_sig(s["pending"]["jira"][key]); atl_updates.save_state(s)

    def clear_as_pull_skip(self, key="CUD-0"):
        from pullkit import state as pstate
        with mock.patch("builtins.print"):
            pstate.cmd_skip([key])
        return key in atl_updates.load_state()["pending"]["jira"]

    def test_a_row_skipped_after_the_copy_must_be_shown_again_before_it_is_cleared(self):
        self.mark_shown()                    # a packet showed CUD-0 before the copy
        backup.make("2026-12-24")
        self.skip_now()                      # skipped after the copy
        backup.restore_pull_state()
        s = atl_updates.load_state()
        self.assertIn("CUD-0", s["pending"]["jira"], "the row is back, not suppressed")
        self.assertNotIn("CUD-0", s["run"].get("shown", {}), "its mark from before the copy is dropped")
        self.assertTrue(self.clear_as_pull_skip(), "pull.py skip keeps it waiting until a packet shows it again")
        self.mark_shown()                    # the next pull's packet shows it
        self.assertFalse(self.clear_as_pull_skip(), "once shown again, the owner's skip clears it")

    def test_rows_put_back_for_a_skip_taken_back_since_the_copy_must_be_shown_again(self):
        self.mark_shown()
        self.skip_now()
        backup.make("2026-12-24")            # the copy: skipped and cleared, its shown mark still in the run
        self.take_back()
        backup.restore_pull_state()
        s = atl_updates.load_state()
        self.assertIn("CUD-0", s["pending"]["jira"])
        self.assertNotIn("CUD-0", s["run"].get("shown", {}))
        self.assertTrue(self.clear_as_pull_skip())

    def test_a_row_under_no_skip_keeps_its_shown_mark(self):
        self.step(1); self.mark_shown("CUD-1")
        backup.make("2026-12-24")
        backup.restore_pull_state()
        self.assertIn("CUD-1", atl_updates.load_state()["run"]["shown"], "a restore mid-pull does not make unrelated rows be shown again")


if __name__ == "__main__":
    unittest.main()
