"""An old acceptance is not carried onto changed content, a changed verdict or another scanner version (tools/skillscan.py)."""
import sys; sys.dont_write_bytecode = True
import unittest
import skillscan as sk


class Carry(unittest.TestCase):
    OLD = {"fingerprint": "abc", "recommendation": "CAUTION", "version": sk.VERSION, "accepted": {"reason": "read it", "on": "2026-11-12"}}

    def test_kept_only_when_content_verdict_and_version_all_match(self):
        self.assertEqual(sk.carried_acceptance(self.OLD, "abc", "CAUTION"), self.OLD["accepted"])

    def test_dropped_when_the_files_changed(self):
        self.assertIsNone(sk.carried_acceptance(self.OLD, "def", "CAUTION"))

    def test_dropped_when_the_verdict_changed(self):
        self.assertIsNone(sk.carried_acceptance(self.OLD, "abc", "DO_NOT_INSTALL"))

    def test_dropped_when_another_scanner_version_made_the_acceptance(self):
        self.assertIsNone(sk.carried_acceptance({**self.OLD, "version": "0.0.1"}, "abc", "CAUTION"))

    def test_a_restored_ledger_whose_fingerprint_or_version_differs_is_not_ok(self):
        import tempfile, json, pathlib
        d = pathlib.Path(tempfile.mkdtemp()); (d / "SKILL.md").write_text("x", encoding="utf-8")
        for rec, want in (({"fingerprint": sk.fingerprint(d), "recommendation": "CAUTION", "version": sk.VERSION, "accepted": {"reason": "r"}}, "ok (accepted)"),
                          ({"fingerprint": "0" * 16, "recommendation": "CAUTION", "version": sk.VERSION, "accepted": {"reason": "r"}}, "changed"),
                          ({"fingerprint": sk.fingerprint(d), "recommendation": "CAUTION", "version": "0.0.1", "accepted": {"reason": "r"}}, "scanned with an older SkillSpector")):
            old_load, old_disc = sk.load, sk.discover
            sk.load = lambda rec=rec: {"s": rec}; sk.discover = lambda: {"s": ("project", d)}
            try:
                self.assertEqual(sk.status()[0]["state"], want)
            finally:
                sk.load, sk.discover = old_load, old_disc


if __name__ == "__main__":
    unittest.main()
