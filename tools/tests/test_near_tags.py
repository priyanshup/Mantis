"""Near-miss tags (tools/knowledge/cards.py near_tags): a source a card misses only because its tag differs slightly is listed, never linked."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import unittest

from knowledge import cards


def card(slug, tags, linked=()):
    return {"slug": slug, "fm": {"match_topics": list(tags)}, "linked": list(linked)}


class NearTags(unittest.TestCase):
    def test_a_longer_tag_is_a_near_miss(self):
        got = cards.near_tags([card("widget-v2", ["widget-v2"])], {"DOC-1": {"topics": ["widget-v2-migration"]}})
        self.assertEqual(got, [{"slug": "widget-v2", "card_tag": "widget-v2", "doc_tag": "widget-v2-migration", "docs": ["DOC-1"]}])

    def test_an_exact_tag_or_a_linked_doc_is_not(self):
        self.assertEqual(cards.near_tags([card("a", ["widget-v2"])], {"DOC-1": {"topics": ["widget-v2"]}}), [])
        self.assertEqual(cards.near_tags([card("a", ["widget-v2"], ["DOC-1"])], {"DOC-1": {"topics": ["widget-v2-migration"]}}), [])

    def test_one_short_shared_word_is_not_near(self):
        self.assertFalse(cards._near("ui", "ui-kit"))
        self.assertFalse(cards._near("order-export", "order-import"))
        self.assertTrue(cards._near("gadget", "gadget-sdk"))

    def test_a_broader_source_tag_is_not_near(self):
        self.assertFalse(cards._near("api-design", "design"))

    def test_a_tag_another_card_matches_is_left_out(self):
        cs = [card("platform", ["widget"]), card("widget-v2", ["widget-v2"])]
        self.assertEqual(cards.near_tags(cs, {"DOC-1": {"topics": ["widget-v2"]}}), [])

    def test_same_words_but_one_is_near(self):
        self.assertTrue(cards._near("bulk-stock-upload", "bulk-stock-upload-ui"))
        self.assertTrue(cards._near("offline-order-sync", "offline-order-mode"))


if __name__ == "__main__":
    unittest.main()
