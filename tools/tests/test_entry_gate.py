"""Only the owner closes a register entry (tools/entry.py, IMP-120 step 10).
A gap cannot be closed, resolved, confirmed, promoted or deferred without an explicit owner approval, whichever command is used,
and never from an unattended job. A temporary register stands in; nothing real is read or written."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import contextlib, io, os, tempfile, unittest
from pathlib import Path
from unittest import mock

import entry
from knowledge import knowledge_log

GAP = "MANTIS-GAP-001"
CFL = "MANTIS-CFL-001"
SRC = "MANTIS-DOC-0001"
OPEN = f"### {GAP}\n\n- **Topic:** what is the target\n- **Status:** Open\n"


def run(*argv):
    """Run the command line in-process: (exit message or None, printed text)."""
    out = io.StringIO()
    try:
        with contextlib.redirect_stdout(out):
            entry.main(list(argv))
    except SystemExit as e:
        return (str(e.code) if e.code not in (None, 0) else None), out.getvalue()
    return None, out.getvalue()


class Gate(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        k = Path(self.tmp.name) / "knowledge"
        (k / "registers" / "gaps").mkdir(parents=True)
        (k / "registers" / "conflicts").mkdir(parents=True)
        for name, value in (("K", k), ("REG", k / "registers"), ("CLAIMS", k / "id_claims.json"), ("LOCK", k / ".id_lock"),
                            ("DIGESTS", Path(self.tmp.name) / "d"), ("SOURCES", Path(self.tmp.name) / "s")):
            p = mock.patch.object(entry, name, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch.object(knowledge_log, "LOG", Path(self.tmp.name) / "log" / "knowledge-history.jsonl")   # the history goes to the temp folder
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch.dict(os.environ, {}, clear=False)
        p.start()
        self.addCleanup(p.stop)
        os.environ.pop("MANTIS_UNATTENDED", None)
        self.gap = k / "registers" / "gaps" / f"{GAP}.md"
        self.gap.write_text(OPEN, encoding="utf-8")
        self.cfl = k / "registers" / "conflicts" / f"{CFL}.md"
        self.cfl.write_text(f"### {CFL}\n\n- **Topic:** two sources\n- **Status:** Open\n", encoding="utf-8")

    def status(self, path=None):
        import re
        return re.search(r"\*\*Status:\*\*\s*(.*)", (path or self.gap).read_text(encoding="utf-8")).group(1)

    # --- close ---------------------------------------------------------------------------------------------
    def test_close_without_the_owners_approval_writes_nothing(self):
        msg, _ = run("close", GAP, "the deck sets the target", SRC)
        self.assertIn("owner's decision", msg)
        self.assertEqual(self.status(), "Open")

    def test_close_with_an_empty_or_one_word_approval_is_refused(self):
        for approval in ("", "yes", "  "):
            msg, _ = run("close", GAP, "evidence", SRC, "--owner-approved", approval)
            self.assertIsNotNone(msg, repr(approval))
            self.assertEqual(self.status(), "Open")

    def test_close_with_the_owners_approval_closes_and_records_it(self):
        msg, _ = run("close", GAP, "the deck sets the target", SRC, "--owner-approved", "chat 2026-11-21: owner said close it")
        self.assertIsNone(msg)
        s = self.status()
        self.assertTrue(s.startswith("Closed ("), s)
        self.assertIn("by the owner", s)
        self.assertIn("owner-approved: chat 2026-11-21", s)

    def test_close_never_writes_the_old_automatic_status(self):
        run("close", GAP, "evidence", SRC, "--owner-approved", "chat 2026-11-21: owner said so")
        self.assertNotIn("auto", self.status())

    def test_close_is_for_gaps_only(self):
        msg, _ = run("close", CFL, "evidence", SRC, "--owner-approved", "chat 2026-11-21: owner said so")
        self.assertIn("gaps", msg)
        self.assertEqual(self.status(self.cfl), "Open")

    # --- status --------------------------------------------------------------------------------------------
    def test_a_final_status_by_status_command_needs_the_approval_too(self):
        for final in ("Closed (answered)", "Resolved (2026-11-21)", "Promoted", "Confirmed", "Corrected", "Deferred (later)", "closed"):
            msg, _ = run("status", GAP, final)
            self.assertIn("owner's decision", msg or "", final)
            self.assertEqual(self.status(), "Open", final)

    def test_a_final_status_with_approval_is_written_with_the_approval(self):
        msg, _ = run("status", GAP, "Closed (answered)", "--owner-approved", "answers file 2026-11-21: owner answered")
        self.assertIsNone(msg)
        self.assertIn("[owner-approved: answers file 2026-11-21: owner answered]", self.status())

    def test_strong_evidence_is_a_potential_resolution_and_needs_no_approval(self):
        msg, _ = run("status", GAP, f"Potential Resolution (2026-11-21: the deck says 10; source {SRC})")
        self.assertIsNone(msg)
        self.assertTrue(self.status().startswith("Potential Resolution"))

    def test_open_and_unconfirmed_need_no_approval(self):
        for s in ("Open (reopened)", "Unconfirmed (possible conflict)"):
            msg, _ = run("status", GAP, s)
            self.assertIsNone(msg, s)

    def test_a_word_that_only_starts_like_a_final_state_is_not_blocked(self):
        msg, _ = run("status", GAP, "Closedown planned, still Open")
        self.assertIsNone(msg)

    # --- apply ---------------------------------------------------------------------------------------------
    def batch(self, status_line):
        f = Path(self.tmp.name) / "batch.md"
        f.write_text(f"## {GAP}\nstatus: {status_line}\nnote Owner answer: the deck says so\n", encoding="utf-8")
        return str(f)

    def test_apply_refuses_a_final_status_without_approval_and_writes_nothing_at_all(self):
        before = self.gap.read_text(encoding="utf-8")
        msg, _ = run("apply", self.batch("Closed (answered)"))
        self.assertIn("owner's decision", msg)
        self.assertEqual(self.gap.read_text(encoding="utf-8"), before)   # the note in the same batch was not written either

    def test_apply_with_approval_writes_the_batch(self):
        msg, _ = run("apply", self.batch("Closed (answered)"), "--owner-approved", "answers file 2026-11-21: owner answered")
        self.assertIsNone(msg)
        self.assertIn("owner-approved", self.status())

    def test_apply_dry_run_with_a_final_status_also_refuses_without_approval(self):
        msg, _ = run("apply", "--dry-run", self.batch("Closed (answered)"))
        self.assertIn("owner's decision", msg)

    def test_apply_of_a_potential_resolution_needs_no_approval(self):
        msg, _ = run("apply", self.batch("Potential Resolution (2026-11-21: evidence)"))
        self.assertIsNone(msg)

    # --- add -----------------------------------------------------------------------------------------------
    def test_a_new_gap_cannot_be_added_already_closed(self):
        f = Path(self.tmp.name) / "new.md"
        f.write_text("### MANTIS-GAP-0001\n\n- **Topic:** a new question\n- **Status:** Closed (answered)\n", encoding="utf-8")
        msg, _ = run("add", "gap", str(f), "--still-new")
        self.assertIn("added in a final state", msg)
        self.assertFalse((self.gap.parent / "MANTIS-GAP-0001.md").exists())

    # --- unattended jobs -----------------------------------------------------------------------------------
    def test_an_unattended_job_cannot_close_even_with_the_flag(self):
        with mock.patch.dict(os.environ, {"MANTIS_UNATTENDED": "1"}):
            for args in (("close", GAP, "evidence", SRC, "--owner-approved", "chat: the owner said so"),
                         ("status", GAP, "Closed (answered)", "--owner-approved", "chat: the owner said so"),
                         ("apply", self.batch("Closed (answered)"), "--owner-approved", "chat: the owner said so")):
                msg, _ = run(*args)
                self.assertIn("unattended job cannot close", msg, args[0])
        self.assertEqual(self.status(), "Open")

    def test_an_unattended_job_can_still_record_a_potential_resolution(self):
        with mock.patch.dict(os.environ, {"MANTIS_UNATTENDED": "1"}):
            msg, _ = run("status", GAP, f"Potential Resolution (2026-11-21: evidence; source {SRC})")
        self.assertIsNone(msg)

    def test_jobs_mark_their_environment_as_unattended(self):
        import jobs
        self.assertEqual(jobs._clean_env().get("MANTIS_UNATTENDED"), "1")

    # --- the old undo still works --------------------------------------------------------------------------
    def test_an_old_automatic_close_can_still_be_undone(self):
        self.gap.write_text(f"### {GAP}\n\n- **Topic:** t\n- **Status:** Closed (auto, 2026-10-30: evidence; source {SRC})\n", encoding="utf-8")
        msg, _ = run("reopen", GAP)
        self.assertIsNone(msg)
        self.assertTrue(self.status().startswith("Open (reopened"))


if __name__ == "__main__":
    unittest.main()
