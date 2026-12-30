"""Daily backup (tools/backup.py): what goes in, what stays out, how long copies are kept, and restoring one file safely.
A temporary repository stands in for the real one; nothing real is read or written."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, os, tempfile, threading, time, unittest, zipfile
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

import backup
import vault


def put(root, rel, text="x"):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


class BackupCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.dir = Path(self.tmp.name) / "backups"
        self.vault = Path(self.tmp.name) / "vault"
        for mod, target, value in ((backup, "ROOT", self.root), (backup, "M", self.root / "mantis"), (backup, "DIR", self.dir),
                                   (vault, "ROOT", self.root), (vault, "VAULT", self.vault),   # never the owner's vault
                                   (backup, "vault_check", lambda: "")):   # the weekly deep check's sentence: tests/test_vault_check.py
            p = mock.patch.object(mod, target, value)
            p.start()
            self.addCleanup(p.stop)
        put(self.root, "mantis/tasks/tasks.json", '{"tasks": ["a"]}')
        put(self.root, "mantis/growth/growth.json", "{}")
        put(self.root, "mantis/config/settings.json", "{}")
        put(self.root, "mantis/config/.env", "SECRET=1")
        put(self.root, "mantis/knowledge/features/pricing.md", "# Pricing")
        put(self.root, "mantis/knowledge/map/entities.json", "{}")
        put(self.root, "mantis/tasks/tasks.json.bak", "old")
        put(self.root, "mantis/01_sources/big.pdf", "not copied")
        put(self.root, "mantis/eval/cases.json", "{}")
        put(self.root, "mantis/mirror/page.md", "not copied")
        put(self.root, "mantis/03_archive/sources/DOC-A/2026-07-02-text.md", "an older source, kept only here")
        put(self.root, "mantis/03_archive/DOC-A-v1.md", "an archived digest")

    def names(self, path):
        with zipfile.ZipFile(path) as z:
            return set(z.namelist())


class WhatIsCopied(BackupCase):
    def test_the_owners_data_and_knowledge_are_in_the_copy(self):
        path, n = backup.make("2026-11-12")
        got = self.names(path)
        for rel in ("mantis/tasks/tasks.json", "mantis/growth/growth.json", "mantis/config/settings.json", "mantis/knowledge/features/pricing.md"):
            self.assertIn(rel, got)
        self.assertEqual(n, len(got))

    def test_the_archive_is_in_the_copy(self):
        """Improvement plan IMP-120 step 5: the archive holds older sources and digests that exist nowhere else but the OneDrive folder."""
        got = self.names(backup.make("2026-11-12")[0])
        self.assertIn("mantis/03_archive/sources/DOC-A/2026-07-02-text.md", got)
        self.assertIn("mantis/03_archive/DOC-A-v1.md", got)

    def test_the_evaluation_cases_and_runs_are_in_the_copy(self):
        self.assertIn("mantis/eval/cases.json", self.names(backup.make("2026-11-12")[0]))

    def test_credentials_generated_files_backups_sources_and_the_mirror_are_not(self):
        got = self.names(backup.make("2026-11-12")[0])
        for rel in ("mantis/config/.env", "mantis/knowledge/map/entities.json", "mantis/tasks/tasks.json.bak", "mantis/01_sources/big.pdf", "mantis/mirror/page.md"):
            self.assertNotIn(rel, got)

    def test_a_copy_is_due_until_today_s_exists(self):
        self.assertTrue(backup.due())
        backup.make()
        self.assertFalse(backup.due())

    def test_the_inbox_pull_state_review_state_and_local_notes_are_copied(self):
        """The 2026-12-23 review: the waiting list (mirror/state.json), the inbox and the local project notes existed only in the OneDrive folder."""
        keep = ("mantis/00_inbox/meeting-notes.md", "mantis/mirror/state.json", "mantis/mirror/inventory.json", "mantis/mirror/jira/index.json",
                "mantis/mirror/confluence/index.json", "mantis/knowledge/map/freshness.json", "mantis/knowledge/map/health-state.json",
                "docs/project/IMPROVEMENT_BACKLOG.md", "docs/project/reviews/open/x/REVIEW.md", "docs/system/DECISION_LOG.md", "CLAUDE.local.md")
        for rel in keep:
            put(self.root, rel)
        got = self.names(backup.make("2026-11-12")[0])
        for rel in keep:
            self.assertIn(rel, got)

    def test_browser_profiles_big_files_and_the_rest_of_the_mirror_stay_out(self):
        put(self.root, "docs/project/reviews/open/x/browser-profile/Default/Cookies", "a browser's cookies")
        put(self.root, "docs/project/reviews/open/x/shot.png", "1234567890")
        put(self.root, "mantis/mirror/jira/issues/CUD-1.md", "fetched again on the next pull")
        with mock.patch.object(backup, "NOTES_MAX", 5):
            got = self.names(backup.make("2026-11-12")[0])
        for rel in ("docs/project/reviews/open/x/browser-profile/Default/Cookies", "docs/project/reviews/open/x/shot.png", "mantis/mirror/jira/issues/CUD-1.md",
                    "mantis/config/.env"):
            self.assertNotIn(rel, got)

    def test_a_copy_for_a_drill_goes_where_it_is_told_and_prunes_nothing(self):
        self.dir.mkdir(parents=True)
        old = self.dir / "mantis-2020-01-01.zip"
        old.write_bytes(b"")
        n = backup.write_zip(Path(self.tmp.name) / "drill" / "copy.zip")
        self.assertTrue(n > 0 and old.exists())
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), [old.name])


class Arguments(BackupCase):
    def test_help_and_unknown_arguments_copy_nothing(self):
        """`backup.py --help` used to make a backup: anything it did not know fell through to the daily run."""
        for argv, code in ((["--help"], 0), (["-h"], 0), (["bogus"], 2), (["now", "extra"], 2), (["daily", "x"], 2)):
            with mock.patch("builtins.print"):
                self.assertEqual(backup.main(argv), code, argv)
        self.assertFalse(self.dir.exists())
        self.assertFalse(self.vault.exists())


    def test_restore_with_a_date_flag_but_no_date_prints_usage(self):
        """L16: `restore x --date` with no value raised IndexError."""
        backup.make((date.today() - timedelta(days=1)).isoformat())
        with mock.patch("builtins.print"):
            for argv in (["restore", "tasks.json", "--date"], ["restore", "tasks.json", "--date", "2026-13-40"], ["restore", "--date", "2026-12-01"]):
                self.assertEqual(backup.main(argv), 2, argv)
            self.assertEqual(backup.main(["restore", "--date", (date.today() - timedelta(days=1)).isoformat(), "tasks.json"]), 0)


class Vault(BackupCase):
    def test_the_daily_run_adds_new_sources_to_the_vault_even_when_today_s_copy_exists(self):
        """86 sources from 30 Nov to 21 Dec had no vault copy: nothing ran vault.add after 20 Nov."""
        backup.make()
        put(self.root, "mantis/01_sources/DOC-B/2026-12-21.md", "a new source")
        with mock.patch("builtins.print"):
            self.assertEqual(backup.main([]), 0)
        self.assertIn("mantis/01_sources/DOC-B/2026-12-21.md", vault.load_manifest(self.vault)["items"])
        self.assertEqual(backup.problem(), "")

    def test_the_daily_run_hashes_nothing_when_every_source_has_its_copy(self):
        """The session start waits for this run, and vault.add hashes every source (6 to 10 s for 493 files on 2026-12-23)."""
        backup.make()
        backup.sync_vault()
        with mock.patch.object(vault, "add", lambda *a, **k: self.fail("vault.add ran with nothing new")), mock.patch("builtins.print"):
            self.assertEqual(backup.main([]), 0)
        put(self.root, "mantis/01_sources/DOC-B/2026-12-23.md", "new today")
        with mock.patch("builtins.print"):
            self.assertEqual(backup.main([]), 0)
        self.assertIn("mantis/01_sources/DOC-B/2026-12-23.md", vault.load_manifest(self.vault)["items"])

    def test_another_copy_of_the_code_never_writes_its_sources_into_the_vault(self):
        with mock.patch.object(vault, "ROOT", Path(self.tmp.name) / "elsewhere"):
            self.assertIn("skipped", backup.sync_vault())
        self.assertFalse(self.vault.exists())

    def test_health_names_sources_without_a_vault_copy(self):
        backup.make()
        self.assertIn("no second copy in the vault", backup.problem())
        backup.sync_vault()
        self.assertEqual(backup.problem(), "")
        put(self.root, "mantis/01_sources/DOC-A/2026-12-22.md", "added after the last vault run")
        self.assertIn("1 source file(s) have no second copy", backup.problem())


class HowLongCopiesAreKept(BackupCase):
    def fake(self, day):
        self.dir.mkdir(parents=True, exist_ok=True)
        (self.dir / f"mantis-{day}.zip").write_bytes(b"")

    def test_the_last_14_days_are_all_kept_then_one_per_week_for_8_weeks_then_nothing(self):
        today = date(2026, 11, 12)
        days = [today - timedelta(days=n) for n in range(0, 100)]
        for d in days:
            self.fake(d.isoformat())
        backup.prune(today)
        kept = [d for d, _ in backup.copies()]
        recent = [d for d in kept if date.fromisoformat(d) >= today - timedelta(days=14)]
        self.assertEqual(len(recent), 15)   # day 0 to day 14 inclusive
        older = [date.fromisoformat(d) for d in kept if date.fromisoformat(d) < today - timedelta(days=14)]
        self.assertEqual(len({d.isocalendar()[:2] for d in older}), len(older), "more than one copy kept in a week")
        self.assertTrue(older and max(today - d for d in older) <= timedelta(weeks=8))

    def test_a_copy_older_than_8_weeks_is_deleted(self):
        today = date(2026, 11, 12)
        self.fake((today - timedelta(weeks=9)).isoformat())
        backup.prune(today)
        self.assertEqual(backup.copies(), [])


class Restoring(BackupCase):
    def test_a_file_comes_back_and_the_one_it_replaces_is_kept(self):
        backup.make("2026-11-12")
        target = self.root / "mantis/tasks/tasks.json"
        target.write_text('{"tasks": []}', encoding="utf-8")   # the bad save
        hit, when = backup.restore("tasks.json")
        self.assertEqual((hit, when), ("mantis/tasks/tasks.json", "2026-11-12"))
        self.assertEqual(target.read_text(encoding="utf-8"), '{"tasks": ["a"]}')
        self.assertEqual((self.root / "mantis/tasks/tasks.json.before-restore").read_text(encoding="utf-8"), '{"tasks": []}')

    def test_a_name_that_matches_two_files_is_refused_until_it_is_specific(self):
        put(self.root, "mantis/growth/tasks.json", "{}")
        backup.make("2026-11-12")
        with self.assertRaises(ValueError) as e:
            backup.restore("tasks.json")
        self.assertIn("2 files", str(e.exception))
        self.assertEqual(backup.restore("mantis/growth/tasks.json")[0], "mantis/growth/tasks.json")

    def test_an_unknown_file_or_date_is_refused(self):
        backup.make("2026-11-12")
        with self.assertRaises(ValueError):
            backup.restore("nothing.json")
        with self.assertRaises(ValueError):
            backup.restore("tasks.json", "2020-01-01")

    def test_a_chosen_date_restores_that_copy_not_the_newest(self):
        older, newer = (date.today() - timedelta(days=d) for d in (10, 3))   # recent, so pruning (14 daily, 8 weekly) keeps both whatever the day
        backup.make(older.isoformat())
        (self.root / "mantis/tasks/tasks.json").write_text('{"tasks": ["b"]}', encoding="utf-8")
        backup.make(newer.isoformat())
        backup.restore("tasks.json", older.isoformat())
        self.assertEqual((self.root / "mantis/tasks/tasks.json").read_text(encoding="utf-8"), '{"tasks": ["a"]}')

    def zip_of(self, day, entries):
        """A synthetic copy for `day` holding {zip name: text}."""
        self.dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(backup.name_for(day), "w") as z:
            for n, t in entries.items():
                z.writestr(n, t)

    def test_a_file_from_an_old_layout_copy_goes_back_to_its_new_place(self):
        """M19: a copy made before the 2026-12-28 folder moves restored id_claims.json to mantis/knowledge/, which nothing reads."""
        day = (date.today() - timedelta(days=5)).isoformat()
        self.zip_of(day, {"mantis/knowledge/id_claims.json": '{"old": 1}', "mantis/03_archive/transcripts/t.md": "a transcript"})
        hit, when = backup.restore("id_claims.json", day)
        self.assertEqual(hit, "mantis/state/id_claims.json")
        self.assertEqual((self.root / "mantis/state/id_claims.json").read_text(encoding="utf-8"), '{"old": 1}')
        self.assertFalse((self.root / "mantis/knowledge/id_claims.json").exists())
        self.assertEqual(backup.restore("mantis/transcripts/t.md", day)[0], "mantis/transcripts/t.md")
        self.assertFalse((self.root / "mantis/03_archive/transcripts").exists())
        self.assertEqual(backup.restore("mantis/state/id_claims.json", day)[0], "mantis/state/id_claims.json")   # asked by its new name

    def test_a_file_missing_from_the_newest_copy_comes_from_the_one_before(self):
        """L30: the newest copy left tasks.json out (another program held it); the restore stopped there."""
        older, newer = (date.today() - timedelta(days=d) for d in (4, 2))
        backup.make(older.isoformat())
        target = self.root / "mantis/tasks/tasks.json"
        target.unlink()
        backup.make(newer.isoformat())
        hit, when = backup.restore("mantis/tasks/tasks.json")
        self.assertEqual((hit, when), ("mantis/tasks/tasks.json", older.isoformat()))
        self.assertEqual(target.read_text(encoding="utf-8"), '{"tasks": ["a"]}')
        with self.assertRaises(ValueError):   # a chosen date is that copy only
            backup.restore("mantis/tasks/tasks.json", newer.isoformat())

    def test_a_copy_with_the_same_damage_is_passed_over_for_an_older_good_one(self):
        """M17: the advised restore brought back the same damaged bytes and said 'Restored'."""
        older, newer = (date.today() - timedelta(days=d) for d in (4, 2))
        backup.make(older.isoformat())
        target = self.root / "mantis/tasks/tasks.json"
        target.write_text('{"tasks": [', encoding="utf-8")   # damaged before the newer copy
        backup.make(newer.isoformat())
        hit, when = backup.restore("mantis/tasks/tasks.json")
        self.assertEqual(when, older.isoformat())
        self.assertEqual(json.loads(target.read_text(encoding="utf-8")), {"tasks": ["a"]})

    def test_a_chosen_date_whose_copy_is_damaged_is_refused(self):
        day = (date.today() - timedelta(days=2)).isoformat()
        target = self.root / "mantis/tasks/tasks.json"
        target.write_text('{"tasks": [', encoding="utf-8")
        backup.make(day)
        target.write_text('{"tasks": ["now"]', encoding="utf-8")
        with self.assertRaises(ValueError) as e:
            backup.restore("mantis/tasks/tasks.json", day)
        self.assertIn("cannot be read", str(e.exception))
        self.assertEqual(target.read_text(encoding="utf-8"), '{"tasks": ["now"]')   # nothing changed

    def test_restoring_a_file_that_was_gone_does_not_claim_a_kept_copy(self):
        """L33: 'The file it replaced is kept as ...before-restore' was printed when there was no file to keep."""
        backup.make((date.today() - timedelta(days=1)).isoformat())
        (self.root / "mantis/growth/growth.json").unlink()
        out = []
        with mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a)))):
            self.assertEqual(backup.main(["restore", "mantis/growth/growth.json"]), 0)
        self.assertNotIn("before-restore", " ".join(out))
        self.assertIn("no file there before", " ".join(out))
        self.assertFalse((self.root / "mantis/growth/growth.json.before-restore").exists())


class AtTheSameTime(BackupCase):
    """The site server's daily copy, the session start's, an in-app apply's and a card review's can run at the same moment (final review, 2026-12-24)."""

    def slowly(self, extra):
        """files(), a little slower, so two copies overlap; the copy in the thread named "second" also finds `extra`, a file saved between the two starts."""
        original = backup.files

        def files():
            if threading.current_thread().name == "second":
                yield extra
            for p in original():
                time.sleep(0.01)
                yield p
        return mock.patch.object(backup, "files", files)

    def test_two_copies_of_one_day_at_once_both_finish_and_leave_one_whole_zip(self):
        """Both wrote one temporary file (mantis-<day>.zip.tmp), each at its own offsets: the zip held bytes of both, or one copy failed on the replace."""
        for i in range(40):
            put(self.root, f"mantis/knowledge/features/card-{i}.md", f"# Card {i}\n" + "text " * 200)
        extra = put(self.root, "mantis/mirror/saved-meanwhile.md", "# Saved between the two starts\n" + "more " * 300)
        final, errors = backup.name_for("2026-12-24"), []

        def run():
            try:
                backup.write_zip(final)
            except Exception as e:
                errors.append(repr(e))
        with self.slowly(extra):
            threads = [threading.Thread(target=run, name=n) for n in ("first", "second")]
            for t in threads:
                t.start()
                time.sleep(0.02)
            for t in threads:
                t.join(60)
        self.assertEqual(errors, [])
        with zipfile.ZipFile(final) as z:
            self.assertIsNone(z.testzip())
            self.assertIn("mantis/knowledge/features/card-39.md", z.namelist())
        self.assertEqual([p.name for p in self.dir.iterdir()], [final.name])   # no temporary file left behind

    def test_a_copy_that_fails_partway_leaves_no_temporary_file_and_keeps_the_last_good_zip(self):
        final = backup.name_for("2026-12-24")
        backup.write_zip(final)
        good = final.read_bytes()

        def broken():
            yield self.root / "mantis/tasks/tasks.json"
            raise OSError("the disk is full")
        with mock.patch.object(backup, "files", broken), self.assertRaises(OSError):
            backup.write_zip(final)
        self.assertEqual(final.read_bytes(), good)
        self.assertEqual([p.name for p in self.dir.iterdir()], [final.name])

    def test_a_stopped_copy_s_temporary_file_goes_after_a_day_and_a_running_one_s_stays(self):
        """Each copy now has a temporary file of its own name, so one the session start's time limit stopped is no longer overwritten next time."""
        self.dir.mkdir(parents=True)
        old, new = self.dir / "mantis-2026-12-20.zip.111-222.tmp", self.dir / "mantis-2026-12-24.zip.333-444.tmp"
        for p in (old, new):
            p.write_bytes(b"part of a zip")
        stale = time.time() - 25 * 3600
        os.utime(old, (stale, stale))
        backup.prune(date(2026, 12, 24))
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), [new.name])


