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


if __name__ == "__main__":
    unittest.main()
