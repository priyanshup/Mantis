"""What the safety net records about a failing check (tools/guard.py). On 2026-12-27 eight page types had changed markup, and Health and
`guard.py status` named only library: the detail kept the last three output lines and the status line cut each detail at 90 characters."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, tempfile, unittest
from pathlib import Path
from unittest import mock

import guard

SNAP_OUT = "\n".join(f"{n}: {c} line(s) of markup changed, for example: +    a.skip-link | +            span.ni | +              svg"
                     for n, c in [("app", 51), ("feature", 49), ("topic", 49), ("document", 45), ("people", 47), ("library", 46), ("work", 49), ("changes", 45)])


class Detail(unittest.TestCase):
    def test_the_snapshot_detail_names_every_changed_page_type(self):
        d = guard._snapshot_summary(SNAP_OUT)
        self.assertTrue(d.startswith("8 page type(s) changed: app (51 lines), feature (49 lines)"), d)
        for n in ("topic", "document", "people", "library", "work", "changes"):
            self.assertIn(n, d)
        self.assertLessEqual(len(d), 400)

    def test_other_output_falls_back_to_the_tail(self):
        self.assertEqual(guard._snapshot_summary("Traceback\nboom"), "Traceback | boom")

    def test_a_tail_says_how_many_lines_it_leaves_out(self):
        self.assertEqual(guard._tail("a\nb\nc\nd\ne"), "2 earlier line(s) not shown | c | d | e")
        self.assertEqual(guard._tail("a\n\nb"), "a | b")

    def test_status_keeps_enough_of_each_detail_and_marks_a_cut(self):
        long = guard._snapshot_summary(SNAP_OUT)
        state = {"quick": {"ran_at": "2026-12-27T11:08:07", "failed": ["page structure snapshots"],
                           "checks": [{"name": "page structure snapshots", "ok": False, "detail": long}]}}
        with tempfile.TemporaryDirectory() as tmp:
            f = Path(tmp) / "guard.json"
            f.write_text(json.dumps(state), encoding="utf-8")
            with mock.patch.object(guard, "STATE", f):
                msg = next(m for lvl, m in guard.problems() if "page structure" in m)
        self.assertIn("8 page type(s) changed", msg)
        self.assertIn("changes (45 lines)", msg)   # the last page type too, not only the first few

    def test_status_marks_a_detail_it_cuts(self):
        self.assertEqual(guard._clip("x" * 300, 260), "x" * 257 + "...")
        self.assertEqual(guard._clip("short", 260), "short")


class QuickSelfTest(unittest.TestCase):
    """H5 (2026-12-29): the quick self-test ran the whole unit suite in-process (about 155 s) under guard's 120 s limit, and guard
    then ran the same suite again as "rule tests", so the quick check always timed out. Guard now asks the self-test to leave them out."""

    def test_guard_runs_the_quick_self_test_without_the_unit_suite(self):
        name, _ = guard.checks("quick")[0]
        self.assertEqual(name, "self-test (quick)")
        with mock.patch.object(guard, "_run", return_value=(0, "", 1.0)) as run:
            guard.checks("quick")[0][1]()
        cmd = run.call_args[0][0]
        self.assertIn("--quick", cmd)
        self.assertIn("--no-rule-tests", cmd)
        self.assertTrue(any(c[0] == "rule tests" for c in guard.checks("quick")))   # the suite still runs once, as its own check

    def test_selftest_main_skips_rule_tests_only_when_asked(self):
        import selftest
        names = ["code", "js_css", "theme_and_style", "docs", "incremental", "skills", "requirements", "broad_excepts", "rule_tests",
                 "readiness_rules", "decision_watch", "search_index", "pull_logic", "repeats_rule", "tools", "data"]
        for argv, want in ((["--quick", "--no-rule-tests"], False), (["--quick"], True)):
            mocks = {n: mock.Mock() for n in names}
            with mock.patch.multiple(selftest, **mocks), mock.patch.object(selftest, "fails", []), mock.patch("builtins.print"):
                selftest.main(argv)
            self.assertEqual(mocks["rule_tests"].called, want, argv)
            self.assertTrue(mocks["code"].called)
            self.assertFalse(mocks["tools"].called)   # --quick still leaves the tool runs out


class JsdomDetail(unittest.TestCase):
    """L21: flows-check prints every step and ends with "errors: []"; the last three lines named no failing step on Health."""

    def test_a_jsdom_failure_in_the_middle_is_named(self):
        out = "\n".join([f"ok   step {i}" for i in range(40)] + ["FAIL save a task  no toast"] + [f"ok   step {i}" for i in range(40, 71)] + ["errors: []"])
        with mock.patch.object(guard, "_run", return_value=(1, out, 2.0)), mock.patch.object(guard.Path, "exists", return_value=True):
            name, fn = guard.jsdom_checks(["flows-check"])[0]
            ok, detail, _ = fn()
        self.assertFalse(ok)
        self.assertIn("FAIL save a task  no toast", detail)
        self.assertLessEqual(len(detail), 400)

    def test_console_errors_are_named_too(self):
        out = "ok   a\nok   b\nok   c\nok   d\nerrors: [\"console.error boom\"]"
        with mock.patch.object(guard, "_run", return_value=(1, out, 2.0)), mock.patch.object(guard.Path, "exists", return_value=True):
            ok, detail, _ = guard.jsdom_checks(["flows-check"])[0][1]()
        self.assertIn("console.error boom", detail)


RACER = """
import collections, sys
sys.path.insert(0, sys.argv[1])
import guard
guard.checks = lambda level: []
errs = collections.Counter()
for i in range(int(sys.argv[3])):
    try:
        guard.run(sys.argv[2])
    except Exception as e:
        errs[type(e).__name__] += 1
print(dict(errs))
"""


class Concurrent(unittest.TestCase):
    """S8: the site server's run and a run from chat are two processes. They shared one guard.tmp and did load-change-replace with no
    lock between processes: a probe of 300 runs each gave about 200 PermissionErrors per process and lost results."""

    def test_two_processes_keep_both_results(self):
        import os, subprocess
        tools = str(Path(guard.__file__).resolve().parent)
        with tempfile.TemporaryDirectory() as d:
            env = dict(os.environ, LOCALAPPDATA=d)
            procs = [subprocess.Popen([sys.executable, "-c", RACER, tools, lvl, "100"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                     for lvl in ("quick", "affected")]
            outs = [p.communicate(timeout=120) for p in procs]
            for out, err in outs:
                self.assertEqual(out.strip(), "{}", err[-500:])   # no run lost to an error
            state = json.loads((Path(d) / "Mantis" / "guard.json").read_text(encoding="utf-8"))
            self.assertIn("quick", state)
            self.assertIn("affected", state)
            self.assertEqual([p.name for p in (Path(d) / "Mantis").glob("*.tmp")], [])


if __name__ == "__main__":
    unittest.main()
