"""Meeting agendas without overload (review finding B2, 2026-12-24): every item kept, Mantis housekeeping kept off.

Synthetic meetings, follow-ups and open items only; nothing under mantis/ is read or written.
python -m unittest tests.test_overload_agenda   (from tools/)
"""
import json
import sys
import tempfile
import unittest
import unittest.mock
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from daily import extra  # noqa: E402
import brief  # noqa: E402

BOSS = "Zed Synthetic"   # a name no people file holds, so _who() keeps it as written


def meeting(**kw):
    m = {"id": "m1", "name": "Synthetic 1-1", "attendees": [BOSS], "draws": ["people", "subjects"], "cards": ["card-a"]}
    m.update(kw)
    return m


def gap(n, **kw):
    o = {"id": f"SYN-GAP-{n:03d}", "kind": "gap", "status": "Open", "topic": f"Synthetic question {n}", "features": ["card-a"],
         "ask": {"name": BOSS, "how": "named"}}
    o.update(kw)
    return o


def follow(n, kind="wait", chase=""):
    return {"id": f"fu{n}", "topic": f"Synthetic follow-up {n}", "person": BOSS, "kind": kind, "chase": chase, "card": "card-a"}


class Housekeeping(unittest.TestCase):
    def test_names_and_terms_are_mantis_upkeep(self):
        self.assertTrue(extra.housekeeping({"kind": "name"}))
        self.assertTrue(extra.housekeeping({"kind": "term"}))

    def test_an_item_marked_about_mantis_is_upkeep_whatever_its_kind(self):
        self.assertTrue(extra.housekeeping(gap(1, about="mantis")))
        self.assertTrue(extra.housekeeping(gap(1, about=" Mantis ")))

    def test_the_wording_alone_never_makes_an_item_housekeeping(self):
        # an item that only sounds like transcript upkeep stays work until it carries the marker
        self.assertFalse(extra.housekeeping(gap(1, topic="Unidentified speakers in the synthetic transcript")))
        self.assertFalse(extra.housekeeping(gap(2, about="pricing")))
        self.assertFalse(extra.housekeeping({"kind": "conflict", "status": "Unconfirmed"}))


class AgendaKeepsEverything(unittest.TestCase):
    def test_a_long_section_returns_every_item_in_order(self):
        items = [gap(n) for n in range(1, 13)]
        ag = extra.agenda(meeting(), {}, items, {"card-a": "Card A"}, [])
        ask = next(s for s in ag if s["name"] == "Ask")
        self.assertEqual([x["text"] for x in ask["items"]], [f"Synthetic question {n}" for n in range(1, 13)])

    def test_housekeeping_never_reaches_an_agenda_even_when_its_person_attends(self):
        items = [gap(1), gap(2, about="mantis", topic="Speaker labels in the synthetic sync"),
                 {"id": "NAME-x", "kind": "name", "status": "Open", "topic": 'Are "A" and "B" the same?', "features": ["card-a"],
                  "ask": {"name": BOSS, "how": "named"}}]
        ag = extra.agenda(meeting(), {}, items, {}, [])
        texts = [x["text"] for s in ag for x in s["items"]]
        self.assertEqual(texts, ["Synthetic question 1"])

    def test_owners_and_agenda_together_leave_upkeep_on_no_meeting(self):
        ms = [meeting(), meeting(id="m2", name="Synthetic group", attendees=[BOSS, "Ann Synthetic"], next="2026-12-30")]
        items = [o for o in [gap(1), gap(2, about="mantis")] if not extra.housekeeping(o)]   # as payload() narrows them
        own = extra.owners(ms, items)
        self.assertEqual(set(own), {"SYN-GAP-001"})

    def test_chase_lists_the_earliest_chase_date_first_and_undated_last(self):
        fus = {BOSS: {"items": [follow(1, chase=""), follow(2, chase="2026-12-20"), follow(3, chase="2026-11-02"), follow(4, kind="raise")]}}
        ag = extra.agenda(meeting(), fus, [], {}, [])
        chase = next(s for s in ag if s["name"] == "Chase")
        self.assertEqual([x["fu"] for x in chase["items"]], ["fu3", "fu2", "fu1"])
        self.assertEqual([x["fu"] for x in next(s for s in ag if s["name"] == "Ask")["items"]], ["fu4"])


class BriefContext(unittest.TestCase):
    def test_a_meeting_brief_is_not_given_housekeeping_items(self):
        with tempfile.TemporaryDirectory() as d:
            k = Path(d)
            (k / "map").mkdir()
            (k / "map" / "open-items.json").write_text(json.dumps([gap(1), gap(2, about="mantis"), {"id": "TERM-x", "kind": "term", "features": ["card-a"], "topic": "t"}]),
                                                      encoding="utf-8")
            with unittest.mock.patch.object(brief, "K", k):
                self.assertEqual([o["id"] for o in brief.open_items(["card-a"])], ["SYN-GAP-001"])


if __name__ == "__main__":
    unittest.main()
