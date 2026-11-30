"""Versioned evaluation runs (tools/evaluate.py, IMP-120 step 7): statuses, selective verification, fingerprints, estimate.
No model is called and no real knowledge is read: a temporary tree and a fake verifier stand in."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import io, json, tempfile, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import evaluate
import support


def case(cid, group, **kw):
    return dict({"id": cid, "group": group, "claim": "a claim", "cites": ["DOC-A"]}, **kw)


class Statuses(unittest.TestCase):
    def test_a_support_case_without_a_verdict_is_not_run(self):
        self.assertEqual(evaluate.case_status(case("S1", "support"), False, None, "x"), "not_run")

    def test_a_verdict_on_changed_inputs_is_stale(self):
        v = {"verdict": "supported", "input_sha": "old"}
        self.assertEqual(evaluate.case_status(case("S1", "support"), True, v, "new"), "stale")

    def test_a_verdict_on_the_same_inputs_passes_or_fails_normally(self):
        v = {"verdict": "supported", "input_sha": "same"}
        self.assertEqual(evaluate.case_status(case("S1", "support"), True, v, "same"), "pass")
        self.assertEqual(evaluate.case_status(case("S1", "support"), False, v, "same"), "fail")

    def test_a_verdict_from_before_fingerprinting_is_not_called_stale(self):
        self.assertEqual(evaluate.case_status(case("S1", "counter"), True, {"verdict": "supported"}, "new"), "pass")

    def test_a_saved_answer_is_an_artifact_check(self):
        self.assertEqual(evaluate.case_status(case("A1", "answer"), True, None, None), "artifact")
        self.assertEqual(evaluate.case_status(case("A1", "answer"), False, None, None), "artifact")

    def test_other_groups_pass_or_fail(self):
        self.assertEqual(evaluate.case_status(case("Q1", "qa"), True, None, None), "pass")
        self.assertEqual(evaluate.case_status(case("Q1", "qa"), False, None, None), "fail")


class Selecting(unittest.TestCase):
    def setUp(self):
        self.cases = [case("S1", "support"), case("S2", "support"), case("C1", "counter"), case("Q1", "qa")]
        self.sha = lambda c: "now-" + c["id"]

    def test_only_cases_without_a_verdict_are_chosen(self):
        verdicts = {"S1": {"input_sha": "now-S1"}, "S2": {"verdict": "supported"}}
        ids = [c["id"] for c in evaluate.needs_verdict(self.cases, verdicts, self.sha)]
        self.assertEqual(ids, ["C1"])   # S1 current, S2 written before fingerprinting, C1 never judged

    def test_a_stale_verdict_is_chosen_again(self):
        verdicts = {"S1": {"input_sha": "old"}, "S2": {"input_sha": "now-S2"}, "C1": {"input_sha": "now-C1"}}
        self.assertEqual([c["id"] for c in evaluate.needs_verdict(self.cases, verdicts, self.sha)], ["S1"])

    def test_verify_all_chooses_every_support_and_counter_case_and_nothing_else(self):
        ids = [c["id"] for c in evaluate.needs_verdict(self.cases, {"S1": {"input_sha": "now-S1"}}, self.sha, everything=True)]
        self.assertEqual(ids, ["S1", "S2", "C1"])

    def test_nothing_is_chosen_when_everything_is_current(self):
        verdicts = {c["id"]: {"input_sha": "now-" + c["id"]} for c in self.cases}
        self.assertEqual(evaluate.needs_verdict(self.cases, verdicts, self.sha), [])


class Fingerprints(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "mantis" / "02_digests").mkdir(parents=True)
        (self.root / "mantis" / "knowledge" / "features").mkdir(parents=True)
        (self.root / "mantis" / "knowledge" / "topics").mkdir(parents=True)
        (self.root / "mantis" / "eval").mkdir(parents=True)
        (self.root / "mantis" / "02_digests" / "DOC-A.md").write_text("digest one", encoding="utf-8")
        (self.root / "mantis" / "knowledge" / "features" / "f.md").write_text("card", encoding="utf-8")
        (self.root / "mantis" / "eval" / "cases.json").write_text('{"cases": []}', encoding="utf-8")
        for name, value in (("ROOT", self.root), ("M", self.root / "mantis"), ("CASES", self.root / "mantis" / "eval" / "cases.json")):
            p = mock.patch.object(evaluate, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(evaluate, "optional", lambda name: None)
        p.start()
        self.addCleanup(p.stop)

    def test_it_names_what_the_run_was_made_against(self):
        fp = evaluate.fingerprint()
        for key in ("code_commit", "cases_sha", "digests_sha", "cards_sha", "prompt_sha", "model_settings"):
            self.assertIn(key, fp)

    def test_the_same_inputs_give_the_same_fingerprint(self):
        self.assertEqual(evaluate.fingerprint(), evaluate.fingerprint())

    def test_changing_a_digest_changes_only_the_digest_hash(self):
        a = evaluate.fingerprint()
        (self.root / "mantis" / "02_digests" / "DOC-A.md").write_text("digest one, edited", encoding="utf-8")
        b = evaluate.fingerprint()
        self.assertNotEqual(a["digests_sha"], b["digests_sha"])
        self.assertEqual((a["cases_sha"], a["cards_sha"]), (b["cases_sha"], b["cards_sha"]))

    def test_changing_a_card_or_the_case_file_changes_its_own_hash(self):
        a = evaluate.fingerprint()
        (self.root / "mantis" / "knowledge" / "features" / "f.md").write_text("card, edited", encoding="utf-8")
        self.assertNotEqual(a["cards_sha"], evaluate.fingerprint()["cards_sha"])
        (self.root / "mantis" / "eval" / "cases.json").write_text('{"cases": [1]}', encoding="utf-8")
        self.assertNotEqual(a["cases_sha"], evaluate.fingerprint()["cases_sha"])

    def test_adding_a_digest_changes_the_digest_hash(self):
        a = evaluate.fingerprint()
        (self.root / "mantis" / "02_digests" / "DOC-B.md").write_text("another", encoding="utf-8")
        self.assertNotEqual(a["digests_sha"], evaluate.fingerprint()["digests_sha"])


class Estimating(unittest.TestCase):
    """estimate() shows what a verifier run would send and calls no model."""

    def test_it_counts_the_cases_and_documents_and_calls_nothing(self):
        cases = [case("S1", "support"), case("C1", "counter", cites=["DOC-B"])]
        fake = mock.Mock()
        fake.input_sha = lambda c: "sha"
        fake.packet_for_cases = lambda cs: "x" * 4000
        fake.settings = lambda: {"model_setting": "default"}
        saved = {"verdicts": [], "usage": {"cost_usd": 1.0, "prompt_chars": 8000}}
        out = io.StringIO()
        with mock.patch.object(evaluate, "load_cases", lambda: cases), mock.patch.object(evaluate, "optional", lambda n: fake), \
                mock.patch.object(evaluate, "_saved_verdicts", lambda: saved), redirect_stdout(out):
            info = evaluate.estimate()
        self.assertEqual((info["cases"], info["model_calls"], info["prompt_chars"]), (2, 1, 4000))
        self.assertEqual(info["cited_documents"], ["DOC-A", "DOC-B"])
        self.assertEqual(info["estimated_cost_usd"], 0.5)
        fake.verify_cases.assert_not_called()

    def test_it_says_so_when_nothing_needs_verifying(self):
        fake = mock.Mock()
        fake.input_sha = lambda c: "sha"
        saved = {"verdicts": [{"id": "S1", "input_sha": "sha"}], "usage": None}
        out = io.StringIO()
        with mock.patch.object(evaluate, "load_cases", lambda: [case("S1", "support")]), mock.patch.object(evaluate, "optional", lambda n: fake), \
                mock.patch.object(evaluate, "_saved_verdicts", lambda: saved), redirect_stdout(out):
            self.assertEqual(evaluate.estimate(), {"cases": 0})
        self.assertIn("Nothing to verify", out.getvalue())


class Conflicts(unittest.TestCase):
    """run_conflict: both sides of a known conflict must reach the evidence pack, and a missing side is named."""
    case = {"id": "K0", "group": "conflict", "question": "q",
            "sides": [{"doc": "MANTIS-DOC-0001", "must": "alpha"}, {"doc": "MANTIS-DOC-0002", "must": "beta"}]}

    def run_with(self, pack):
        import ask
        with mock.patch.object(ask, "evidence", lambda q: pack):
            return evaluate.run_conflict(self.case, {})

    def test_both_sides_shown_passes(self):
        ok, got = self.run_with('[MANTIS-DOC-0001 "One"] says alpha here' + chr(10) + '[MANTIS-DOC-0002 "Two"] says beta here')
        self.assertTrue(ok)
        self.assertIn("both claims shown", got)

    def test_a_side_with_no_passage_is_named(self):
        ok, got = self.run_with('[MANTIS-DOC-0001 "One"] says alpha here')
        self.assertFalse(ok)
        self.assertIn("0002: no passage in the pack", got)

    def test_a_side_shown_without_its_claim_is_named(self):
        ok, got = self.run_with('[MANTIS-DOC-0001 "One"] says alpha' + chr(10) + '[MANTIS-DOC-0002 "Two"] says something else')
        self.assertFalse(ok)
        self.assertIn("not the passage that carries its claim", got)

    def test_a_claim_only_in_a_card_line_does_not_count(self):
        ok, got = self.run_with('[card] alpha and beta (MANTIS-DOC-0001, MANTIS-DOC-0002)' + chr(10) + '[MANTIS-DOC-0001 "One"] alpha')
        self.assertFalse(ok)


class GenericPhrase(unittest.TestCase):
    def test_go_live_is_not_a_search_word_but_the_entity_is(self):
        import ask
        for q in ("When will telesales go live?", "When does telesales go-live?", "Is telesales going live soon?"):
            w = ask.expand(q)
            self.assertIn("telesales", w, q)
            self.assertNotIn("live", w, q)

    def test_live_on_its_own_is_kept(self):
        import ask
        self.assertIn("live", ask.expand("Which promotions are live?"))


class Recall(unittest.TestCase):
    case = {"id": "H0", "group": "recall", "question": "q", "docs": ["MANTIS-DOC-0001", "MANTIS-DOC-0002"]}

    def run_with(self, pack):
        import ask
        with mock.patch.object(ask, "evidence", lambda q: pack):
            return evaluate.run_recall(self.case, {})

    def test_every_cited_source_in_the_pack_passes(self):
        ok, got = self.run_with('[MANTIS-DOC-0001 "A"] x' + chr(10) + '[MANTIS-DOC-0002 "B"] y')
        self.assertTrue(ok)
        self.assertEqual(got, "found 2 of 2 sources")

    def test_a_missing_source_is_named_and_the_case_fails(self):
        ok, got = self.run_with('[MANTIS-DOC-0001 "A"] x')
        self.assertFalse(ok)
        self.assertIn("found 1 of 2 sources; missing 0002", got)


class Routine(unittest.TestCase):
    """routine(): records the free checks and writes the summary Health reads, with regressions against the run before."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(evaluate, "ROUTINE", Path(self.tmp.name) / "routine.json")
        p.start()
        self.addCleanup(p.stop)

    def routine(self, results, label):
        rec = {"label": label, "when": "2026-11-20T10:00:00", "results": results}
        with mock.patch.object(evaluate, "run", lambda l, v: None), mock.patch.object(evaluate, "runs", lambda: [rec]):
            return evaluate.routine(label)

    def r(self, cid, ok, status=None, group="qa"):
        return {"id": cid, "group": group, "ok": ok, "status": status or ("pass" if ok else "fail"), "got": ""}

    def test_the_first_run_has_no_regressions_and_records_the_counts(self):
        o = self.routine([self.r("A", True), self.r("B", False)], "r1")
        self.assertEqual((o["passed_count"], o["total"], o["regressions"]), (1, 2, []))
        self.assertEqual(o["groups"]["qa"], [1, 2])

    def test_a_case_that_passed_before_and_fails_now_is_a_regression(self):
        self.routine([self.r("A", True), self.r("B", True)], "r1")
        o = self.routine([self.r("A", True), self.r("B", False)], "r2")
        self.assertEqual(o["regressions"], ["B"])
        self.assertEqual([h["passed"] for h in o["history"]], [2, 1])

    def test_a_case_that_never_passed_is_not_a_regression(self):
        self.routine([self.r("A", False)], "r1")
        self.assertEqual(self.routine([self.r("A", False)], "r2")["regressions"], [])

    def test_a_stale_or_unrun_verdict_is_listed_as_unscored_and_not_called_a_regression(self):
        self.routine([self.r("V1", True, group="counter")], "r1")
        o = self.routine([self.r("V1", False, "stale", "counter")], "r2")
        self.assertEqual(o["regressions"], [])
        self.assertEqual(o["unscored"], ["V1"])

    def test_the_history_keeps_the_last_twelve_runs(self):
        for i in range(15):
            o = self.routine([self.r("A", True)], f"r{i}")
        self.assertEqual(len(o["history"]), 12)

    def test_the_summary_says_how_many_real_question_cases_exist_against_the_plan(self):
        o = self.routine([self.r("H1", True, group="recall"), self.r("H2", False, group="recall"), self.r("Q1", True)], "r1")
        self.assertEqual((o["real_question_cases"], o["real_question_target"]), (2, evaluate.REAL_QUESTION_TARGET))

    def test_the_gap_note_is_plain_and_says_nothing_is_invented(self):
        note = evaluate.real_question_note({"real_question_cases": 6, "real_question_target": 10})
        self.assertIn("6 of the 10 planned", note)
        self.assertIn("4 are missing", note)
        self.assertIn("none is invented", note)

    def test_there_is_no_note_when_there_is_no_gap(self):
        self.assertEqual(evaluate.real_question_note({"real_question_cases": 10, "real_question_target": 10}), "")
        self.assertEqual(evaluate.real_question_note({"real_question_cases": 12, "real_question_target": 10}), "")

    def test_a_summary_with_no_recall_cases_reports_zero_of_the_plan(self):
        o = self.routine([self.r("Q1", True)], "r1")
        self.assertEqual(o["real_question_cases"], 0)
        self.assertIn("0 of the 10 planned", evaluate.real_question_note(o))

    def test_the_routine_calls_no_model(self):
        import support
        with mock.patch.object(support, "verify_cases", side_effect=AssertionError("a model was called")):
            self.routine([self.r("A", True)], "r1")


