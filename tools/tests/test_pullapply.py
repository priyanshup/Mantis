"""The limited in-app pull route (pullkit/apply.py): preview writes nothing, apply writes exactly the saved bytes, a stale or tampered proposal is refused, a failed write is
put back, items are marked only after the writes, a repeated click is safe, and Undo never overwrites a newer edit. Made-up packet, digest and card in a temp folder."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import base64, hashlib, json, tempfile, unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

from knowledge import knowledge_log
import pulldraft
from atlassian import atl_store, atl_updates
from pullkit import apply, appview
from tests.test_pulldraft import CARD, DAY, DIGEST, DOC, PACKET

IDS = ["AB-10", "AB-11", "AB-12", "555"]


def tree(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(root).rglob("*")) if p.is_file()}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.M = Path(self.tmp.name)
        self.logdir = tempfile.TemporaryDirectory()
        self.addCleanup(self.logdir.cleanup)
        for rel, text in (("02_digests/" + DOC + ".md", DIGEST), ("knowledge/features/widgets.md", CARD), (f"mirror/packets/{DAY}-widgets.md", PACKET)):
            p = self.M / rel
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(text.encode("utf-8"))
        self.marked, self.expects = [], []
        self.state = {"pending": {"jira": {k: {"v": 1} for k in IDS[:3]}, "confluence": {"555": {"version": 9}}}, "base": {}}
        for patch in (mock.patch.object(apply, "M", self.M), mock.patch.object(appview, "M", self.M),
                      mock.patch.object(apply, "MARK", lambda ids, expect=None: self.marked.append(list(ids)) or self.expects.append(expect) or list(ids)),
                      mock.patch.object(apply, "_state", lambda: self.state), mock.patch.object(appview, "_state", lambda: self.state),
                      mock.patch.object(appview, "_restore_marks", lambda marks: self.restored.append(marks)), mock.patch("backup.make", lambda *a, **k: None),
                      mock.patch.object(knowledge_log, "LOG", Path(self.logdir.name) / "knowledge-history.jsonl")):   # the history goes to its own temp folder
            patch.start()
            self.addCleanup(patch.stop)
        self.restored = []

    def proposal(self, **over):
        plan = apply.plan_card("widgets", PACKET, DAY, self.M)
        plan.update(title="Widgets", waiting=4, left_for_chat=0, pending_sig=apply._pending_sig(self.state, plan["ids"]))
        p = {"id": "abc123", "created": datetime.now().isoformat(timespec="seconds"), "expires": (datetime.now() + timedelta(hours=24)).isoformat(timespec="seconds"),
             "day": DAY, "cards": {"widgets": plan}, "applied": {}, **over}
        p["seal"] = apply._seal(p)
        apply._write(self.M / "state" / "pull-proposal.json", json.dumps(p).encode("utf-8"))
        return p

    def dig(self):
        return (self.M / "02_digests" / (DOC + ".md"))

    def card(self):
        return self.M / "knowledge" / "features" / "widgets.md"


class Preview(Base):
    def test_preview_writes_nothing_but_the_proposal_and_lists_exactly_the_three_writes(self):
        before = tree(self.M)
        p = self.proposal()
        after = tree(self.M)
        self.assertEqual({k for k in after if before.get(k) != after[k]}, {"state/pull-proposal.json"})
        c = p["cards"]["widgets"]
        self.assertEqual([w["kind"] for w in c["writes"]], ["packet_copy", "digest", "card_note"])
        self.assertEqual(c["ids"], IDS)

    def test_what_is_not_this_routes_stays_for_chat(self):
        self.assertFalse(apply.plan_card("widgets", PACKET.replace("This month's pull digest: " + DOC, "No pull digest for this card this month yet"), DAY, self.M)["eligible"])
        self.assertFalse(apply.plan_card("widgets", "# nothing\n", DAY, self.M)["eligible"])


class Apply(Base):
    def test_apply_writes_the_saved_bytes_and_they_equal_what_the_chat_route_writes(self):
        p = self.proposal()
        res = apply.apply_proposal("abc123", ["widgets"])
        self.assertEqual(res["widgets"]["state"], "applied")
        for w in p["cards"]["widgets"]["writes"]:   # exactly the previewed bytes
            self.assertEqual((self.M / w["path"]).read_bytes(), base64.b64decode(w["after_b64"]))
        other = Path(tempfile.mkdtemp())   # the same draft made by the chat route on a second copy
        for rel in ("02_digests/" + DOC + ".md", "knowledge/features/widgets.md", f"mirror/packets/{DAY}-widgets.md"):
            (other / rel).parent.mkdir(parents=True, exist_ok=True)
            (other / rel).write_bytes({"02_digests/" + DOC + ".md": DIGEST, "knowledge/features/widgets.md": CARD}.get(rel, PACKET).encode("utf-8"))
        pulldraft.apply("widgets", DAY, other)
        pulldraft.cardnote("widgets", DAY, DOC, other)
        self.assertEqual(self.dig().read_bytes(), (other / "02_digests" / (DOC + ".md")).read_bytes())
        self.assertEqual(self.card().read_bytes(), (other / "knowledge" / "features" / "widgets.md").read_bytes())
        self.assertEqual(self.marked, [IDS])

    def test_no_write_without_apply_and_a_wrong_id_writes_nothing(self):
        self.proposal()
        before = tree(self.M)
        with self.assertRaises(ValueError):
            apply.apply_proposal("someone-elses", ["widgets"])
        self.assertEqual(tree(self.M), before)
        self.assertEqual(self.marked, [])

    def test_a_destination_changed_since_the_preview_refuses_the_card_and_writes_nothing(self):
        self.proposal()
        self.dig().write_bytes(self.dig().read_bytes() + b"\nsomeone's edit\n")
        before = tree(self.M)
        res = apply.apply_proposal("abc123", ["widgets"])
        self.assertEqual(res["widgets"]["state"], "refused")
        self.assertIn("changed since the preview", res["widgets"]["detail"])
        self.assertEqual({k for k in tree(self.M) if before.get(k) != tree(self.M)[k]}, set())
        self.assertEqual(self.marked, [])

    def test_items_that_changed_or_a_changed_packet_refuse_too(self):
        self.proposal()
        self.state["pending"]["jira"]["AB-10"] = {"v": 2}
        self.assertEqual(apply.apply_proposal("abc123", ["widgets"])["widgets"]["state"], "refused")
        self.state["pending"]["jira"]["AB-10"] = {"v": 1}
        (self.M / "mirror" / "packets" / f"{DAY}-widgets.md").write_bytes(PACKET.encode("utf-8") + b"\nmore\n")
        self.assertEqual(apply.apply_proposal("abc123", ["widgets"])["widgets"]["state"], "refused")

    def test_an_old_or_altered_proposal_is_refused_as_a_whole(self):
        self.proposal(expires=(datetime.now() - timedelta(minutes=1)).isoformat(timespec="seconds"))
        with self.assertRaisesRegex(ValueError, "older than"):
            apply.apply_proposal("abc123", ["widgets"])
        p = self.proposal()
        p["cards"]["widgets"]["writes"][1]["after_b64"] = base64.b64encode(b"tampered").decode()   # the bytes changed, the seal did not
        apply._write(self.M / "state" / "pull-proposal.json", json.dumps(p).encode("utf-8"))
        with self.assertRaisesRegex(ValueError, "seal"):
            apply.apply_proposal("abc123", ["widgets"])
        self.assertEqual(self.marked, [])

    def test_a_failed_write_is_put_back_and_nothing_is_marked(self):
        self.proposal()
        before = tree(self.M)
        real = apply._write
        calls = []

        def flaky(path, data):
            calls.append(path)
            if str(path).endswith("widgets.md") and "knowledge" in str(path):
                raise OSError("disk full")
            return real(path, data)
        with mock.patch.object(apply, "_write", flaky):
            res = apply.apply_proposal("abc123", ["widgets"])
        self.assertEqual(res["widgets"]["state"], "failed")
        self.assertIn("put back", res["widgets"]["detail"])
        self.assertEqual({k for k, v in tree(self.M).items() if k not in ("state/pull-proposal.json",) and not k.startswith("state/pull-undo") and before.get(k) != v}, set())
        self.assertFalse((self.M / "01_sources" / DOC / f"{DAY}.md").exists())
        self.assertEqual(self.marked, [])

    def test_marks_wait_for_the_writes_and_a_failed_mark_is_reported_and_retried(self):
        self.proposal()
        with mock.patch.object(apply, "MARK", mock.Mock(side_effect=RuntimeError("state locked"))):
            res = apply.apply_proposal("abc123", ["widgets"])
        self.assertEqual(res["widgets"]["state"], "written_not_marked")
        self.assertIn("retry", res["widgets"]["detail"])
        self.assertTrue(self.card().read_bytes().count(b"Changes of") == 1)   # written once
        again = apply.apply_proposal("abc123", ["widgets"])
        self.assertEqual(again["widgets"]["state"], "applied")
        self.assertEqual(self.card().read_bytes().count(b"Changes of"), 1)   # the retry wrote nothing more

    def test_a_repeated_click_writes_nothing_again_and_overlapping_applies_are_refused(self):
        self.proposal()
        apply.apply_proposal("abc123", ["widgets"])
        snap = tree(self.M)
        self.assertEqual(apply.apply_proposal("abc123", ["widgets", "widgets"])["widgets"]["state"], "already_applied")
        self.assertEqual({k for k, v in tree(self.M).items() if k != "state/pull-proposal.json" and snap.get(k) != v}, set())
        self.assertEqual(self.marked, [IDS])
        self.assertEqual(self.expects, [{k: atl_updates.row_sig(r) for src in ("jira", "confluence") for k, r in self.state["pending"][src].items()}])   # as checked
        apply._APPLY.acquire()
        self.addCleanup(lambda: apply._APPLY.locked() and apply._APPLY.release())
        with self.assertRaisesRegex(ValueError, "Another apply"):
            apply.apply_proposal("abc123", ["widgets"])


class AChangeDuringTheApply(Base):
    """The real pull state on a temporary mirror: a fetch that merges a newer change into an item while the apply makes its backup or writes must not
    have that change cleared unseen (round 8, 2026-12-24). Before, the mark cleared every item of the card, as it was at mark time."""

    def setUp(self):
        super().setUp()
        mirror = self.M / "mirror"
        for patch in (mock.patch.object(atl_store, "MIRROR", mirror), mock.patch.object(apply, "_state", atl_updates.load_state),
                      mock.patch.object(apply, "MARK", lambda ids, expect=None: atl_updates.mark_digested(ids, expect=expect))):
            patch.start()
            self.addCleanup(patch.stop)
        s = atl_updates.load_state()
        s["pending"] = json.loads(json.dumps(self.state["pending"]))
        atl_updates.save_state(s)
        self.state = atl_updates.load_state()

    def fetch_merges(self, key, *a, **k):
        s = atl_updates.load_state()
        s["pending"]["jira"][key] = {"v": 2, "changes": ["description edited"]}
        atl_updates.save_state(s)

    def test_an_item_changed_during_the_backup_stays_waiting_and_is_named(self):
        self.proposal()
        with mock.patch("backup.make", lambda *a, **k: self.fetch_merges("AB-11")):
            res = apply.apply_proposal("abc123", ["widgets"])
        r = res["widgets"]
        self.assertEqual(r["state"], "applied")
        left = atl_updates.load_state()["pending"]
        self.assertEqual(set(left["jira"]), {"AB-11"})
        self.assertEqual(left["jira"]["AB-11"]["v"], 2)
        self.assertIn("AB-11", r["detail"])
        self.assertNotIn("AB-11", r["marks"]["rows"])   # Undo puts back only what this apply cleared
        self.assertEqual(sorted(r["marks"]["cleared"]), sorted(["AB-10", "AB-12", "555"]))

    def test_a_retried_mark_uses_the_fingerprints_of_the_check(self):
        self.proposal()
        with mock.patch.object(apply, "MARK", mock.Mock(side_effect=RuntimeError("state locked"))):
            self.assertEqual(apply.apply_proposal("abc123", ["widgets"])["widgets"]["state"], "written_not_marked")
        self.fetch_merges("AB-12")
        again = apply.apply_proposal("abc123", ["widgets"])["widgets"]
        self.assertEqual(again["state"], "applied")
        self.assertEqual(set(atl_updates.load_state()["pending"]["jira"]), {"AB-12"})
        self.assertIn("AB-12", again["detail"])

    def test_a_failed_mark_recorded_without_fingerprints_retries_only_while_nothing_changed(self):
        p = self.proposal()
        p["applied"]["widgets"] = {"state": "written_not_marked", "marks": {"rows": {}, "base": {}, "cleared": []}}
        p["seal"] = apply._seal(p)
        apply._write(self.M / "state" / "pull-proposal.json", json.dumps(p).encode("utf-8"))
        self.fetch_merges("AB-10")
        r = apply.apply_proposal("abc123", ["widgets"])["widgets"]
        self.assertEqual(r["state"], "written_not_marked")
        self.assertEqual(len(atl_updates.load_state()["pending"]["jira"]), 3)


class Undo(Base):
    def test_undo_puts_back_what_was_written(self):
        self.proposal()
        before = {"d": self.dig().read_bytes(), "c": self.card().read_bytes()}
        apply.apply_proposal("abc123", ["widgets"])
        self.assertEqual(appview.undo("abc123")["widgets"]["state"], "undone")
        self.assertEqual((self.dig().read_bytes(), self.card().read_bytes()), (before["d"], before["c"]))
        self.assertFalse((self.M / "01_sources" / DOC / f"{DAY}.md").exists())
        self.assertEqual(len(self.restored), 1)

    def test_undo_never_overwrites_a_newer_edit(self):
        self.proposal()
        apply.apply_proposal("abc123", ["widgets"])
        edited = self.card().read_bytes() + b"\nmy later edit\n"
        self.card().write_bytes(edited)
        res = appview.undo("abc123")["widgets"]
        self.assertEqual(res["state"], "undo_partial")
        self.assertEqual(self.card().read_bytes(), edited)   # kept
        self.assertEqual(self.restored, [])   # the items stay marked digested


def _fail_once(target, exc):
    """A replacement for Path.write_bytes, os.replace and atl_store._win.replace that raises exc once for the file `target`, then behaves as before."""
    import os
    from pathlib import Path as P
    state, real_wb, real_rep, real_win = {"n": 0}, P.write_bytes, os.replace, atl_store._win.replace

    def hit(dst):
        if os.path.abspath(str(dst)) == os.path.abspath(str(target)) and not state["n"]:
            state["n"] += 1
            raise exc
    def wb(self, data):
        hit(self)
        return real_wb(self, data)
    def rep(src, dst, *a, **k):
        hit(dst)
        return real_rep(src, dst, *a, **k)
    def win(src, dst):
        hit(dst)
        return real_win(src, dst)
    return state, (mock.patch.object(P, "write_bytes", wb), mock.patch("os.replace", rep), mock.patch.object(atl_store._win, "replace", win))


class WriteRetry(Base):
    """L20 (2026-12-29 bug hunt): apply's own writer had a fixed tmp name and no retry; a momentary hold (OneDrive, a scanner) failed the card."""

    def test_a_momentary_permission_error_on_replace_is_retried(self):
        self.proposal()
        state, patches = _fail_once(self.card(), PermissionError(13, "held by another program"))
        with patches[0], patches[1], patches[2]:
            res = apply.apply_proposal("abc123", ["widgets"])["widgets"]
        self.assertEqual(state["n"], 1, "the hold was hit")
        self.assertEqual(res["state"], "applied", res.get("detail"))


