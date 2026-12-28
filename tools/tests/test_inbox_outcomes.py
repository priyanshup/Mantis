"""Inbox outcomes (tools/inbox_outcomes.py): every file gets an explicit outcome, remembered by name and content hash. Fixture files only, in a temp folder."""
import json
import sys
import tempfile
import unittest
import unittest.mock
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import inbox_outcomes as io


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); root = Path(self.tmp.name)
        self._old = (io.INBOX, io.CONFIG, io.KEPT_COPIES); io.INBOX = root / "00_inbox"; io.CONFIG = root / "config" / "inbox.json"; io.INBOX.mkdir(); io._confirmed.clear()
        self.sources = root / "01_sources"; io.KEPT_COPIES = (self.sources, root / "03_archive"); io._copy_hash.clear()
        from knowledge import knowledge_log   # decisions are recorded in the knowledge history: never the real one from a test
        self._rec = unittest.mock.patch.object(knowledge_log, "record", return_value=True); self._rec.start()

    def tearDown(self):
        self._rec.stop(); io.INBOX, io.CONFIG, io.KEPT_COPIES = self._old; self.tmp.cleanup()

    def ingest(self, name, doc="MANTIS-DOC-0001", dated="2026-12-01.md"):
        """What ingest does: the original is saved under the sources (renamed), leaves the inbox, and the digest names it as its source."""
        dest = self.sources / doc / dated; dest.parent.mkdir(parents=True, exist_ok=True); (io.INBOX / name).replace(dest)
        dg = self.sources.parent / "02_digests"; dg.mkdir(exist_ok=True)
        (dg / f"{doc}.md").write_text(f"---\ndocument_id: {doc}\nsource_file: 01_sources/{doc}/{dated}\n---\n", encoding="utf-8")

    def put(self, name, text="hello"):
        (io.INBOX / name).write_text(text, encoding="utf-8")


