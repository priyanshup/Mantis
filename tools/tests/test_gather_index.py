"""ask.collect ranks sources with the search index and reads only the digests it shows; the summary scan stays as the fallback.
A temporary instance with made-up documents stands in; nothing real is read."""
import sys; sys.dont_write_bytecode = True
import tempfile, unittest
from pathlib import Path
from unittest import mock

import ask, search

PFX = "MANTIS-" + "DOC-"   # built here so no knowledge ID appears as a literal

TERMS = "a pricing rule decides when the credit limit blocks an order"


def digest(n, summary, body):
    return f'---\noriginal_title: "Doc {n}"\n---\n## Summary\n\n{summary}\n\n## Business Rules\n\n{body}\n'


class GatherIndex(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        self.m = d / "mantis"
        (self.m / "02_digests").mkdir(parents=True)
        (self.m / "knowledge" / "features").mkdir(parents=True)
        # 9001's summary is generic; the rule is only in its body, where a summary scan cannot see it
        for n, summ, body in ((9001, "A general overview of the ordering module.", f"- The credit limit rule: {TERMS} before release."),
                              (9002, "Notes on warehouse picking.", "- Pickers scan each crate twice."),
                              (9003, "Release calendar.", "- Releases ship every second Thursday of the month.")):
            (self.m / "02_digests" / f"{PFX}{n}.md").write_text(digest(n, summ, body), encoding="utf-8")
        self.old = (search.M, search.K, search.DB, ask.M, ask.K)
        search.M, search.K, ask.M, ask.K = self.m, self.m / "knowledge", self.m, self.m / "knowledge"
        self.db = d / "s.db"
        self.addCleanup(self.restore)
        real = search.connect
        self.patch = mock.patch.object(search, "connect", lambda path=None: real(path or self.db))
        self.patch.start()
        self.addCleanup(self.patch.stop)

    def restore(self):
        search.M, search.K, search.DB, ask.M, ask.K = self.old

    def test_a_fact_only_in_the_body_finds_its_source_through_the_index(self):
        e = ask.collect("When does the credit limit block an order?")
        self.assertEqual(e["top_d"][0][1], PFX + "9001")
        self.assertEqual(ask.collect("When does the credit limit block an order?", legacy=True)["top_d"], [])   # the summary scan cannot see it

    def test_only_the_shown_digests_are_read_not_the_whole_folder(self):
        with mock.patch.object(ask, "docs", side_effect=AssertionError("the whole folder was scanned")):
            e = ask.collect("When does the credit limit block an order?")
        self.assertEqual(set(e["docs"]), {d for _, d in e["top_d"]})

    def test_a_broken_index_falls_back_to_the_summary_scan_and_says_so(self):
        import io
        from contextlib import redirect_stdout
        with mock.patch.object(search, "search", side_effect=RuntimeError("damaged")):
            e = ask.collect("warehouse picking notes")
            buf = io.StringIO()
            with redirect_stdout(buf):
                ask.gather("warehouse picking notes")
        self.assertEqual(e["top_d"][0][1], PFX + "9002")
        self.assertIn("RuntimeError: damaged", e["problem"])
        self.assertIn("NOTE: the search index could not be used (RuntimeError: damaged)", buf.getvalue())
        self.assertEqual(ask.collect("warehouse picking notes")["problem"], "")   # a working index prints no note

    def test_the_index_follows_added_changed_and_deleted_sources(self):
        q = "night shuttles depot midnight"
        self.assertNotIn(PFX + "9004", [d for _, d in ask.collect(q)["top_d"]])
        new = self.m / "02_digests" / f"{PFX}9004.md"
        new.write_text(digest(9004, "Shuttle times.", "- The night shuttles wait at the depot until midnight."), encoding="utf-8")
        self.assertEqual(ask.collect(q)["top_d"][0][1], PFX + "9004")   # added
        new.write_text(digest(9004, "Shuttle times.", "- Morning ferries cross the harbour at dawn."), encoding="utf-8")
        self.assertNotIn(PFX + "9004", [d for _, d in ask.collect(q)["top_d"]])   # changed: the old words no longer find it
        self.assertEqual(ask.collect("morning ferries harbour dawn")["top_d"][0][1], PFX + "9004")
        new.unlink()
        self.assertNotIn(PFX + "9004", [d for _, d in ask.collect("morning ferries harbour dawn")["top_d"]])   # deleted

    def test_a_ranked_source_is_labelled_by_rank_and_gather_prints_it(self):
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            top_c, top_d = ask.gather("When does the credit limit block an order?")
        self.assertIn(f'SOURCE {PFX}9001 "Doc 9001", rank 1', buf.getvalue())
        self.assertEqual([d for _, d in top_d][0], PFX + "9001")


if __name__ == "__main__":
    unittest.main()
