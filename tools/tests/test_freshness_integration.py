"""Freshness end to end on a disposable root: a changed source flags its card; Health and the session line show it; a build does not clear it."""
import sys; sys.dont_write_bytecode = True
import unittest

import freshness, maintain
from tests.test_freshness import Base, D1


class TestIntegration(Base):
    def health(self):
        items, skipped = [], []
        maintain.freshness_health(lambda lvl, area, msg, key=None, **x: items.append((lvl, key, msg, x.get("link"))),
                                  lambda area, msg: skipped.append(msg), root=self.root)
        return items, skipped

    def test_changed_source_reaches_health_and_session_and_stays_until_reviewed(self):
        self.world()
        self.check()                                    # first run baselines
        self.digest(D1, "Source one now says something else entirely.")
        items, skipped = self.health()
        self.assertEqual(skipped, [])
        todo = [i for i in items if i[0] == "todo"]
        self.assertEqual(len(todo), 1)
        self.assertEqual(todo[0][1], "freshness:card:alpha")
        self.assertIn("freshness.py review card:alpha", todo[0][2])
        self.assertTrue(todo[0][3])                     # a link
        self.assertEqual(len(freshness.problems(self.root)), 1)   # one session line, not one per finding
        self.assertEqual(len([i for i in self.health()[0] if i[0] == "todo"]), 1)   # a second build does not clear or duplicate it
        freshness.review("card:alpha", "no_change", self.root, today="2026-12-01")
        self.assertEqual([i for i in self.health()[0] if i[0] == "todo"], [])
        self.assertEqual(freshness.problems(self.root), [])

    def test_core_findings_are_left_to_corefresh(self):
        self.world(); self.check()
        items, _ = self.health()
        self.assertEqual([i for i in items if i[0] == "todo"], [])


    def test_first_run_is_not_called_reviewed_and_unknown_related_is_a_gap(self):
        self.world()
        self.card("gamma", "# Gamma\nSame topic as alpha.", [], extra="related_cards: [no-such-card]\n")
        r = self.check()
        self.assertGreaterEqual(r["unassessed"], 1)
        self.assertTrue(any("no-such-card" in g for g in r["gaps"]))
        items, _ = self.health()
        self.assertTrue(any("freshness not assessed" in i[2].lower() for i in items))
        freshness.review("card:alpha", "no_change", self.root, today="2026-12-01")
        self.assertLess(self.check()["unassessed"], r["unassessed"])

    def test_similar_topic_without_declaration_is_not_a_dependency(self):
        self.world()
        self.card("delta", "# Delta\nAlpha summary.", [D1])   # same source and wording as alpha, but no related_cards
        self.check()
        self.digest(D1, "Source one changed.")
        r = self.check()
        self.assertEqual(sorted(f["item"] for f in r["findings"]), ["card:alpha", "card:delta"])
        for f in r["findings"]:   # each is flagged through its own source, never through the other card
            self.assertEqual([d["dep"] for d in f["changed"]], ["source:" + D1])


if __name__ == "__main__":
    unittest.main()