REAL_RESTORE = appview._restore_marks


class ApplyInterrupted(Base):
    """M1 (2026-12-29 bug hunt): the proposal recorded each card's result only after every card, so a kill or an escaped error after a card's
    writes left no record: Undo found nothing and Apply refused ("now exists")."""

    def kill_after_mark(self):
        real_mark = apply.MARK

        def killed(ids, expect=None):
            real_mark(ids, expect)
            raise KeyboardInterrupt   # the server stopped, or the PC slept or restarted, just after the marks
        with mock.patch.object(apply, "MARK", killed):
            with self.assertRaises(KeyboardInterrupt):
                apply.apply_proposal("abc123", ["widgets"])

    def test_a_process_killed_after_the_writes_leaves_no_undo_and_no_retry(self):
        self.proposal()
        before = (self.dig().read_bytes(), self.card().read_bytes())
        self.kill_after_mark()
        p = json.loads((self.M / "state" / "pull-proposal.json").read_text(encoding="utf-8"))
        self.assertTrue(p["applied"].get("widgets"), "the card's files were written and its items marked, yet nothing records it")
        res = appview.undo("abc123")
        self.assertEqual(res.get("widgets", {}).get("state"), "undone", res)
        self.assertEqual((self.dig().read_bytes(), self.card().read_bytes()), before)
        self.assertFalse((self.M / "01_sources" / DOC / f"{DAY}.md").exists())
        self.assertEqual(len(self.restored), 1)

    def test_apply_again_after_a_kill_finishes_the_marks_without_writing_again(self):
        self.proposal()
        self.kill_after_mark()
        again = apply.apply_proposal("abc123", ["widgets"])["widgets"]
        self.assertEqual(again["state"], "applied", again)
        self.assertEqual(self.card().read_bytes().count(b"Changes of"), 1)

    def test_an_error_reading_the_state_after_the_writes_keeps_a_record(self):
        self.proposal()
        calls = []

        def flaky():
            calls.append(1)
            if len(calls) > 1:   # the first read is the check before any write; the next is after the card's writes
                raise OSError("state.json held")
            return self.state
        with mock.patch.object(apply, "_state", flaky):
            try:
                res = apply.apply_proposal("abc123", ["widgets"])["widgets"]
            except OSError:
                res = {}
        p = json.loads((self.M / "state" / "pull-proposal.json").read_text(encoding="utf-8"))
        self.assertEqual(p["applied"].get("widgets", {}).get("state"), "written_not_marked", (res, p["applied"]))