class Outcomes(Base):
    def test_new_files_need_a_decision_and_answers_and_edits_are_not_files(self):
        self.put("notes.md"); self.put("answers-2026-01-01.md"); self.put("edit-x.md"); self.put(".hidden")
        self.assertEqual(io.needs_decision(), ["notes.md"])
        self.assertEqual(io.waiting_names(), ["notes.md"])

    def test_not_relevant_leaves_the_list_the_count_and_the_pull_but_never_the_disk(self):
        self.put("a.md"); self.put("b.md")
        io.decide(["a.md"], "dismissed", "a draft")
        self.assertEqual(io.needs_decision(), ["b.md"]); self.assertEqual(io.waiting_names(), ["b.md"])
        self.assertTrue((io.INBOX / "a.md").exists())
        h = io.payload()["history"]; self.assertEqual((h[0]["name"], h[0]["state"], h[0]["reason"]), ("a.md", "dismissed", "a draft"))

    def test_it_comes_back_only_when_its_content_changes(self):
        self.put("a.md", "v1"); io.decide(["a.md"], "dismissed")
        self.assertEqual(io.needs_decision(), [])
        self.put("a.md", "v1")   # rewritten with the same content
        self.assertEqual(io.needs_decision(), [])
        self.put("a.md", "v2")
        self.assertEqual(io.needs_decision(), ["a.md"])
        self.assertIn("changed", io.load()["items"]["a.md"]["note"])

    def _edit_same_size_same_mtime(self, name, text):
        import os
        p = io.INBOX / name; st = p.stat()
        p.write_text(text, encoding="utf-8"); os.utime(p, ns=(st.st_atime_ns, st.st_mtime_ns))
        self.assertEqual((p.stat().st_size, p.stat().st_mtime_ns), (st.st_size, st.st_mtime_ns))

    def test_a_same_size_edit_with_the_timestamp_restored_is_still_detected(self):
        for state in ("dismissed", "reference", "snoozed"):
            n = f"{state}.md"; self.put(n, "aaaa")
            if state == "reference":
                io.decide([n], state, link={"kind": "task", "label": "T1"})
            else:
                io.decide([n], state, until=(date.today() + timedelta(days=5)).isoformat() if state == "snoozed" else "")
            self.assertNotIn(n, io.needs_decision())
            self._edit_same_size_same_mtime(n, "bbbb")
            self.assertIn(n, io.needs_decision(), state)
            it = io.load()["items"][n]; self.assertEqual(it["state"], "pending"); self.assertIn("changed since you decided", it["note"])
            self.assertNotIn("until", it)

    def test_unchanged_content_stays_decided_on_a_full_scan_and_the_fast_scan_skips_big_files_only(self):
        self.put("a.md", "aaaa"); io.decide(["a.md"], "dismissed")
        io.refresh(); self.assertEqual(io.needs_decision(), [])
        big = "x" * (io.SMALL_FILE + 1); self.put("big.md", big); io.decide(["big.md"], "dismissed"); io.refresh()   # a clean full scan confirms the content
        self._edit_same_size_same_mtime("big.md", "y" * len(big))
        self.assertEqual(io.needs_decision(fast=True), [], "the cheap poll trusts metadata for a big file")
        self.assertEqual(io.needs_decision(), ["big.md"], "the full scan hashes it")
        self._edit_same_size_same_mtime("a.md", "bbbb")
        self.assertIn("a.md", io.needs_decision(fast=True), "small files are always hashed")

    def test_the_fast_poll_catches_a_changed_big_file_once_the_trust_has_run_out_and_keeps_catching_it(self):
        big = "x" * (io.SMALL_FILE + 1); self.put("big.md", big); io.decide(["big.md"], "dismissed"); io.refresh()   # a clean full scan confirms the content
        self._edit_same_size_same_mtime("big.md", "y" * len(big))
        self.assertEqual(io.needs_decision(write=False, fast=True), [], "inside the trust time the poll skips the hash")
        old = io.VERIFY_EVERY; io.VERIFY_EVERY = 0
        try:
            self.assertEqual(io.needs_decision(write=False, fast=True), ["big.md"], "after the trust time the poll hashes it again")
            self.assertEqual(io.needs_decision(write=False, fast=True), ["big.md"], "still counted on the next poll: nothing was written, so it is not marked confirmed")
        finally:
            io.VERIFY_EVERY = old
        self.assertEqual(io.load()["items"]["big.md"]["state"], "dismissed", "the poll wrote nothing")

    def test_the_same_content_under_another_name_stays_dismissed(self):
        self.put("a.md", "same"); io.decide(["a.md"], "dismissed")
        self.put("copy of a.md", "same")
        self.assertEqual(io.needs_decision(), [])
        self.put("other.md", "different")
        self.assertEqual(io.needs_decision(), ["other.md"])

    def test_used_as_reference_needs_a_place_and_keeps_the_link(self):
        self.put("a.md")
        with self.assertRaises(ValueError):
            io.decide(["a.md"], "reference")
        io.decide(["a.md"], "reference", link={"kind": "meeting", "label": "Pri-CK 1-1, 2 Dec"})
        h = io.payload()["history"][0]
        self.assertEqual((h["state"], h["link"]["kind"], h["link"]["label"]), ("reference", "meeting", "Pri-CK 1-1, 2 Dec"))
        self.assertEqual(io.waiting_names(), []); self.assertEqual(io.needs_decision(), [])

    def test_snooze_hides_until_the_date_and_needs_a_future_date(self):
        self.put("a.md")
        with self.assertRaises(ValueError):
            io.decide(["a.md"], "snoozed", until=date.today().isoformat())
        io.decide(["a.md"], "snoozed", until=(date.today() + timedelta(days=3)).isoformat())
        self.assertEqual(io.needs_decision(), [])
        d = io.load(); d["items"]["a.md"]["until"] = (date.today() - timedelta(days=1)).isoformat(); io.save(d)   # the date has passed
        self.assertEqual(io.needs_decision(), ["a.md"])

    def test_digest_is_queued_for_the_pull_and_is_not_counted_as_needing_a_decision(self):
        self.put("a.md"); io.decide(["a.md"], "digest")
        self.assertEqual(io.waiting_names(), ["a.md"]); self.assertEqual(io.needs_decision(), [])

    def test_a_file_a_pull_moved_to_the_sources_is_recorded_as_digested(self):
        self.put("a.md"); io.refresh(); self.ingest("a.md")
        io.refresh()
        self.assertEqual(io.load()["items"]["a.md"]["state"], "digested")
        self.assertEqual(io.payload()["history"][0]["state"], "digested")

    def test_undo_puts_a_decision_back_but_not_a_digested_file(self):
        self.put("a.md"); io.decide(["a.md"], "dismissed"); io.undo("a.md")
        self.assertEqual(io.needs_decision(), ["a.md"])
        self.put("b.md"); io.refresh(); self.ingest("b.md"); io.refresh()
        with self.assertRaises(ValueError):
            io.undo("b.md")

    def test_bulk_decisions_apply_to_every_selected_file(self):
        for n in "abc":
            self.put(f"{n}.md")
        io.decide(["a.md", "b.md"], "dismissed", "not mine")
        self.assertEqual(io.needs_decision(), ["c.md"])
        with self.assertRaises(ValueError):
            io.decide([], "dismissed")
        with self.assertRaises(ValueError):
            io.decide(["nothere.md"], "dismissed")


