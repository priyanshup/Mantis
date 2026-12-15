"""What the Ask box's pack carries and what it tells the owner (2026-12-14): the matching part of a long passage, no pretence of a full
document, and an honest note with what is missing when the passages were not enough."""
import sys; sys.dont_write_bytecode = True
import unittest

import ask



class ExcerptTests(unittest.TestCase):
    def test_short_passage_is_unchanged(self):
        self.assertEqual(ask.excerpt("A short passage about prices.", ["price"]), "A short passage about prices.")

    def test_long_passage_keeps_the_matching_part_and_marks_the_cut(self):
        text = ("filler " * 300) + "The competition rule sits here." + (" filler" * 300)
        out = ask.excerpt(text, ["compe"])
        self.assertIn("competition rule", out)   # the old first-700-characters cut would have dropped it
        self.assertTrue(out.startswith("…") and out.endswith("…"))
        self.assertLessEqual(len(out), ask.EXCERPT + 8)

    def test_no_match_falls_back_to_the_start_with_a_cut_mark(self):
        out = ask.excerpt("word " * 400, ["zzzzz"])
        self.assertTrue(out.endswith("…") and not out.startswith("…"))


class StemTests(unittest.TestCase):
    def test_stems_are_distinct_and_skip_short_words(self):
        self.assertEqual(ask.stems(["influencing", "prices", "sale", "law"]), ["influ", "pric", "sale"])   # "pric" matches price, prices and pricing


class PackNoteTests(unittest.TestCase):
    PACK = ('=== CARD LINES ===\n[pricing] a card line\n[customer-groups] another\n=== SOURCE PASSAGES ===\n[MANTIS-DOC-0001 "A"] x\n'
            '[MANTIS-DOC-0001 "A"] y\n[MANTIS-DOC-9002 "B"] z\n=== OPEN QUESTIONS ===\nMANTIS-GAP-001 [Open]: q')

    def test_counts_what_the_pack_holds_and_says_no_full_document(self):
        note = ask.pack_note(self.PACK, True, [], "Strong: two sources")
        self.assertIn("3 short excerpt(s) from 2 document(s), 2 card line(s), open questions", note)
        self.assertIn("no full document was opened", note)
        self.assertNotIn("Dig deeper", note)

    def test_not_enough_names_what_is_missing_and_does_not_claim_dig_deeper_ran(self):
        note = ask.pack_note(self.PACK, False, ["the legal text", "who decided it"])
        self.assertIn("Missing: the legal text; who decided it", note)
        self.assertIn("Dig deeper would", note)
        self.assertIn("has not been run", note)

    def test_weak_evidence_offers_dig_deeper_even_when_enough(self):
        note = ask.pack_note(self.PACK, True, [], "Weak: one summary")
        self.assertIn("The evidence is weak", note)
        self.assertIn("has not been run", note)


class UnmatchedWordsTests(unittest.TestCase):
    def test_unmatched_words_are_a_hint_not_a_verdict(self):
        import inspect
        src = inspect.getsource(ask.evidence)
        self.assertIn("a search hint only", src)
        self.assertNotIn("cannot answer", src)
        self.assertIn("a search hint", ask.ONE_STEP)
        self.assertNotIn('set "enough" to false.', ask.ONE_STEP.split("Judge")[0])   # no rule that unmatched words force "not enough"


class CachedAnswerTests(unittest.TestCase):
    def test_reused_answer_recounts_the_note_from_the_pack_and_calls_no_model(self):
        import hashlib, json, tempfile
        from pathlib import Path
        from unittest import mock
        pack = 'x\n=== SOURCE PASSAGES ===\n[MANTIS-DOC-0001 "A"] x\n'
        key = hashlib.sha1(pack.encode("utf-8")).hexdigest()[:16]
        brief = {"title": "Is it allowed?", "evidence_key": key, "enough": False,
                 "sections": [{"name": "Answer", "bullets": [{"text": "Partly.", "detail": "Weak: one source", "source": ""}]},
                              {"name": "Not known", "bullets": [{"text": "the statute", "detail": "", "source": ""}]}]}
        with tempfile.TemporaryDirectory() as d:
            Path(d, "2026-12-14-000000-answer.json").write_text(json.dumps(brief), encoding="utf-8")
            with mock.patch.object(ask, "BRIEFS", Path(d)), mock.patch.object(ask, "evidence", return_value=pack), \
                 mock.patch("support.run_model_text", side_effect=AssertionError("no model call on a cached answer")):
                r = ask.answer("Is it allowed?")
        self.assertTrue(r["reused"])
        self.assertIn("1 short excerpt(s) from 1 document(s)", r["summary"])
        self.assertIn("Missing: the statute", r["summary"])
        self.assertIn("has not been run", r["summary"])


if __name__ == "__main__":
    unittest.main()
