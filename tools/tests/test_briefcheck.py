"""IMP-099: the daily brief is prepared only when it would say something new."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import unittest
from datetime import date

from daily import briefcheck as bc

D = date.fromisoformat


class Rule(unittest.TestCase):
    TODAY = D("2026-11-13")

    def need(self, **kw):
        args = dict(today=self.TODAY, last_brief=D("2026-11-12"), last_pull=D("2026-11-11"))
        args.update(kw)
        return bc.needed(**args)

    def test_nothing_new_since_yesterdays_brief_means_no_brief(self):
        self.assertFalse(self.need(open_work=True))

    def test_a_pull_after_the_last_brief_makes_one_worth_it(self):
        self.assertTrue(self.need(last_pull=D("2026-11-13")))

    def test_a_pull_on_the_same_day_as_the_brief_does_not(self):
        self.assertFalse(self.need(last_pull=D("2026-11-12")))

    def test_a_meeting_today_a_due_review_or_time_away_each_make_one_worth_it(self):
        for key in ("meeting_today", "review_due", "away_soon"):
            self.assertTrue(self.need(**{key: True}), key)

    def test_an_old_brief_with_work_on_the_list_is_refreshed_and_an_old_one_with_none_is_not(self):
        self.assertTrue(self.need(last_brief=D("2026-11-10"), last_pull=D("2026-11-09"), open_work=True))
        self.assertFalse(self.need(last_brief=D("2026-11-10"), last_pull=D("2026-11-09"), open_work=False))

    def test_a_first_ever_brief_needs_something_to_say(self):
        self.assertTrue(self.need(last_brief=None, open_work=True))
        self.assertFalse(self.need(last_brief=None, open_work=False))

    def test_dates_are_read_from_a_day_or_a_time_and_bad_text_is_none(self):
        from datetime import datetime   # since L1 (2026-12-29) a time is kept, and a bare day is midnight
        self.assertEqual(bc.parse("2026-11-13T02:02"), datetime(2026, 11, 13, 2, 2))
        self.assertEqual(bc.parse("2026-11-13"), datetime(2026, 11, 13))
        self.assertIsNone(bc.parse("soon"))
        self.assertIsNone(bc.parse(None))


class Times(unittest.TestCase):
    """L1 (bug hunt 2026-12-29): the brief's own time is compared with the pull's time, not only their dates."""
    def test_a_pull_after_the_brief_on_the_same_day_makes_the_next_brief_needed(self):
        brief_at, pull_at = bc.parse("2026-12-28T09:00:00"), bc.parse("2026-12-28T15:30")
        self.assertTrue(bc.needed(D("2026-12-29"), brief_at, pull_at, open_work=True))

    def test_a_pull_before_the_brief_on_the_same_day_does_not(self):
        brief_at, pull_at = bc.parse("2026-12-28T16:00:00"), bc.parse("2026-12-28T15:30")
        self.assertFalse(bc.needed(D("2026-12-29"), brief_at, pull_at, open_work=True))

    def test_a_date_only_brief_counts_as_midnight(self):
        self.assertTrue(bc.needed(D("2026-12-29"), bc.parse("2026-12-28"), bc.parse("2026-12-28T15:30"), open_work=True))

    def test_the_stale_rule_still_counts_days(self):
        self.assertTrue(bc.needed(D("2026-12-29"), bc.parse("2026-12-26T10:00"), None, open_work=True))
        self.assertFalse(bc.needed(D("2026-12-29"), bc.parse("2026-12-27T10:00"), None, open_work=True))

    def test_the_brief_time_comes_from_brief_at_and_falls_back_to_the_date(self):
        self.assertEqual(bc.brief_time({"date": "2026-12-29", "brief_at": "2026-12-28T09:00:00"}), bc.parse("2026-12-28T09:00:00"))
        self.assertEqual(bc.brief_time({"date": "2026-12-29"}), bc.parse("2026-12-29"))
        self.assertIsNone(bc.brief_time({"date": "2026-12-29", "brief_at": ""}))


if __name__ == "__main__":
    unittest.main()