class NotAConflict(unittest.TestCase):
    """Cases the owner closed as 'not a conflict': the verifier may flag the register's other side, but must not call the claim contradicted."""
    case = {"id": "V0", "group": "counter", "expect_counter": evaluate.NOT_CONTRADICTED}

    def run_with(self, verdict):
        return evaluate.run_counter(self.case, {"verdicts": {"V0": verdict} if verdict else {}})

    def test_a_supported_claim_with_the_other_side_flagged_passes(self):
        ok, got = self.run_with({"verdict": "supported", "counterevidence": [{"doc": "MANTIS-DOC-0001", "why": "x"}]})
        self.assertTrue(ok)
        self.assertIn("flagged 0001", got)

    def test_a_supported_claim_with_nothing_flagged_passes(self):
        self.assertTrue(self.run_with({"verdict": "supported", "counterevidence": []})[0])

    def test_a_partly_supported_claim_passes(self):
        self.assertTrue(self.run_with({"verdict": "partially supported", "counterevidence": [{"doc": "MANTIS-DOC-0001", "why": "x"}]})[0])

    def test_calling_the_claim_contradicted_fails_whether_or_not_anything_is_flagged(self):
        self.assertFalse(self.run_with({"verdict": "contradicted", "counterevidence": []})[0])
        self.assertFalse(self.run_with({"verdict": "contradicted", "counterevidence": [{"doc": "MANTIS-DOC-0001", "why": "x"}]})[0])

    def test_no_verdict_is_a_failure_not_a_pass(self):
        self.assertFalse(self.run_with(None)[0])

    def test_the_old_expectations_still_work(self):
        v = {"verdict": "supported", "counterevidence": [{"doc": "D", "why": "x"}]}
        self.assertTrue(evaluate.run_counter({"id": "V0", "expect_counter": True}, {"verdicts": {"V0": v}})[0])
        self.assertFalse(evaluate.run_counter({"id": "V0", "expect_counter": False}, {"verdicts": {"V0": v}})[0])
        self.assertTrue(evaluate.run_counter({"id": "V0", "expect_counter": "either"}, {"verdicts": {"V0": v}})[0])


