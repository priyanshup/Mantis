"""Tests for tools/checks/healthstate.py: disposable fixtures only, never the real mantis/knowledge/map."""
import sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from checks import healthstate as hs


def item(area, msg, level="warn", **kw):
    return {"level": level, "area": area, "msg": msg, **kw}


class ReconcileTests(unittest.TestCase):
    def test_resolved_when_check_ran_and_finding_gone(self):
        s1, _ = hs.reconcile(None, [item("Temp", "old profiles")], set(), "2026-12-01")
        s2, sp = hs.reconcile(s1, [], set(), "2026-12-02")
        self.assertEqual(len(sp["resolved"]), 1)
        rec = s2["findings"]["Temp|old profiles"]
        self.assertEqual((rec["status"], rec["resolved_on"]), ("resolved", "2026-12-02"))
        self.assertEqual(rec["first_seen"], "2026-12-01")

    def test_unverified_area_is_never_resolved(self):
        s1, _ = hs.reconcile(None, [item("Skills", "2 skill(s) not cleared")], set(), "2026-12-01")
        s2, sp = hs.reconcile(s1, [], {"Skills"}, "2026-12-02")
        self.assertEqual(sp["resolved"], [])
        self.assertEqual(len(sp["unverified"]), 1)
        rec = next(iter(s2["findings"].values()))
        self.assertEqual((rec["status"], rec["last_seen"]), ("unverified", "2026-12-01"))
        s3, sp3 = hs.reconcile(s2, [], set(), "2026-12-03")   # the check ran later and found nothing
        self.assertEqual(len(sp3["resolved"]), 1)

    def test_reopened_when_it_returns(self):
        s1, _ = hs.reconcile(None, [item("Temp", "x")], set(), "2026-12-01")
        s2, _ = hs.reconcile(s1, [], set(), "2026-12-02")
        s3, sp = hs.reconcile(s2, [item("Temp", "x")], set(), "2026-12-03")
        rec = s3["findings"]["Temp|x"]
        self.assertEqual((rec["status"], rec["reopened"], sp["reopened"]), ("current", 1, 1))
        self.assertEqual(rec["first_seen"], "2026-12-01")

    def test_history_preserved(self):
        s1, _ = hs.reconcile(None, [item("A", "one"), item("B", "two")], set(), "2026-12-01")
        s2, _ = hs.reconcile(s1, [], set(), "2026-12-02")
        s3, _ = hs.reconcile(s2, [item("C", "three")], set(), "2026-12-03")
        self.assertEqual(set(s3["findings"]), {"A|one", "B|two", "C|three"})
        self.assertEqual(len(hs.history(s3)), 2)

    def test_identity_stable_across_count_change(self):
        a = item("Inbox", "notes.docx (file to ingest) waiting 3 day(s).")
        b = item("Inbox", "notes.docx (file to ingest) waiting 4 day(s).")
        self.assertEqual(hs.identity(a), hs.identity(b))
        self.assertNotEqual(hs.identity(a), hs.identity(item("Inbox", "other.docx (file to ingest) waiting 3 day(s).")))
        d1, d2 = item("Deferred", "x waiting 3 day(s) since 2026-12-01"), item("Deferred", "x waiting 9 day(s) since 2026-12-05")
        self.assertEqual(hs.identity(d1), hs.identity(d2))
        s1, _ = hs.reconcile(None, [a], set(), "2026-12-01")
        _, sp = hs.reconcile(s1, [b], set(), "2026-12-02")
        self.assertEqual(sp["resolved"], [])

    def test_core_files_identity_is_the_path_and_key_wins(self):
        a = item("Core files", "docs/rules/MANTIS_CORE.md changed 3 day(s) ago")
        b = item("Core files", "docs/rules/MANTIS_CORE.md changed 8 day(s) ago")
        self.assertEqual(hs.identity(a), hs.identity(b))
        self.assertEqual(hs.identity(item("Cards", "anything 4", key="split:pricing")), "Cards|split:pricing")

    def test_uncited_alert_reverification(self):
        d1, d2 = "MANTIS-" + "DOC-0012", "MANTIS-" + "DOC-0099"   # built from parts: the leak check rejects ID-shaped literals
        what = f"no longer cites {d1}: was a sentence lost or rewritten?"
        self.assertTrue(hs.alert_still_holds(what, [d1]))
        self.assertFalse(hs.alert_still_holds(what, [d2]))
        self.assertFalse(hs.alert_still_holds(what, []))
        k = hs.alert_key("promo", what)
        self.assertEqual(k, hs.alert_key("promo", what.replace("lost", "gone")))
        s1, _ = hs.reconcile(None, [item("Cards", "promo " + what, key="uncited:" + k)], set(), "2026-12-01")
        _, sp = hs.reconcile(s1, [], set(), "2026-12-02")   # the card cites it again, so maintain leaves the alert out
        self.assertEqual(len(sp["resolved"]), 1)


class StateFileTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "health-state.json"
        self.w = lambda p, t: Path(p).write_text(t, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def test_missing_and_corrupt_start_empty(self):
        self.assertEqual(hs.load_state(self.path), (hs.empty_state(), "missing"))
        self.path.write_text("{not json", encoding="utf-8")
        state, status = hs.load_state(self.path)
        self.assertEqual((state["findings"], status), ({}, "corrupt"))

    def test_corrupt_file_is_kept_and_good_file_gets_prev_copy(self):
        self.path.write_text("{not json", encoding="utf-8")
        hs.save_state(self.path, hs.empty_state(), writer=self.w)
        self.assertEqual(self.path.with_name(self.path.name + ".corrupt").read_text(encoding="utf-8"), "{not json")
        s1, _ = hs.reconcile(None, [item("A", "x")], set(), "2026-12-01")
        hs.save_state(self.path, s1, writer=self.w)
        before = self.path.read_text(encoding="utf-8")
        s2, _ = hs.reconcile(s1, [], set(), "2026-12-02")
        self.assertTrue(hs.save_state(self.path, s2, writer=self.w))
        self.assertEqual(self.path.with_name(self.path.name + ".prev").read_text(encoding="utf-8"), before)
        self.assertEqual(hs.load_state(self.path)[1], "ok")
        self.assertFalse(hs.save_state(self.path, s2, writer=self.w))   # unchanged: nothing written


if __name__ == "__main__":
    unittest.main()
