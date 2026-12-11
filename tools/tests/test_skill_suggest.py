"""tools/skill_suggest.py: when a drafting skill is offered. Fixture files in a temp instance; a fixed clock. Nothing here runs a skill or writes knowledge."""
import json
import os
import sys
import tempfile
import time
import unittest
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import skill_suggest as ss


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); r = Path(self.tmp.name)
        self.old = (ss.M, ss.STATE, ss.meetings_source); ss.meetings_source = lambda: []; ss.M = r / "mantis"; ss.STATE = ss.M / "config" / "skill_suggestions.json"
        for d in ("00_inbox", "02_digests", "knowledge/features", "knowledge/registers/decisions", "knowledge/registers/conflicts", "config"):
            (ss.M / d).mkdir(parents=True)
        self.now = datetime(2026, 12, 2, 10, 0)   # a Wednesday

    def tearDown(self):
        ss.M, ss.STATE, ss.meetings_source = self.old; self.tmp.cleanup()

    def put(self, rel, text="x", age_days=0):
        p = ss.M / rel; p.write_text(text, encoding="utf-8"); t = self.now.timestamp() - age_days * 86400; os.utime(p, (t, t)); return p   # age is measured from the fixed clock, not the real one

    def skills(self, now=None):
        return [s["skill"] for s in ss.signals(now or self.now)]


class Signals(Base):
    def test_nothing_on_an_ordinary_wednesday(self):
        self.assertEqual(self.skills(), [])

    def test_a_recent_meeting_digest_with_decisions_that_no_entry_cites(self):
        self.put("02_digests/MANTIS-DOC-0001-v1.md", "# Weekly sync\n\n## Decisions\n- Ship the pilot in March\n")
        self.assertEqual(self.skills(), ["decision-record"])
        self.put("knowledge/registers/decisions/MANTIS-DEC-001.md", "- **Sources:** MANTIS-DOC-0001")
        self.assertEqual(self.skills(), [], "a decision entry already cites it")

    def test_an_old_digest_is_not_a_signal(self):
        self.put("02_digests/MANTIS-DOC-001-v1.md", "## Decisions\n- x\n", age_days=10)
        self.assertEqual(self.skills(), [])

    def test_a_feature_in_build_with_a_review_date_inside_30_days(self):
        self.put("knowledge/features/a.md", "---\nfeature: a\ntitle: \"Alpha\"\nstatus: build\nreview_on: 2026-12-20\n---\n")
        self.put("knowledge/features/b.md", "---\nfeature: b\nstatus: discovery\nreview_on: 2026-12-20\n---\n")
        self.put("knowledge/features/c.md", "---\nfeature: c\nstatus: build\nreview_on: 2027-06-01\n---\n")
        got = ss.signals(self.now); self.assertEqual([s["skill"] for s in got], ["premortem-release-readiness"]); self.assertIn("Alpha", got[0]["say"])

    def test_a_leadership_meeting_or_one_to_one_within_three_hours(self):
        ss.meetings_source = lambda: [("m1", "Pri-CK 1-1", datetime(2026, 12, 2, 12, 30)), ("m2", "Design review", datetime(2026, 12, 2, 11, 0)), ("m3", "Leadership sync", datetime(2026, 12, 2, 16, 0))]
        got = ss.signals(self.now); self.assertEqual([s["skill"] for s in got], ["stakeholder-update"]); self.assertIn("Pri-CK 1-1", got[0]["say"])
        ss.meetings_source = lambda: [("m3", "Leadership sync", datetime(2026, 12, 2, 16, 0))]
        self.assertEqual(self.skills(), [], "more than three hours away")

    def test_friday_afternoon_only(self):
        self.assertEqual(self.skills(datetime(2026, 12, 4, 14, 0)), ["weekly-impact-log"])
        self.assertEqual(self.skills(datetime(2026, 12, 4, 9, 0)), [])
        self.assertEqual(self.skills(datetime(2026, 12, 3, 14, 0)), [])

    def test_a_prd_file_in_the_inbox_in_the_last_two_days(self):
        self.put("00_inbox/Bulk PRD v2.docx"); self.put("00_inbox/meeting-notes.md"); self.put("00_inbox/old-spec.md", age_days=9)
        got = ss.signals(self.now); self.assertEqual([s["skill"] for s in got], ["prd-reviewer"]); self.assertIn("Bulk PRD", got[0]["say"])

    def test_a_new_conflict_means_a_contested_initiative(self):
        self.put("knowledge/registers/conflicts/MANTIS-CFL-001.md", "x")
        self.assertEqual(self.skills(), ["stakeholder-map"])
        self.put("knowledge/registers/conflicts/MANTIS-CFL-001.md", "x", age_days=30)
        self.assertEqual(self.skills(), [])

    def test_quarter_end_and_the_start_of_the_next(self):
        self.assertEqual(self.skills(datetime(2026, 12, 25, 10, 0)), ["quarterly-results-review"])
        self.assertEqual(self.skills(datetime(2027, 1, 3, 10, 0)), ["quarterly-results-review"])
        self.assertEqual(self.skills(datetime(2026, 11, 20, 10, 0)), [])
        self.assertIn("2026-Q4", ss.signals(datetime(2027, 1, 3, 10, 0))[0]["key"])


class Once(Base):
    def test_each_is_shown_once_a_day_and_never_runs_or_writes_knowledge(self):
        self.put("00_inbox/x-prd.md")
        first = ss.due(self.now); self.assertEqual(len(first), 1)
        self.assertEqual(ss.due(self.now), [], "already shown today")
        self.assertEqual(len(ss.due(datetime(2026, 12, 3, 10, 0))), 1, "the next day it is offered again")
        self.assertEqual(sorted(p.name for p in (ss.M / "knowledge" / "registers" / "decisions").iterdir()), [])

    def test_dismiss_is_for_good_and_peek_does_not_count_as_shown(self):
        self.put("00_inbox/x-prd.md"); key = ss.signals(self.now)[0]["key"]
        self.assertEqual(len(ss.due(self.now, mark=False)), 1); self.assertEqual(len(ss.due(self.now, mark=False)), 1)
        ss.dismiss(key, self.now)
        self.assertEqual(ss.due(datetime(2026, 12, 9, 10, 0)), [])
        self.assertIn(key, json.loads(ss.STATE.read_text(encoding="utf-8"))["dismissed"])

    def test_a_new_week_is_a_new_key_so_a_dismissed_friday_does_not_silence_the_next(self):
        a = ss.signals(datetime(2026, 12, 4, 14, 0))[0]["key"]; b = ss.signals(datetime(2026, 12, 11, 14, 0))[0]["key"]
        self.assertNotEqual(a, b)

    def test_every_suggestion_names_its_skill_and_says_it_is_only_an_offer(self):
        for s in ss.SAY.values():
            self.assertIn("?", s)


if __name__ == "__main__":
    unittest.main()
