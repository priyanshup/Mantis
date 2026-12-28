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


if __name__ == "__main__":
    unittest.main()
