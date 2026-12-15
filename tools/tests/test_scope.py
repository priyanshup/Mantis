"""Market scope in retrieval (tools/scope.py, search.py, ask.py). Synthetic markets and documents only; a temporary index and
a temporary markets file stand in, so nothing real is read."""
import sys; sys.dont_write_bytecode = True
import json, os, tempfile, unittest
from pathlib import Path

import scope, search, ask

PFX = "MANTIS-" + "DOC-"   # built here so no knowledge ID appears as a literal

MARKETS = {"markets": {"Alpha": ["alphan"], "Beta": [], "Gamma": []}}
TEXT = "Distributors approve orders with the credit limit rule before the order is released to the warehouse."


def digest(n, region, extra=""):
    return f'---\noriginal_title: "Doc {n}"\nregion: {region}\n{extra}---\n## Summary\n\n{TEXT} Variant {n}.\n'


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        self.m = d / "mantis"
        (self.m / "02_digests").mkdir(parents=True)
        (self.m / "knowledge" / "features").mkdir(parents=True)
        docs = {1: digest(1, "Alpha"), 2: digest(2, "Beta"), 3: digest(3, "Global"), 4: digest(4, "Global (shared backend)"),
                5: digest(5, "free text", "scope: [Beta]\n"), 6: digest(6, "Alpha, Beta"), 7: digest(7, "free text", "scope: mystery\n"), 8: digest(8, "Alpha")}
        for n, t in docs.items():
            (self.m / "02_digests" / f"{PFX}900{n}.md").write_text(t, encoding="utf-8")
        cfgfile = d / "markets.json"
        cfgfile.write_text(json.dumps(MARKETS), encoding="utf-8")
        self.old = (search.M, search.K, os.environ.get("MANTIS_MARKETS_FILE"))
        search.M, search.K = self.m, self.m / "knowledge"
        os.environ["MANTIS_MARKETS_FILE"] = str(cfgfile)
        self.addCleanup(self.restore)
        self.con = search.connect(d / "s.db")
        self.addCleanup(self.con.close)
        search.update(self.con)
        self.cfg = scope.load()

    def restore(self):
        search.M, search.K = self.old[0], self.old[1]
        if self.old[2] is None:
            os.environ.pop("MANTIS_MARKETS_FILE", None)
        else:
            os.environ["MANTIS_MARKETS_FILE"] = self.old[2]

    def ranked_off(self, question):
        os.environ["MANTIS_MARKETS_FILE"] = str(Path(self.tmp.name) / "absent.json")
        try:
            return self.ranked(question)
        finally:
            os.environ["MANTIS_MARKETS_FILE"] = str(Path(self.tmp.name) / "markets.json")

    def doc(self, n):
        return f"{PFX}900{n}"

    def ranked(self, question):
        picked, *_ = search.search(question, ask.expand(question), n_passages=8, per_doc=1, con=self.con)
        return [d for d, _, _ in picked]


class Interpretation(Fixture):
    def test_only_exact_known_values_get_a_scope(self):
        got = {n: scope.doc_scope(r, f, self.cfg)[0] for n, (r, f) in {1: ("Alpha", None), 3: ("Global", None), 4: ("Global (shared backend)", None),
                                                                      5: ("free text", ["Beta"]), 7: ("free text", "mystery")}.items()}
        self.assertEqual(got, {1: "known", 3: "known", 4: "unknown", 5: "known", 7: "unknown"})

    def test_the_scope_field_wins_over_region(self):
        self.assertEqual(scope.doc_scope("Alpha", ["Beta"], self.cfg)[1], {"Beta"})

    def test_an_alias_and_a_list_are_read(self):
        self.assertEqual(scope.doc_scope("Alphan; Beta", None, self.cfg)[1], {"Alpha", "Beta"})

    def test_no_markets_file_means_scope_is_off(self):
        os.environ["MANTIS_MARKETS_FILE"] = str(Path(self.tmp.name) / "absent.json")
        self.assertIsNone(scope.load())

    def test_question_markets_and_cross_market_wording(self):
        self.assertEqual(scope.question_markets("orders in the alphan market", self.cfg), ["Alpha"])
        self.assertEqual(scope.question_markets("what is Alphabet doing", self.cfg), [])   # whole words only
        self.assertFalse(scope.is_cross("credit limits in Alpha", ["Alpha"]))
        self.assertTrue(scope.is_cross("compare credit limits in Alpha", ["Alpha"]))
        self.assertTrue(scope.is_cross("credit limits in Alpha and Beta", ["Alpha", "Beta"]))


