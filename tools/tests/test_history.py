"""History on request (tools/history.py, ask.evidence, ask.quote_found) and the read-only scope candidates command.
A temporary instance with made-up documents stands in; nothing real is read or written."""
import sys; sys.dont_write_bytecode = True
import io, json, os, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import ask, history, scope, search

P = "MANTIS-" + "DOC-"   # built here so no knowledge ID appears as a literal
OLD = "The warehouse cutoff for same day orders is noon, and late orders wait for the next picking wave."
NEW = "The warehouse cutoff for same day orders is two in the afternoon, and late orders wait for the next picking wave."
SAME = "Pickers scan each crate twice before the truck leaves the depot."


def digest(n, version, generated, body, extra="", log=""):
    return (f'---\ndocument_id: {P}{n}\noriginal_title: "Doc {n}"\nversion: {version}\nregion: Market A\ngenerated_on: {generated}\n{extra}---\n'
            f"## Summary\n\nSummary of the picking document.\n\n## Business Rules\n\n{body}\n\n## Change Log\n\n{log}\n")


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        self.m = d / "mantis"
        for sub in ("02_digests", "03_archive", "knowledge/features"):
            (self.m / sub).mkdir(parents=True)
        (self.m / "03_archive" / f"{P}9001-v1.md").write_text(digest(9001, 1, "2026-07-02", f"- {OLD}\n- {SAME}"), encoding="utf-8")
        (self.m / "02_digests" / f"{P}9001.md").write_text(
            digest(9001, 2, "2026-10-11", f"- {NEW}\n- {SAME}", log=f"- 2026-10-11: Version 2 from the live page. Version 1 archived as `03_archive/{P}9001-v1.md`."), encoding="utf-8")
        (self.m / "02_digests" / f"{P}9002.md").write_text(digest(9002, 1, "2026-09-01", "- Drivers wait at gate three."), encoding="utf-8")
        self.saved = (search.M, search.K, search.DB, ask.M, ask.K, history.M)
        search.M, search.K, ask.M, ask.K, history.M = self.m, self.m / "knowledge", self.m, self.m / "knowledge", self.m
        self.addCleanup(self.restore)
        real = search.connect
        patch = mock.patch.object(search, "connect", lambda path=None: real(path or d / "s.db"))
        patch.start()
        self.addCleanup(patch.stop)

    def restore(self):
        search.M, search.K, search.DB, ask.M, ask.K, history.M = self.saved


class Asking(Fixture):
    def test_only_explicit_history_wording_asks_for_history(self):
        for q in ("What changed in the picking cutoff?", "What is the history of the cutoff?", "What did it say previously?",
                  "What was the original version of the rule?", "What did the rule say as of 2026-07-02?", "How has the cutoff changed?"):
            self.assertTrue(history.wants_history(q), q)
        for q in ("What is the warehouse cutoff?", "Who may approve a late order?", "What is the market for crates?", "What was decided in December?"):
            self.assertFalse(history.wants_history(q), q)

    def test_dates_in_the_question_are_found_as_written_and_a_verb_is_not_a_month(self):
        self.assertEqual(history.requested_dates("what changed since October 2026?"), ["October 2026"])
        self.assertEqual(history.requested_dates("as of 2026-07-02"), ["2026-07-02"])
        self.assertEqual(history.requested_dates("who may approve it"), [])