class RestoringASource(BackupCase):
    def test_a_restore_from_a_damaged_vault_copy_leaves_the_file_it_was_to_replace(self):
        """vault.restore copied over the file, found the copy damaged and removed it: the file it was meant to repair was gone."""
        rel = "mantis/01_sources/DOC-A/2026-12-01.md"
        src = put(self.root, rel, "the source as it was vaulted")
        vault.add(self.root, self.vault)
        vault.obj_path(vault.sha256(src), self.vault).write_text("damaged", encoding="utf-8")
        src.write_text("edited by mistake", encoding="utf-8")
        with self.assertRaises(OSError):
            vault.restore(rel, self.root, self.vault)
        self.assertEqual(src.read_text(encoding="utf-8"), "edited by mistake")
        self.assertEqual(sorted(p.name for p in src.parent.iterdir()), [src.name])   # no partial copy beside it

    def test_a_restore_from_a_good_vault_copy_puts_the_source_back(self):
        rel = "mantis/01_sources/DOC-A/2026-12-01.md"
        src = put(self.root, rel, "the source as it was vaulted")
        vault.add(self.root, self.vault)
        src.write_text("edited by mistake", encoding="utf-8")
        self.assertEqual(vault.restore(rel, self.root, self.vault), src)
        self.assertEqual(src.read_text(encoding="utf-8"), "the source as it was vaulted")
        self.assertEqual(sorted(p.name for p in src.parent.iterdir()), [src.name])