class UndoInterrupted(Base):
    """H4 (2026-12-29 bug hunt): an Undo stopped part way (a held file, a conflicting save of the pull state) could never be finished: the retry
    saw files Undo itself had put back as "edited since" and left the items marked digested."""

    def test_undo_whose_mark_restore_hits_a_conflict_can_never_restore_the_marks(self):
        self.proposal()
        self.assertEqual(apply.apply_proposal("abc123", ["widgets"])["widgets"]["state"], "applied")
        calls = []

        def conflict_once(marks):
            calls.append(marks)
            if len(calls) == 1:
                raise atl_updates.StateConflict("another step saved")
        with mock.patch.object(appview, "_restore_marks", conflict_once):
            with self.assertRaises(atl_updates.StateConflict):
                appview.undo("abc123")
            res = appview.undo("abc123")   # the error says "run this step again"
        self.assertEqual(res["widgets"]["state"], "undone", res)
        self.assertEqual(len(calls), 2)

    def test_undo_stopped_by_a_held_file_finishes_on_retry(self):
        self.proposal()
        before = (self.dig().read_bytes(), self.card().read_bytes())
        apply.apply_proposal("abc123", ["widgets"])
        state, patches = _fail_once(self.dig(), PermissionError(13, "held by another program"))
        with patches[0], patches[1], patches[2], mock.patch.object(atl_store, "REPLACE_WAIT_S", 0.0):
            with self.assertRaises(PermissionError):
                appview.undo("abc123")   # the card is put back, then the digest is held
            res = appview.undo("abc123")
        self.assertEqual(res["widgets"]["state"], "undone", res)
        self.assertEqual((self.dig().read_bytes(), self.card().read_bytes()), before)
        self.assertEqual(len(self.restored), 1)

    def test_restoring_the_marks_retries_a_conflict_and_puts_back_only_what_was_cleared(self):
        mirror = self.M / "mirror"
        with mock.patch.object(atl_store, "MIRROR", mirror), mock.patch.object(appview, "_state", atl_updates.load_state):
            s = atl_updates.load_state()
            s["pending"]["jira"] = {}
            atl_updates.save_state(s)
            real, n = atl_updates.save_state, []

            def conflict_once(st):
                n.append(1)
                if len(n) == 1:
                    raise atl_updates.StateConflict("a fetch saved meanwhile")
                return real(st)
            with mock.patch.object(atl_updates, "save_state", conflict_once):
                REAL_RESTORE({"rows": {"AB-10": {"v": 1}, "AB-11": {"v": 1}}, "base": {}, "cleared": ["AB-10"]})
            self.assertEqual(set(atl_updates.load_state()["pending"]["jira"]), {"AB-10"})


