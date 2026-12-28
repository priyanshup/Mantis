"""The data-folder layout of 2026-12: tools/folder_moves.py (dry run, apply, conflicts, idempotence, references), the .bak copies going to
mantis/state/bak, housekeeping keeping them, and the export default folder. Temp folders only; nothing under the real mantis/ is touched."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, os, tempfile, time, unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

from daily import datafile
from knowledge import knowledge_log
import folder_moves, maintain
import export as ex


def put(root, rel, text="x"):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


class Moves(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.m = self.root / "mantis"
        self.log = self.root / "hist" / "knowledge-history.jsonl"
        p = mock.patch.object(knowledge_log, "LOG", self.log)
        p.start()
        self.addCleanup(p.stop)
        self.out = []
        for rel in ("tasks/pull-approval.json", "tasks/pull-brief.json", "tasks/pull-undo/p1/a.before", "tasks/knowledge-history.jsonl",
                    "knowledge/support.json", "knowledge/id_claims.json", "knowledge/changelog.json",
                    "tasks/tasks.json.bak", "tasks/followups.json.bak", "tasks/archive.json.bak",
                    "03_archive/transcripts/2026-12-01-sync.txt", "03_archive/transcripts/2026-12-02-sync.txt",
                    "outputs/deck.pptx", "outputs/README.md", "outputs/page.md", "outputs/epics/e1.md",
                    "tasks/tasks.json", "knowledge/focus.json"):
            put(self.m, rel, rel)
        os.utime(self.m / "outputs" / "deck.pptx", (datetime(2026, 3, 9).timestamp(),) * 2)
        (self.m / ".scratch").mkdir()

    def run_it(self, **kw):
        self.out = []
        return folder_moves.run(root=self.root, out=self.out.append, **kw)

    def text(self):
        return "\n".join(self.out)

    def test_a_dry_run_prints_every_move_and_changes_nothing(self):
        before = sorted(p.relative_to(self.m).as_posix() for p in self.m.rglob("*"))
        r = self.run_it()
        self.assertEqual(sorted(p.relative_to(self.m).as_posix() for p in self.m.rglob("*")), before)
        for needle in ("tasks/pull-approval.json -> state/pull-approval.json", "knowledge/support.json -> state/support.json",
                       "tasks/tasks.json.bak -> state/bak/tasks/tasks.json.bak",
                       "03_archive/transcripts/2026-12-01-sync.txt -> transcripts/2026-12-01-sync.txt",
                       "outputs/deck.pptx -> outputs/files/2026-03/deck.pptx", "tasks/pull-undo -> state/pull-undo",
                       "would remove .scratch", "would remove 03_archive/transcripts"):
            self.assertIn(needle, self.text())
        self.assertEqual(r["moved"], 0)
        self.assertFalse((self.m / "state" / "folder-moves.log").exists())

    def test_apply_moves_each_file_and_keeps_the_owners_files(self):
        r = self.run_it(apply=True)
        self.assertEqual(r["outcome"], "ok")
        m = self.m
        for rel in ("state/pull-approval.json", "state/pull-brief.json", "state/pull-undo/p1/a.before", "state/knowledge-history.jsonl", "state/support.json",
                    "state/id_claims.json", "state/changelog.json", "state/bak/tasks/tasks.json.bak", "state/bak/tasks/followups.json.bak",
                    "state/bak/tasks/archive.json.bak", "transcripts/2026-12-01-sync.txt", "transcripts/2026-12-02-sync.txt", "outputs/files/2026-03/deck.pptx"):
            self.assertTrue((m / rel).is_file(), rel)
        for rel in ("tasks/pull-approval.json", "knowledge/support.json", "tasks/tasks.json.bak", "outputs/deck.pptx", "03_archive/transcripts", ".scratch"):
            self.assertFalse((m / rel).exists(), rel)
        for rel in ("tasks/tasks.json", "knowledge/focus.json", "outputs/README.md", "outputs/page.md", "outputs/epics/e1.md"):
            self.assertTrue((m / rel).is_file(), rel)   # live owner files, the README and Markdown pages stay
        self.assertIn("page.md", self.text())
        log = (m / "state" / "folder-moves.log").read_text(encoding="utf-8")
        self.assertIn("moved tasks/pull-approval.json -> state/pull-approval.json", log)
        entry = json.loads(self.log.read_text(encoding="utf-8").splitlines()[-1])
        self.assertEqual((entry["route"], entry["outcome"]), ("folder_moves.apply", "ok"))

    def test_a_second_run_moves_nothing(self):
        self.run_it(apply=True)
        lines = len((self.m / "state" / "folder-moves.log").read_text(encoding="utf-8").splitlines())
        r = self.run_it(apply=True)
        self.assertEqual((r["moved"], r["conflicts"], r["outcome"]), (0, 0, "ok"))
        self.assertEqual(len((self.m / "state" / "folder-moves.log").read_text(encoding="utf-8").splitlines()), lines)

    def test_when_both_exist_it_reports_a_conflict_and_leaves_both(self):
        put(self.m, "state/support.json", "new one")
        r = self.run_it(apply=True)
        self.assertEqual((r["conflicts"], r["outcome"]), (1, "partial"))
        self.assertEqual((self.m / "state" / "support.json").read_text(encoding="utf-8"), "new one")
        self.assertEqual((self.m / "knowledge" / "support.json").read_text(encoding="utf-8"), "knowledge/support.json")
        self.assertIn("CONFLICT", self.text())
        self.assertEqual(json.loads(self.log.read_text(encoding="utf-8").splitlines()[-1])["outcome"], "partial")
        self.assertTrue((self.m / "state" / "pull-brief.json").is_file())   # the rest still moved

    def test_a_locked_empty_folder_is_reported_not_a_crash(self):
        real = Path.rmdir
        def locked(p, *a):
            if p.name == "transcripts":
                raise PermissionError(5, "Access is denied")
            return real(p, *a)
        with mock.patch.object(Path, "rmdir", locked):
            r = self.run_it(apply=True)
        self.assertEqual((r["errors"], r["outcome"]), (1, "partial"))
        self.assertIn("could not remove the empty folder 03_archive/transcripts", self.text())
        self.assertTrue((self.m / "transcripts" / "2026-12-01-sync.txt").is_file())
        self.assertEqual(json.loads(self.log.read_text(encoding="utf-8").splitlines()[-1])["outcome"], "partial")

    def test_a_scratch_folder_with_content_stays(self):
        put(self.m, ".scratch/keep.txt")
        self.run_it(apply=True)
        self.assertTrue((self.m / ".scratch" / "keep.txt").is_file())

    def test_references_are_reported_and_only_json_under_tasks_and_state_are_rewritten(self):
        put(self.m, "tasks/suggestions.json", json.dumps({"from": "mantis/tasks/pull-brief.json", "other": "tasks/pull-brief.json.keep"}))
        put(self.m, "knowledge/features/f1.md", "see mantis/knowledge/support.json and 03_archive/transcripts/2026-12-01-sync.txt")
        put(self.m, "02_digests/MANTIS-DOC-0001.md", "the file outputs/deck.pptx")
        self.run_it()
        for needle in ("tasks/suggestions.json:1", "knowledge/features/f1.md:1", "02_digests/MANTIS-DOC-0001.md:1"):
            self.assertIn(needle, self.text())
        self.assertIn("Nothing rewritten", self.text())
        self.run_it(apply=True, rewrite=True)
        self.assertIn("rewrote   tasks/suggestions.json: 1 reference", self.text())
        d = json.loads((self.m / "tasks" / "suggestions.json").read_text(encoding="utf-8"))
        self.assertEqual(d["from"], "mantis/state/pull-brief.json")
        self.assertEqual(d["other"], "tasks/pull-brief.json.keep")   # only the exact path string
        self.assertIn("mantis/knowledge/support.json", (self.m / "knowledge" / "features" / "f1.md").read_text(encoding="utf-8"))   # cards never rewritten
        self.assertEqual((self.m / "02_digests" / "MANTIS-DOC-0001.md").read_text(encoding="utf-8"), "the file outputs/deck.pptx")

    def test_unknown_options_do_nothing(self):
        with mock.patch("builtins.print"):
            self.assertEqual(folder_moves.main(["--wat"]), 2)


class BakCopies(unittest.TestCase):
    def test_a_save_under_mantis_keeps_its_copy_in_state_bak(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "mantis" / "tasks" / "tasks.json"
            datafile.write(p, {"rev": 1})
            datafile.write(p, {"rev": 2})
            bak = Path(d) / "mantis" / "state" / "bak" / "tasks" / "tasks.json.bak"
            self.assertEqual(json.loads(bak.read_text(encoding="utf-8"))["rev"], 1)
            self.assertEqual(list(p.parent.glob("*.bak")), [])
            self.assertEqual(datafile.bak_path(p), bak)

    def test_a_file_outside_mantis_keeps_its_copy_beside_it(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.json"
            self.assertEqual(datafile.bak_path(p), Path(d) / "x.json.bak")

    def test_housekeeping_deletes_loose_bak_files_but_keeps_state_bak(self):
        with tempfile.TemporaryDirectory() as d:
            put(d, "mantis/state/bak/tasks/tasks.json.bak")
            put(d, "mantis/tasks/old.json.bak")
            got = [p.relative_to(d).as_posix() for p in maintain.junk_files(Path(d))]
            self.assertEqual(got, ["mantis/tasks/old.json.bak"])


    def test_cleanup_keeps_state_bak_and_still_removes_a_stray_bak(self):
        with tempfile.TemporaryDirectory() as d:
            keep = put(d, "mantis/state/bak/tasks/tasks.json.bak")
            stray = put(d, "mantis/tasks/old.json.bak")
            with mock.patch.object(maintain, "ROOT", Path(d)), mock.patch.object(maintain, "M", Path(d) / "mantis"), \
                    mock.patch.object(maintain, "prune_asset_files", lambda: 0), mock.patch.object(maintain, "prune_source_snapshots", lambda: []), \
                    mock.patch("daily.tasks_store.load", lambda: None):
                removed = maintain.cleanup()
            self.assertTrue(keep.exists())
            self.assertFalse(stray.exists())
            self.assertIn("mantis/tasks/old.json.bak", removed)


class ExportFolder(unittest.TestCase):
    def test_the_default_output_is_a_month_folder_under_outputs_files(self):
        with tempfile.TemporaryDirectory() as d:
            page = put(d, "demo.md", "# T\n\n## S\nOne line.\n")
            with mock.patch.object(ex, "OUTDIR", Path(d) / "mantis" / "outputs" / "files"), mock.patch("builtins.print"):
                self.assertEqual(ex.main(["docx", str(page)]), 0)
            month = datetime.now().strftime("%Y-%m")
            self.assertTrue((Path(d) / "mantis" / "outputs" / "files" / month / "demo.docx").is_file())


if __name__ == "__main__":
    unittest.main()