class Lifecycle(Base):
    def test_a_file_queued_as_digest_stays_in_the_pulls_list_and_an_undecided_one_does_too(self):
        import pullkit.state as ps
        self.put("a.md"); self.put("b.md"); self.put("c.md"); io.decide(["a.md"], "digest"); io.decide(["c.md"], "dismissed")
        with unittest.mock.patch.object(ps, "deferred_names", lambda: set()):
            self.assertEqual(ps.inbox_files(), ["a.md", "b.md"])   # Digest and undecided are read; Not relevant is not
        self.assertEqual(io.needs_decision(), ["b.md"], "only the undecided one needs a decision")

    def test_digest_then_the_pull_moves_it_out_gives_digested_history_and_cancelling_leaves_it_queued(self):
        self.put("a.md"); io.decide(["a.md"], "digest")
        # the owner cancels or the run fails before the original is moved out: nothing changed, it is still queued and recoverable
        io.refresh(); self.assertEqual(io.waiting_names(), ["a.md"]); self.assertEqual(io.load()["items"]["a.md"]["state"], "digest")
        io.undo("a.md"); self.assertEqual(io.load()["items"]["a.md"]["state"], "pending")
        io.decide(["a.md"], "digest")
        self.ingest("a.md")   # ingest steps 4 and 9: the original is saved with the sources and leaves the inbox after the owner approved the digest
        io.refresh(); self.assertEqual(io.load()["items"]["a.md"]["state"], "digested")
        self.assertEqual(io.payload()["history"][0]["state"], "digested"); self.assertEqual(io.waiting_names(), [])
        with self.assertRaises(ValueError):
            io.undo("a.md")

    def test_the_same_file_can_be_a_reference_in_several_places_and_undo_clears_them_all(self):
        self.put("a.md")
        io.decide(["a.md"], "reference", link={"kind": "meeting", "label": "Sync, 2 Dec"})
        io.decide(["a.md"], "reference", link={"kind": "decision", "label": "Ship in March"})
        h = io.payload()["history"][0]
        self.assertEqual([(l["kind"], l["label"]) for l in h["links"]], [("meeting", "Sync, 2 Dec"), ("decision", "Ship in March")])
        io.undo("a.md"); self.assertEqual(io.load()["items"]["a.md"]["links"], [])

    def test_a_renamed_copy_of_a_reference_file_keeps_its_places(self):
        self.put("a.md", "same text"); io.decide(["a.md"], "reference", link={"kind": "task", "label": "T1"})
        self.put("renamed.md", "same text")
        r = io.load(); io.refresh(r)
        it = io.load()["items"]["renamed.md"]; self.assertEqual((it["state"], [l["label"] for l in it["links"]]), ("reference", ["T1"]))