class VerifierFingerprint(unittest.TestCase):
    def test_a_verdict_goes_stale_when_a_cited_source_changes(self):
        c = case("S1", "support")
        with mock.patch.object(support, "passage", lambda d, n, whole=False: "text one"), mock.patch.object(support, "others", lambda *a, **k: []):
            a = support.input_sha(c)
        with mock.patch.object(support, "passage", lambda d, n, whole=False: "text two"), mock.patch.object(support, "others", lambda *a, **k: []):
            b = support.input_sha(c)
        self.assertNotEqual(a, b)

    def test_a_verdict_goes_stale_when_the_verifier_version_changes(self):
        c = case("S1", "support")
        with mock.patch.object(support, "passage", lambda d, n, whole=False: "t"), mock.patch.object(support, "others", lambda *a, **k: []):
            a = support.input_sha(c)
            with mock.patch.object(support, "VERSION", support.VERSION + 1):
                b = support.input_sha(c)
        self.assertNotEqual(a, b)

    def test_verify_cases_stamps_each_verdict(self):
        c = case("S1", "support")
        with mock.patch.object(support, "passage", lambda d, n, whole=False: "t"), mock.patch.object(support, "others", lambda *a, **k: []), \
                mock.patch.object(support, "run_model", lambda prompt: ([{"id": "S1", "verdict": "supported"}], {"cost_usd": 0})):
            out = support.verify_cases([c])
            expected = support.input_sha(c)
        self.assertEqual(out["verdicts"][0]["input_sha"], expected)


if __name__ == "__main__":
    unittest.main()
