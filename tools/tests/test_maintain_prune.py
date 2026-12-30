"""Housekeeping does not remove source snapshots unless the owner turns it on (improvement plan M7, paused 2026-11-20).
The prune and settings modules are replaced by stand-ins; nothing real is read or removed."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import os, tempfile, time, unittest
from pathlib import Path
from unittest import mock

import maintain


def run_step(setting, dupes, superseded):
    fake_prune = mock.Mock()
    fake_prune.plan.return_value = (dupes, superseded)
    fake_config = mock.Mock()
    fake_config.load.return_value = setting
    with mock.patch.dict(sys.modules, {"prune_sources": fake_prune, "local_config": fake_config}):
        with mock.patch("builtins.print"):
            removed = maintain.prune_source_snapshots()
    return fake_prune, removed


class SourcePruningPause(unittest.TestCase):
    def setUp(self):
        self.dupe = (maintain.M / "01_sources" / "DOC-1" / "copy.pdf", None)
        self.old = maintain.M / "01_sources" / "DOC-2" / "old.pdf"

    def test_default_removes_nothing(self):
        prune, removed = run_step({}, [self.dupe], [self.old])
        prune.apply.assert_not_called()
        self.assertEqual(removed, [])

    def test_explicit_false_removes_nothing(self):
        prune, removed = run_step({"auto_prune_sources": False}, [self.dupe], [self.old])
        prune.apply.assert_not_called()
        self.assertEqual(removed, [])

    def test_owner_can_turn_it_back_on(self):
        prune, removed = run_step({"auto_prune_sources": True}, [self.dupe], [self.old])
        prune.apply.assert_called_once()
        self.assertEqual(len(removed), 2)

    def test_paused_pruning_does_not_plan(self):
        # H11 (2026-12-29): planning hashed every source (about 47 s) only to print a count, and pushed the session-start hook past 30 s
        prune, removed = run_step({}, [self.dupe], [self.old])
        prune.plan.assert_not_called()
        self.assertEqual(removed, [])

    def test_nothing_planned_does_nothing(self):
        prune, removed = run_step({"auto_prune_sources": True}, [], [])
        prune.apply.assert_not_called()
        self.assertEqual(removed, [])


class WritesInProgressAreLeftAlone(unittest.TestCase):
    """The 2026-12-23 review: cleanup deleted every *.tmp, including one an atomic write (atlassian/atl_store.py and others) was about to
    rename into place, so a pull or a save running at that moment failed."""

    def test_a_fresh_tmp_file_stays_and_an_old_one_goes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            files = {}
            for rel in ("mantis/mirror/state.json.123-456.tmp", "mantis/mirror/old.json.9-9.tmp", "mantis/tasks/tasks.json.bak",
                        "mantis/01_sources/DOC-1/x.tmp", "mantis/knowledge/card.md"):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("x", encoding="utf-8")
                files[rel] = p
            two_hours_ago = time.time() - 7200
            for rel in ("mantis/mirror/old.json.9-9.tmp", "mantis/01_sources/DOC-1/x.tmp"):
                os.utime(files[rel], (two_hours_ago, two_hours_ago))
            got = sorted(p.relative_to(root).as_posix() for p in maintain.junk_files(root))
            self.assertEqual(got, ["mantis/mirror/old.json.9-9.tmp", "mantis/tasks/tasks.json.bak"])


class BackupsAreNotTrimmedHere(unittest.TestCase):
    """Improvement plan IMP-120 step 5: housekeeping once kept only the newest five zips, which cut the daily backup's 14 days and
    8 weeks to five days and would have removed the zip made before a prune. tools/backup.py owns retention now."""

    def test_housekeeping_does_not_delete_backup_zips(self):
        src = (maintain.ROOT / "tools" / "maintain.py").read_text(encoding="utf-8")
        code = "\n".join(l for l in src.splitlines() if not l.strip().startswith("#"))
        self.assertNotIn('"backups"', code)
        self.assertNotIn("glob(\"*.zip\")", code)
        self.assertNotIn("newest five", code.split('"""', 2)[-1])