class Deferred(Base):
    def test_a_file_deferred_in_settings_is_not_counted_so_every_page_shows_the_same_number(self):
        self.put("a.md"); self.put("b.md")
        with unittest.mock.patch.object(io, "_deferred", lambda: {"b.md"}):
            self.assertEqual(io.needs_decision(), ["a.md"])
            p = io.payload()
        self.assertEqual(p["pending"], 1)
        row = next(x for x in p["items"] if x["name"] == "b.md")
        self.assertTrue(row["deferred"]); self.assertIn("not counted", row["note"])


class Windows(Base):
    def test_a_replace_refused_for_a_moment_is_retried_so_a_decision_is_not_lost(self):
        self.put("a.md"); real, n = io.os.replace, {"n": 0}

        def flaky(a, b):
            n["n"] += 1
            if n["n"] < 3:
                raise PermissionError(5, "Access is denied")
            return real(a, b)
        with unittest.mock.patch.object(io.os, "replace", flaky), unittest.mock.patch.object(io.time, "sleep"):
            io.decide(["a.md"], "dismissed")
        self.assertEqual(io.load()["items"]["a.md"]["state"], "dismissed")
        self.assertEqual([p.name for p in io.CONFIG.parent.glob("*.tmp")], [], "no temp file is left behind")


class Rules(Base):
    def test_ignore_rules_keep_files_out_by_pattern_and_by_folder_prefix(self):
        self.put("mantis-design-concept.html"); self.put("real-notes.md")
        io.add_rule("mantis-design-*")
        self.assertEqual(io.needs_decision(), ["real-notes.md"]); self.assertEqual(io.waiting_names(), ["real-notes.md"])
        for folder_rule in ("drafts/", "drafts/*", "a" + chr(92) + "b"):
            with self.assertRaises(ValueError, msg="subfolders are never read, so a folder rule could match nothing"):
                io.add_rule(folder_rule)
        io.remove_rule("mantis-design-*")
        self.assertEqual(io.needs_decision(), ["mantis-design-concept.html", "real-notes.md"])
        self.assertTrue((io.INBOX / "mantis-design-concept.html").exists())

    def test_a_rule_that_would_hide_everything_is_refused(self):
        for bad in ("*", "*.*", "", "  ", "/"):
            with self.assertRaises(ValueError):
                io.add_rule(bad)

    def test_old_files_are_grouped_only_when_the_setting_is_on(self):
        self.put("old.md"); self.put("new.md"); io.refresh()
        d = io.load(); d["items"]["old.md"]["first_seen"] = (date.today() - timedelta(days=40)).isoformat() + "T09:00:00"; io.save(d)
        self.assertFalse(any(x["stale"] for x in io.payload()["items"]))
        io.set_stale_days(30)
        p = io.payload()
        self.assertEqual([x["name"] for x in p["items"] if x["stale"]], ["old.md"])
        self.assertEqual(p["pending"], 2, "old files still need a decision, so they still count")
        with self.assertRaises(ValueError):
            io.set_stale_days(-1)

    def test_the_decisions_live_in_instance_config_and_the_site_call_returns_the_new_view(self):
        self.put("a.md")
        p = io.act({"action": "decide", "names": ["a.md"], "outcome": "dismissed", "reason": "x"})
        self.assertEqual(p["pending"], 0)
        self.assertEqual(json.loads(io.CONFIG.read_text(encoding="utf-8"))["items"]["a.md"]["state"], "dismissed")
        with self.assertRaises(ValueError):
            io.act({"action": "nonsense"})

    def test_reading_without_writing_leaves_the_config_alone(self):
        self.put("a.md")
        io.waiting_names(write=False); io.needs_decision(write=False)
        self.assertFalse(io.CONFIG.exists())


if __name__ == "__main__":
    unittest.main()
