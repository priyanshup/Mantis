"""Focus ranking in shadow mode (tools/focus_rank.py): the five inputs, the "inputs known" label, the rules, the trial and the corrections.
A temporary repository stands in; nothing real is read or written."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, tempfile, unittest
from datetime import date
from pathlib import Path

import focus_rank

TODAY = date(2026, 11, 20)


def task(i, title, order, **kw):
    t = {"id": i, "title": title, "status": "todo", "priority": "medium", "estimate": 0, "due": "", "contact": "", "source": "Added by Mantis",
         "group": "", "order": order, "deleted_at": ""}
    t.update(kw)
    return t


class Fixture(unittest.TestCase):
    """A temporary repository with four open tasks; the base of the test classes below."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.write("mantis/knowledge/focus.json", {"following": ["promotions", "forecasting"], "on_roadmap": []})
        self.tasks([task("t1", "Plain chore", 1), task("t2", "Write the promotions stories", 2, due="2026-11-21", source="Takeaway: weekly sync, 2026-11-16"),
                    task("t3", "Another chore", 3), task("t4", "Reply to Sam Lee on pricing", 4, contact="Sam Lee", estimate=15, due="2026-11-19")])
        self.write("mantis/tasks/briefs/2026-11-16-sync-takeaways.json", {"mine": [{"task": "t2"}], "theirs": []})   # the meeting recorded t2 as the owner's
        (self.root / "mantis/knowledge/people.md").write_text("## Sam Lee\nPricing owner\n", encoding="utf-8")

    def write(self, rel, data):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(data), encoding="utf-8")

    def tasks(self, ts):
        self.write("mantis/tasks/tasks.json", {"tasks": ts})

    def rank(self):
        return {r["id"]: r for r in focus_rank.rank(self.root, TODAY)}



