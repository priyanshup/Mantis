"""Paid-call controls around Ask and the Claude jobs (tools/ask.py, tools/jobs.py): a failed model call is reported as failed, never as done
and never as a crash that leaves the job running; the daily cap is checked under the queue lock and never loses count when records are pruned;
no budget or turn limit is passed to the CLI, and a job the CLI stops early is failed and says so. No model is called: support.run_model_text and subprocess.run are mocked,
and every job record goes to a temp folder."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, os, tempfile, threading, unittest
from datetime import datetime, timedelta
from pathlib import Path
from unittest import mock

import ask
import jobs

PACK = 'q\n=== SOURCE PASSAGES ===\n[MANTIS-DOC-0001 "Widget notes"] widgets are blue\n'


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = Path(self.tmp.name)
        for obj, target, value in ((ask, "BRIEFS", self.dir / "briefs"), (ask, "evidence", lambda q: PACK), (jobs, "DIR", self.dir / "jobs"),
                                   (jobs, "agent_command", lambda: ["claude"]), (jobs, "_ensure_worker", lambda: None), (jobs, "paused_jobs", lambda: set())):
            p = mock.patch.object(obj, target, value)
            p.start()
            self.addCleanup(p.stop)
        p = mock.patch("local_config.load", lambda: self.settings)
        p.start()
        self.addCleanup(p.stop)
        self.settings = {}
        jobs._queue.clear()
        self.addCleanup(jobs._queue.clear)


class AskFailures(Temp):
    def test_no_reply_from_the_cli_is_a_failed_answer_not_a_crash(self):
        with mock.patch("support.run_model_text", side_effect=SystemExit("The model did not answer: not signed in")):
            r = ask.answer("What colour are widgets?")
        self.assertTrue(r["failed"])
        self.assertIn("not signed in", r["summary"])
        self.assertIsNone(r["usage"])

    def test_an_error_reply_is_failed_and_says_what_came_back(self):
        usage = {"input": 10, "output": 5, "cache_read": 0, "cache_write": 0, "cost_usd": 0.0, "wall": 1, "model": "m"}
        with mock.patch("support.run_model_text", return_value=("Usage limit reached", usage)):
            r = ask.answer("What colour are widgets?")
        self.assertTrue(r["failed"])
        self.assertIn("Usage limit reached", r["summary"])
        self.assertEqual(list((self.dir / "briefs").glob("*-answer.json")) if (self.dir / "briefs").exists() else [], [])   # nothing saved

    def test_a_good_reply_is_not_failed(self):
        reply = json.dumps({"answer": "Widgets are blue.", "strength": "Moderate: one source", "points": [], "enough": True})
        usage = {"input": 10, "output": 5, "cache_read": 0, "cache_write": 0, "cost_usd": 0.01, "wall": 1, "model": "m"}
        with mock.patch("support.run_model_text", return_value=(reply, usage)) as call, mock.patch.object(ask, "K", self.dir):
            r = ask.answer("What colour are widgets?")
        self.assertFalse(r["failed"])
        self.assertNotIn("max_budget", call.call_args.kwargs)
        self.assertEqual(call.call_args.kwargs.get("role"), "ask")


class AskJob(Temp):
    def run_ask(self, result=None, exc=None):
        j = jobs.submit("ask", "What colour are widgets?")
        with mock.patch.object(ask, "answer", side_effect=exc, return_value=result) as a:
            out = jobs.run(j)
        return out, a

    def test_a_failed_answer_is_a_failed_job(self):
        out, _ = self.run_ask({"summary": "The answer could not be read", "usage": None, "reused": False, "failed": True})
        self.assertEqual(out["state"], "failed")

    def test_a_system_exit_inside_ask_ends_the_job_as_failed(self):
        out, _ = self.run_ask(exc=SystemExit("No headless agent found (claude)."))
        self.assertEqual(out["state"], "failed")
        self.assertIn("No headless agent", out["summary"])
        self.assertEqual(jobs.load(out["id"])["state"], "failed")   # the record on disk, not only the dict

    def test_a_reused_answer_does_not_count_against_the_cap(self):
        out, _ = self.run_ask({"summary": "Answered before", "usage": None, "reused": True, "failed": False})
        self.assertEqual(out["state"], "done")
        self.assertTrue(jobs.load(out["id"]).get("reused"))
        self.assertEqual(jobs.claude_today(), 0)


class Limits(Temp):
    def agent_cmd(self, settings, out):
        self.settings = settings
        job = {"id": "20261227-000000-abcd", "type": "status-update", "arg": "", "label": "x", "kind": "claude", "state": "running", "created": datetime.now().isoformat()}
        with mock.patch.object(jobs, "tripwire_on", lambda: False), \
             mock.patch("subprocess.run", return_value=mock.Mock(stdout=json.dumps(out), stderr="", returncode=0)) as run:
            jobs._run_agent(job)
        return run.call_args.args[0], job

    def test_the_cli_gets_no_budget_or_turn_limit_even_if_old_settings_remain(self):
        cmd, _ = self.agent_cmd({"job_max_turns": {"status-update": 25}, "job_max_budget_usd": {"status-update": 1.5}}, {"result": "done", "num_turns": 2})
        self.assertNotIn("--max-turns", cmd)
        self.assertNotIn("--max-budget-usd", cmd)

    def test_a_job_the_cli_stopped_early_is_failed_and_says_so(self):
        _, job = self.agent_cmd({}, {"subtype": "error_during_execution", "is_error": False, "result": "All done.", "num_turns": 5})
        self.assertEqual(job["state"], "failed")
        self.assertIn("Stopped before finishing", job["summary"])

    def test_the_closing_instructions_ask_for_a_self_rating_kept_out_of_saved_text(self):
        self.assertIn("SELF-RATING:", jobs.UNATTENDED)
        self.assertIn("never in the saved text", jobs.UNATTENDED)


class Cap(Temp):
    def write(self, jtype, created, state="done", n=0):
        jobs.DIR.mkdir(parents=True, exist_ok=True)
        jid = f"{created:%Y%m%d-%H%M%S}-{n:04d}"
        p = jobs.DIR / f"{jid}.json"
        p.write_text(json.dumps({"id": jid, "type": jtype, "state": state, "created": created.isoformat(timespec="seconds"), "arg": str(n)}), encoding="utf-8")
        t = created.timestamp()
        os.utime(p, (t, t))

    def test_pruning_keeps_todays_claude_jobs_so_the_cap_keeps_count(self):
        now = datetime.now().replace(microsecond=0)
        early = now.replace(hour=0, minute=0, second=1)
        for i in range(3):
            self.write("status-update", early + timedelta(seconds=i), n=i)
        for i in range(jobs.KEEP + 5):   # more free jobs today than records are kept
            self.write("rebuild", early + timedelta(seconds=10 + i), n=100 + i)
        self.write("status-update", now - timedelta(days=2), n=999)   # an old Claude job is pruned as before
        jobs._prune()
        self.assertEqual(jobs.claude_today(), 3)
        self.assertEqual(len(list(jobs.DIR.glob("*.json"))), jobs.KEEP + 3)

    def test_two_submits_at_once_cannot_both_pass_the_cap(self):
        self.settings = {"max_claude_jobs_per_day": 1}
        errors, done, gate = [], [], threading.Barrier(2)

        def one(q):
            gate.wait()
            try:
                done.append(jobs.submit("ask", q))
            except ValueError as e:
                errors.append(str(e))
        ts = [threading.Thread(target=one, args=(q,)) for q in ("first question here", "second question here")]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertEqual((len(done), len(errors)), (1, 1), errors)
        self.assertIn("limit of 1", errors[0])


class SettingsUnreadable(unittest.TestCase):
    """H1 (bug hunt 2026-12-29): no model call runs unpinned when the settings file exists but cannot be read."""
    def test_a_model_call_is_refused_when_settings_cannot_be_read(self):
        import local_config, support
        with tempfile.TemporaryDirectory() as d:
            bad = Path(d) / "settings.json"
            bad.write_text('{"job_models": {"ask": "sonnet"},}', encoding="utf-8")
            with mock.patch.object(local_config, "PATH", bad), mock.patch.object(local_config, "RETRY_SECONDS", 0, create=True), \
                 mock.patch.object(jobs, "agent_command", lambda: ["claude"]), \
                 mock.patch("subprocess.run", return_value=mock.Mock(stdout=json.dumps({"result": "x"}), stderr="", returncode=0)) as run:
                with self.assertRaises(SystemExit) as e:
                    support.run_model_text("prompt", role="ask")
            self.assertIn("settings.json", str(e.exception.code))
            run.assert_not_called()


class ModelCallReplies(Temp):
    """support.run_model_text (bug hunt 2026-12-29): a timeout says how long the call ran (L4); an error reply is a failed call with its reason (L6)."""
    def call(self, **run):
        import support
        with mock.patch.object(jobs, "agent_command", lambda: ["claude"]), mock.patch("subprocess.run", **run):
            return support.run_model_text("prompt", role="ask", bare=True)

    def test_an_ask_that_times_out_says_15_minutes(self):   # L4
        import subprocess
        with mock.patch.object(jobs, "agent_command", lambda: ["claude"]), \
             mock.patch("subprocess.run", side_effect=subprocess.TimeoutExpired("claude", 900)):
            r = ask.answer("What colour are widgets?")
        self.assertTrue(r["failed"])
        self.assertIn("15 minutes", r["summary"])
        self.assertNotIn("40 minutes", r["summary"])

    def test_an_is_error_reply_is_a_failed_call_with_its_reason(self):   # L6
        import onecall
        out = {"type": "result", "subtype": "success", "is_error": True, "result": "Credit balance is too low", "usage": {}}
        with mock.patch.object(jobs, "agent_command", lambda: ["claude"]), \
             mock.patch("subprocess.run", return_value=mock.Mock(stdout=json.dumps(out), stderr="", returncode=1)), \
             mock.patch.object(onecall, "CALL", None), mock.patch.dict(os.environ, {"MANTIS_NO_MODEL": ""}):
            r = onecall.call("prompt", "brief-points")
        self.assertFalse(r["ok"])
        self.assertIn("Credit balance is too low", r["error"])

    def test_an_error_subtype_is_a_failed_call(self):   # L6
        out = {"type": "result", "subtype": "error_max_budget_usd", "is_error": False, "result": "", "usage": {}}
        with self.assertRaises(SystemExit) as e:
            self.call(return_value=mock.Mock(stdout=json.dumps(out), stderr="", returncode=1))
        self.assertIn("error_max_budget_usd", str(e.exception.code))

    def test_a_good_reply_still_comes_back(self):
        out = {"type": "result", "subtype": "success", "is_error": False, "result": "fine", "usage": {"output_tokens": 3}}
        text, usage = self.call(return_value=mock.Mock(stdout=json.dumps(out), stderr="", returncode=0))
        self.assertEqual((text, usage["output"]), ("fine", 3))


GOOD = 'q\n=== SOURCE PASSAGES (quote only from these) ===\n[MANTIS-DOC-0001 "Widget notes"] widgets are blue\n'
USAGE = {"input": 10, "output": 5, "cache_read": 0, "cache_write": 0, "cost_usd": 0.01, "wall": 1, "model": "stub"}


class SavedAnswers(Temp):
    """ask.save and the reuse path (bug hunt 2026-12-29): S6, M12, L2, L3."""
    def setUp(self):
        super().setUp()
        for name in ("K", "M"):
            p = mock.patch.object(ask, name, self.dir)
            p.start()
            self.addCleanup(p.stop)
        (self.dir / "02_digests").mkdir()
        (self.dir / "02_digests" / "MANTIS-DOC-0001.md").write_text("---\noriginal_title: x\n---\nwidgets are blue\n", encoding="utf-8")
        p = mock.patch.object(ask, "evidence", lambda q: GOOD)
        p.start()
        self.addCleanup(p.stop)
        p = mock.patch("builtins.print")
        p.start()
        self.addCleanup(p.stop)

    def answers(self):
        return [json.loads(p.read_text(encoding="utf-8")) for p in sorted((self.dir / "briefs").glob("*-answer.json"))]

    def save_file(self, question, answer, **kw):
        f = self.dir / "in.json"
        f.write_text(json.dumps({"question": question, "answer": answer, "points": [], **kw}), encoding="utf-8")
        return ask.save(f)

    def test_two_answers_saved_in_one_second_both_stay(self):   # S6
        class Clock(datetime):
            @classmethod
            def now(cls, tz=None):
                return datetime(2026, 12, 29, 10, 10, 10)
        with mock.patch.object(ask, "datetime", Clock):
            self.save_file("first question", "A first")
            self.save_file("second question", "A second")
        self.assertEqual(sorted(b["title"] for b in self.answers()), ["first question", "second question"])

    def test_a_one_step_answer_keeps_the_same_days_dig_deeper_answer(self):   # M12
        self.save_file("What colour are widgets?", "Deep answer, sections opened.")   # what ask-deep's agent saves (ask.py save FILE)
        reply = json.dumps({"answer": "Quick answer.", "strength": "Weak", "enough": False, "points": []})
        with mock.patch("support.run_model_text", return_value=(reply, USAGE)):
            ask.answer("What colour are widgets?")
        texts = sorted(b["sections"][0]["bullets"][0]["text"] for b in self.answers())
        self.assertEqual(texts, ["Deep answer, sections opened.", "Quick answer."])

    def test_a_dig_deeper_answer_replaces_the_one_step_answer(self):   # M12
        reply = json.dumps({"answer": "Quick answer.", "strength": "Weak", "enough": False, "points": []})
        with mock.patch("support.run_model_text", return_value=(reply, USAGE)):
            ask.answer("What colour are widgets?")
        self.save_file("What colour are widgets?", "Deep answer.")
        self.assertEqual([b["sections"][0]["bullets"][0]["text"] for b in self.answers()], ["Deep answer."])

    def test_a_resave_of_the_same_mode_still_replaces(self):   # M12: the re-save after fixing a quote
        self.save_file("What colour are widgets?", "Deep, first try.")
        self.save_file("What colour are widgets?", "Deep, quote fixed.")
        self.assertEqual([b["sections"][0]["bullets"][0]["text"] for b in self.answers()], ["Deep, quote fixed."])

    def test_a_reused_answer_keeps_the_quotes_not_found_warning(self):   # L2
        reply = json.dumps({"answer": "Widgets are green.", "strength": "Moderate", "enough": True,
                            "points": [{"text": "green", "doc": "MANTIS-DOC-0001", "quote": "widgets are green"}]})
        with mock.patch("support.run_model_text", return_value=(reply, USAGE)):
            first = ask.answer("What colour are widgets?")
        self.assertIn("1 quote(s) not found", first["summary"])
        with mock.patch("support.run_model_text", side_effect=AssertionError("no call expected")):
            again = ask.answer("What colour are widgets?")
        self.assertTrue(again["reused"])
        self.assertIn("1 quote(s) not found", again["summary"])

    def test_points_null_saves_the_answer_with_no_evidence(self):   # L3
        reply = json.dumps({"answer": "Widgets are blue.", "strength": "Moderate", "points": None, "enough": True})
        with mock.patch("support.run_model_text", return_value=(reply, USAGE)):
            r = ask.answer("What colour are widgets?")
        self.assertFalse(r["failed"])
        self.assertEqual(len(self.answers()), 1)

    def test_a_string_point_is_left_out_and_said(self):   # L3
        reply = json.dumps({"answer": "Widgets are blue.", "strength": "Moderate", "enough": True,
                            "points": ["widgets are blue", {"text": "blue", "doc": "MANTIS-DOC-0001", "quote": "widgets are blue"}],
                            "conflicts": "not a list", "unknowns": None})
        with mock.patch("support.run_model_text", return_value=(reply, USAGE)):
            r = ask.answer("What colour are widgets?")
        self.assertFalse(r["failed"])
        b = self.answers()[0]
        self.assertEqual(len(b["sections"][1]["bullets"]), 1)
        self.assertIn("1 point(s) in an unreadable shape were left out", r["summary"])


if __name__ == "__main__":
    unittest.main()
