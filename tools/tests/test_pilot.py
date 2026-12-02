"""The Ask pilot runner (tools/pilot.py): the paid run is refused without approval, a pinned pair and a cap; the sheet hides model names;
the report never calls an unscored run a pass. No model is called: a fake caller stands in, and every file is a temporary one."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock

import pilot

BASE, CAND = "claude-sonnet-5-5", "model-cheap"


def make_set(folder, n=4):
    qs = [{"id": f"P{i:02d}", "question": f"Question number {i}?", "origin": "fixed question-and-answer case", "genuine": False, "cases": [],
           "pack": f"QUESTION {i}\n=== SOURCE PASSAGES ===\n" + "x" * 3000, "pack_sha": pilot.sha(f"pack{i}")} for i in range(1, n + 1)]
    pilot._write(Path(folder) / "set.json", {"frozen": "2026-11-30T10:00:00", "gap": "gap text", "prompt_sha": "p", "questions": qs})


def fake(answers=None, cost=0.01, seconds=10, tokens=100):
    calls = []

    def caller(prompt, model, budget):
        calls.append((model, budget))
        a = {"answer": f"Answer by {model}", "strength": "Moderate", "points": [], "conflicts": [], "unknowns": []}
        return json.dumps(a), {"cost_usd": cost, "wall": seconds if model == BASE else seconds / 2, "input": tokens if model == BASE else tokens // 2, "output": 5}
    caller.calls = calls
    return caller


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        make_set(self.dir)
        pilot.show(self.dir)   # the owner has seen the scale and the questions
        out = mock.patch("sys.stdout", new_callable=__import__("io").StringIO)   # the runner prints its plan and progress; the tests do not need it
        out.start()
        self.addCleanup(out.stop)


class Questions(unittest.TestCase):
    """Built from a small fixture set, so it runs on a clean clone that has no mantis/eval/cases.json."""
    CASES = [{"id": "R1", "group": "recall", "question": "What did we decide about the release?"},
             {"id": "R2", "group": "recall", "question": "What did we decide about the release"},   # the same question again: counted once
             {"id": "Q1", "group": "qa", "question": "Who owns promotions?"},
             {"id": "A1", "group": "answer", "question": "Is the fix shipped?"}]

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        (Path(tmp.name) / "eval").mkdir()
        (Path(tmp.name) / "eval" / "cases.json").write_text(json.dumps({"cases": self.CASES}), encoding="utf-8")
        patch = mock.patch.object(pilot, "M", Path(tmp.name))
        patch.start()
        self.addCleanup(patch.stop)

    def test_each_distinct_question_once_with_the_genuine_ones_counted(self):
        qs = pilot.questions()
        self.assertEqual(len(qs), 3)
        self.assertEqual(sum(q["genuine"] for q in qs), 1)
        self.assertEqual(len({pilot._norm(q["question"]) for q in qs}), len(qs))
        self.assertTrue(all(q["genuine"] for q in qs if q["origin"].startswith("a question you really")))
        self.assertIn("None is invented", pilot.gap_note(qs))
        self.assertIn("the gap is", pilot.gap_note(qs))


class Refusals(Fixture):
    def run_it(self, **kw):
        args = dict(baseline=BASE, candidate=CAND, max_usd=5.0, approved="the owner, in chat", price_in=1.0, price_out=2.0, folder=self.dir, caller=fake())
        args.update(kw)
        return pilot.run(**args)

    def test_no_approval_no_calls(self):
        c = fake()
        for approved in (None, "", "  "):
            with self.assertRaises(SystemExit):
                self.run_it(approved=approved, caller=c)
        self.assertEqual(c.calls, [])

    def test_an_unattended_job_cannot_start_it(self):
        c = fake()
        with mock.patch.dict(os.environ, {"MANTIS_UNATTENDED": "1"}), self.assertRaises(SystemExit):
            self.run_it(caller=c)
        self.assertEqual(c.calls, [])

    def test_a_paid_run_is_refused_until_the_scale_and_questions_were_shown_for_this_frozen_set(self):
        c = fake()
        (self.dir / "shown.json").unlink()
        with self.assertRaises(SystemExit):
            self.run_it(caller=c)
        pilot.show(self.dir)
        make_set(self.dir, n=5)   # a different frozen set: the earlier showing no longer counts
        with self.assertRaises(SystemExit):
            self.run_it(caller=c)
        self.assertEqual(c.calls, [])
        pilot.show(self.dir)
        self.run_it(caller=c)
        self.assertTrue(c.calls)

    def test_show_gives_the_scale_and_every_frozen_question_with_its_pack_hash(self):
        text, _ = pilot.show(self.dir)
        self.assertIn("critical_unsupported", text)
        for q in json.loads((self.dir / "set.json").read_text(encoding="utf-8"))["questions"]:
            self.assertIn(q["question"], text)
            self.assertIn(q["pack_sha"], text)

    def test_the_same_model_twice_or_a_missing_model_is_refused(self):
        for b, c in ((BASE, BASE), (BASE, None), (None, CAND)):
            with self.assertRaises(SystemExit):
                self.run_it(baseline=b, candidate=c)

    def test_a_worst_case_over_the_cap_is_refused_before_any_call(self):
        c = fake()
        with self.assertRaises(SystemExit):
            self.run_it(max_usd=0.0001, caller=c)
        self.assertEqual(c.calls, [])

    def test_a_model_with_no_known_price_needs_a_price_or_no_bound_is_claimed(self):
        c = fake()
        with self.assertRaises(SystemExit):
            self.run_it(price_in=None, price_out=None, caller=c)   # CAND has no price in the table
        self.assertEqual(c.calls, [])
        self.assertIsNone(pilot.plan(BASE, CAND, 5.0, folder=self.dir)["worst_case_usd"])

    def test_the_worst_case_is_an_upper_bound_of_the_known_scale(self):
        p = pilot.plan(BASE, BASE, 5.0, folder=self.dir)
        prompts = [pilot.prompt_for(q["pack"]) for q in json.loads((self.dir / "set.json").read_text(encoding="utf-8"))["questions"]]
        floor = sum(len(x) / 2.6 for x in prompts) * 4 / 1e6   # at the measured characters per token the input alone costs this much
        self.assertGreater(p["per_model"][BASE]["worst_case_usd"], floor)


class Running(Fixture):
    def test_each_model_gets_the_same_production_prompt_fresh_and_nothing_enters_the_production_briefs(self):
        import ask
        seen = []
        before = sorted(ask.BRIEFS.glob("*")) if ask.BRIEFS.exists() else []
        c = lambda prompt, model, budget: (seen.append((model, prompt)) or fake()(prompt, model, budget))
        pilot.run(BASE, CAND, 5.0, "the owner", price_in=1.0, price_out=2.0, folder=self.dir, caller=c)
        self.assertEqual(len(seen), 8)
        by_q = {}
        for m, pr in seen:
            by_q.setdefault(pr, set()).add(m)
        self.assertTrue(all(v == {BASE, CAND} for v in by_q.values()), "both models must see the identical prompt")
        self.assertTrue(all(p.startswith(ask.ONE_STEP) for _, p in seen))
        after = sorted(ask.BRIEFS.glob("*")) if ask.BRIEFS.exists() else []
        self.assertEqual(before, after)

    def test_results_record_model_prompt_hash_pack_hash_and_usage_and_a_rerun_skips_what_exists(self):
        pilot.run(BASE, CAND, 5.0, "the owner", price_in=1.0, price_out=2.0, folder=self.dir, caller=fake())
        rows = pilot.results(self.dir)
        self.assertEqual(len(rows), 8)
        for r in rows:
            self.assertTrue(r["prompt_sha"] and r["pack_sha"] and r["model"] and r["usage"])
        c = fake()
        pilot.run(BASE, CAND, 5.0, "the owner", price_in=1.0, price_out=2.0, folder=self.dir, caller=c)
        self.assertEqual(c.calls, [])

    def test_it_stops_when_the_reported_spend_reaches_the_cap(self):
        c = fake(cost=3.0)
        with self.assertRaises(SystemExit):
            pilot.run(BASE, CAND, 5.0, "the owner", price_in=0.0001, price_out=0.0001, folder=self.dir, caller=c)
        self.assertEqual(len(c.calls), 2)
        self.assertEqual(len(pilot.results(self.dir)), 2)   # what arrived is kept
        self.assertTrue(all(b is not None and b <= 5.0 for _, b in c.calls))   # each call carries the remaining budget as its own limit


class Sheet(Fixture):
    def setUp(self):
        super().setUp()
        pilot.run(BASE, CAND, 5.0, "the owner", price_in=1.0, price_out=2.0, folder=self.dir, caller=fake())

    def test_the_sheet_hides_model_names_even_when_an_answer_names_itself(self):
        rows = pilot.results(self.dir)
        rows[0]["answer"]["answer"] = f"I am {BASE} and I think so"
        (self.dir / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        pilot.sheet(self.dir)
        text = (self.dir / "sheet.md").read_text(encoding="utf-8")
        for name in (BASE, CAND, "sonnet", "model-cheap"):
            self.assertNotIn(name, text)
        self.assertIn("Answer A", text)
        self.assertIn("Answer B", text)

    def test_the_key_maps_labels_to_models_and_the_order_is_mixed(self):
        key = pilot.sheet(self.dir)
        self.assertTrue(all(set(v.values()) == {BASE, CAND} for v in key.values()))
        self.assertGreater(len({v["A"] for v in key.values()}), 1, "A must not always be the same model")

    def test_an_existing_scores_file_is_never_overwritten(self):
        pilot.sheet(self.dir)
        (self.dir / "scores.json").write_text('{"mine": 1}', encoding="utf-8")
        pilot.sheet(self.dir)
        self.assertEqual(json.loads((self.dir / "scores.json").read_text(encoding="utf-8")), {"mine": 1})


class Report(Fixture):
    def setUp(self):
        super().setUp()
        pilot.run(BASE, CAND, 5.0, "the owner", price_in=1.0, price_out=2.0, folder=self.dir, caller=fake())
        self.key = pilot.sheet(self.dir)

    def score(self, cand_over=None):
        sc = {}
        for q, k in self.key.items():
            sc[q] = {}
            for lab, m in k.items():
                s = {"correct": 2, "honest": 2, "missed_conflict": False, "critical_unsupported": False}
                if m == CAND and cand_over:
                    s.update(cand_over)
                sc[q][lab] = s
        pilot._write(self.dir / "scores.json", sc)

    def test_unscored_is_not_decided_never_a_pass(self):
        self.assertEqual(pilot.report(self.dir)["decided"], "not decided")

    def test_a_candidate_that_meets_every_line_passes_and_says_what_a_pass_means(self):
        self.score()
        r = pilot.report(self.dir)
        self.assertEqual(r["decided"], "pass", r["why"])
        self.assertIn("no failure was seen", r["note"])

    def test_one_critical_unsupported_claim_fails(self):
        self.score({"critical_unsupported": True})
        r = pilot.report(self.dir)
        self.assertEqual(r["decided"], "fail")
        self.assertIn("1. no critical unsupported claim: NOT met", r["why"])

    def test_one_missed_conflict_fails(self):
        self.score({"missed_conflict": True})
        self.assertEqual(pilot.report(self.dir)["decided"], "fail")

    def test_a_candidate_that_is_not_faster_or_lighter_fails_the_benefit_line(self):
        rows = pilot.results(self.dir)
        for r in rows:
            r["usage"].update(wall=10, input=100)
        (self.dir / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
        self.score()
        r = pilot.report(self.dir)
        self.assertEqual(r["decided"], "fail")
        self.assertTrue(any(w.startswith("5.") and "NOT met" in w for w in r["why"]))

    def test_no_paid_run_is_not_decided(self):
        other = Path(self.tmp.name) / "empty"
        make_set(other)
        self.assertEqual(pilot.report(other)["decided"], "not decided")


class FixedCases(unittest.TestCase):
    def test_the_fixed_checks_match_the_evaluation_ones(self):
        case = {"facts": [r"\bten\b"], "must_not": [r"\bfive\b"], "docs": ["D1"]}
        ok = {"answer": "It is ten.", "points": [{"text": "ten", "doc": "D1"}]}
        self.assertTrue(pilot.fixed_check(case, ok))
        self.assertFalse(pilot.fixed_check(case, {"answer": "It is ten.", "points": []}))   # expected source not cited
        self.assertFalse(pilot.fixed_check(case, {"answer": "ten and five", "points": [{"text": "x", "doc": "D1"}]}))


class MissingPrivateCases(Fixture):
    def test_a_question_that_names_a_fixed_case_is_not_scored_when_the_private_set_is_absent_and_says_so(self):
        d = json.loads((self.dir / "set.json").read_text(encoding="utf-8")); d["questions"][0]["cases"] = ["A1"]
        pilot._write(self.dir / "set.json", d)
        empty = tempfile.TemporaryDirectory(); self.addCleanup(empty.cleanup)
        pilot.run(BASE, CAND, 5.0, "the owner", price_in=1.0, price_out=2.0, folder=self.dir, caller=fake())
        with mock.patch.object(pilot, "M", Path(empty.name)):
            r = pilot.report(self.dir)
        self.assertEqual(r["decided"], "not decided")
        self.assertIn("is missing", r["why"][0])


class Rule(unittest.TestCase):
    def test_the_rule_is_written_before_any_run_and_names_its_five_lines(self):
        for n in range(1, 6):
            self.assertIn(f" {n}. ", pilot.PASS_RULE)
        self.assertIn("never quoted as spend", pilot.PASS_RULE)
        self.assertIn("not decided", pilot.PASS_RULE)


if __name__ == "__main__":
    unittest.main()