class HeldJunkFiles(unittest.TestCase):
    """L15: cleanup deleted junk with a bare unlink, so one held file (an open Office document's ~$ owner file, a held .bak) raised out of the
    weekly run: no stamp, no health report, and nothing said."""

    def run_cleanup(self, root, held_name):
        real_unlink = Path.unlink

        def unlink(p, *a, **k):
            if p.name == held_name:
                raise PermissionError(32, "The process cannot access the file because it is being used by another process", str(p))
            return real_unlink(p, *a, **k)
        fake_tasks = mock.Mock()
        with mock.patch.object(maintain, "ROOT", root), mock.patch.object(maintain, "M", root / "mantis"), \
                mock.patch.object(maintain, "prune_asset_files", return_value=0), mock.patch.object(maintain, "prune_source_snapshots", return_value=[]), \
                mock.patch.object(maintain.tempfile, "gettempdir", return_value=str(root / "tmp")), \
                mock.patch.dict(sys.modules, {"daily.tasks_store": fake_tasks}), mock.patch("daily.tasks_store", fake_tasks, create=True), \
                mock.patch.object(Path, "unlink", unlink):
            return maintain.cleanup()

    def test_a_held_junk_file_is_left_and_cleanup_finishes(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "tmp").mkdir()
            day_ago = time.time() - 2 * 86400
            for rel in ("mantis/outputs/~$report.xlsx", "mantis/tasks/old.bak"):
                p = root / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_text("x", encoding="utf-8")
                os.utime(p, (day_ago, day_ago))
            removed = self.run_cleanup(root, "~$report.xlsx")
            self.assertTrue((root / "mantis/outputs/~$report.xlsx").exists())
            self.assertFalse((root / "mantis/tasks/old.bak").exists())
            self.assertIn("mantis/tasks/old.bak", removed)
            self.assertTrue(any("held" in r and "~$report.xlsx" in r for r in removed), removed)

    def test_an_office_owner_file_under_a_day_old_is_not_junk(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            fresh, old = root / "mantis/outputs/~$open.docx", root / "mantis/outputs/~$closed.docx"
            fresh.parent.mkdir(parents=True)
            for p in (fresh, old):
                p.write_text("x", encoding="utf-8")
            two_days = time.time() - 2 * 86400
            os.utime(old, (two_days, two_days))
            self.assertEqual(maintain.junk_files(root), [old])

    def test_a_cleanup_that_fails_is_said_and_the_week_is_tried_again(self):
        """L15: an error out of cleanup ended the run with a traceback: no health report, no stamp, and since the hook kept only stdout,
        nothing said. Now the run says it in the line the next session start shows, still reports, and leaves the stamp for a retry."""
        out = []
        with tempfile.TemporaryDirectory() as d:
            stamp = Path(d) / "maintain-stamp"
            with mock.patch.object(maintain, "cleanup", side_effect=OSError("held")), mock.patch.object(maintain, "report", return_value=[]), \
                    mock.patch.object(maintain, "STAMP", stamp), mock.patch("builtins.print", side_effect=lambda *a, **k: out.append(" ".join(map(str, a)))):
                self.assertEqual(maintain.main([]), 1)
            self.assertFalse(stamp.exists())
        self.assertIn("to fix", " ".join(out))
        self.assertIn("held", " ".join(out))


class UncitedCardAdvice(unittest.TestCase):
    def test_the_uncited_card_advice_names_the_full_path(self):
        """L17: "restore <card>.md" matched the card and its 03_archive snapshots of the same name, so the restore refused."""
        rows = []
        card = {"slug": "pricing", "path": maintain.ROOT / "mantis/knowledge/features/pricing.md"}
        fake_cards = mock.Mock()
        fake_cards.load.return_value = [card]
        fake_hs = mock.Mock()
        fake_hs.alert_still_holds.return_value = True
        fake_hs.alert_key.return_value = "k"
        alert = {"alerts": [{"slug": "pricing", "what": "lost a citation", "on": "2026-12-28"}]}
        with mock.patch.object(maintain.textcache, "read", return_value=__import__("json").dumps(alert)), \
                mock.patch("knowledge.cards", fake_cards, create=True), mock.patch.dict(sys.modules, {"knowledge.cards": fake_cards}), \
                mock.patch("checks.healthstate", fake_hs, create=True), mock.patch.dict(sys.modules, {"checks.healthstate": fake_hs}):
            maintain.uncited_card_alerts(lambda *a, **k: rows.append(a), lambda *a: rows.append(("skipped",) + a))
        self.assertEqual(len(rows), 1, rows)
        self.assertIn("backup.py restore mantis/knowledge/features/pricing.md", rows[0][2])

class LintSummary(unittest.TestCase):
    """L12 (2026-12-29): the Health line listed every GAP/ASM/CFL id found in any lint line as "cited but does not exist"."""

    def test_lint_summary_names_only_missing_entries(self):
        gap, cfl = "MANTIS" + "-GAP-011", "MANTIS" + "-CFL-090"
        lint = [f"registers/gaps/{gap}.md: one entry holds 2 Topic and 2 Status lines; another entry's history may be inside it",
                f"{'MANTIS' + '-DOC-0001'}: front matter cites {cfl}, which is not in any register"]
        msg = maintain.lint_message(lint)
        self.assertIn(f"do not exist: {cfl}.", msg)
        self.assertNotIn(gap, msg)
        self.assertTrue(msg.startswith("2 register problem(s)"))


if __name__ == "__main__":
    unittest.main()
