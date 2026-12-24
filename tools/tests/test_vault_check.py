"""The source vault's weekly deep check (tools/vault.py deep_check, check_due, check_problem) and where it runs (the site server's watcher).
A temporary repository, vault and backups folder stand in for the real ones; nothing real is read or written."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, tempfile, threading, time, unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import backup
import vault

A = "mantis/01_sources/DOC-A/2026-12-01.md"
B = "mantis/03_archive/sources/DOC-B/2026-11-01.md"


def put(root, rel, text="x"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


class VaultCase(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root, self.vault, self.backups = Path(d.name) / "repo", Path(d.name) / "vault", Path(d.name) / "backups"
        for mod, target, value in ((vault, "ROOT", self.root), (vault, "VAULT", self.vault), (backup, "ROOT", self.root),
                                   (backup, "M", self.root / "mantis"), (backup, "DIR", self.backups)):
            p = mock.patch.object(mod, target, value)
            p.start()
            self.addCleanup(p.stop)
        self.a = put(self.root, A, "first source")
        self.b = put(self.root, B, "archived source")
        vault.add(self.root, self.vault)

    def record(self):
        return json.loads((self.vault / vault.LAST_CHECK).read_text(encoding="utf-8"))

    def obj(self, path):
        return vault.obj_path(vault.sha256(path), self.vault)


class DeepCheck(VaultCase):
    def test_a_whole_vault_passes_and_says_so(self):
        r = vault.deep_check(self.root, self.vault)
        self.assertEqual((r["status"], r["objects_checked"], r["sources_checked"], r["added"]), ("passed", 2, 2, []))
        self.assertEqual(self.record()["status"], "passed")
        self.assertEqual(vault.check_problem(self.vault), "")
        self.assertFalse(vault.check_due(self.vault))

    def test_an_edit_that_keeps_the_size_is_found_and_its_new_version_added(self):
        """The cheap check that Health runs on every build compares path and size, so it cannot see this edit."""
        old = self.obj(self.a)
        self.a.write_text("FIRST SOURCE", encoding="utf-8")   # the same number of bytes
        self.assertEqual(vault.problem(self.root, self.vault), "")
        r = vault.deep_check(self.root, self.vault)
        self.assertEqual((r["status"], r["changed"], r["added"]), ("passed", [A], [A]))
        history = vault.load_manifest(self.vault)["items"][A]
        self.assertEqual([v["sha256"] for v in history], [old.name, vault.sha256(self.a)])
        self.assertTrue(old.exists() and self.obj(self.a).exists(), "both versions are kept")
        self.assertEqual(vault.deep_check(self.root, self.vault)["changed"], [])

    def test_a_damaged_copy_fails_the_check_stays_as_it_is_and_shows_on_health(self):
        damaged = self.obj(self.a)
        damaged.write_bytes(b"x" * damaged.stat().st_size)   # the same size, other bytes
        r = vault.deep_check(self.root, self.vault)
        self.assertEqual((r["status"], r["damaged"]), ("failed", [damaged.name]))
        self.assertEqual(damaged.read_bytes(), b"x" * len("first source"), "never overwritten or removed")
        self.assertIn("1 vault copy no longer matches its hash", vault.check_problem(self.vault))
        with mock.patch.object(backup, "age_hours", lambda: 1.0):   # a fresh zip: only the vault speaks
            self.assertIn("deep check of the source vault failed", backup.problem())

    def test_a_missing_copy_whose_source_is_unchanged_is_copied_again(self):
        self.obj(self.b).unlink()
        r = vault.deep_check(self.root, self.vault)
        self.assertEqual((r["status"], r["missing"], len(r["recopied"])), ("passed", [], 1))
        self.assertTrue(self.obj(self.b).exists())

    def test_a_missing_older_version_fails_the_check(self):
        first = self.obj(self.a)
        self.a.write_text("a longer second version", encoding="utf-8")
        vault.add(self.root, self.vault)
        first.unlink()   # that version exists nowhere else now
        r = vault.deep_check(self.root, self.vault)
        self.assertEqual((r["status"], len(r["missing"])), ("failed", 1))
        self.assertIn("1 vault copy is missing", vault.check_problem(self.vault))

    def test_a_file_that_cannot_be_read_makes_the_check_incomplete_not_passed(self):
        real = vault.sha256

        def sha(p):
            if Path(p).name == "2026-11-01.md":
                raise PermissionError("open in another program")
            return real(p)
        with mock.patch.object(vault, "sha256", sha):
            r = vault.deep_check(self.root, self.vault)
        self.assertEqual((r["status"], r["unreadable"]), ("incomplete", [B]))
        self.assertIn("did not complete (1 file(s) could not be read", vault.check_problem(self.vault))
        self.assertFalse(vault.check_due(self.vault))
        self.assertTrue(vault.check_due(self.vault, datetime.now() + timedelta(hours=25)), "repeated the next day")

    def test_an_error_midway_is_recorded_as_incomplete(self):
        with mock.patch.object(vault, "status", mock.Mock(side_effect=OSError("disk gone"))):
            r = vault.deep_check(self.root, self.vault)
        self.assertEqual((r["status"], self.record()["status"]), ("incomplete", "incomplete"))
        self.assertIn("disk gone", r["error"])
        self.assertIn("disk gone", vault.check_problem(self.vault))

    def test_a_check_that_stops_without_finishing_never_counts_as_passed(self):
        with mock.patch.object(vault, "status", mock.Mock(side_effect=KeyboardInterrupt)), self.assertRaises(KeyboardInterrupt):
            vault.deep_check(self.root, self.vault)   # like the server closing in the middle of a check
        self.assertEqual(self.record()["status"], "running")
        self.assertEqual(vault.check_problem(self.vault), "", "it may still be running: not reported in its first hour")
        later = datetime.now() + timedelta(hours=2)
        self.assertIn("did not finish", vault.check_problem(self.vault, later))
        self.assertEqual((vault.check_due(self.vault), vault.check_due(self.vault, later)), (False, True))

    def test_one_check_or_copy_at_a_time(self):
        with vault._locked(self.vault, wait=0):
            self.assertEqual(vault.deep_check(self.root, self.vault), {"status": "busy"})
            put(self.root, "mantis/01_sources/DOC-C/2026-12-23.md", "new today")
            self.assertIn("skipped", backup.sync_vault())   # the daily copy leaves the vault to the check, which copies new sources itself
        self.assertFalse((self.vault / vault.LAST_CHECK).exists())
        r = vault.deep_check(self.root, self.vault)
        self.assertEqual((r["status"], r["new"], r["added"]), ("passed", ["mantis/01_sources/DOC-C/2026-12-23.md"], ["mantis/01_sources/DOC-C/2026-12-23.md"]))

    def test_existing_backups_are_left_as_they_are(self):
        self.backups.mkdir()
        z = self.backups / "mantis-2026-12-23.zip"
        z.write_bytes(b"zip")
        before = (z.stat().st_mtime_ns, z.read_bytes())
        self.a.write_text("FIRST SOURCE", encoding="utf-8")
        vault.deep_check(self.root, self.vault)
        self.assertEqual(((z.stat().st_mtime_ns, z.read_bytes())), before)
        self.assertEqual([p.name for p in self.backups.iterdir()], [z.name])


class WhenItRuns(VaultCase):
    def test_weekly_after_a_pass_and_the_next_day_after_a_failure(self):
        now = datetime(2026, 12, 23, 12, 0)
        never = self.vault / "never-checked"
        self.assertTrue(vault.check_due(never, now))
        self.assertIn("has not run yet", vault.check_problem(never, now))
        vault._save_check(self.vault, {"status": "passed", "started": "2026-12-20T12:00:00", "finished": "2026-12-20T12:00:20"})
        self.assertFalse(vault.check_due(self.vault, now))
        self.assertTrue(vault.check_due(self.vault, now + timedelta(days=5)))
        self.assertEqual(vault.check_problem(self.vault, now + timedelta(days=5)), "", "due, not yet overdue")
        self.assertIn("more than 9 days ago", vault.check_problem(self.vault, now + timedelta(days=7)))
        vault._save_check(self.vault, {"status": "failed", "started": "2026-12-23T08:00:00", "finished": "2026-12-23T08:00:20", "damaged": ["ab"]})
        self.assertEqual((vault.check_due(self.vault, now), vault.check_due(self.vault, now + timedelta(hours=21))), (False, True))
        (self.vault / vault.LAST_CHECK).write_text("{not json", encoding="utf-8")
        self.assertTrue(vault.check_due(self.vault, now))
        self.assertIn("cannot be read", vault.check_problem(self.vault, now))

    def test_the_site_server_starts_it_in_its_own_thread_and_rebuilds_when_health_changes(self):
        from webserver import watching
        ran, done = [], threading.Event()

        def check(*a, **k):
            ran.append(threading.current_thread() is not threading.main_thread())
            time.sleep(0.2)
            vault._save_check(self.vault, {"status": "passed", "started": vault._now(), "finished": vault._now()})
            done.set()
            return {"status": "passed"}
        with mock.patch.object(vault, "deep_check", check), mock.patch.object(watching, "rebuild") as rebuild, \
                mock.patch.object(watching, "_vault_next_try", 0.0):
            watching.vault_check_if_due()
            watching.vault_check_if_due()   # while the first runs: not a second one
            self.assertTrue(done.wait(10))
            for _ in range(100):
                if not watching._VAULT_CHECK.locked():
                    break
                time.sleep(0.05)
            self.assertEqual(ran, [True])
            rebuild.assert_called_once()   # "has not run yet" became nothing: Health is rebuilt
            watching.vault_check_if_due()   # passed just now: not due
            time.sleep(0.3)
        self.assertEqual(ran, [True])


if __name__ == "__main__":
    unittest.main()