class FetchAndApply(Base):
    """L22 (2026-12-29 bug hunt): Apply, Undo and the site's fetch did not refuse each other, so the last to write pull-proposal.json won."""

    def test_apply_is_refused_while_a_fetch_runs(self):
        self.proposal()
        apply._FETCH.acquire()
        try:
            before = tree(self.M)
            with self.assertRaisesRegex(ValueError, "fetch"):
                apply.apply_proposal("abc123", ["widgets"])
            with self.assertRaisesRegex(ValueError, "fetch"):
                appview.undo("abc123")
            self.assertEqual(tree(self.M), before)
        finally:
            apply._FETCH.release()

    def test_a_preview_is_refused_while_an_apply_runs(self):
        p = self.proposal()
        from pullkit import grouping, state as pstate
        got = {}

        def backup_during_which_a_fetch_previews(*a, **k):
            with mock.patch.object(pstate, "state", lambda: self.state), mock.patch.object(pstate, "cards", lambda: {}), \
                 mock.patch.object(grouping, "grouped", lambda s, cs: {}):
                try:
                    apply.make_preview()
                    got["preview"] = "written"
                except ValueError as e:
                    got["preview"] = str(e)
        with mock.patch("backup.make", backup_during_which_a_fetch_previews):
            apply.apply_proposal("abc123", ["widgets"])
        self.assertIn("apply", got["preview"])
        on_disk = json.loads((self.M / "state" / "pull-proposal.json").read_text(encoding="utf-8"))
        self.assertEqual(on_disk["id"], p["id"])
        self.assertEqual(on_disk["applied"]["widgets"]["state"], "applied")