class Focus(Fixture):
    # --- the five inputs and the label --------------------------------------------------------------------
    def test_a_task_with_nothing_known_says_so_and_scores_zero(self):
        r = self.rank()["t1"]
        self.assertEqual((r["points"], r["label"], r["known"]), (0, "0 of 5 inputs known", []))
        self.assertIn("none of the five inputs is known", r["reason"])

    def test_outcome_cost_of_delay_and_commitment_are_read_from_the_task(self):
        r = self.rank()["t2"]
        self.assertEqual(r["known"], ["outcome", "cost of delay", "commitment"])
        self.assertEqual(r["label"], "3 of 5 inputs known")
        self.assertIn("serves promotions, which you follow", r["reason"])
        self.assertIn("due in 1 day", r["reason"])
        self.assertIn("a commitment you made in a meeting", r["reason"])

    def test_waiting_effort_and_overdue_are_read_too(self):
        r = self.rank()["t4"]
        self.assertEqual(r["known"], ["cost of delay", "who is waiting", "effort"])
        self.assertIn("overdue", r["reason"])
        self.assertIn("Sam Lee is waiting", r["reason"])

    def test_a_person_named_in_the_title_counts_as_someone_waiting(self):
        self.tasks([task("t9", "Send Sam Lee the draft", 1)])
        self.assertEqual(self.rank()["t9"]["known"], ["who is waiting"])

    def test_added_by_you_alone_is_not_a_commitment(self):
        self.tasks([task("a", "x", 1, source="Added by Mantis"), task("b", "y", 2, source="Added by you"), task("c", "z", 3, source="Added by you", owner="owner")])
        r = self.rank()
        self.assertNotIn("commitment", r["a"]["known"])
        self.assertNotIn("commitment", r["b"]["known"])
        self.assertIn("commitment", r["c"]["known"])   # an explicit owner field is

    def test_a_takeaway_is_the_owners_only_when_a_meeting_recorded_it_as_mine(self):
        self.tasks([task("a", "x", 1, source="Takeaway: sync, 2026-11-16"), task("b", "y", 2, source="Takeaway: sync, 2026-11-16")])
        self.write("mantis/tasks/briefs/2026-11-16-sync-takeaways.json", {"mine": [{"task": "b"}], "theirs": []})
        r = self.rank()
        self.assertNotIn("commitment", r["a"]["known"])
        self.assertIn("commitment", r["b"]["known"])
        self.assertIn("a commitment you made in a meeting", r["b"]["reason"])

    def test_a_task_that_names_someone_else_as_owner_is_not_a_commitment(self):
        self.tasks([task("a", "Plan the promotions rollout", 1, source="Added by you", assignee="Sam Lee")])
        self.assertNotIn("commitment", self.rank()["a"]["known"])

    def test_the_owners_explicit_priority_counts(self):
        self.tasks([task("h", "x", 1, priority="high"), task("m", "y", 2), task("l", "z", 3, priority="low")])
        r = self.rank()
        self.assertEqual((r["h"]["points"], r["m"]["points"], r["l"]["points"]), (3, 0, -1))
        self.assertIn("high priority (+3)", r["h"]["reason"])
        self.assertIn("medium priority (+0)", r["m"]["reason"])
        self.assertIn("low priority (-1)", r["l"]["reason"])
        self.assertEqual(list(r), ["h", "m", "l"])

    def test_older_overdue_ranks_higher_and_the_age_is_bounded(self):
        self.tasks([task("n", "x", 1, due="2026-11-19"), task("o", "y", 2, due="2026-10-31"), task("v", "z", 3, due="2025-01-01")])
        r = self.rank()
        self.assertEqual((r["n"]["points"], r["o"]["points"], r["v"]["points"]), (4, 6, 7))
        self.assertIn("overdue 20 days", r["o"]["reason"])

    def test_dependencies_are_used_only_when_the_data_states_them(self):
        self.tasks([task("a", "x", 1), task("b", "y", 2, depends_on=["a"]), task("c", "z", 3)])
        r = self.rank()
        self.assertEqual((r["a"]["points"], r["b"]["points"], r["c"]["points"]), (1, -1, 0))
        self.assertIn("wait on it", r["a"]["reason"])

    def test_the_label_counts_inputs_and_never_claims_confidence(self):
        for r in self.rank().values():
            self.assertRegex(r["label"], r"^\d of 5 inputs known$")
            self.assertNotIn("confiden", (r["label"] + r["reason"]).lower())

    # --- ordering -------------------------------------------------------------------------------------------
    def test_the_best_supported_task_ranks_first(self):
        rows = focus_rank.rank(self.root, TODAY)
        self.assertEqual([r["id"] for r in rows][:2], ["t2", "t4"])   # t2: a followed card, due tomorrow, recorded as yours in the meeting; t4: overdue, someone waiting, small (7)

    def test_ties_keep_the_today_lists_own_order(self):
        rows = focus_rank.rank(self.root, TODAY)
        self.assertEqual([r["id"] for r in rows if r["points"] == 0], ["t1", "t3"])

    def test_done_and_deleted_tasks_are_not_ranked(self):
        self.tasks([task("a", "x", 1), task("b", "y", 2, status="done"), task("c", "z", 3, deleted_at="2026-11-01")])
        self.assertEqual(list(self.rank()), ["a"])

    def test_each_row_shows_where_the_today_list_has_it(self):
        self.assertEqual({r["id"]: r["today_position"] for r in focus_rank.rank(self.root, TODAY)}, {"t1": 1, "t2": 2, "t3": 3, "t4": 4})

    # --- the rules ------------------------------------------------------------------------------------------
    def test_ranking_changes_no_task_deadline_or_focus_file(self):
        files = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        focus_rank.rank(self.root, TODAY)
        focus_rank.write_page(self.root, TODAY)
        focus_rank.trial(self.root, TODAY)
        for p, b in files.items():
            self.assertEqual(p.read_bytes(), b, p.name)

    def test_a_correction_changes_only_the_corrections_file(self):
        files = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        focus_rank.correct("t3", "too_low", "Forecast renewal", self.root, TODAY)
        for p, b in files.items():
            self.assertEqual(p.read_bytes(), b, p.name)
        self.assertTrue((self.root / focus_rank.CORRECTIONS).exists())

    # --- the trial --------------------------------------------------------------------------------------------
    def test_the_trial_starts_on_the_first_run_and_lasts_fourteen_days(self):
        t = focus_rank.trial(self.root, TODAY)
        self.assertEqual((t["started"], t["ends"], t["day"], t["over"]), ("2026-11-20", "2026-12-04", 1, False))

    def test_the_trial_clock_is_never_reset_by_a_later_run(self):
        focus_rank.trial(self.root, TODAY)
        t = focus_rank.trial(self.root, date(2026, 11, 27))
        self.assertEqual((t["started"], t["day"]), ("2026-11-20", 8))

    def test_it_is_not_over_before_the_full_two_weeks(self):
        focus_rank.trial(self.root, TODAY)
        self.assertFalse(focus_rank.trial(self.root, date(2026, 12, 3))["over"])
        self.assertTrue(focus_rank.trial(self.root, date(2026, 12, 4))["over"])

    def test_the_page_says_shadow_until_the_end_whatever_the_corrections_are(self):
        for i in range(10):
            focus_rank.correct("t3", "too_low", "", self.root, TODAY)
        text = focus_rank.page(self.root, date(2026, 11, 27))
        self.assertIn("stays in shadow mode until the two weeks are over", text)
        self.assertNotIn("your decision whether", text)

    def test_after_two_weeks_the_page_hands_the_decision_to_the_owner(self):
        focus_rank.trial(self.root, TODAY)
        self.assertIn("it is your decision whether this becomes the default", focus_rank.page(self.root, date(2026, 12, 5)))

    def test_the_page_explains_the_label_and_shows_both_positions(self):
        text = focus_rank.page(self.root, TODAY)
        self.assertIn("It is not a measure of how likely the rank is to be right", text)
        self.assertIn("| Rank | Today | Task | Reason | Inputs known |", text)
        self.assertNotIn("confidence", text.lower())

    def test_writing_an_unchanged_page_again_changes_nothing(self):
        self.assertTrue(focus_rank.write_page(self.root, TODAY))
        self.assertFalse(focus_rank.write_page(self.root, TODAY))

    # --- corrections --------------------------------------------------------------------------------------------
    def test_the_three_kinds_are_recorded_with_what_was_shown(self):
        for kind in focus_rank.KINDS:
            focus_rank.correct("t4", kind, "because", self.root, TODAY)
        log = focus_rank.corrections(self.root)
        self.assertEqual([c["kind"] for c in log], ["too_high", "too_low", "wrong_reason"])
        self.assertEqual((log[0]["rank_then"], log[0]["label_shown"]), (2, "3 of 5 inputs known"))
        self.assertIn("overdue", log[0]["reason_shown"])

    def test_an_unknown_kind_is_refused(self):
        with self.assertRaises(ValueError):
            focus_rank.correct("t4", "great", "", self.root, TODAY)

    def test_a_task_can_be_named_by_part_of_its_title_but_not_ambiguously(self):
        self.assertEqual(focus_rank.correct("promotions stories", "too_high", "", self.root, TODAY)["task_id"], "t2")
        with self.assertRaises(LookupError):
            focus_rank.correct("chore", "too_high", "", self.root, TODAY)   # two tasks match
        with self.assertRaises(LookupError):
            focus_rank.correct("nothing like this", "too_high", "", self.root, TODAY)

    def test_a_missing_or_unreadable_task_file_gives_an_empty_list_not_a_crash(self):
        (self.root / "mantis/tasks/tasks.json").write_text("{broken", encoding="utf-8")
        self.assertEqual(focus_rank.rank(self.root, TODAY), [])


