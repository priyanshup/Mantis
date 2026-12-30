"""Sources > Inbox (review B6): viewing writes nothing, a vanished file is called digested only on evidence, decisions and undos are written and
recorded in the knowledge history, a history failure is reported, old records load as they were, and the inbox's pull control does what it says.
Fixture files only, in a temp folder; knowledge_log.record is mocked."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
import unittest.mock
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import inbox_outcomes as io
from knowledge import knowledge_log

APP = Path(__file__).resolve().parent.parent / "site_assets" / "app"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); self.root = root = Path(self.tmp.name)
        self._old = (io.INBOX, io.CONFIG, io.KEPT_COPIES)
        io.INBOX = root / "00_inbox"; io.CONFIG = root / "config" / "inbox.json"; io.INBOX.mkdir()
        self.sources = root / "01_sources"; io.KEPT_COPIES = (self.sources, root / "03_archive")
        io._confirmed.clear(); io._copy_hash.clear()
        self.rec = unittest.mock.patch.object(knowledge_log, "record", return_value=True); self.record = self.rec.start()
        self.dfr = unittest.mock.patch.object(io, "_deferred", lambda: set()); self.dfr.start()

    def tearDown(self):
        self.rec.stop(); self.dfr.stop()
        io.INBOX, io.CONFIG, io.KEPT_COPIES = self._old; self.tmp.cleanup()

    def put(self, name, text="hello"):
        (io.INBOX / name).write_text(text, encoding="utf-8")

    def ingest(self, name, doc="MANTIS-DOC-0001", dated="2026-12-01.md", cite=True):
        dest = self.sources / doc / dated; dest.parent.mkdir(parents=True, exist_ok=True); (io.INBOX / name).replace(dest)
        if cite:   # the digest ingest writes names the kept copy as its source
            self.digest(doc, f"01_sources/{doc}/{dated}")

    def digest(self, doc, source):
        d = self.root / "02_digests"; d.mkdir(exist_ok=True)
        (d / f"{doc}.md").write_text(f"---\ndocument_id: {doc}\nsource_file: {source}\n---\n# {doc}\n", encoding="utf-8")

    def snapshot(self):
        out = {}
        for p in sorted(self.root.rglob("*")):
            if p.is_file():
                st = p.stat(); out[str(p.relative_to(self.root))] = (p.read_bytes(), st.st_mtime_ns, st.st_size)
        return out


class ViewingWritesNothing(Base):
    def test_listing_changes_no_file_and_records_no_history_whatever_the_scan_notices(self):
        self.put("decided.md", "v1"); self.put("vanishes.md"); self.put("snoozed.md"); self.put("changes.md", "old")
        io.decide(["decided.md"], "dismissed", "not mine"); io.decide(["changes.md"], "dismissed")
        io.decide(["snoozed.md"], "snoozed", until=(date.today() + timedelta(days=2)).isoformat())
        io.refresh()   # vanishes.md recorded as pending
        d = io.load(); d["items"]["snoozed.md"]["until"] = (date.today() - timedelta(days=1)).isoformat(); io.save(d)   # the snooze has ended
        (io.INBOX / "vanishes.md").unlink(); self.put("new.md"); self.put("changes.md", "new content")
        self.record.reset_mock(); before = self.snapshot()
        p = io.act({"action": "list"}); io.payload(); io.act({})
        self.assertEqual(self.snapshot(), before, "no byte, mtime or new file anywhere")
        self.record.assert_not_called()
        self.assertNotIn("recorded", p); self.assertNotIn("warning", p)
        states = {x["name"]: x["state"] for x in p["items"] + p["history"]}
        self.assertEqual((states["new.md"], states["snoozed.md"], states["changes.md"], states["vanishes.md"]), ("pending", "pending", "pending", "unknown"),
                         "the view still shows what the scan found")

    def test_an_unrecorded_file_keeps_its_arrival_date_across_views(self):
        self.put("a.md"); bt = (io.INBOX / "a.md").stat().st_birthtime
        old = bt - 10 * 86400
        with unittest.mock.patch.object(io, "_first_seen", lambda st: io.datetime.fromtimestamp(old).replace(microsecond=0).isoformat()):
            ages = [io.payload()["items"][0]["age_days"] for _ in range(2)]
        self.assertEqual(ages, [10, 10])
        self.assertFalse(io.CONFIG.exists())


class VanishedFiles(Base):
    def test_a_file_removed_with_no_kept_copy_is_not_reported_as_pulled(self):
        self.put("a.md", "notes"); io.refresh(); (io.INBOX / "a.md").unlink()
        h = io.payload()["history"][0]
        self.assertEqual((h["name"], h["state"], h["exists"]), ("a.md", "unknown", False))
        self.assertNotEqual(h["state"], "digested"); self.assertNotIn("by a pull", h["note"])
        self.put("b.md"); io.decide(["b.md"], "dismissed")   # the next write saves what the scan found
        d = io.load(); self.assertEqual(d["items"]["a.md"]["state"], "unknown")
        entry = next(e for e in d["log"] if e["name"] == "a.md" and e["to"] != "pending")
        self.assertEqual((entry["to"], entry["reason"]), ("unknown", io.UNKNOWN_REASON))
        self.assertFalse(any(e["to"] == "digested" for e in d["log"]))
        with self.assertRaises(ValueError):
            io.undo("a.md")

    def test_a_file_whose_content_is_kept_with_the_sources_is_digested(self):
        self.put("a.md", "meeting notes"); io.decide(["a.md"], "digest"); self.ingest("a.md")
        h = io.payload()["history"][0]; self.assertEqual(h["state"], "digested")
        self.put("b.md"); io.decide(["b.md"], "dismissed")
        r = io.load()["items"]["a.md"]; self.assertEqual((r["state"], r.get("evidence")), ("digested", "kept copy named by a digest"))

    def test_a_kept_copy_no_digest_names_is_unknown_not_digested(self):
        self.put("a.md", "meeting notes"); io.refresh(); self.ingest("a.md", cite=False)
        h = io.payload()["history"][0]
        self.assertEqual(h["state"], "unknown")
        self.assertIn("no digest names it", h["note"]); self.assertIn("01_sources/MANTIS-DOC-0001/2026-12-01.md", h["note"])

    def test_a_digest_naming_another_file_is_not_evidence(self):
        self.put("a.md", "meeting notes"); io.refresh(); self.ingest("a.md", cite=False)
        self.digest("MANTIS-DOC-0001", "01_sources/MANTIS-DOC-0001/2026-11-01.pdf")
        self.assertEqual(io.payload()["history"][0]["state"], "unknown")

    def test_a_kept_copy_with_other_content_is_not_evidence(self):
        self.put("a.md", "one text"); io.refresh()
        (self.sources / "X").mkdir(parents=True); (self.sources / "X" / "a.md").write_text("another txt", encoding="utf-8")   # same size, other content
        (io.INBOX / "a.md").unlink()
        self.assertEqual(io.payload()["history"][0]["state"], "unknown")

    def test_an_unknown_file_that_comes_back_needs_a_decision_again(self):
        self.put("a.md"); io.refresh(); (io.INBOX / "a.md").unlink(); io.refresh()
        self.assertEqual(io.load()["items"]["a.md"]["state"], "unknown")
        self.put("a.md")
        self.assertEqual(io.needs_decision(write=False), ["a.md"])
        self.assertIn("a.md", io.waiting_names(write=False))


class DecisionsAreWrittenAndRecorded(Base):
    def test_a_decision_writes_and_is_recorded_without_file_content(self):
        self.put("a.md", "SECRET-CONTENT"); self.put("b.md", "SECRET-CONTENT-2")
        p = io.act({"action": "decide", "names": ["a.md", "b.md"], "outcome": "dismissed", "reason": "PRIVATE-REASON"})
        self.assertEqual(io.load()["items"]["a.md"]["state"], "dismissed")
        self.assertIs(p["recorded"], True); self.assertNotIn("warning", p)
        self.record.assert_called_once()
        args, kw = self.record.call_args
        self.assertEqual(args[0], "inbox.decide")
        self.assertEqual(args[2], ["mantis/config/inbox.json", "mantis/00_inbox/a.md", "mantis/00_inbox/b.md"])
        self.assertIsNone(kw.get("approval")); self.assertEqual(kw.get("outcome"), "ok")
        everything = json.dumps([args, kw])
        for secret in ("SECRET-CONTENT", "PRIVATE-REASON"):
            self.assertNotIn(secret, everything)
        self.assertLess(len(kw["detail"]), 160); self.assertNotIn("\n", kw["detail"])

    def test_an_undo_writes_and_is_recorded(self):
        self.put("a.md"); io.decide(["a.md"], "dismissed"); self.record.reset_mock()
        p = io.act({"action": "undo", "name": "a.md"})
        self.assertEqual(io.load()["items"]["a.md"]["state"], "pending"); self.assertIs(p["recorded"], True)
        args, kw = self.record.call_args
        self.assertEqual((args[0], args[2]), ("inbox.undo", ["mantis/config/inbox.json", "mantis/00_inbox/a.md"]))
        self.assertIn("not relevant", kw["detail"])

    def test_a_decision_saves_once_with_what_the_scan_found(self):
        self.put("a.md"); self.put("b.md")
        with unittest.mock.patch.object(io, "save", wraps=io.save) as sv:
            io.decide(["a.md"], "dismissed")
        self.assertEqual(sv.call_count, 1)
        self.assertEqual(set(io.load()["items"]), {"a.md", "b.md"})

    def test_a_history_failure_is_reported_and_the_decision_is_still_saved(self):
        self.put("a.md")
        self.record.return_value = False
        p = io.act({"action": "decide", "names": ["a.md"], "outcome": "digest"})
        self.assertEqual(io.load()["items"]["a.md"]["state"], "digest")
        self.assertIs(p["recorded"], False); self.assertEqual(p["warning"], io.NOT_RECORDED)
        self.record.side_effect = RuntimeError("history broke")   # a log that raises against its contract still counts as not recorded
        p = io.act({"action": "undo", "name": "a.md"})
        self.assertEqual(p["warning"], io.NOT_RECORDED); self.assertEqual(io.load()["items"]["a.md"]["state"], "pending")

    def test_the_real_stub_is_reported_as_not_recorded(self):
        self.rec.stop()
        try:
            self.put("a.md")
            with unittest.mock.patch.object(knowledge_log, "record", return_value=False):
                self.assertEqual(io.act({"action": "decide", "names": ["a.md"], "outcome": "dismissed"})["warning"], io.NOT_RECORDED)
        finally:
            self.rec.start()

    def test_a_failed_save_is_recorded_as_failed_and_raised(self):
        self.put("a.md")
        with unittest.mock.patch.object(io, "save", side_effect=OSError("disk full")):
            with self.assertRaises(OSError):
                io.decide(["a.md"], "dismissed")
        self.assertEqual(self.record.call_args.kwargs["outcome"], "failed")
        self.assertFalse(io.CONFIG.exists())

    def test_the_command_line_says_when_the_history_has_no_entry(self):
        self.put("a.md"); self.record.return_value = False
        with unittest.mock.patch("builtins.print") as pr:
            self.assertEqual(io.main(["dismiss", "a.md"]), 0)
        self.assertIn(io.NOT_RECORDED, [c.args[0] for c in pr.call_args_list if c.args])


class OldRecords(Base):
    OLD = {"ignore": ["mantis-design-*"], "stale_days": 14, "items": {
        "old-pulled.md": {"hash": "0" * 64, "state": "digested", "first_seen": "2026-12-02T21:45:16", "at": "2026-12-07T09:39:12", "mtime": 1, "size": 5},
        "kept.md": {"hash": "x", "state": "digested", "first_seen": "2026-12-02T21:45:16", "at": "2026-12-07T09:39:12", "mtime": 1, "size": 5},
        "ref.md": {"hash": "1" * 64, "state": "reference", "first_seen": "2026-12-01T10:00:00", "at": "2026-12-03T10:00:00", "mtime": 1, "size": 5,
                   "link": {"kind": "meeting", "label": "Sync, 2 Dec", "ref": ""}},
        "gone-dismissed.md": {"hash": "2" * 64, "state": "dismissed", "first_seen": "2026-12-01T10:00:00", "at": "2026-12-04T13:34:15", "mtime": 1, "size": 5,
                              "prev": "pending", "reason": "design material (owner, 2026-12-04)", "note": "", "links": [], "link": None}},
        "log": [{"at": "2026-12-03T11:46:36", "name": "old-pulled.md", "from": "pending", "to": "digested", "reason": "moved out of the inbox by a pull"},
                {"at": "2026-12-04T13:34:15", "name": "gone-dismissed.md", "from": "pending", "to": "dismissed", "reason": "design material (owner, 2026-12-04)"}]}

    def setUp(self):
        super().setUp()
        io.CONFIG.parent.mkdir(parents=True); io.CONFIG.write_text(json.dumps(self.OLD, indent=1), encoding="utf-8")
        kept = self.sources / "MANTIS-DOC-0001" / "2026-12-03.md"; kept.parent.mkdir(parents=True); kept.write_text("kept!", encoding="utf-8")
        self.OLD["items"]["kept.md"]["hash"] = io._hash(kept); io.CONFIG.write_text(json.dumps(self.OLD, indent=1), encoding="utf-8")
        self.digest("MANTIS-DOC-0001", "01_sources/MANTIS-DOC-0001/2026-12-03.md")

    def test_old_records_load_and_show_as_before(self):
        before = io.CONFIG.read_bytes()
        p = io.payload()
        self.assertEqual(io.CONFIG.read_bytes(), before)
        h = {x["name"]: x for x in p["history"]}
        self.assertEqual({n: x["state"] for n, x in h.items()}, {"old-pulled.md": "digested", "kept.md": "digested", "ref.md": "reference", "gone-dismissed.md": "dismissed"})
        self.assertEqual(h["ref.md"]["links"], [{"kind": "meeting", "label": "Sync, 2 Dec", "ref": ""}], "an old single link still shows")
        self.assertEqual(h["gone-dismissed.md"]["reason"], "design material (owner, 2026-12-04)")
        self.assertEqual((p["ignore"], p["stale_days"]), (["mantis-design-*"], 14))
        self.assertIn("not verified", h["old-pulled.md"]["note"], "an old digested record with no evidence says so, on display only")
        self.assertEqual(h["kept.md"]["note"], "")

    def test_an_old_digested_record_whose_copy_no_digest_names_is_shown_as_not_verified_and_kept(self):
        (self.root / "02_digests" / "MANTIS-DOC-0001.md").unlink()
        before = io.CONFIG.read_bytes()
        h = {x["name"]: x for x in io.payload()["history"]}
        self.assertEqual(h["kept.md"]["state"], "digested")
        self.assertIn("not verified", h["kept.md"]["note"])
        self.assertEqual(io.CONFIG.read_bytes(), before)

    def test_an_old_gone_record_reads_as_unknown(self):
        d = json.loads(io.CONFIG.read_text(encoding="utf-8")); d["items"]["x.md"] = {"hash": "3" * 64, "state": "gone", "first_seen": "2026-12-01T10:00:00", "at": "2026-12-05T10:00:00", "mtime": 1, "size": 5}
        io.CONFIG.write_text(json.dumps(d), encoding="utf-8")
        self.assertEqual({x["name"]: x["state"] for x in io.payload()["history"]}["x.md"], "unknown")

    def test_a_new_decision_keeps_every_old_entry_exactly(self):
        self.put("new.md"); io.decide(["new.md"], "dismissed")
        d = io.load()
        for n, r in self.OLD["items"].items():
            self.assertEqual(d["items"][n], r, n)
        self.assertEqual(d["log"][:2], self.OLD["log"])


class PullControl(unittest.TestCase):
    """The inbox's control copies the chat command for the full pull (which reads inbox files) and no longer starts the Jira and Confluence fetch."""
    def test_the_inbox_control_copies_the_chat_command(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node is not installed")
        script = r"""
const vm = require("vm"), fs = require("fs");
const ctx = { ST: {}, LV: { inboxN: 2 }, esc: (s) => String(s), X: "x", QALL: [{ q: "Question one" }], ansCount: () => 1, console };
vm.createContext(ctx);
vm.runInContext(fs.readFileSync(process.argv[1], "utf8"), ctx);
ctx.ST.inbox = []; ctx.ST.ans = { 0: "An answer" };
const files = (ctx.ST.ibxData = { items: [], history: [] }, ctx.ST.ans = {}, ctx.inboxHtml());
ctx.ST.ibxData = null; ctx.ST.ans = { 0: "An answer" };
console.log(JSON.stringify({ files, legacy: ctx.inboxHtml(), sbar: ctx.sbarHtml() }));
"""
        r = subprocess.run([node, "-e", script, str(APP / "tasks-add-edit-inbox.js")], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        out = json.loads(r.stdout)
        for k, html in out.items():
            self.assertIn('data-act="pull-copy-chat"', html, k)
            self.assertIn("Copy chat command", html, k)
            self.assertNotIn("data-pull", html, k)
            self.assertNotIn("Start a pull", html, k)
        self.assertIn("reads only Jira and Confluence", out["files"])
        pv = (APP / "feature-pullpreview.js").read_text(encoding="utf-8")
        self.assertIn('UI.action("pull-copy-chat"', pv)
        self.assertIn('const say = "Pull and brief"', pv)
        self.assertIn("navigator.clipboard.writeText(say)", pv)


class SaveAnswers(unittest.TestCase):
    """S6, second instance (2026-12-29): webserver/inbox.py named the file answers-<HHMMSS>.md, so two submissions in one second overwrote
    each other. A clash now gets -2, -3 ... and every submission is kept."""

    def test_two_submissions_in_one_second_both_stay(self):
        from webserver import inbox
        with tempfile.TemporaryDirectory() as d, unittest.mock.patch.object(inbox, "INBOX", Path(d)), \
                unittest.mock.patch.object(inbox.time, "strftime", lambda fmt, *a: "2026-12-29-101010" if "%H%M%S" in fmt else "2026-12-29 10:10"):
            n1, f1 = inbox.save_answers([{"id": "MANTIS" + "-GAP-001", "verdict": "later", "topic": "first question"}])
            n2, f2 = inbox.save_answers([{"id": "MANTIS" + "-GAP-002", "verdict": "later", "topic": "second question"}])
            self.assertEqual((n1, n2), (1, 1))
            self.assertNotEqual(f1, f2)
            texts = sorted(p.read_text(encoding="utf-8") for p in Path(d).glob("answers-*.md"))
            self.assertEqual(len(texts), 2)
            self.assertTrue(any("first question" in t for t in texts) and any("second question" in t for t in texts))


if __name__ == "__main__":
    unittest.main()
