"""M6 (2026-12-29): a card-pass edit may not drop a citation the replaced text carried. Replacing a claim cited to one source with
another source's claim, and losing the first citation, silently resolved a conflict (core rule 2). Made-up card and sources, no model."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import unittest

from knowledge import cardpass_check as chk

A, B = "MANTIS" + "-DOC-0001", "MANTIS" + "-DOC-0002"   # built from parts so the test text holds no real-looking knowledge id
CARD = (f"---\ntitle: T\nsource_documents: [{A}]\n---\n\n## Summary\n\n"
        f"The pilot runs in three markets ({A}).\n\n<!-- GENERATED x -->\n")
SRC = {A: "---\n---\n## Summary\nThe pilot runs in three markets.\n",
       B: "---\n---\n## Summary\nThe pilot runs in five markets.\n"}


def check(new_text, cites):
    edit = {"section": "Summary", "old_text": f"The pilot runs in three markets ({A}).", "new_text": new_text, "cites": cites}
    return chk.check(edit, CARD, {A, B}, SRC.get, {})


class DroppedCitation(unittest.TestCase):
    def test_check_refuses_dropped_citation(self):
        ok, why, _ = check(f"The pilot runs in five markets ({B}).", [B])
        self.assertFalse(ok)
        self.assertIn(f"drops the citation of {A}", why)

    def test_check_allows_update_that_keeps_both_citations(self):
        ok, why, e = check(f"The pilot ran in three markets ({A}); it now runs in five ({B}).", [A, B])
        self.assertTrue(ok, why)
        self.assertIn(A, e["new_text"])

    def test_citing_the_old_source_again_counts_as_keeping_it(self):
        ok, why, e = check("The pilot still runs in three markets.", [A])   # the id is added back at the end by check()
        self.assertTrue(ok, why)
        self.assertIn(f"({A})", e["new_text"])


if __name__ == "__main__":
    unittest.main()
