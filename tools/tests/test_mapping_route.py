"""Mapping or skipping the tickets no card owns from Sources (POST /api/mapping: tools/webserver/routes.py mapping, tools/pullkit/grouping.py apply_mapping,
undo_mapping). The real pull state and settings on a temporary mirror; the Jira index, the cards and the history are stand-ins. Nothing outside a
temporary folder is read or written, and nothing is fetched."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import http.server
import io
import json
import tempfile
import threading
import time
import unittest
import urllib.error
import urllib.request
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

import buildlock
from knowledge import knowledge_log
from atlassian import atl_client, atl_store, atl_updates
from pullkit import commands, grouping, state as pstate
from webserver import handler, routes
from webserver.config import PORT

# CUD-1 is an epic with CUD-2 and CUD-3 under it; CUD-9 stands alone. No card owns any of them at the start.
INDEX = {"CUD-1": {"summary": "Price lists", "type": "Epic", "parent": ""}, "CUD-2": {"summary": "Upload", "parent": "CUD-1"},
         "CUD-3": {"summary": "Export", "parent": "CUD-1"}, "CUD-9": {"summary": "Odd one", "type": "Task", "parent": ""}}
REAL_CARDS = pstate.cards   # taken before any test replaces it
CARDS = {"pricing": {"title": "Pricing", "match": set(), "followed": False, "path": ""}, "promotions": {"title": "Promotions", "match": set(), "followed": False, "path": ""}}


class Out(io.StringIO):
    def reconfigure(self, **kw):
        pass


def row(summary, updated="2026-12-24T09:00"):
    return {"summary": summary, "type": "Story", "status": "Open", "updated": updated, "changes": ["summary edited"], "kinds": ["summary"]}


def post(body):
    return routes.post("/api/mapping", json.dumps(body).encode("utf-8"))


class Case(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.mirror = root / "mantis" / "mirror"
        self.mirror.mkdir(parents=True)
        self.cfg = root / "mantis" / "config" / "atlassian.json"
        self.cfg.parent.mkdir(parents=True)
        self.cfg.write_text(json.dumps({"filters": [{"id": "f", "value": "project = CUD"}]}), encoding="utf-8")
        self.logged = []
        for mod, name, value in ((atl_store, "MIRROR", self.mirror), (atl_client, "CONFIG", self.cfg), (commands, "ROOT", root), (pstate, "ROOT", root),
                                 (pstate, "cards", lambda: CARDS), (commands, "cards", lambda: CARDS), (grouping, "cards", lambda: CARDS),
                                 (atl_store, "load_index", lambda kind: INDEX if kind == "jira" else {}), (atl_updates, "_STORY_OWNERS", {}),
                                 (grouping, "_hints", lambda entries, idx, cs: {"CUD-1": [{"slug": "pricing", "title": "Pricing", "shared": ["price", "lists"]}]}),
                                 (knowledge_log, "record", self.record), (routes, "_log", lambda msg: None)):
            p = mock.patch.object(mod, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.queue({"CUD-1": row("one"), "CUD-2": row("two"), "CUD-3": row("three"), "CUD-9": row("nine")})

    def record(self, route, action, files, approval=None, detail="", outcome="ok"):
        self.logged.append({"route": route, "action": action, "files": files, "approval": approval, "detail": detail, "outcome": outcome})
        return True

    def queue(self, rows):
        s = atl_updates.load_state()
        s["pending"]["jira"].update(rows)
        s.setdefault("run", {}).setdefault("started", "2026-12-24T08:00")
        atl_updates.save_state(s)

    def quiet(self, fn, *a):
        out = Out()
        with redirect_stdout(out):
            return fn(*a)

    def conf(self):
        return json.loads(self.cfg.read_text(encoding="utf-8"))

    def waiting(self):
        return set(atl_updates.load_state()["pending"]["jira"])

    def roots(self):
        return [e["root"] for e in grouping.unmapped()]


class Map(Case):
    def test_a_map_records_the_root_on_the_card_and_its_waiting_tickets_move_there_at_once(self):
        status, out = post({"root": "CUD-1", "card": "pricing"})
        self.assertEqual(status, 200)
        self.assertEqual(self.conf()["card_jira"]["pricing"]["items"], ["CUD-1"])
        self.assertEqual((out["action"], out["card_title"], out["moved"]), ("map", "Pricing", ["CUD-1", "CUD-2", "CUD-3"]))
        self.assertEqual([e["root"] for e in out["items"]], ["CUD-9"])
        self.assertEqual(self.waiting(), {"CUD-1", "CUD-2", "CUD-3", "CUD-9"})   # nothing is cleared: the next pull digests them on the card
        self.assertEqual(self.conf()["filters"], [{"id": "f", "value": "project = CUD"}])   # the rest of the settings is kept

    def test_a_map_is_recorded_in_the_history_without_content(self):
        status, out = post({"root": "CUD-1", "card": "pricing"})
        self.assertTrue(out["logged"])
        self.assertEqual(self.logged, [{"route": "mapping.map", "action": "mapped a Jira item to a card", "files": ["mantis/config/atlassian.json"],
                                        "approval": None, "detail": "CUD-1 to pricing", "outcome": "ok"}])

    def test_a_second_click_is_refused_and_changes_nothing(self):
        post({"root": "CUD-1", "card": "pricing"})
        before = self.cfg.read_text(encoding="utf-8")
        status, out = post({"root": "CUD-1", "card": "pricing"})
        self.assertEqual(status, 400)
        self.assertIn("not waiting for a card", out["error"])
        self.assertEqual(self.cfg.read_text(encoding="utf-8"), before)
        self.assertEqual(len(self.logged), 1)

    def test_the_list_carries_the_hint_and_the_skipped_flag(self):
        got = {e["root"]: e for e in grouping.unmapped(hints=True)}
        self.assertEqual(got["CUD-1"]["hint"][0]["slug"], "pricing")
        self.assertEqual((got["CUD-1"]["skipped"], got["CUD-9"]["hint"]), (False, []))
        self.assertNotIn("hint", grouping.unmapped()[0])   # the pull's own reports do not pay for the hint


class Validation(Case):
    def refused(self, body, words):
        before = self.cfg.read_text(encoding="utf-8")
        status, out = post(body)
        self.assertEqual(status, 400, out)
        self.assertIn(words, out["error"])
        self.assertEqual(self.cfg.read_text(encoding="utf-8"), before)
        self.assertEqual(self.logged, [])

    def test_an_unknown_or_archived_card_is_refused(self):
        self.refused({"root": "CUD-1", "card": "ghost"}, "no card 'ghost'")

    def test_an_empty_root_or_card_is_refused(self):
        self.refused({"root": "", "card": "pricing"}, "No Jira item")
        self.refused({"root": "CUD-1", "card": ""}, "Choose a card")
        self.refused({"root": "CUD-1"}, "Choose a card")

    def test_a_root_that_is_not_waiting_or_is_under_another_item_is_refused(self):
        self.refused({"root": "CUD-404", "card": "pricing"}, "not waiting for a card")
        self.refused({"root": "CUD-2", "card": "pricing"}, "not waiting for a card")   # only the top item is mapped, with all under it

    def test_a_skipped_item_must_be_unskipped_before_it_is_mapped(self):
        self.quiet(post, {"root": "CUD-9", "card": "skip"})   # no packet showed it: it stays waiting, listed as skipped
        self.logged.clear()
        self.refused({"root": "CUD-9", "card": "pricing"}, "Undo the skip first")

    def test_a_mapping_another_entry_would_override_is_refused(self):
        self.cfg.write_text(json.dumps({"card_jira": {"gone": {"feature": None, "items": ["CUD-9"]}}}), encoding="utf-8")   # a card that no longer exists
        self.refused({"root": "CUD-9", "card": "pricing"}, "would still not go to Pricing")

    def test_a_body_that_is_not_an_object_is_a_400(self):
        status, _ = routes.post("/api/mapping", b"[1, 2]")
        self.assertEqual(status, 400)

    def test_an_archived_card_is_not_offered_and_is_refused(self):
        k = Path(self.tmp.name) / "mantis" / "knowledge"
        (k / "features").mkdir(parents=True)
        for slug in ("live", "old"):
            (k / "features" / f"{slug}.md").write_text(f"---\ntitle: {slug.title()}\n---\nbody\n", encoding="utf-8")
        (k / "focus.json").write_text(json.dumps({"archived": ["old"]}), encoding="utf-8")
        with mock.patch.object(pstate, "K", k), mock.patch.object(grouping, "cards", REAL_CARDS):   # the real cards(), not the stand-in
            self.assertEqual(list(REAL_CARDS()), ["live"])
            self.refused({"root": "CUD-9", "card": "old"}, "archived")



class Skip(Case):
    def test_a_skip_keeps_every_row_no_packet_showed_and_says_so(self):
        status, out = self.quiet(post, {"root": "CUD-1", "card": "skip"})
        self.assertEqual(status, 200)
        self.assertEqual(self.conf()["jira_skip"], ["CUD-1"])
        self.assertEqual((out["cleared"], out["kept"]), ([], ["CUD-1", "CUD-2", "CUD-3"]))
        self.assertEqual(self.waiting(), {"CUD-1", "CUD-2", "CUD-3", "CUD-9"})
        e = next(x for x in out["items"] if x["root"] == "CUD-1")
        self.assertTrue(e["skipped"])
        self.assertEqual(self.logged[0]["route"], "mapping.skip")
        self.assertEqual(self.logged[0]["files"], ["mantis/config/atlassian.json"])

    def test_after_a_packet_showed_them_a_skip_clears_only_the_rows_as_shown(self):
        self.quiet(commands.cmd_packet, "none")
        self.queue({"CUD-2": row("two", "2026-12-24T11:00")})   # a later fetch merged a newer change into CUD-2
        status, out = self.quiet(post, {"root": "CUD-1", "card": "skip"})
        self.assertEqual((out["cleared"], out["kept"]), (["CUD-1", "CUD-3"], ["CUD-2"]))
        self.assertEqual(self.waiting(), {"CUD-2", "CUD-9"})
        self.assertIn("mantis/mirror/state.json", self.logged[0]["files"])

    def test_a_repeated_skip_with_nothing_new_to_clear_writes_and_records_nothing(self):
        self.quiet(post, {"root": "CUD-9", "card": "skip"})
        before = self.cfg.read_text(encoding="utf-8")
        status, out = self.quiet(post, {"root": "CUD-9", "card": "skip"})
        self.assertEqual((status, out["changed"], out["logged"]), (200, False, None))
        self.assertEqual(self.cfg.read_text(encoding="utf-8"), before)
        self.assertEqual(len(self.logged), 1)

    def test_a_skip_whose_clear_meets_a_concurrent_save_is_recorded_as_partial(self):
        with mock.patch.object(grouping, "cmd_skip", mock.Mock(side_effect=atl_updates.StateConflict("saved by another step"))):
            status, out = post({"root": "CUD-9", "card": "skip"})
        self.assertEqual(status, 200)
        self.assertIn("no waiting row was cleared", out["note"])
        self.assertEqual(self.conf()["jira_skip"], ["CUD-9"])
        self.assertEqual(self.logged[0]["outcome"], "partial")


class Undo(Case):
    def test_undo_of_a_map_puts_the_item_back_on_the_list(self):
        post({"root": "CUD-1", "card": "pricing"})
        status, out = post({"root": "CUD-1", "card": "pricing", "undo": True})
        self.assertEqual(status, 200)
        self.assertNotIn("pricing", self.conf().get("card_jira", {}))   # the entry the mapping made, now empty, is removed
        self.assertEqual(self.roots(), ["CUD-1", "CUD-9"])
        self.assertEqual(self.logged[-1]["route"], "mapping.undo")

    def test_undo_keeps_a_card_entry_that_holds_more(self):
        self.cfg.write_text(json.dumps({"card_jira": {"pricing": {"feature": "CUD-500", "items": []}}}), encoding="utf-8")
        post({"root": "CUD-9", "card": "pricing"})
        post({"root": "CUD-9", "card": "pricing", "undo": True})
        self.assertEqual(self.conf()["card_jira"]["pricing"], {"feature": "CUD-500", "items": []})

    def jira(self):
        return atl_updates.load_state()["pending"]["jira"]

    def test_undo_of_a_skip_puts_back_exactly_the_rows_it_cleared(self):
        self.quiet(commands.cmd_packet, "none")
        before = {k: v for k, v in self.jira().items() if k in ("CUD-1", "CUD-2", "CUD-3")}
        run_before = atl_updates.load_state()["run"].get("skipped", [])
        self.quiet(post, {"root": "CUD-1", "card": "skip"})
        self.assertEqual(self.waiting(), {"CUD-9"})
        status, out = post({"root": "CUD-1", "card": "skip", "undo": True})
        self.assertEqual((status, self.conf()["jira_skip"]), (200, []))
        self.assertEqual((out["restored"], out["kept_newer"], out["unknown"], out["had_record"]), (["CUD-1", "CUD-2", "CUD-3"], [], [], True))
        self.assertEqual({k: v for k, v in self.jira().items() if k in before}, before)   # byte for byte as they were
        self.assertEqual(atl_updates.load_state()["run"].get("skipped", []), run_before)
        self.assertIn("mantis/mirror/state.json", self.logged[-1]["files"])
        self.assertIn("3 row(s) put back", self.logged[-1]["detail"])
        self.assertFalse((self.mirror / "skip-undo.json").exists() and json.loads((self.mirror / "skip-undo.json").read_text(encoding="utf-8")))

    def test_undo_never_overwrites_a_newer_change_under_the_same_key(self):
        self.quiet(commands.cmd_packet, "none")
        self.quiet(post, {"root": "CUD-9", "card": "skip"})
        newer = row("nine, edited later", "2026-12-24T15:00")
        self.queue({"CUD-9": newer})   # something queued a newer row under the key after the skip
        status, out = post({"root": "CUD-9", "card": "skip", "undo": True})
        self.assertEqual((out["restored"], out["kept_newer"]), ([], ["CUD-9"]))
        self.assertEqual(self.jira()["CUD-9"], newer)

    def test_rows_the_skip_kept_waiting_are_not_doubled_or_touched(self):
        self.quiet(commands.cmd_packet, "none")
        self.queue({"CUD-2": row("two", "2026-12-24T11:00")})   # not as shown: the skip keeps it
        kept = self.jira()["CUD-2"]
        self.quiet(post, {"root": "CUD-1", "card": "skip"})
        status, out = post({"root": "CUD-1", "card": "skip", "undo": True})
        self.assertEqual(out["restored"], ["CUD-1", "CUD-3"])
        self.assertEqual(self.jira()["CUD-2"], kept)

    def test_a_fresh_skip_ignores_a_stale_record_left_for_the_item(self):
        (self.mirror / "skip-undo.json").write_text(json.dumps({"CUD-9": {"complete": True, "rows": {"CUD-5": row("stale")}, "added_to_run": []}}), encoding="utf-8")
        self.quiet(commands.cmd_packet, "none")
        self.quiet(post, {"root": "CUD-9", "card": "skip"})
        status, out = post({"root": "CUD-9", "card": "skip", "undo": True})
        self.assertEqual(out["restored"], ["CUD-9"])
        self.assertNotIn("CUD-5", self.waiting(), "a row from the stale record is not put back")

    def test_undo_of_a_skip_with_no_record_whose_rows_still_wait_says_they_were_never_cleared(self):
        self.cfg.write_text(json.dumps({"jira_skip": ["CUD-9"]}), encoding="utf-8")   # skipped after a backup that was then restored: CUD-9 waits
        status, out = post({"root": "CUD-9", "card": "skip", "undo": True})
        self.assertEqual((status, out["had_record"], out["still_waiting"]), (200, False, ["CUD-9"]))
        self.assertIn("never cleared and still wait for review", out["note"])
        self.assertIn("CUD-9", self.waiting())

    def test_a_skip_without_a_record_is_undone_but_says_no_rows_came_back(self):
        self.cfg.write_text(json.dumps({"jira_skip": ["CUD-9"]}), encoding="utf-8")   # skipped in chat, before Sources kept a record
        s = atl_updates.load_state(); s["pending"]["jira"].pop("CUD-9"); atl_updates.save_state(s)
        status, out = post({"root": "CUD-9", "card": "skip", "undo": True})
        self.assertEqual((status, out["had_record"], out["restored"], self.conf()["jira_skip"]), (200, False, [], []))
        self.assertIn("none were put back", out["note"])
        self.assertIn("(no record of the skip)", self.logged[-1]["detail"])

    def test_a_skip_whose_record_cannot_be_written_changes_nothing(self):
        self.quiet(commands.cmd_packet, "none")
        before = (self.cfg.read_text(encoding="utf-8"), dict(self.jira()))
        with mock.patch("pullkit.skipundo._update", mock.Mock(side_effect=OSError("disk full"))):
            status, out = post({"root": "CUD-9", "card": "skip"})
        self.assertEqual(status, 400)
        self.assertIn("The skip was not made", out["error"])
        self.assertEqual((self.cfg.read_text(encoding="utf-8"), dict(self.jira())), before)

    def test_an_undo_that_meets_a_busy_state_puts_nothing_back_and_keeps_the_skip(self):
        self.quiet(commands.cmd_packet, "none")
        self.quiet(post, {"root": "CUD-9", "card": "skip"})
        with mock.patch.object(atl_updates, "save_state", mock.Mock(side_effect=atl_updates.StateConflict("saved by another step"))):
            status, out = post({"root": "CUD-9", "card": "skip", "undo": True})
        self.assertEqual(status, 400)
        self.assertEqual(self.conf()["jira_skip"], ["CUD-9"])
        self.assertNotIn("CUD-9", self.waiting())
        status, out = post({"root": "CUD-9", "card": "skip", "undo": True})   # tried again once it is free: the rows come back
        self.assertEqual((status, out["restored"]), (200, ["CUD-9"]))

    def test_an_undo_with_nothing_to_take_back_is_refused(self):
        for body in ({"root": "CUD-1", "card": "pricing", "undo": True}, {"root": "CUD-1", "card": "skip", "undo": True}, {"root": "", "card": "skip", "undo": True}):
            status, out = post(body)
            self.assertEqual(status, 400, body)
        self.assertEqual(self.logged, [])

    def test_undo_must_be_the_literal_true(self):
        status, out = post({"root": "CUD-1", "card": "pricing", "undo": "yes"})   # not an undo: a map
        self.assertEqual((status, out["action"]), (200, "map"))


class History(Case):
    def test_a_history_that_cannot_be_written_is_said_and_the_change_stands(self):
        with mock.patch.object(knowledge_log, "record", lambda *a, **k: False):
            status, out = post({"root": "CUD-1", "card": "pricing"})
        self.assertEqual((status, out["logged"]), (200, False))
        self.assertIn("not recorded in the history", out["log_note"])
        self.assertEqual(self.conf()["card_jira"]["pricing"]["items"], ["CUD-1"])

    def test_a_history_that_raises_counts_as_not_written(self):
        with mock.patch.object(knowledge_log, "record", mock.Mock(side_effect=OSError("disk full"))):
            status, out = post({"root": "CUD-1", "card": "pricing"})
        self.assertEqual((status, out["logged"]), (200, False))


class Lock(Case):
    def test_a_mapping_waits_for_the_state_lock_and_refuses_when_it_stays_held(self):
        held = buildlock.Lock(self.mirror / "state.lock")
        held.acquire(wait_seconds=5)
        try:
            with mock.patch.object(grouping, "LOCK_WAIT", 0.5):
                status, out = post({"root": "CUD-1", "card": "pricing"})
        finally:
            held.release()
        self.assertEqual(status, 400)
        self.assertIn("Nothing was changed", out["error"])
        self.assertNotIn("card_jira", self.conf())

    def test_a_checkpoint_saved_while_a_mapping_runs_is_kept(self):
        """record_runs (a fetch's checkpoints) starts while the mapping holds the lock: it waits, reads the file again and keeps the mapping;
        the mapping read the file under the lock, so it cannot overwrite the checkpoint."""
        real, started = atl_updates.card_of, []

        def slow(*a, **k):
            if not started:
                t = threading.Thread(target=atl_updates.record_runs, args=({"f": ("project = CUD", "2026-12-24T10:00", {"n": 1})},))
                started.append(t)
                t.start()
                time.sleep(0.6)   # record_runs would have saved by now without the lock
            return real(*a, **k)
        with mock.patch.object(atl_updates, "card_of", slow):
            status, _ = post({"root": "CUD-1", "card": "pricing"})
        started[0].join(10)
        c = self.conf()
        self.assertEqual(status, 200)
        self.assertEqual(c["card_jira"]["pricing"]["items"], ["CUD-1"])
        self.assertEqual(c["filters"][0]["last_run"], "2026-12-24T10:00")


class OverHttp(Case):
    def setUp(self):
        super().setUp()
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler.Quiet)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def send(self, body, origin):
        req = urllib.request.Request(self.url + "/api/mapping", data=json.dumps(body).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json", **({"Origin": origin} if origin else {})})
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                return r.status, json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                return e.code, json.loads(e.read() or b"{}")
            finally:
                e.close()

    def test_the_site_can_map_and_another_site_cannot(self):
        self.assertEqual(self.send({"root": "CUD-1", "card": "pricing"}, "https://evil.example")[0], 403)
        self.assertNotIn("card_jira", self.conf())
        status, out = self.send({"root": "CUD-1", "card": "pricing"}, f"http://localhost:{PORT}")
        self.assertEqual((status, out["moved"]), (200, ["CUD-1", "CUD-2", "CUD-3"]))


if __name__ == "__main__":
    unittest.main()