class ViaAppSticks(unittest.TestCase):
    """M3 (2026-12-29 bug hunt): the site's fetch marked the run via=app and nothing cleared it, so a later chat pull was not seen as open."""

    def fetch(self, run, **kw):
        from pullkit import commands
        saved = {}
        full = {"run": dict(run, noise={"jira": {}, "confluence": {}}), "pending": {"jira": {}, "confluence": {}}, "base": {}}
        with mock.patch.object(commands, "state", lambda: full), \
             mock.patch.object(atl_updates, "save_state", lambda s: saved.update(json.loads(json.dumps(s)))), \
             mock.patch.object(atl_updates, "check", lambda conf, log=print: {}), \
             mock.patch.object(commands, "cmd_plan", lambda *a, **k: None), \
             mock.patch("atlassian.atl_client.load_config", lambda: {"filters": []}), \
             mock.patch.object(atl_updates, "filters", lambda conf: []), mock.patch.object(commands, "say", lambda *a: None):
            commands.cmd_fetch(**kw)
        return saved.get("run", {})

    def test_chat_pull_after_a_site_fetch_is_not_open(self):
        run = self.fetch({"started": "2026-12-20T09:00", "via": "app"})   # the owner says "pull" in chat
        self.assertNotEqual(run.get("via"), "app", run)
        self.assertGreater(run.get("started", ""), "2026-12-20T09:00", "the chat pull starts its own span")
        self.assertIn("noise", run)

    def test_the_site_fetch_marks_its_own_run(self):
        self.assertEqual(self.fetch({}, via="app").get("via"), "app")



class Routes(Base):
    def test_the_routes_exist_and_a_field_claiming_a_click_is_not_approval(self):
        from webserver import routes
        for path in ("/api/pull-fetch", "/api/pull-apply", "/api/pull-undo"):
            self.assertIn(path, routes.ROUTES)   # the handler's origin check covers every route in this table
        self.proposal()
        before = tree(self.M)
        status, answer = routes.post("/api/pull-apply", json.dumps({"proposal": "not-the-saved-id", "cards": ["widgets"], "approved": True, "clicked": True}).encode("utf-8"))
        self.assertEqual(status, 409)
        self.assertIn("not the saved one", answer["error"])
        self.assertEqual(tree(self.M), before)


if __name__ == "__main__":
    unittest.main()
