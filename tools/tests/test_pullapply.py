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
