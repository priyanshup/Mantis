"""Possible duplicates before something is created (tools/dupcheck.py): matches are found and explained, different items pass,
an unreadable store is reported as unchecked, the create-anyway path works, and the check itself changes nothing.
Synthetic data in temp folders only."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import contextlib, hashlib, io, json, os, tempfile, unittest
from pathlib import Path
from unittest import mock

import dupcheck
import entry
from knowledge import knowledge_log
from daily import tasks_store as T


def snapshot(folder):
    """{relative path: sha256} of every file under folder, to prove nothing was written."""
    return {str(p.relative_to(folder)): hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(Path(folder).rglob("*")) if p.is_file()}


class Tmp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def patch(self, obj, name, value):
        p = mock.patch.object(obj, name, value)
        p.start()
        self.addCleanup(p.stop)


class Tasks(Tmp):
    def setUp(self):
        super().setUp()
        d = self.root / "tasks"
        d.mkdir()
        for name, value in (("DIR", d), ("TASKS", d / "tasks.json"), ("ARCHIVE", d / "archive.json"), ("SUGGEST", d / "s.json"), ("LOCK", d / ".lock")):
            self.patch(T, name, value)
        self.state = {"rev": 3, "rollover": "2000-01-01", "dismissed": [], "groups": [{"id": "g1", "name": "Widget launch", "card": "widget-launch"}],
                      "tasks": [{"id": "t1", "title": "Send the Widget release notes to Acme", "status": "todo", "group": "g1", "contact": "Sam Lee", "due": "2030-05-02"},
                                {"id": "t2", "title": "Book the quarterly planning room", "status": "done", "done_at": "2030-04-01"},
                                {"id": "t3", "title": "Review the Widget release notes draft", "status": "deleted"},
                                {"id": "t4", "title": "Update the pricing sheet", "status": "doing"}]}
        T.TASKS.write_text(json.dumps(self.state), encoding="utf-8")

    def test_a_reworded_task_is_a_likely_match_with_its_reasons(self):
        r = dupcheck.tasks("Send Widget release notes over to Acme", group="Widget launch", contact="Sam Lee", due="2030-05-04")
        self.assertTrue(r["checked"])
        m = r["matches"][0]
        self.assertEqual((m["id"], m["confidence"]), ("t1", "likely"))
        text = " ".join(m["reasons"])
        for part in ("shares the words", "the same group: Widget launch", "the same contact: Sam Lee", "dates within a week", "status: New"):
            self.assertIn(part, text)

    def test_a_partial_overlap_is_possible_not_likely(self):
        r = dupcheck.tasks("Ask Acme about the Widget release date")
        self.assertEqual([(m["id"], m["confidence"]) for m in r["matches"]], [("t1", "possible")])

    def test_a_legitimately_different_task_has_no_match(self):
        r = dupcheck.tasks("Draft the onboarding survey questions")
        self.assertTrue(r["checked"])
        self.assertEqual(r["matches"], [])
        self.assertIn("no match does not prove", r["limits"])

    def test_the_same_group_alone_never_makes_a_match(self):
        self.assertEqual(dupcheck.tasks("Order lunch", group="Widget launch")["matches"], [])

    def test_deleted_tasks_are_left_out_and_done_ones_rank_below_open_ones(self):
        ids = [m["id"] for m in dupcheck.tasks("Widget release notes")["matches"]]
        self.assertNotIn("t3", ids)
        r = dupcheck.tasks("Book quarterly planning room")
        self.assertEqual(r["matches"][0]["id"], "t2")
        self.assertIn("status: Done on 2030-04-01", r["matches"][0]["reasons"])
        self.assertFalse(r["matches"][0]["open"])

    def test_a_one_word_title_says_only_the_same_wording_can_be_found(self):
        r = dupcheck.tasks("Widget")
        self.assertEqual(r["matches"], [])
        self.assertIn("fewer than two meaningful words", r["note"])

    def test_an_unreadable_task_list_is_reported_unchecked_not_as_no_duplicates(self):
        T.TASKS.write_text("{not json", encoding="utf-8")
        r = dupcheck.tasks("Send Widget release notes to Acme")
        self.assertFalse(r["checked"])
        self.assertTrue(r["reason"].startswith("Could not check for duplicates"))
        self.assertIn("Nothing was blocked", dupcheck.lines(r)[0])

    def test_no_task_list_yet_is_checked_with_nothing_to_repeat(self):
        T.TASKS.unlink()
        r = dupcheck.tasks("Anything at all here")
        self.assertTrue(r["checked"])
        self.assertIn("no task list yet", r["note"])

    def test_the_check_writes_nothing_and_skips_the_daily_rollover(self):
        before = snapshot(self.root)
        dupcheck.tasks("Send Widget release notes to Acme", group="Widget launch")
        out = io.StringIO()
        with contextlib.redirect_stdout(out), mock.patch.object(sys.stdout, "reconfigure", create=True):
            dupcheck.main(["task", "Send Widget release notes", "--json"])
        self.assertEqual(json.loads(out.getvalue())["matches"][0]["id"], "t1")
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(json.loads(T.TASKS.read_text(encoding="utf-8"))["rollover"], "2000-01-01")

    def test_the_endpoint_answers_matches_and_an_empty_query_as_unchecked(self):
        from webserver import handler
        r = handler.duplicates("/api/dupcheck?kind=task&q=Send%20Widget%20release%20notes%20to%20Acme&group=Widget%20launch")
        self.assertEqual(r["matches"][0]["id"], "t1")
        self.assertFalse(handler.duplicates("/api/dupcheck?kind=task&q=")["checked"])
        self.assertFalse(handler.duplicates("/api/dupcheck?kind=nope&q=x")["checked"])


class Followups(Tmp):
    def test_the_same_person_adds_to_shared_words_but_never_matches_alone(self):
        import followups as F
        f = self.root / "followups.json"
        f.write_text(json.dumps({"rev": 1, "items": [{"id": "f1", "person": "Sam Lee", "topic": "Widget pricing for the north region", "status": "open"}]}), encoding="utf-8")
        self.patch(F, "FILE", f)
        self.patch(F, "canonical", lambda p: " ".join(p.split()))
        r = dupcheck.followups("Sam Lee", "pricing for the Widget in the north")
        self.assertEqual(r["matches"][0]["id"], "f1")
        self.assertIn("the same person: Sam Lee", r["matches"][0]["reasons"])
        self.assertEqual(dupcheck.followups("Sam Lee", "holiday cover")["matches"], [])


# Sample IDs all end in 1 (01, 0001, 00001) so the public repo leak check reads them as samples, never as real register numbers.
GAP_OLD = "### MANTIS-GAP-001\n\n- **Topic:** Who approves the Widget refund limit\n- **Digests affected:** MANTIS-DOC-0001\n- **Status:** Open\n"
GAP_SETTLED = "### MANTIS-GAP-01\n\n- **Topic:** Which currency the Acme invoices use\n- **Status:** Closed (answered)\n"
CFL_OLD = "### MANTIS-CFL-001\n\n- **Topic:** Two sources give different Widget launch dates\n- **Status:** Open\n"


class Entries(Tmp):
    def setUp(self):
        super().setUp()
        k = self.root / "knowledge"
        for f in ("gaps", "conflicts", "assumptions", "decisions"):
            (k / "registers" / f).mkdir(parents=True)
        (k / "registers" / "gaps" / "MANTIS-GAP-001.md").write_text(GAP_OLD, encoding="utf-8")
        (k / "registers" / "gaps" / "MANTIS-GAP-01.md").write_text(GAP_SETTLED, encoding="utf-8")
        (k / "registers" / "conflicts" / "MANTIS-CFL-001.md").write_text(CFL_OLD, encoding="utf-8")
        for name, value in (("K", k), ("REG", k / "registers"), ("CLAIMS", k / "id_claims.json"), ("LOCK", k / ".id_lock"),
                            ("DIGESTS", self.root / "d"), ("SOURCES", self.root / "s")):
            self.patch(entry, name, value)
        self.patch(dupcheck, "REG", k / "registers")
        self.patch(knowledge_log, "LOG", self.root / "log" / "history.jsonl")
        import answered
        self.patch(answered, "check_entries", lambda text: 0)   # the settled-question check has its own tests
        self.k = k
        env = mock.patch.dict(os.environ, {}, clear=False)
        env.start()
        self.addCleanup(env.stop)
        os.environ.pop("MANTIS_UNATTENDED", None)

    def add(self, body, *flags):
        f = self.root / "new.md"
        f.write_text(body, encoding="utf-8")
        out = io.StringIO()
        try:
            with contextlib.redirect_stdout(out):
                entry.main(["add", "gap", str(f), *flags])
        except SystemExit as e:
            return (str(e.code) if e.code not in (None, 0) else None), out.getvalue()
        return None, out.getvalue()

    def test_a_reworded_open_gap_is_found_across_registers_with_its_source(self):
        new = "### MANTIS-GAP-0001\n\n- **Topic:** Who approves the refund limit for Widget\n- **Digests affected:** MANTIS-DOC-0001\n- **Status:** Open\n"
        r = dupcheck.entries(new, "gap")["MANTIS-GAP-0001"]
        m = r["matches"][0]
        self.assertEqual((m["id"], m["confidence"]), ("MANTIS-GAP-001", "likely"))
        self.assertIn("cites the same source: MANTIS-DOC-0001", m["reasons"])
        r = dupcheck.entries("### MANTIS-GAP-00001\n\n- **Topic:** Widget launch dates differ between sources\n- **Status:** Open\n", "gap")
        self.assertEqual(r["MANTIS-GAP-00001"]["matches"][0]["id"], "MANTIS-CFL-001")

    def test_settled_entries_can_be_left_out(self):
        new = "### MANTIS-GAP-0001\n\n- **Topic:** Which currency do Acme invoices use\n- **Status:** Open\n"
        self.assertEqual(dupcheck.entries(new, "gap")["MANTIS-GAP-0001"]["matches"][0]["id"], "MANTIS-GAP-01")
        self.assertEqual(dupcheck.entries(new, "gap", include_settled=False)["MANTIS-GAP-0001"]["matches"], [])

    def test_a_likely_duplicate_is_shown_and_still_written(self):
        """Advice only while the thresholds are not validated: never a silent or a hard block."""
        new = "### MANTIS-GAP-0001\n\n- **Topic:** Who approves the refund limit for Widget\n- **Status:** Open\n"
        msg, out = self.add(new)
        self.assertIsNone(msg, out)
        self.assertIn("MANTIS-GAP-001", out)
        self.assertIn("Added anyway", out)
        self.assertTrue((self.k / "registers" / "gaps" / "MANTIS-GAP-0001.md").exists())

    def test_a_different_gap_is_written_without_any_warning(self):
        msg, out = self.add("### MANTIS-GAP-0001\n\n- **Topic:** Office opening hours in winter\n- **Status:** Open\n")
        self.assertIsNone(msg, out)
        self.assertNotIn("Possible duplicates", out)
        self.assertTrue((self.k / "registers" / "gaps" / "MANTIS-GAP-0001.md").exists())

    def test_missing_registers_are_reported_and_the_add_still_goes_on(self):
        import shutil
        for f in ("gaps", "conflicts", "assumptions"):
            shutil.rmtree(self.k / "registers" / f)
        msg, out = self.add("### MANTIS-GAP-0001\n\n- **Topic:** Office opening hours in winter\n- **Status:** Open\n")
        self.assertIsNone(msg, out)
        self.assertIn("Could not check for duplicates", out)
        self.assertTrue((self.k / "registers" / "gaps" / "MANTIS-GAP-0001.md").exists())


class Cards(Tmp):
    def setUp(self):
        super().setUp()
        f, t = self.root / "features", self.root / "topics"
        f.mkdir()
        t.mkdir()
        (f / "widget-returns.md").write_text('---\nfeature: widget-returns\ntitle: "Widget returns portal"\nstatus: build\nmatch_topics: [returns, refunds]\n---\nBody\n', encoding="utf-8")
        (t / "office-moves.md").write_text('---\ntopic: office-moves\ntitle: "Office moves"\nmatch_topics: [facilities]\n---\nBody\n', encoding="utf-8")
        self.patch(dupcheck, "CARDS", {"features": f, "topics": t})
        import local_config
        self.patch(local_config, "load", lambda: {"brand_prefixes": ["Acme"]})

    def test_a_card_title_with_a_brand_word_matches_the_card_without_it(self):
        m = dupcheck.cards("Acme Widget returns portal")["matches"][0]
        self.assertEqual((m["id"], m["confidence"]), ("widget-returns", "likely"))

    def test_shared_tags_and_the_file_name_are_signals(self):
        r = dupcheck.cards("Refund handling", tags=["returns", "refunds"])
        self.assertEqual(r["matches"][0]["id"], "widget-returns")
        self.assertIn("match_topics", " ".join(r["matches"][0]["reasons"]))
        self.assertEqual(dupcheck.cards("office moves")["matches"][0]["confidence"], "likely")

    def test_a_different_subject_has_no_match_and_missing_folders_are_unchecked(self):
        self.assertEqual(dupcheck.cards("Holiday calendar")["matches"], [])
        self.patch(dupcheck, "CARDS", {"features": self.root / "no", "topics": self.root / "none"})
        self.assertFalse(dupcheck.cards("Holiday calendar")["checked"])


if __name__ == "__main__":
    unittest.main()
