"""Structure snapshots (tools/snapshots.py): the dated span in a recent day heading must not make the outline depend on today's date."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import unittest

import snapshots

RECENT = '<section class="ev-day" data-date="x"><h3><span>Today<span class="muted"> · 30 Nov</span></span><span class="muted ev-n">1 change</span></h3></section>'
OLDER = '<section class="ev-day" data-date="x"><h3><span>Friday 20 November</span><span class="muted ev-n">1 change</span></h3></section>'


class DayHeading(unittest.TestCase):
    def test_a_recent_and_an_older_heading_have_the_same_outline(self):
        self.assertEqual(snapshots.outline(RECENT), snapshots.outline(OLDER))

    def test_a_real_markup_change_still_shows(self):
        self.assertNotEqual(snapshots.outline(OLDER), snapshots.outline(OLDER.replace("ev-n", "ev-m")))
        self.assertNotEqual(snapshots.outline(OLDER), snapshots.outline(OLDER.replace("<h3>", "<h4>").replace("</h3>", "</h4>")))


if __name__ == "__main__":
    unittest.main()
