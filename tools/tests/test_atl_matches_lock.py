"""confluence/matches.json (tools/atl.py save_matches): two runs keep each other's entries, and an unreadable file is never replaced.
Runs on a temporary mirror; no network, nothing under the real mantis/."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

import atl
from atlassian import atl_store


class MatchesFile(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.mirror = Path(d.name)
        (self.mirror / "confluence").mkdir()
        p = mock.patch.object(atl_store, "MIRROR", self.mirror)
        p.start()
        self.addCleanup(p.stop)
        self.file = self.mirror / "confluence" / "matches.json"

    def test_a_save_keeps_entries_another_run_wrote_meanwhile(self):
        self.file.write_text(json.dumps({"1": {"verdict": "same"}}), encoding="utf-8")
        mine = atl.load_matches()                       # this run read {1}
        atl.save_matches({"2": {"verdict": "new"}})     # another run added 2 meanwhile
        mine["3"] = {"verdict": "changed"}
        merged = atl.save_matches(mine)
        self.assertEqual(set(json.loads(self.file.read_text(encoding="utf-8"))), {"1", "2", "3"})
        self.assertEqual(set(merged), {"1", "2", "3"})

    def test_this_runs_entry_wins_for_a_page_both_have(self):
        self.file.write_text(json.dumps({"1": {"verdict": "same"}}), encoding="utf-8")
        atl.save_matches({"1": {"verdict": "changed"}})
        self.assertEqual(json.loads(self.file.read_text(encoding="utf-8"))["1"]["verdict"], "changed")

    def test_threads_saving_at_once_lose_nothing(self):
        errors = []
        def run(i):
            try:
                atl.save_matches({str(i): {"verdict": "new"}})
            except Exception as e:   # a refused replace would show here
                errors.append(e)
        ts = [threading.Thread(target=run, args=(i,)) for i in range(6)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual(errors, [])
        self.assertEqual(set(json.loads(self.file.read_text(encoding="utf-8"))), {str(i) for i in range(6)})

    def test_an_unreadable_file_is_left_as_it_was(self):
        self.file.write_text("{not json", encoding="utf-8")
        with self.assertRaises(atl_store.Unreadable):
            atl.save_matches({"2": {"verdict": "new"}})
        self.assertEqual(self.file.read_text(encoding="utf-8"), "{not json")

    def test_unreadable_matches_and_attachment_index_advice_does_not_offer_a_restore(self):
        """L18: both said "Restore it from a backup", but neither file is in the daily backup; moving it aside and rebuilding works."""
        from atlassian import atl_media
        self.file.write_text("{not json", encoding="utf-8")
        (self.mirror / "attachments").mkdir()
        (self.mirror / "attachments" / "index.json").write_text("{not json", encoding="utf-8")
        for load in (atl.load_matches, atl_media.load):
            with self.assertRaises(atl_store.Unreadable) as e:
                load()
            self.assertNotIn("restore", str(e.exception).lower())
            self.assertIn("move it aside", str(e.exception).lower())

    def test_no_file_reads_as_empty(self):
        self.assertEqual(atl.load_matches(), {})


if __name__ == "__main__":
    unittest.main()
