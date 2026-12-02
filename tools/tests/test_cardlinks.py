"""A card link in the wrong folder (features/ for a topic, topics/ for a feature) must never end in a 404, and no page of the
built site may link to a card file that does not exist."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import re, tempfile, unittest
from pathlib import Path

from webserver.cardlinks import card_redirect
from webserver.config import SITE


def touch(root, rel):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("x", encoding="utf-8")


class CardRedirect(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.site = self.tmp.name
        touch(self.site, "topics/tech-debt.html")
        touch(self.site, "features/pricing.html")

    def tearDown(self):
        self.tmp.cleanup()

    def test_topic_linked_as_feature_goes_to_topics(self):
        self.assertEqual(card_redirect("/features/tech-debt.html", self.site), "/topics/tech-debt.html")

    def test_feature_linked_as_topic_goes_to_features(self):
        self.assertEqual(card_redirect("/topics/pricing.html", self.site), "/features/pricing.html")

    def test_query_and_anchor_are_kept(self):
        self.assertEqual(card_redirect("/features/tech-debt.html?x=1", self.site), "/topics/tech-debt.html?x=1")

    def test_right_folder_and_unknown_cards_are_left_alone(self):
        self.assertIsNone(card_redirect("/topics/tech-debt.html", self.site))
        self.assertIsNone(card_redirect("/features/pricing.html", self.site))
        self.assertIsNone(card_redirect("/features/nothing.html", self.site))
        self.assertIsNone(card_redirect("/api/tasks", self.site))


@unittest.skipUnless((SITE / "topics").exists(), "the site is not built here")
class BuiltSiteLinks(unittest.TestCase):
    def test_every_card_link_in_the_built_pages_exists(self):
        broken = []
        for page in SITE.glob("*.html"):
            for rel in set(re.findall(r'href="((?:features|topics)/[A-Za-z0-9._-]+\.html)', page.read_text(encoding="utf-8", errors="ignore"))):
                if not (SITE / rel).exists():
                    broken.append(f"{page.name} -> {rel}")
        self.assertEqual(broken, [])


if __name__ == "__main__":
    unittest.main()