class Retrieval(Fixture):
    QUESTION = "How do distributors approve orders with the credit limit rule in Alpha?"

    def test_the_index_keeps_what_each_digest_records(self):
        rows = dict((d, (r, s)) for d, r, s in self.con.execute("SELECT doc, region, scope FROM docscope"))
        self.assertEqual(rows[self.doc(5)], ("free text", '["Beta"]'))
        self.assertEqual(rows[self.doc(1)], ("Alpha", ""))

    def test_correct_market_ranks_before_other_market(self):
        off = self.ranked_off(self.QUESTION)
        self.assertLess(off.index(self.doc(2)), off.index(self.doc(8)), "precondition: without scope the other market ranks first")
        order = self.ranked(self.QUESTION)
        for late in (1, 8):
            for other in (2, 5):
                self.assertLess(order.index(self.doc(late)), order.index(self.doc(other)), (late, other))

    def test_other_market_is_demoted_not_dropped(self):
        order = self.ranked(self.QUESTION)
        self.assertIn(self.doc(2), order)
        self.assertIn(self.doc(5), order)

    def test_shared_unknown_and_multi_market_are_not_demoted(self):
        order = self.ranked(self.QUESTION)
        other = max(order.index(self.doc(2)), order.index(self.doc(5)))
        for n in (3, 4, 6, 7):   # shared, free-text region, Alpha+Beta, unrecognised scope value
            self.assertLess(order.index(self.doc(n)), other, n)

    def test_cross_market_question_changes_nothing(self):
        q = "Compare how distributors approve orders with the credit limit rule across Alpha and Beta"
        self.assertEqual(self.ranked(q), self.ranked_off(q))

    def test_question_naming_no_market_changes_nothing(self):
        q = "How do distributors approve orders with the credit limit rule?"
        self.assertEqual(self.ranked(q), self.ranked_off(q))

    def test_scope_off_gives_the_unscoped_order(self):
        os.environ["MANTIS_MARKETS_FILE"] = str(Path(self.tmp.name) / "absent.json")
        marks, note = ask.scope_marks(self.con, self.QUESTION, [(self.doc(2), "t", "x")])
        self.assertEqual((marks, note), ({}, ""))

    def test_the_pack_marks_other_and_unrecorded_sources_and_says_why(self):
        picked = [(self.doc(n), "t", "x") for n in (1, 2, 3, 4, 5)]
        marks, note = ask.scope_marks(self.con, self.QUESTION, picked)
        self.assertEqual(marks[self.doc(2)], " (other market: Beta)")
        self.assertEqual(marks[self.doc(5)], " (other market: Beta)")
        self.assertEqual(marks[self.doc(4)], " (market not recorded)")
        self.assertNotIn(self.doc(1), marks)
        self.assertNotIn(self.doc(3), marks)
        self.assertIn("The question names Alpha", note)

    def test_a_cross_market_pack_has_no_marks(self):
        self.assertEqual(ask.scope_marks(self.con, "Compare credit limits in Alpha and Beta", [(self.doc(2), "t", "x")]), ({}, ""))

    def test_editing_only_the_scope_line_is_picked_up(self):
        p = self.m / "02_digests" / (self.doc(1) + ".md")
        p.write_text(p.read_text(encoding="utf-8").replace("region: Alpha", "region: Alpha\nscope: [Gamma]"), encoding="utf-8")
        self.assertEqual(search.update(self.con)[0], 1)
        self.assertEqual(search.doc_scopes(self.con, [self.doc(1)], self.cfg)[self.doc(1)][1], {"Gamma"})

    def test_a_document_missing_from_the_index_is_unknown(self):
        self.assertEqual(search.doc_scopes(self.con, [PFX + "9999"], self.cfg)[PFX + "9999"][0], "unknown")


if __name__ == "__main__":
    unittest.main()
