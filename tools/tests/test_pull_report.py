"""The pull report, the approval boundary and the unmapped-ticket review (tools/pullkit/report.py, approval.py, unmapped_review.py),
and that the optional skill scan is no longer called automatically. Nothing is fetched or written outside a temporary folder."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import tempfile, unittest
from pathlib import Path
from unittest import mock

from pullkit import approval, report, unmapped_review

TOOLS = Path(__file__).resolve().parent.parent


def brief(**kw):
    b = {"at": "2026-12-16T13:07", "since": "2026-12-10T14:16", "cards": [{"slug": "pricing", "title": "Pricing", "lines": ["Upload passed QA."], "digest": "MANTIS-DOC-0001", "tickets": ["ABC-1", "ABC-2"]}],
         "status_moves": ["x"], "formatting": [], "closed": [], "needs": [], "waiting": 3, "decisions": [], "next": [], "unmapped": 0}
    b.update(kw)
    return b


class Report(unittest.TestCase):
    def lines(self, b, maint=()):
        return report.render(b, lambda s: s, maint=list(maint), link=lambda k: k)

    def test_decisions_come_first_with_options_evidence_consequence_and_uncertainty(self):
        d = {"question": "Reject or skip?", "options": [{"label": "Reject", "evidence": "built that way", "consequence": "users fix the file"},
                                                         {"label": "Skip", "evidence": "open questions say so", "consequence": "silent data loss risk"}],
             "recommend": "Reject", "unsure": "no acceptance criteria", "source": ["ABC-9"]}
        text = "\n".join(self.lines(brief(decisions=[d])))
        self.assertLess(text.index("Decisions needing you"), text.index("What changed"))
        for s in ("built that way", "If chosen: users fix the file", "Recommended: Reject", "Uncertain: no acceptance criteria", "Source: ABC-9"):
            self.assertIn(s, text)

    def test_no_decisions_says_none_and_keeps_the_order_of_the_four_parts(self):
        text = "\n".join(self.lines(brief()))
        self.assertIn("None.", text)
        pos = [text.index(h) for h in ("1. Decisions", "2. What changed", "3. What happens next", "4. Maintenance")]
        self.assertEqual(pos, sorted(pos))

    def test_sources_are_shown_for_each_card_and_unchanged_things_are_not_repeated(self):
        text = "\n".join(self.lines(brief()))
        self.assertIn("digest MANTIS-DOC-0001", text)
        self.assertIn("ABC-1, ABC-2", text)
        self.assertEqual(text.count("Upload passed QA."), 1)

    def test_maintenance_is_apart_with_impact_and_urgency(self):
        m = [{"area": "Backup", "text": "no copy today", "impact": "no rollback", "when": "urgent"}]
        text = "\n".join(self.lines(brief(), m))
        self.assertGreater(text.index("no copy today"), text.index("4. Maintenance"))
        self.assertLess(text.index("Upload passed QA."), text.index("4. Maintenance"))
        self.assertIn("Impact: no rollback", text)
        self.assertIn("(urgent)", text)

    def test_unmapped_tickets_are_counted_once_not_added_to_the_waiting_line(self):
        text = "\n".join(self.lines(brief(unmapped=2, waiting=3)))
        self.assertIn("2 ticket(s) no card owns wait for you; not mapped or skipped", text)
        self.assertIn("1 other item(s) still wait", text)

    def test_an_old_brief_without_the_new_fields_still_prints(self):
        old = {"at": "a", "since": "b", "cards": [{"slug": "p", "title": "P", "lines": ["x"]}], "status_moves": [], "formatting": [], "closed": [], "needs": ["Old note"], "waiting": 0}
        text = "\n".join(self.lines(old))
        self.assertIn("Old note", text)

    def test_a_failing_check_is_listed_as_not_checked_not_dropped(self):
        with mock.patch.dict(sys.modules, {"corefresh": None}):
            m = report.maintenance()
        self.assertTrue(any(x["area"] == "Core files" and "not checked" in x["text"] for x in m))


class Approval(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(approval, "FILE", Path(self.tmp.name) / "a.json")
        p.start()
        self.addCleanup(p.stop)

    def test_digest_and_other_bare_words_are_not_approval(self):
        for w in ("digest", "pull", "pull the changes and digest", "yes", "ok", "go on", "Digest.", ""):
            self.assertFalse(approval.valid_words(w), w)
            with self.assertRaises(ValueError):
                approval.record(w, "r1", "t")

    def test_apply_in_the_owners_words_is_approval(self):
        for w in ("apply", "Apply all of it", "yes, approved"):
            self.assertTrue(approval.valid_words(w), w)

    def test_paused_pull_refuses_writes_until_approved_and_the_approval_belongs_to_one_pull(self):
        paused = {"paused_jobs": ["pull"]}
        with self.assertRaises(ValueError):
            approval.require("pull.py done", "r1", paused)
        approval.record("apply", "r1", "t")
        approval.require("pull.py done", "r1", paused)
        with self.assertRaises(ValueError):
            approval.require("pull.py done", "r2", paused)   # a later pull needs its own

    def test_not_paused_nothing_is_checked(self):
        approval.require("pull.py done", "r1", {"paused_jobs": []})


class Unmapped(unittest.TestCase):
    ENTRIES = [{"root": f"ABC-{i}", "summary": f"Item {i}", "type": "Feature", "keys": [f"ABC-{i * 100 + n}" for n in range(30 if i == 1 else 2)]} for i in range(1, 10)]
    IDX = {k: {"status": "To do", "type": "Task", "summary": "s", "updated": k} for e in ENTRIES for k in e["keys"]}

    def run_it(self, fn, *a):
        out = []
        with mock.patch.object(unmapped_review, "suggestions", return_value={}):
            rc = fn(*a, out=out.append)
        return rc, "\n".join(out)

    def test_items_come_in_groups_and_the_next_page_is_named(self):
        _, text = self.run_it(unmapped_review.overview, self.ENTRIES, self.IDX, 1)
        self.assertEqual(text.count("Tickets: python tools/pull.py unmapped"), unmapped_review.GROUP_SIZE)
        self.assertIn("Page 1 of 3", text)
        self.assertIn("--page 2", text)
        self.assertIn("Nothing here is mapped or skipped", text)

    def test_one_items_tickets_page_and_last_page_has_no_next(self):
        _, p1 = self.run_it(unmapped_review.one, self.ENTRIES, "ABC-1", self.IDX, 1)
        self.assertIn("page 1 of 3", p1)
        self.assertIn("--page 2", p1)
        _, p3 = self.run_it(unmapped_review.one, self.ENTRIES, "ABC-1", self.IDX, 3)
        self.assertNotIn("Next page", p3)

    def test_an_unknown_item_is_reported_not_guessed(self):
        rc, text = self.run_it(unmapped_review.one, self.ENTRIES, "NOPE-1", self.IDX, 1)
        self.assertEqual(rc, 1)
        self.assertIn("not waiting", text)

    def test_the_review_module_never_maps_or_skips(self):
        src = (TOOLS / "pullkit" / "unmapped_review.py").read_text(encoding="utf-8")
        for call in ("map_ticket", "cmd_skip", "save_config", "mark_digested"):
            self.assertNotIn(call, src.split('"""', 2)[2])


class SkillScanIsNotAutomatic(unittest.TestCase):
    def test_no_automatic_caller_reads_the_skill_scan(self):
        for name in ("session_start.py", "maintain.py", "selftest.py", "thinking.py", "build_map.py"):
            src = (TOOLS / name).read_text(encoding="utf-8")
            code = [l for l in src.splitlines() if "skillscan" in l and not l.strip().startswith(("#", '"""')) and "optional" not in l.lower()]
            self.assertEqual(code, [], f"{name} still calls the skill scan: {code}")

    def test_the_scanner_stays_available_by_hand(self):
        self.assertTrue((TOOLS / "skillscan.py").exists())
        self.assertIn("Optional, manual", (TOOLS / "skillscan.py").read_text(encoding="utf-8")[:200])


if __name__ == "__main__":
    unittest.main()
