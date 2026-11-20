"""Housekeeping does not remove source snapshots unless the owner turns it on (improvement plan M7, paused 2026-11-20).
The prune and settings modules are replaced by stand-ins; nothing real is read or removed."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import unittest
from unittest import mock

import maintain


def run_step(setting, dupes, superseded):
    fake_prune = mock.Mock()
    fake_prune.plan.return_value = (dupes, superseded)
    fake_config = mock.Mock()
    fake_config.load.return_value = setting
    with mock.patch.dict(sys.modules, {"prune_sources": fake_prune, "local_config": fake_config}):
        with mock.patch("builtins.print"):
            removed = maintain.prune_source_snapshots()
    return fake_prune, removed


class SourcePruningPause(unittest.TestCase):
    def setUp(self):
        self.dupe = (maintain.M / "01_sources" / "DOC-1" / "copy.pdf", None)
        self.old = maintain.M / "01_sources" / "DOC-2" / "old.pdf"

    def test_default_removes_nothing(self):
        prune, removed = run_step({}, [self.dupe], [self.old])
        prune.apply.assert_not_called()
        self.assertEqual(removed, [])

    def test_explicit_false_removes_nothing(self):
        prune, removed = run_step({"auto_prune_sources": False}, [self.dupe], [self.old])
        prune.apply.assert_not_called()
        self.assertEqual(removed, [])

    def test_owner_can_turn_it_back_on(self):
        prune, removed = run_step({"auto_prune_sources": True}, [self.dupe], [self.old])
        prune.apply.assert_called_once()
        self.assertEqual(len(removed), 2)

    def test_nothing_planned_does_nothing(self):
        prune, removed = run_step({"auto_prune_sources": True}, [], [])
        prune.apply.assert_not_called()
        self.assertEqual(removed, [])


if __name__ == "__main__":
    unittest.main()