class HollowTree(BackupCase):
    """H9: a session in a git worktree (mantis/ holds only README and TEMPLATES) wrote an 8-file zip as today's copy, so no real copy
    was made that day, and Health said nothing."""

    def test_a_tree_without_cards_makes_no_copy_and_today_stays_due(self):
        (self.root / "mantis/knowledge/features/pricing.md").unlink()
        put(self.root, "mantis/knowledge/README.md", "# Knowledge")   # a worktree has the README only
        with self.assertRaises(backup.BackupRefused):
            backup.make()
        self.assertFalse(backup.name_for(date.today().isoformat()).exists())
        self.assertIn("refused", backup.problem())
        self.assertEqual(list(self.dir.glob("*.tmp")), [])

    def test_a_copy_far_smaller_than_the_last_is_refused_unless_allowed(self):
        earlier = backup.name_for((date.today() - timedelta(days=1)).isoformat())
        self.dir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(earlier, "w") as z:
            for i in range(100):
                z.writestr(f"mantis/knowledge/features/c{i}.md", "x")
        with self.assertRaises(backup.BackupRefused) as e:
            backup.make()
        self.assertIn("--allow-smaller", str(e.exception))
        self.assertFalse(backup.name_for(date.today().isoformat()).exists())
        self.assertEqual(len(zipfile.ZipFile(earlier).namelist()), 100)   # the earlier copy is untouched
        with mock.patch("builtins.print"):
            self.assertEqual(backup.main(["now"]), 1)
            self.assertEqual(backup.main(["now", "--allow-smaller"]), 0)
        self.assertTrue(backup.name_for(date.today().isoformat()).exists())

    def test_a_refusal_waits_an_hour_before_the_next_try_from_the_same_folder(self):
        (self.root / "mantis/knowledge/features/pricing.md").unlink()
        with self.assertRaises(backup.BackupRefused):
            backup.make()
        self.assertFalse(backup.due())   # the server's watcher asks every 5 s
        rec = self.dir / "last-refused.json"
        data = json.loads(rec.read_text(encoding="utf-8"))
        data["at"] -= 2 * 3600
        rec.write_text(json.dumps(data), encoding="utf-8")
        self.assertTrue(backup.due())
        data["at"] += 2 * 3600
        data["root"] = "C:/elsewhere"   # another folder's refusal never holds back this one's copy
        rec.write_text(json.dumps(data), encoding="utf-8")
        self.assertTrue(backup.due())