class TodayScreen(Fixture):
    """What the Today screen needs: a read-only payload, corrections with an id and an Undo, and the site's route."""

    def test_reading_the_payload_does_not_start_the_trial_clock(self):
        p = focus_rank.payload(self.root, TODAY)
        self.assertFalse(p["trial"]["running"])
        self.assertFalse((self.root / focus_rank.STATE).exists())

    def test_the_payload_changes_nothing_on_disk(self):
        files = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        focus_rank.payload(self.root, TODAY)
        self.assertEqual({p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}, files)

    def test_the_payload_shows_the_top_rows_with_their_reason_and_inputs_label(self):
        p = focus_rank.payload(self.root, TODAY, limit=2)
        self.assertEqual([r["id"] for r in p["rows"]], ["t2", "t4"])
        self.assertEqual(p["rows"][0]["label"], "3 of 5 inputs known")
        self.assertIn("serves promotions", p["rows"][0]["reason"])
        self.assertEqual((p["ranked"], p["corrections"], p["kinds"]), (4, 0, list(focus_rank.KINDS)))

    def test_a_task_that_carries_a_correction_says_which(self):
        c = focus_rank.correct("t4", "too_high", "", self.root, TODAY)
        row = next(r for r in focus_rank.payload(self.root, TODAY)["rows"] if r["id"] == "t4")
        self.assertEqual(row["corrections"], [{"id": c["id"], "kind": "too_high"}])

    def test_every_correction_gets_its_own_id(self):
        a = focus_rank.correct("t1", "too_low", "", self.root, TODAY)
        b = focus_rank.correct("t1", "too_low", "", self.root, TODAY)
        self.assertTrue(a["id"] and b["id"] and a["id"] != b["id"])

    def test_undo_removes_only_that_correction(self):
        a = focus_rank.correct("t1", "too_low", "", self.root, TODAY)
        b = focus_rank.correct("t3", "too_high", "", self.root, TODAY)
        self.assertEqual(focus_rank.undo(a["id"], self.root), {"removed": a["id"], "left": 1})
        self.assertEqual([c["id"] for c in focus_rank.corrections(self.root)], [b["id"]])

    def test_undo_of_something_that_is_not_there_says_so(self):
        with self.assertRaises(LookupError):
            focus_rank.undo("nope", self.root)

    def test_the_corrections_file_is_swapped_in_whole_and_no_side_file_is_left(self):
        focus_rank.correct("t1", "too_low", "", self.root, TODAY)
        self.assertEqual([p.name for p in (self.root / "mantis/tasks").glob("*.part")], [])
        self.assertEqual(len(json.loads((self.root / focus_rank.CORRECTIONS).read_text(encoding="utf-8"))), 1)

    def test_the_payload_follows_an_undo(self):
        c = focus_rank.correct("t4", "wrong_reason", "", self.root, TODAY)
        focus_rank.undo(c["id"], self.root)
        self.assertEqual(focus_rank.payload(self.root, TODAY)["corrections"], 0)


