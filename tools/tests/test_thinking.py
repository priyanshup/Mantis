"""How Mantis thinks (tools/thinking.py): five answers from existing files, read-only, no model call, every line names its file."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import builtins, json, tempfile, unittest
from pathlib import Path
from unittest import mock

import thinking


def refuse(*a, **k):
    raise AssertionError("thinking.py must not write or start a process")


class Quiet(unittest.TestCase):
    def test_it_writes_nothing_and_calls_no_model(self):
        real_open = builtins.open

        def guarded(f, mode="r", *a, **k):
            if any(c in str(mode) for c in "wax+"):
                raise AssertionError(f"write attempted: {f}")
            return real_open(f, mode, *a, **k)

        with mock.patch("builtins.open", guarded), mock.patch.object(Path, "write_text", refuse), mock.patch.object(Path, "write_bytes", refuse), \
                mock.patch("subprocess.run", refuse), mock.patch("subprocess.Popen", refuse):
            data = thinking.gather()
        self.assertEqual([s["question"] for s in data], list(thinking.QUESTIONS))

    def test_each_answer_has_lines_and_every_line_names_its_file(self):
        for s in thinking.gather():
            self.assertTrue(s["lines"], s["question"])
            for l in s["lines"]:
                if not l["text"].startswith("This part could not be read"):
                    self.assertTrue(l["source"], l["text"])

    def test_cost_is_never_shown_as_a_figure(self):
        text = json.dumps(thinking.gather())
        self.assertNotIn("$", text)
        self.assertIn("not what you paid", text)

    def test_the_real_question_gap_is_stated_in_the_quality_answer(self):
        q = next(s for s in thinking.gather() if s["question"] == thinking.QUESTIONS[3])
        self.assertTrue(any("Real-question" in l["text"] or "No evaluation run" in l["text"] for l in q["lines"]))


class Parts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        (self.root / "mantis" / "jobs").mkdir(parents=True)

    def job(self, name, **kw):
        (self.root / "mantis" / "jobs" / f"{name}.json").write_text(json.dumps(kw), encoding="utf-8")

    def test_jobs_are_grouped_by_type_and_model_with_tokens_and_seconds(self):
        self.job("a", kind="claude", type="ask", usage={"model": "m1", "input": 10, "output": 5, "seconds": 3})
        self.job("b", kind="claude", type="ask", usage={"model": "m1", "input": 1, "cache_read": 4, "seconds": 2})
        self.job("c", kind="claude", type="pull", usage={})
        self.job("d", kind="code", type="build", usage={"model": "x"})
        got = [l["text"] for l in thinking.models(self.root)]
        self.assertIn("All time: ask on m1: 2 job(s), 20 tokens, 5 s", got)
        self.assertIn("All time: pull on not recorded: 1 job(s), tokens not recorded, time not recorded", got)   # missing usage is "not recorded", not zero
        self.assertFalse(any(t.startswith("build") for t in got))

    def test_a_missing_evaluation_run_is_said_not_invented(self):
        self.assertIn("No evaluation run yet", thinking.quality(self.root)[0]["text"])

    def test_a_part_that_fails_says_so_and_the_rest_still_answer(self):
        with mock.patch.object(thinking, "models", side_effect=RuntimeError("boom")):
            data = thinking.gather()
        self.assertEqual(len(data), 5)
        self.assertIn("could not be read: boom", data[2]["lines"][0]["text"])
        self.assertTrue(data[0]["lines"])


if __name__ == "__main__":
    unittest.main()