class Section(Fixture):
    def section(self, q):
        return history.section(q)

    def test_an_ordinary_question_gets_no_archive_material(self):
        self.assertEqual(self.section("What is the warehouse cutoff for same day orders?"), "")

    def test_a_history_question_shows_the_archived_text_labelled_not_current(self):
        out = self.section("What changed in the warehouse cutoff for same day orders?")
        self.assertIn(f'[{P}9001 ARCHIVED version 1 "Doc 9001"]', out)
        self.assertIn("noon", out)
        self.assertIn("wording differs from the current version", out)
        self.assertIn(f'[{P}9001 CURRENT version 2 "Doc 9001"]', out)
        self.assertIn("two in the afternoon", out)
        self.assertIn("they are not current", out)

    def test_text_that_did_not_change_is_said_to_be_unchanged(self):
        out = self.section("What did the pickers scan previously before the truck leaves?")
        self.assertIn("the same text is in the current version", out)

    def test_the_three_date_kinds_stay_apart_and_none_is_inferred(self):
        out = self.section("What changed in the warehouse cutoff?")
        self.assertIn("processed by Mantis 2026-07-02; document date: not recorded; effective date: not recorded", out)
        self.assertIn("processed by Mantis 2026-10-11; document date: not recorded; effective date: not recorded", out)
        self.assertNotIn("effective date: 2026", out)

    def test_a_recorded_document_date_is_shown_as_the_document_date_only(self):
        p = self.m / "03_archive" / f"{P}9001-v1.md"
        p.write_text(p.read_text(encoding="utf-8").replace("generated_on: 2026-07-02\n", "generated_on: 2026-07-02\ndocument_date: 2026-05-20\n"), encoding="utf-8")
        out = self.section("What changed in the warehouse cutoff?")
        self.assertIn("processed by Mantis 2026-07-02; document date: 2026-05-20; effective date: not recorded", out)

    def test_a_wording_difference_is_not_called_a_change_of_meaning(self):
        out = self.section("What changed in the warehouse cutoff?")
        self.assertIn("exact-text comparison, so the meaning may or may not differ", out)
        self.assertNotIn("not in the current version", out)
        self.assertIn("not when the fact was written, became effective or changed", out)

    def test_the_change_log_is_quoted_as_written(self):
        out = self.section("What changed in the warehouse cutoff?")
        self.assertIn(f"[{P}9001 CHANGE LOG, as written in the current digest] - 2026-10-11: Version 2 from the live page.", out)

    def test_a_requested_date_is_named_and_not_treated_as_established(self):
        out = self.section("What did the warehouse cutoff for same day orders say as of 2026-08-15?")
        self.assertIn("The question refers to: 2026-08-15", out)
        self.assertIn("state on the requested date is not established", out)
        self.assertIn("effective date: not recorded", out)

    def test_nothing_in_the_archive_says_so_instead_of_inventing_a_past(self):
        out = self.section("What was the previous position on drone deliveries?")
        self.assertIn("No archived earlier version matches", out)
        self.assertNotIn("ARCHIVED version", out)

    def test_a_missing_archive_folder_is_the_same_as_no_match(self):
        import shutil
        shutil.rmtree(self.m / "03_archive")
        self.assertIn("No archived earlier version matches", self.section("What changed in the cutoff?"))

    def test_without_a_current_digest_no_difference_is_claimed(self):
        (self.m / "02_digests" / f"{P}9001.md").unlink()
        out = self.section("What changed in the warehouse cutoff?")
        self.assertIn("ARCHIVED version 1", out)
        self.assertNotIn("wording differs from the current version", out)

    def test_the_command_lists_archived_versions(self):
        buf = io.StringIO()
        with redirect_stdout(buf):
            history.main(["list"])
        self.assertIn(f"{P}9001 version 1 processed 2026-07-02", buf.getvalue())


