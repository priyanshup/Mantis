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


if __name__ == "__main__":
    unittest.main()
