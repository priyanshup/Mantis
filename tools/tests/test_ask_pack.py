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


class LivePack(unittest.TestCase):
    """The pack built from a temporary index over temporary digests, cards and owner facts (bug hunt 2026-12-29, M7 and M13).
    Nothing real is read: search.M/K/DB and ask.M/K point at a temp folder."""
    D1, D2 = "MANTIS-" + "DOC-" + "9101", "MANTIS-" + "DOC-" + "9102"

    def setUp(self):
        import tempfile
        from pathlib import Path
        from unittest import mock
        import search
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        m = Path(self.tmp.name) / "mantis"
        k = m / "knowledge"
        for d in (m / "02_digests", k / "features", k / "topics", k / "map"):
            d.mkdir(parents=True)
        (m / "02_digests" / f"{self.D1}.md").write_text(
            "---\noriginal_title: Widget rules\ndocument_date: 2026-05-01\ngenerated_on: 2026-05-03\n---\n## Summary\n\n"
            "Widgets in the northern warehouse are painted blue before they are shipped to every distributor.\n", encoding="utf-8")
        (m / "02_digests" / f"{self.D2}.md").write_text(
            "---\noriginal_title: Widget notes\ngenerated_on: 2026-06-10\n---\n## Summary\n\n"
            "Widgets for the southern distributors are painted green, according to the newer warehouse notes.\n", encoding="utf-8")
        self.owner = k / "user_knowledge.md"
        self.m = m
        for obj, name, value in ((search, "M", m), (search, "K", k), (search, "DB", Path(self.tmp.name) / "s.db"), (ask, "M", m), (ask, "K", k)):
            p = mock.patch.object(obj, name, value)
            p.start()
            self.addCleanup(p.stop)

    def pack(self):
        return ask.evidence("What colour are widgets painted for distributors?")

    def test_each_passage_label_carries_its_document_date(self):   # M13
        pack = self.pack()
        self.assertIn(f'[{self.D1} "Widget rules"] (dated 2026-05-01)', pack)

    def test_a_source_with_no_document_date_says_processed(self):   # M13
        self.assertIn(f'[{self.D2} "Widget notes"] (processed 2026-06-10)', self.pack())

    def test_dates_do_not_change_the_saved_answer_key(self):   # M13, lead decision: no saved answer is invalidated
        import re
        pack = self.pack()
        plain = re.sub(r'(?m)^(\[MANTIS-DOC-\d{4} "[^\n]*?"\]) \((?:dated|processed) \d{4}-\d{2}-\d{2}\)', r"\1", pack)
        self.assertEqual(ask.evidence_key(pack), ask.evidence_key(plain))

    def test_owner_stated_facts_are_in_the_pack(self):   # M7
        self.owner.write_text("# User knowledge\n\nWhat the owner told Mantis.\n\n## Products\n\n"
                              "- **Widgets for distributors are painted orange from this year.** (user knowledge: 2026-12-01, [widgets])\n", encoding="utf-8")
        pack = self.pack()
        self.assertIn("=== OWNER-STATED FACTS", pack)
        self.assertIn("painted orange", pack)

    def test_owner_facts_do_not_change_which_passages_are_picked(self):   # M7: a separate index, so no saved answer moves
        import re
        before = re.findall(r"(?m)^\[(MANTIS-DOC-\d{4})", self.pack())
        self.owner.write_text("# User knowledge\n\n## Products\n\n- Widgets for distributors are painted orange; the blue and green rules are older.\n", encoding="utf-8")
        self.assertEqual(re.findall(r"(?m)^\[(MANTIS-DOC-\d{4})", self.pack()), before)


    def test_gather_lists_owner_facts_for_dig_deeper(self):   # M7: the chat and Dig deeper path
        import io, contextlib
        self.owner.write_text("# User knowledge\n\n## Products\n\n- Widgets for distributors are painted orange from this year on.\n", encoding="utf-8")
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            ask.gather("What colour are widgets painted for distributors?")
        self.assertIn("OWNER FACT", out.getvalue())
        self.assertIn("painted orange", out.getvalue())


if __name__ == "__main__":
    unittest.main()
