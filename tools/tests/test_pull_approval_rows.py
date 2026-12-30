"""The pull's approval covers the waiting changes the owner saw, and none queued or changed after it (tools/pullkit/approval.py; final review, 2026-12-24).

A fetch during an open pull keeps the pull's start time (pullkit/commands.py, cmd_fetch), and the weekly reconcile queues rows through the pull's own
functions without touching the run (atlassian/atl_reconcile.py, fetch_missing). Either could add a change after the owner wrote "apply", and the
approval still covered it: `pull.py done SLUG` then cleared it without anyone having seen it. No file outside a temporary folder is read or written."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import pull
from pullkit import approval

PAUSED = {"paused_jobs": ["pull"]}


def waiting(jira=None, confluence=None):
    return {"run": {"started": "2026-12-24T10:00"}, "pending": {"jira": dict(jira or {}), "confluence": dict(confluence or {})}}


class ApprovalCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p = mock.patch.object(approval, "FILE", Path(self.tmp.name) / "pull-approval.json")
        p.start()
        self.addCleanup(p.stop)

    def approve(self, s):
        approval.record("apply", s["run"]["started"], "2026-12-24T10:05", approval.waiting(s))

    def require(self, s):
        approval.require("pull.py done", s["run"]["started"], PAUSED, approval.waiting(s))


class CoversWhatWasWaiting(ApprovalCase):
    def test_a_change_queued_after_the_approval_needs_its_own(self):
        s = waiting(jira={"CUD-1": {"updated": "2026-12-24T09:00", "changes": ["status Open to Done"]}})
        self.approve(s)
        self.require(s)
        s["pending"]["jira"]["CUD-2"] = {"updated": "2026-12-24T10:30", "changes": ["new issue"]}   # a second fetch in this pull, or the weekly reconcile
        with self.assertRaises(ValueError) as e:
            self.require(s)
        self.assertIn("CUD-2", str(e.exception))

    def test_a_newer_change_merged_into_a_waiting_row_needs_a_new_approval(self):
        s = waiting(confluence={"123": {"kind": "changed", "version": 7, "added": 3}})
        self.approve(s)
        s["pending"]["confluence"]["123"] = {"kind": "changed", "version": 8, "added": 5}   # atl_updates.queue merged a later edit into the waiting row
        with self.assertRaises(ValueError) as e:
            self.require(s)
        self.assertIn("123", str(e.exception))

    def test_clearing_what_was_approved_keeps_the_approval_for_the_rest(self):
        s = waiting(jira={"CUD-1": {"updated": "a"}, "CUD-3": {"updated": "b"}})
        self.approve(s)
        del s["pending"]["jira"]["CUD-1"]   # pull.py done for one card
        self.require(s)

    def test_an_approval_saved_before_it_named_the_waiting_rows_does_not_cover_them(self):
        s = waiting(jira={"CUD-1": {"updated": "a"}})
        approval.FILE.write_text(json.dumps({"at": "t", "run_started": s["run"]["started"], "words": "apply"}), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.require(s)

    def test_a_caller_that_names_no_rows_is_checked_as_before(self):
        s = waiting(jira={"CUD-1": {"updated": "a"}})
        self.approve(s)
        approval.require("pull.py done", s["run"]["started"], PAUSED)
        with self.assertRaises(ValueError):
            approval.require("pull.py done", "a later pull", PAUSED)


class ThroughPullPy(ApprovalCase):
    def test_approve_records_what_waits_and_done_refuses_a_change_added_after_it(self):
        s = waiting(jira={"CUD-1": {"updated": "a"}})
        with mock.patch.object(pull, "state", lambda: s), mock.patch.object(approval, "paused", lambda settings=None: True), \
                mock.patch.object(pull, "cmd_done") as done, mock.patch.object(pull, "cmd_finish") as finish, mock.patch("builtins.print"):
            self.assertEqual(pull.main(["approve", "apply all of it"]), 0)
            self.assertEqual(pull.main(["done", "pricing"]), 0)
            self.assertEqual(done.call_count, 1)
            s["pending"]["jira"]["CUD-2"] = {"updated": "c"}   # queued after the owner's "apply"
            self.assertEqual(pull.main(["done", "pricing"]), 1)
            self.assertEqual(pull.main(["finish"]), 1)
            self.assertEqual((done.call_count, finish.call_count), (1, 0))


class SettingsUnreadable(ApprovalCase):
    """H1 (bug hunt 2026-12-29): a settings file that exists but cannot be read keeps the approval gate on; a missing file means defaults."""
    def test_the_gate_stays_on_when_settings_cannot_be_read(self):
        import local_config
        bad = Path(self.tmp.name) / "settings.json"
        bad.write_text('{"paused_jobs": ["pull"],}', encoding="utf-8")
        with mock.patch.object(local_config, "PATH", bad), mock.patch.object(local_config, "RETRY_SECONDS", 0, create=True):
            self.assertTrue(approval.paused())
            with self.assertRaises(ValueError):
                approval.require("pull.py done", "2026-12-24T10:00")
            bad.unlink()
            self.assertFalse(approval.paused())   # no file: defaults, nothing paused


if __name__ == "__main__":
    unittest.main()
