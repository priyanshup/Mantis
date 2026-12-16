"""The backlog view: every item kept, four groups, four tiers, a reason for each, and nothing written."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import unittest
from datetime import datetime

from pullkit import backlog

TODAY = datetime(2026, 12, 16)
SITES = ("https://j.example", "https://c.example/wiki")
FOLLOWED = {"pricing"}


def jira(card="pricing", kinds=("new",), status="To do", updated="2026-12-15T10:00", typ="Task", changes=()):
    return {"summary": "S", "type": typ, "status": status, "updated": updated, "card": card, "kinds": list(kinds), "changes": list(changes), "new_comments": 0}


STATE = {
    "pending": {
        "jira": {"CUD-1": jira(), "CUD-2": jira(card=None), "CUD-3": jira(status="Done", updated="2025-01-01T00:00"), "CUD-4": jira(kinds=("comments",), card="other")},
        "confluence": {"10": {"title": "P", "version": 3, "when": "2026-12-14", "by": "A", "kind": "new", "cards": ["pricing"], "score": 9},
                       "11": {"title": "Q", "version": 3, "when": "2026-12-14", "by": "A", "kind": "new", "cards": [], "score": 1},
                       "12": {"title": "R", "version": 4, "when": "2026-12-14", "by": "A", "kind": "changed", "doc": "D-1", "held": 3, "added": 120, "removed": 5, "sections": ["Intro"], "cards": []}},
    },
    "run": {"noise": {"jira": {"CUD-5": jira(kinds=("status",), status="Blocked", changes=("status To do → Blocked",)),
                               "CUD-6": jira(kinds=("status",), status="To do", changes=("status Open → To do",)),
                               "CUD-7": jira(kinds=("parent",))},
                      "confluence": {"13": {"title": "F", "version": 5, "when": "2026-12-14", "by": "A", "kind": "changed", "doc": "D-2", "held": 4, "added": 0, "removed": 0, "note": "formatting only"}}}},
}


class Backlog(unittest.TestCase):
    def items(self):
        return {i["id"]: i for i in backlog.gather(STATE, FOLLOWED, TODAY, SITES, {})}

    def test_every_pending_and_noise_item_is_kept(self):
        self.assertEqual(len(backlog.gather(STATE, FOLLOWED, TODAY, SITES, {})), 11)

    def test_groups(self):
        g = {k: v["group"] for k, v in self.items().items()}
        self.assertEqual(g["CUD-1"], "substantive")
        self.assertEqual(g["CUD-2"], "unmapped")
        self.assertEqual(g["CUD-5"], "status")
        self.assertEqual(g["CUD-7"], "formatting")
        self.assertEqual((g["10"], g["11"], g["13"]), ("substantive", "unmapped", "formatting"))

    def test_a_status_change_to_blocked_is_important_and_a_routine_one_is_not(self):
        i = self.items()
        self.assertTrue(i["CUD-5"]["important"])
        self.assertFalse(i["CUD-6"]["important"])
        self.assertIn("routine", i["CUD-6"]["why"])

    def test_current_work_comes_first_and_closed_old_items_last(self):
        i = self.items()
        self.assertEqual(i["CUD-1"]["tier"], 0)
        self.assertEqual(i["CUD-3"]["tier"], 3)
        self.assertIn("history", i["CUD-3"]["why"])
        order = [x["id"] for x in backlog.gather(STATE, FOLLOWED, TODAY, SITES, {})]
        self.assertLess(order.index("CUD-1"), order.index("CUD-3"))

    def test_every_item_says_why_and_links_to_its_source(self):
        for it in self.items().values():
            self.assertTrue(it["why"])
        i = self.items()
        self.assertEqual(i["CUD-1"]["link"], "https://j.example/browse/CUD-1")
        self.assertEqual(i["10"]["link"], "https://c.example/wiki/spaces/CUD/pages/10")

    def test_a_batch_is_a_page_of_one_group_and_names_the_next_page(self):
        text = "\n".join(backlog.batch(backlog.gather(STATE, FOLLOWED, TODAY, SITES, {}), "substantive", 1, size=2))
        self.assertIn("batch 1 of", text)
        self.assertIn("--page 2", text)

    def test_an_item_already_written_by_hand_is_marked_applied_and_stays_in_the_queue(self):
        led = {"CUD-1": {"file": "card.md", "section": "Changes", "through": "2026-12-15T10:00", "applied": "2026-12-16"}}
        i = {x["id"]: x for x in backlog.gather(STATE, FOLLOWED, TODAY, SITES, led)}
        self.assertEqual(i["CUD-1"]["group"], "applied")
        self.assertIn("Do not write it again", i["CUD-1"]["why"])
        self.assertEqual(i["CUD-1"]["kept_as"], "pending")

    def test_a_change_after_the_hand_edit_shows_as_new_again(self):
        led = {"CUD-1": {"file": "card.md", "section": "Changes", "through": "2026-12-14T10:00", "applied": "2026-12-14"}}
        i = {x["id"]: x for x in backlog.gather(STATE, FOLLOWED, TODAY, SITES, led)}
        self.assertEqual(i["CUD-1"]["group"], "substantive")
        self.assertIn("only the newer change is new", i["CUD-1"]["why"])

    def test_viewing_changes_no_state(self):
        import copy
        before = copy.deepcopy(STATE)
        backlog.gather(STATE, FOLLOWED, TODAY, SITES, {})
        self.assertEqual(before, STATE)


if __name__ == "__main__":
    unittest.main()
