"""done and skip clear only what a packet showed, as it showed it (pullkit/commands.py cmd_packet, cmd_done; pullkit/state.py cmd_skip; round 8, 2026-12-24).

A fetch can merge a newer change into a waiting row, or queue a new one, between the packet the card pass read and `pull.py done` (a second fetch in the
same pull, the weekly reconcile, the site's fetch). Before, done and skip cleared every row of the card or every ID given, so that change was dropped
unseen. The real pull state on a temporary mirror; no file outside a temporary folder is read or written."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import io
import json
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

from atlassian import atl_client, atl_store, atl_updates
import pull
from pullkit import commands, grouping, state as pstate


class Out(io.StringIO):
    def reconfigure(self, **kw):   # pull.main sets errors="replace" on the real console
        pass


def row(summary, updated="2026-12-24T09:00", changes=("summary edited",)):
    return {"summary": summary, "type": "Story", "status": "Open", "updated": updated, "changes": list(changes), "kinds": ["summary"]}


class ClearCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.mirror = root / "mantis" / "mirror"
        self.mirror.mkdir(parents=True)
        cfg = root / "mantis" / "config" / "atlassian.json"
        cfg.parent.mkdir(parents=True)
        cfg.write_text(json.dumps({"filters": []}), encoding="utf-8")
        for mod, name, value in ((atl_store, "MIRROR", self.mirror), (atl_client, "CONFIG", cfg), (commands, "ROOT", root), (pstate, "ROOT", root),
                                 (pstate, "cards", lambda: {}), (commands, "cards", lambda: {}), (grouping, "cards", lambda: {})):
            p = mock.patch.object(mod, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.queue({"CUD-1": row("one"), "CUD-2": row("two"), "CUD-3": row("three")})

    def queue(self, rows):
        s = atl_updates.load_state()
        s["pending"]["jira"].update(rows)
        s.setdefault("run", {}).setdefault("started", "2026-12-24T08:00")
        atl_updates.save_state(s)

    def run_quiet(self, fn, *a):
        out = Out()
        with redirect_stdout(out):
            fn(*a)
        return out.getvalue()

    def waiting(self):
        return set(atl_updates.load_state()["pending"]["jira"])


class Done(ClearCase):
    def test_done_clears_what_the_packet_showed_and_keeps_a_row_changed_after_it(self):
        self.run_quiet(commands.cmd_packet, "none")
        self.queue({"CUD-2": row("two", "2026-12-24T11:00", ["description edited"])})   # a later fetch merged a newer change into CUD-2
        said = self.run_quiet(commands.cmd_done, "none", [])
        self.assertEqual(self.waiting(), {"CUD-2"})
        self.assertIn("kept 1 waiting", said)
        self.assertIn("CUD-2", said)

    def test_done_keeps_a_row_queued_after_the_packet(self):
        self.run_quiet(commands.cmd_packet, "none")
        self.queue({"CUD-9": row("nine")})
        self.run_quiet(commands.cmd_done, "none", [])
        self.assertEqual(self.waiting(), {"CUD-9"})

    def test_done_with_ids_given_is_checked_the_same_way(self):
        self.run_quiet(commands.cmd_packet, "none")
        self.queue({"CUD-1": row("one", "2026-12-24T12:00")})
        said = self.run_quiet(commands.cmd_done, "none", ["CUD-1", "CUD-3", "CUD-404"])
        self.assertEqual(self.waiting(), {"CUD-1", "CUD-2"})
        self.assertIn("CUD-1", said)
        self.assertIn("not waiting: CUD-404", said)

    def test_with_no_packet_shown_done_clears_nothing(self):
        self.run_quiet(commands.cmd_done, "none", [])
        self.assertEqual(self.waiting(), {"CUD-1", "CUD-2", "CUD-3"})

    def test_a_change_merged_while_done_checks_is_refused_whole_and_nothing_is_cleared(self):
        """mark_digested reads, checks and saves in one step: a save by another writer in between makes its own save fail (StateConflict)."""
        self.run_quiet(commands.cmd_packet, "none")
        real, merged = atl_updates.row_sig, []

        def sig(r):
            if not merged:   # a fetch saves a newer CUD-3 while done is checking
                merged.append(1)
                self.queue({"CUD-3": row("three", "2026-12-24T13:00")})
            return real(r)
        with mock.patch.object(atl_updates, "row_sig", sig), self.assertRaises(atl_updates.StateConflict):
            self.run_quiet(commands.cmd_done, "none", [])
        self.assertEqual(self.waiting(), {"CUD-1", "CUD-2", "CUD-3"})

    def test_the_command_line_route_clears_only_what_was_shown(self):
        self.run_quiet(commands.cmd_packet, "none")
        self.queue({"CUD-3": row("three", "2026-12-24T14:00")})
        with mock.patch("pullkit.approval.paused", lambda settings=None: False):
            self.run_quiet(pull.main, ["done", "none"])
        self.assertEqual(self.waiting(), {"CUD-3"})

    def test_the_site_preview_does_not_count_as_shown(self):
        self.run_quiet(commands.cmd_packet, "none", False)
        self.run_quiet(commands.cmd_done, "none", [])
        self.assertEqual(self.waiting(), {"CUD-1", "CUD-2", "CUD-3"})


class Skip(ClearCase):
    def test_skip_clears_rows_shown_and_keeps_those_never_shown_or_changed(self):
        self.run_quiet(commands.cmd_packet, "none")
        self.queue({"CUD-2": row("two", "2026-12-24T11:00"), "CUD-8": row("eight")})
        said = self.run_quiet(pstate.cmd_skip, ["CUD-1", "CUD-2", "CUD-8"])
        self.assertEqual(self.waiting(), {"CUD-2", "CUD-3", "CUD-8"})
        self.assertIn("Skipped 1 item(s)", said)
        self.assertIn("CUD-2, CUD-8", said)
        self.assertEqual(atl_updates.load_state()["run"]["skipped"], ["CUD-1"])

    def test_the_mapping_route_s_skip_keeps_rows_no_packet_showed_until_one_does(self):
        with mock.patch.object(atl_store, "load_index", lambda kind: {}):
            self.run_quiet(grouping.map_ticket, "CUD-1", "skip")
            self.assertEqual(self.waiting(), {"CUD-1", "CUD-2", "CUD-3"})
            self.assertIn("CUD-1", atl_client.load_config()["jira_skip"])
            self.run_quiet(commands.cmd_packet, "none")
            self.run_quiet(grouping.map_ticket, "CUD-1", "skip")
        self.assertEqual(self.waiting(), {"CUD-2", "CUD-3"})


if __name__ == "__main__":
    unittest.main()
