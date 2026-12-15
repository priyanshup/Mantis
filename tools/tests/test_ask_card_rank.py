"""Card ranking in ask.collect: a long card that is the real subject must not lose to a short, barely related card (Q1, 2026-12-03)."""
import sys; sys.dont_write_bytecode = True
import unittest
from unittest import mock

import ask


def cards():
    long_text = " ".join(["Promotions"] * 3 + ["distributor promotions target success"] * 6 + ["filler word"] * 2500)
    short_text = "Problem library distributor promotions success target scoping pages " + " ".join(["scoping"] * 8)
    return {"promotions": {"title": "Promotions", "curated": long_text, "text": long_text},
            "problem-library": {"title": "Problem library", "curated": short_text, "text": short_text}}


class CardRankTests(unittest.TestCase):
    def test_long_subject_card_beats_short_related_card(self):
        items = cards()
        q = ask.words("What is the success target for distributor promotions?")
        old = [s for _, s in ask.bm25(q, items)]
        new = [s for _, s in ask.bm25(q, items, b=ask.CARD_B)]
        self.assertEqual(old[0], "problem-library")   # the defect: the short card won at the usual setting
        self.assertEqual(new[0], "promotions")
        self.assertLess(ask.CARD_B, 0.75)
        self.assertEqual(len(old), len(new))

    def test_collect_uses_the_card_setting_and_leaves_sources_alone(self):
        seen = []
        real = ask.bm25

        def spy(query, items, k1=1.4, b=0.75):
            seen.append((b, bool(items) and "curated" in next(iter(items.values()))))
            return real(query, items, k1=k1, b=b)

        with mock.patch.object(ask, "cards", cards), mock.patch.object(ask, "docs", lambda: {}), mock.patch.object(ask, "bm25", spy):
            ask.collect("What is the success target for distributor promotions?", legacy=True)
        self.assertIn((ask.CARD_B, True), seen)       # cards
        self.assertIn((0.75, False), seen)            # sources keep the usual setting

    def test_the_default_path_keeps_the_card_setting_and_ranks_sources_by_the_index_not_the_summary_scan(self):
        seen = []
        real = ask.bm25

        def spy(query, items, k1=1.4, b=0.75):
            seen.append((b, bool(items) and "curated" in next(iter(items.values()))))
            return real(query, items, k1=k1, b=b)

        with mock.patch.object(ask, "cards", cards), mock.patch.object(ask, "bm25", spy), \
             mock.patch.object(ask, "docs", side_effect=AssertionError("summary scan used")), \
             mock.patch.object(ask, "indexed_sources", return_value=([], "")):
            e = ask.collect("What is the success target for distributor promotions?")
        self.assertIn((ask.CARD_B, True), seen)          # cards keep their length setting
        self.assertNotIn((0.75, False), seen)            # no source is ranked from summaries
        self.assertEqual(e["top_c"][0][1], "promotions")


if __name__ == "__main__":
    unittest.main()
