"""Learning from what you tell Mantis (tools/learn.py): nothing is filed without an explicit request and your approval; contradictions and duplicates are shown;
sensitive text never reaches the repository; the log holds no private text. Temporary folders only."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, os, tempfile, unittest
from pathlib import Path
from unittest import mock

import learn

SAID = "remember this: "
IMP = "MANTIS-" + "IMP-"   # built here so no literal id is in the file


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name) / "repo"
        self.state = Path(self.tmp.name) / "state"
        (self.root / "docs" / "rules").mkdir(parents=True)
        (self.root / "docs" / "project").mkdir(parents=True)
        self.rules = self.root / "docs" / "rules" / "RULES_AND_TERMS.md"
        self.rules.write_bytes(b"# Rules\n\n- Always show the owner the exact diff before changing a rule file.\n\n## Other\n\n- Something else.\n")
        self.guide = self.root / "docs" / "rules" / "DEVELOPMENT_GUIDELINES.md"
        self.guide.write_bytes(b"# Guidelines\r\n\r\n## 1. One\r\n\r\n- First.\r\n")
        self.backlog = self.root / "docs" / "project" / "IMPROVEMENT_BACKLOG.md"
        self.backlog.write_bytes(f"# Backlog\n\n### {IMP}007 - Old\n\n**Status:** Open\n".encode())

    def propose(self, kind="rule", text="Never run a paid job without the owner's written approval first.", **kw):
        kw.setdefault("said", SAID + text)
        return learn.propose(kw.pop("said"), kind, text, kw.pop("target", "docs/rules/RULES_AND_TERMS.md" if kind == "rule" else None), root=self.root, state=self.state, **kw)

    def snapshot(self):
        return {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}

    def apply(self, pid, **kw):
        kw.setdefault("approved", "the owner, in chat")
        kw.setdefault("checks", False)
        return learn.apply(pid, root=self.root, state=self.state, **kw)


class Trigger(Fixture):
    def test_only_an_explicit_request_starts_it(self):
        for said in ("I think we should do X", "", "that is wrong", "always do this"):
            with self.assertRaises(SystemExit, msg=said):
                self.propose(said=said)
        self.assertFalse((self.state / "pending.json").exists())

    def test_the_named_requests_start_it(self):
        for said in ("remember this", "Make this a rule", "lesson: use Edit", "add this as a rule"):
            self.assertEqual(self.propose(said=said)["status"], "proposed", said)

    def test_an_unattended_job_can_neither_propose_nor_apply(self):
        pid = self.propose()["id"]
        with mock.patch.dict(os.environ, {"MANTIS_UNATTENDED": "1"}):
            with self.assertRaises(SystemExit):
                self.propose()
            with self.assertRaises(SystemExit):
                self.apply(pid)


class Propose(Fixture):
    def test_propose_writes_nothing_to_the_repository_and_shows_the_exact_diff_and_target(self):
        before = self.snapshot()
        r = self.propose()
        self.assertEqual(self.snapshot(), before)
        self.assertEqual(r["target"], "docs/rules/RULES_AND_TERMS.md")
        self.assertIn("+- Never run a paid job without the owner's written approval first.", r["diff"])
        self.assertIn("## Rules you stated", r["diff"])

    def test_a_vague_statement_gets_one_question_not_a_guess(self):
        r = self.propose(text="be careful")
        self.assertEqual(r["status"], "question")
        self.assertFalse((self.state / "pending.json").exists())

    def test_a_duplicate_is_shown_and_not_added(self):
        r = self.propose(text="Always show the owner the exact diff before changing a rule file.")
        self.assertEqual(r["status"], "duplicate")

    def test_a_contradiction_is_shown_with_its_source_and_apply_refuses_it(self):
        r = self.propose(text="Never show the owner the exact diff before changing a rule file; just change it.")
        self.assertEqual(r["status"], "proposed")
        self.assertEqual(r["conflicts"][0]["where"], "docs/rules/RULES_AND_TERMS.md:3")
        before = self.snapshot()
        with self.assertRaises(SystemExit):
            self.apply(r["id"])
        self.assertEqual(self.snapshot(), before)   # nothing overwritten
        self.apply(r["id"], keep_both=True)
        text = self.rules.read_text(encoding="utf-8")
        self.assertIn("Always show the owner the exact diff", text)   # the existing line stays
        self.assertIn("Never show the owner the exact diff", text)

    def test_a_target_that_is_not_a_rules_file_is_refused(self):
        for t in ("../outside.md", "docs/project/IMPROVEMENT_BACKLOG.md", "docs/rules/missing.md"):
            self.assertEqual(self.propose(target=t)["status"], "refused", t)

    def test_a_fact_and_a_preference_have_no_repository_target(self):
        for kind in ("fact", "preference"):
            r = self.propose(kind=kind, text="The distributor sessions run on Tuesdays in the morning.")
            self.assertIn(kind == "fact" and "normal flow" or "private memory", r["target"])
            self.assertNotIn("diff --git", r["diff"])


class Similar(Fixture):
    def test_a_rule_already_said_in_other_words_is_shown_and_not_added(self):
        r = self.propose(text="Show the owner the exact diff before changing a rule file.")
        self.assertEqual(r["status"], "duplicate")
        self.assertIn("RULES_AND_TERMS.md:3", r["why"])
        self.assertFalse((self.state / "pending.json").exists())

    def test_the_owner_can_say_it_is_a_different_rule(self):
        r = self.propose(text="Show the owner the exact diff before changing a rule file.", even_if_similar=True)
        self.assertEqual(r["status"], "proposed")

    def test_an_unrelated_rule_is_not_flagged(self):
        self.assertEqual(self.propose(text="Write the date of every decision in ISO form, year first.")["status"], "proposed")

    def test_a_sentence_that_wraps_onto_the_next_line_is_still_found(self):
        self.rules.write_bytes(self.rules.read_bytes() + b"\n- Send nothing outside the machine; credentials are never\n  sent to any model.\n")
        self.assertTrue(learn.similar("Credentials are never sent to any model.", self.root))


class Sensitive(Fixture):
    def test_sensitive_text_never_goes_to_the_repository_as_a_rule_lesson_or_idea(self):
        before = self.snapshot()
        for kind in ("rule", "lesson", "idea", "fact"):
            r = self.propose(kind=kind, text="My manager gave me a rating of 3/5 in the review.", problem="p", measure="m")
            self.assertEqual(r["status"], "refused", kind)
        self.assertEqual(self.snapshot(), before)

    def test_a_sensitive_preference_waits_for_a_memory_note_and_the_log_never_holds_its_text(self):
        text = "My manager gave me a rating of 3/5 in the review."
        r = self.propose(kind="preference", text=text)
        self.assertEqual(r["status"], "proposed")
        before = self.snapshot()
        out = self.apply(r["id"])
        self.assertEqual(out["note_for_memory"], text)   # printed for the assistant; this tool never writes memory
        self.assertEqual(self.snapshot(), before)
        log = (self.state / "log.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("manager", log)
        self.assertNotIn("3/5", log)
        self.assertIn("private memory", log)


class Apply(Fixture):
    def test_nothing_is_written_without_approval(self):
        pid = self.propose()["id"]
        before = self.snapshot()
        for approved in (None, "", "   "):
            with self.assertRaises(SystemExit):
                self.apply(pid, approved=approved)
        self.assertEqual(self.snapshot(), before)

    def test_apply_writes_exactly_the_shown_bullet_and_logs_kind_target_date(self):
        r = self.propose()
        out = self.apply(r["id"])
        text = self.rules.read_text(encoding="utf-8")
        self.assertEqual(out["wrote"], "docs/rules/RULES_AND_TERMS.md")
        self.assertIn("## Rules you stated\n\n- Never run a paid job without the owner's written approval first. (stated by the owner,", text)
        self.assertIn("## Other", text)   # the existing sections stay
        e = json.loads((self.state / "log.jsonl").read_text(encoding="utf-8").splitlines()[0])
        self.assertEqual((e["kind"], e["target"]), ("rule", "docs/rules/RULES_AND_TERMS.md"))
        self.assertNotIn("paid job", json.dumps(e))
        self.assertEqual(json.loads((self.state / "pending.json").read_text(encoding="utf-8")), {})

    def test_a_second_lesson_goes_into_the_same_section_and_crlf_is_kept(self):
        a = self.propose(kind="lesson", text="Use Edit for code with backslashes because heredocs mangle them here.")
        self.apply(a["id"])
        b = self.propose(kind="lesson", text="Check the line endings of a file before replacing text across lines in it.")
        self.apply(b["id"])
        raw = self.guide.read_bytes()
        self.assertEqual(raw.count(b"## Lessons you stated"), 1)
        self.assertNotIn(b"\n", raw.replace(b"\r\n", b""))   # every line ending is still CRLF
        text = raw.decode()
        self.assertLess(text.index("heredocs"), text.index("line endings"))

    def test_a_file_that_changed_after_the_proposal_is_refused(self):
        r = self.propose()
        self.rules.write_bytes(self.rules.read_bytes() + b"\n- A new line.\n")
        before = self.snapshot()
        with self.assertRaises(SystemExit):
            self.apply(r["id"])
        self.assertEqual(self.snapshot(), before)

    def test_reject_or_unknown_ids_write_nothing(self):
        with self.assertRaises(SystemExit):
            self.apply("nope")


class Idea(Fixture):
    def test_an_idea_needs_its_problem_and_how_it_will_be_measured(self):
        self.assertEqual(self.propose(kind="idea", text="Show the focus ranking on the phone home screen too")["status"], "question")

    def test_an_idea_becomes_the_next_backlog_entry_with_both_fields(self):
        r = self.propose(kind="idea", text="Show the focus ranking on the phone home screen too", problem="Phone users cannot see it", measure="Seen on 3 of 5 mornings")
        self.assertEqual(r["target"], "docs/project/IMPROVEMENT_BACKLOG.md")
        self.apply(r["id"])
        t = self.backlog.read_text(encoding="utf-8")
        self.assertIn(f"### {IMP}008 - Show the focus ranking", t)
        self.assertIn("**Problem:** Phone users cannot see it", t)
        self.assertIn("**How it will be measured:** Seen on 3 of 5 mornings", t)
        self.assertIn(f"### {IMP}007 - Old", t)


class Memory(Fixture):
    def test_the_tool_never_writes_to_a_memory_folder(self):
        src = (Path(learn.__file__)).read_text(encoding="utf-8")
        self.assertNotIn(".claude", src)
        self.assertNotIn("MEMORY.md", src)


if __name__ == "__main__":
    unittest.main()