class Pack(Fixture):
    def test_the_pack_for_a_history_question_has_the_section_and_a_current_one_does_not(self):
        hist = ask.evidence("What changed in the warehouse cutoff for same day orders?")
        cur = ask.evidence("What is the warehouse cutoff for same day orders?")
        self.assertIn("=== HISTORY", hist)
        self.assertIn("ARCHIVED version 1", hist)
        self.assertNotIn("=== HISTORY", cur)
        self.assertNotIn("ARCHIVED", cur)
        self.assertNotIn("is noon", cur)   # the old rule never reaches an ordinary answer

    def test_current_passages_are_not_counted_as_archived_in_the_note(self):
        hist = ask.evidence("What changed in the warehouse cutoff for same day orders?")
        note = ask.pack_note(hist)
        self.assertIn("1 excerpt(s) from 1 archived earlier version(s), shown as history and not as current", note)
        self.assertNotIn("archived", ask.pack_note(ask.evidence("What is the warehouse cutoff for same day orders?")))

    def test_a_history_pack_without_a_match_says_so_in_the_note(self):
        note = ask.pack_note(ask.evidence("What was the previous position on drone deliveries?"))
        self.assertIn("a history section with no matching archived version", note)

    def test_quotes_from_an_archived_version_are_checked_against_that_version(self):
        self.assertTrue(ask.quote_found(f"{P}9001-v1", "cutoff for same day orders is noon"))
        self.assertFalse(ask.quote_found(f"{P}9001", "cutoff for same day orders is noon"))   # the current digest does not say it
        self.assertFalse(ask.quote_found(f"{P}9001-v7", "cutoff"))

    def test_the_prompt_tells_the_model_not_to_state_an_archived_version_as_true_on_a_date(self):
        self.assertIn("never as what\nwas true on a date", ask.ONE_STEP)
        self.assertIn("not when the fact was written, became effective or changed", ask.ONE_STEP)
        self.assertNotIn('"recorded <date>"', ask.ONE_STEP)


class Candidates(unittest.TestCase):
    CFG = {"Alpha": ["alpha"], "Beta": ["beta"]}

    def test_a_short_qualifier_is_likely_and_a_wide_or_hedged_one_is_not(self):
        cands = lambda r: scope.candidates(r, self.CFG)
        self.assertEqual(cands("Alpha (go-live)")[:2], (["Alpha"], "likely"))
        self.assertEqual(cands("Alpha (the page says it applies to other regions as well)")[1], "check")
        self.assertEqual(cands("Alpha (mainly; Beta also reviewed)")[1], "check")
        self.assertEqual(cands("Global (shared backend)")[1], "check")
        self.assertEqual(cands("Alpha (High); Beta (Rest)")[1], "check")

    def test_text_that_names_no_market_at_its_head_gets_no_proposal(self):
        self.assertEqual(cands := scope.candidates("Multi-market list that mentions Beta in passing", self.CFG)[:2], (None, "none"))
        self.assertEqual(scope.candidates("not region-specific", self.CFG)[:2], (None, "none"))

    def test_the_command_writes_nothing_and_needs_a_markets_file(self):
        with tempfile.TemporaryDirectory() as d:
            m = Path(d) / "mantis"
            (m / "02_digests").mkdir(parents=True)
            doc = m / "02_digests" / f"{P}9001.md"
            doc.write_text('---\nregion: "Alpha (go-live)"\n---\n## Summary\n\nx\n', encoding="utf-8")
            before = doc.read_text(encoding="utf-8")
            cfgfile = Path(d) / "markets.json"
            cfgfile.write_text(json.dumps({"markets": {"Alpha": []}}), encoding="utf-8")
            old, oldenv = scope.ROOT, os.environ.get("MANTIS_MARKETS_FILE")
            scope.ROOT = Path(d)
            try:
                os.environ.pop("MANTIS_MARKETS_FILE", None)
                with mock.patch.object(scope, "config_path", lambda: Path(d) / "absent.json"):
                    buf = io.StringIO()
                    with redirect_stdout(buf):
                        self.assertEqual(scope.run_candidates([]), 1)
                    self.assertIn("No markets file", buf.getvalue())
                buf = io.StringIO()
                with redirect_stdout(buf):
                    self.assertEqual(scope.run_candidates(["--markets", str(cfgfile)]), 0)
                self.assertIn("Nothing was written", buf.getvalue())
                self.assertIn(f"{P}9001 | likely", buf.getvalue())
            finally:
                scope.ROOT = old
                if oldenv is None:
                    os.environ.pop("MANTIS_MARKETS_FILE", None)
                else:
                    os.environ["MANTIS_MARKETS_FILE"] = oldenv
            self.assertEqual(doc.read_text(encoding="utf-8"), before)


if __name__ == "__main__":
    unittest.main()