class LeftOut(BackupCase):
    def test_a_copy_that_left_a_file_out_exits_1_and_is_due_again_after_an_hour(self):
        """M18: with tasks.json held, `backup.py now` printed success and exited 0, and due() stayed False all day, so Health's
        'the next copy tries again' never happened."""
        real = backup._read

        def held(p):
            if p.name == "tasks.json":
                raise PermissionError(32, "held by another program")
            return real(p)
        out = []
        with mock.patch.object(backup, "_read", held), mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a)))):
            self.assertEqual(backup.main(["now"]), 1)
        self.assertIn("mantis/tasks/tasks.json", " ".join(out))
        today = backup.name_for(date.today().isoformat())
        self.assertEqual(backup.skipped_in(today), ["mantis/tasks/tasks.json"])
        self.assertFalse(backup.due())   # not every 5 s
        old = time.time() - 2 * 3600
        os.utime(today, (old, old))
        self.assertTrue(backup.due())
        backup.make()   # the retry, with the file free again
        os.utime(today, (old, old))
        self.assertFalse(backup.due())


class Health(BackupCase):
    def test_no_copy_at_all_is_a_problem(self):
        self.assertIn("no backup", backup.problem())

    def test_a_fresh_copy_is_fine_and_one_older_than_36_hours_is_not(self):
        path, _ = backup.make()
        backup.sync_vault()   # every source has its vault copy, so only the zip's age counts here
        self.assertEqual(backup.problem(), "")
        old = time.time() - 40 * 3600
        os.utime(path, (old, old))
        self.assertIn("days old", backup.problem())


if __name__ == "__main__":
    unittest.main()