class SiteRoute(Fixture):
    """POST /api/focus-rank, called as the handler calls it, against a temporary repository."""

    def setUp(self):
        super().setUp()
        from unittest import mock
        p = mock.patch.object(focus_rank, "ROOT", self.root)
        p.start()
        self.addCleanup(p.stop)
        from webserver import routes
        self.routes = routes

    def post(self, body):
        return self.routes.post("/api/focus-rank", json.dumps(body).encode("utf-8"))

    def test_the_route_exists_and_records_a_correction_and_answers_with_the_new_payload(self):
        status, out = self.post({"action": "correct", "task": "t4", "kind": "too_high", "note": "x"})
        self.assertEqual(status, 200)
        self.assertEqual((out["entry"]["kind"], out["entry"]["task"]), ("too_high", "Reply to Sam Lee on pricing"))
        self.assertEqual(out["focus_rank"]["corrections"], 1)

    def test_undo_through_the_route(self):
        _, out = self.post({"action": "correct", "task": "t4", "kind": "too_low"})
        status, back = self.post({"action": "undo", "id": out["entry"]["id"]})
        self.assertEqual((status, back["focus_rank"]["corrections"]), (200, 0))

    def test_a_bad_kind_or_task_is_a_plain_sentence_not_a_crash(self):
        self.assertEqual(self.post({"action": "correct", "task": "t4", "kind": "great"})[0], 400)
        status, out = self.post({"action": "correct", "task": "no such task", "kind": "too_high"})
        self.assertEqual(status, 400)
        self.assertIn("matches 0 open tasks", out["error"])

    def test_an_unknown_action_and_a_missing_correction_are_refused(self):
        self.assertEqual(self.post({"action": "delete-everything"})[0], 400)
        self.assertEqual(self.post({"action": "undo", "id": "gone"})[0], 400)

    def test_the_route_writes_only_the_corrections_file_and_never_a_task(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.post({"action": "correct", "task": "t4", "kind": "too_high"})
        changed = [p.name for p in self.root.rglob("*") if p.is_file() and (p not in before or p.read_bytes() != before[p])]
        self.assertEqual(sorted(changed), ["focus_corrections.json"])


class FeedGuard(unittest.TestCase):
    def test_if_the_ranking_cannot_be_read_the_rest_of_the_feed_still_loads(self):
        from daily import extra
        from unittest import mock
        with mock.patch.object(focus_rank, "payload", side_effect=OSError("disk gone")):
            out = extra._focus_rank()
        self.assertEqual(out["rows"], [])
        self.assertIn("disk gone", out["error"])
        self.assertFalse(out["trial"]["running"])


if __name__ == "__main__":
    unittest.main()


class NoGuessedOwnership(Fixture):
    def test_a_promotions_title_alone_gets_no_commitment_boost(self):
        self.tasks([task("p", "Review promotions designs", 1)])
        r = self.rank()["p"]
        self.assertNotIn("commitment", r["known"])
        self.assertNotIn("yours", r["reason"])

    def test_a_task_due_today_reads_due_today(self):
        self.tasks([task("d", "x", 1, due=TODAY.isoformat())])
        self.assertIn("due today", self.rank()["d"]["reason"])
