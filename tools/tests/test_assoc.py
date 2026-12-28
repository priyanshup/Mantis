"""How open questions relate to feature cards, and what the card summary claims about its sources (tools/knowledge/assoc.py, pagebuild/glance.py, frame.fresh).

The scenario that prompted these: the Atlas v2 migration question is linked to Distributor-led promotions and to Bulk stock upload only
because their cards share a source document. No card lists it, so it must not be shown as either card's own question."""
import sys, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.dont_write_bytecode = True
from knowledge import assoc

PROMO, BULK, ONB = "distributor-led-promotions", "bulk-stock-upload", "customer-onboarding"
MIG = {"id": "TEST-GAP-1", "topic": "When does the Atlas v2 migration start?", "features": [BULK, PROMO]}     # shared sources only
LISTED = {"id": "TEST-GAP-2", "topic": "Which promotions rules ship first?", "features": [PROMO]}               # the promotions card lists it
SOLE = {"id": "TEST-GAP-3", "topic": "Who signs off onboarding copy?", "features": [ONB]}                        # one card by source only
NONE = {"id": "TEST-GAP-4", "topic": "Is the glossary term right?", "features": []}
CARDS = [{"slug": PROMO, "open_gaps": ["TEST-GAP-2"]}, {"slug": BULK, "open_gaps": []}, {"slug": ONB}]
ITEMS = [MIG, LISTED, SOLE, NONE]


class Classify(unittest.TestCase):
    def setUp(self):
        self.gaps = assoc.card_gaps(CARDS)

    def test_a_question_a_card_lists_is_direct(self):
        r = assoc.classify(LISTED, self.gaps)
        self.assertEqual((r["kind"], r["slug"]), ("direct", PROMO))

    def test_two_cards_through_shared_sources_is_shared_not_direct(self):
        r = assoc.classify(MIG, self.gaps)
        self.assertEqual((r["kind"], r["slug"], r["features"]), ("shared", "", [BULK, PROMO]))

    def test_one_card_through_its_sources_is_not_promoted_to_direct(self):
        r = assoc.classify(SOLE, self.gaps)
        self.assertEqual((r["kind"], r["slug"]), ("source", ""))

    def test_no_card_is_general(self):
        self.assertEqual(assoc.classify(NONE, self.gaps)["kind"], "general")

    def test_direct_for_never_picks_the_migration_question_for_promotions(self):
        self.assertEqual([o["id"] for o in assoc.direct_for(PROMO, ITEMS, self.gaps)], ["TEST-GAP-2"])
        self.assertEqual(assoc.direct_for(BULK, ITEMS, self.gaps), [])
        self.assertEqual(assoc.direct_for(ONB, ITEMS, self.gaps), [])

    def test_when_a_card_does_list_it_only_that_card_owns_it(self):
        gaps = assoc.card_gaps([{"slug": BULK, "open_gaps": [MIG["id"]]}, {"slug": PROMO, "open_gaps": []}])
        self.assertEqual(assoc.direct_for(BULK, ITEMS, gaps), [MIG])
        self.assertEqual(assoc.direct_for(PROMO, ITEMS, gaps), [])

    def test_nothing_is_dropped(self):
        self.assertEqual(len(ITEMS), 4)
        self.assertEqual(sorted(assoc.classify(o, self.gaps)["kind"] for o in ITEMS), ["direct", "general", "shared", "source"])


class Summary(unittest.TestCase):
    def card(self, slug, gaps, new=0, docs=50):
        return {"slug": slug, "open_gaps": gaps, "new_docs": ["d"] * new, "docs": ["d"] * docs, "status_note": ""}

    def test_promotions_summary_does_not_show_the_migration_question_as_its_own(self):
        from pagebuild.glance import glance
        html = glance(self.card(PROMO, []), "In build", [MIG])
        self.assertNotIn("Atlas v2", html)
        self.assertNotIn("shared sources", html)   # the arithmetic is not the headline of the Overview
        from pagebuild.glance import evidence
        self.assertIn("1 only through shared sources", evidence(self.card(PROMO, []), [MIG]))   # it is on the Evidence tab, with its own number

    def test_a_listed_question_is_shown_and_shared_ones_are_only_counted(self):
        from pagebuild.glance import glance
        html = glance(self.card(PROMO, ["TEST-GAP-2"]), "In build", [LISTED, MIG])
        self.assertNotIn("First listed question", html)   # the first listed question is never promoted to a "next decision"
        self.assertNotIn("Which promotions rules ship first?", html)
        self.assertIn('<a href="#questions">1 linked to this card</a>, all listed by the card itself', html)   # the Questions tab's number, with a way in
        self.assertNotIn("Atlas v2", html)

    def test_no_questions_at_all_says_none_recorded(self):
        from pagebuild.glance import glance
        self.assertIn("None linked to this card", glance(self.card(PROMO, []), "In build", []))

    def test_source_wording_zero_new_does_not_claim_the_summary_is_complete(self):
        from pagebuild.frame import fresh
        html = fresh(self.card(PROMO, [], new=0, docs=50))
        self.assertIn("All 50 linked sources on the card source list", html)
        self.assertNotIn("Summary covers", html)
        self.assertIn("not a check that the summary cites each one", html)

    def test_source_wording_non_zero_new(self):
        from pagebuild.frame import fresh
        self.assertIn("3 linked sources not on the card source list", fresh(self.card(PROMO, [], new=3, docs=50)))
        self.assertIn("1 linked source not on the card source list", fresh(self.card(PROMO, [], new=1, docs=50)))


class Tiers(unittest.TestCase):
    """The card's overview and its Questions tab count the same three scopes: listed by the card, linked only to it through its sources, shared."""
    QS = [LISTED, {"id": "TEST-GAP-5", "topic": "Sole-feature question", "features": [PROMO]}, MIG]

    def test_listed_sole_and_shared_are_kept_apart_and_add_up(self):
        listed, sole, shared = assoc.tiers(PROMO, self.QS, {"TEST-GAP-2"})
        self.assertEqual(([o["id"] for o in listed], [o["id"] for o in sole], [o["id"] for o in shared]), (["TEST-GAP-2"], ["TEST-GAP-5"], ["TEST-GAP-1"]))
        self.assertEqual(len(listed) + len(sole) + len(shared), len(self.QS))

    def test_the_evidence_tab_names_the_scopes_the_questions_tab_counts(self):
        from pagebuild.glance import evidence
        html = evidence({"slug": PROMO, "open_gaps": ["TEST-GAP-2"], "docs": [], "new_docs": [], "status_note": ""}, self.QS)
        self.assertIn("2 linked to this card (1 listed by the card, 1 through its own sources)", html)   # the Questions tab's number first
        self.assertIn("1 more only through shared sources", html)   # a different category, named apart and never added in
        self.assertIn("none is assigned to you by this link", html)   # a link between a question and a card, not assigned work
        listed, sole, shared = assoc.tiers(PROMO, self.QS, {"TEST-GAP-2"})
        self.assertEqual((len(listed), len(sole), len(shared)), (1, 1, 1))   # the tab shows listed + sole as "linked to this card" and the shared ones apart


if __name__ == "__main__":
    unittest.main()
