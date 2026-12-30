"""Job rules (tools/jobs.py): which jobs exist, what an argument may contain, when a job is refused, and the daily cap.
No worker thread starts and nothing real is queued: the folder is a temp one and the worker is stubbed."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import tempfile, unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

import jobs

REAL_PAUSED_JOBS = jobs.paused_jobs   # the real function, kept before setUp replaces it with a stand-in


def job(jtype, state="done", output=0, created=None):
    return {"id": "x", "type": jtype, "state": state, "usage": {"output": output}, "created": created or datetime.now().isoformat(timespec="seconds")}


class JobCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for target, value in (("DIR", Path(self.tmp.name)), ("agent_command", lambda: ["claude"]), ("_ensure_worker", lambda: None),
                              ("paused_jobs", lambda: set())):   # never the real local settings
            p = mock.patch.object(jobs, target, value)
            p.start()
            self.addCleanup(p.stop)
        import pull   # never the real pull state: a pull the owner has open in chat would refuse every pull job here
        p = mock.patch.object(pull, "pull_status", lambda: {"run_open": False})
        p.start()
        self.addCleanup(p.stop)
        jobs._queue.clear()
        self.addCleanup(jobs._queue.clear)


class Pausing(JobCase):
    """The owner's pause (improvement plan IMP-120, step 2): a listed job type is refused with a plain sentence; others still run."""

    def test_a_paused_job_is_refused_in_plain_words(self):
        with mock.patch.object(jobs, "paused_jobs", lambda: {"pull"}):
            with self.assertRaises(ValueError) as e:
                jobs.submit("pull")
        self.assertIn("paused", str(e.exception))
        self.assertIn("Run it in chat", str(e.exception))
        self.assertEqual(len(jobs._queue), 0)

    def test_a_job_that_is_not_listed_still_runs(self):
        with mock.patch.object(jobs, "paused_jobs", lambda: {"pull"}):
            self.assertEqual(jobs.submit("rebuild")["type"], "rebuild")

    def test_an_unknown_name_in_the_list_is_ignored(self):
        with mock.patch.object(jobs, "paused_jobs", lambda: {"no-such-job"}):
            self.assertEqual(jobs.submit("rebuild")["type"], "rebuild")

    def test_the_setting_is_read_and_a_wrong_shape_pauses_nothing(self):
        for setting, expected in (({"paused_jobs": ["pull", "refresh-card"]}, {"pull", "refresh-card"}),
                                  ({"paused_jobs": "pull"}, set()), ({}, set()), ({"paused_jobs": []}, set())):
            with mock.patch.object(jobs, "paused_jobs", REAL_PAUSED_JOBS), mock.patch("local_config.load", return_value=setting):
                self.assertEqual(jobs.paused_jobs(), expected)

    def test_the_status_lists_what_is_paused(self):
        with mock.patch.object(jobs, "paused_jobs", lambda: {"refresh-card", "pull"}):
            self.assertEqual(jobs.status()["paused"], ["pull", "refresh-card"])


class Submitting(JobCase):
    def test_an_unknown_job_type_is_refused(self):
        with self.assertRaises(ValueError):
            jobs.submit("format-disk")

    def test_a_job_that_needs_an_argument_refuses_to_start_without_one(self):
        with self.assertRaises(ValueError) as e:
            jobs.submit("refresh-card", "")
        self.assertIn("card", str(e.exception))
        self.assertEqual(jobs.submit("refresh-card", "pricing")["arg"], "pricing")

    def test_an_argument_loses_quotes_and_shell_characters(self):
        arg = jobs.submit("meeting-brief", 'Sam"; rm -rf /; echo `x` $(y)')["arg"]
        for dangerous in '";`$/\\<>|':
            self.assertNotIn(dangerous, arg)
        self.assertTrue(arg.startswith("Sam"))

    def test_an_argument_is_cut_at_80_characters_but_a_question_keeps_300(self):
        self.assertEqual(len(jobs.submit("handover", "a" * 200)["arg"]), 80)
        asked = jobs.submit("ask", "what? " * 100)["arg"]
        self.assertTrue(80 < len(asked) <= 300)

    def test_a_question_keeps_its_punctuation_but_not_double_quotes(self):
        self.assertEqual(jobs.submit("ask", 'Who owns "pricing"? (2026)')["arg"], "Who owns pricing? (2026)")

    def test_the_same_job_already_waiting_is_returned_instead_of_a_twin(self):
        first = jobs.submit("rebuild")
        second = jobs.submit("rebuild")
        self.assertEqual(first["id"], second["id"])
        self.assertEqual(len(jobs._queue), 1)

    def test_a_dead_record_does_not_block_a_new_job(self):
        # M26 (2026-12-29): a record left queued or running by a killed server was returned instead of a new job, so the same job
        # could not be started again until the next server start
        for state in ("queued", "running"):
            dead = {"id": f"20261229-000000-{state[:4]}", "type": "rebuild", "arg": "", "label": "Rebuild", "kind": "free", "state": state,
                    "created": "2026-12-29T00:00:00", "started": "", "ended": "", "summary": "", "needs_you": [], "turns": 0}
            jobs._write(dead)
            j = jobs.submit("rebuild")
            self.assertNotEqual(j["id"], dead["id"])
            self.assertEqual(jobs.load(dead["id"])["state"], "failed")
            self.assertIn("Interrupted", jobs.load(dead["id"])["summary"])
            jobs._queue.clear()
            jobs._write(dict(jobs.load(j["id"]), state="done"))

    def test_a_job_another_live_process_runs_is_returned_not_twinned(self):
        import os, proctree, subprocess, sys
        other = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(lambda: other.poll() is None and other.kill())
        rec = {"id": "20261229-000000-cli0", "type": "rebuild", "arg": "", "label": "Rebuild", "kind": "free", "state": "running",
               "created": "2026-12-29T00:00:00", "started": "", "ended": "", "summary": "", "needs_you": [], "turns": 0,
               "owner": {"pid": other.pid, "created": proctree.created(other.pid)}}
        jobs._write(rec)
        self.assertEqual(jobs.submit("rebuild")["id"], rec["id"])
        jobs.recover()   # a server starting while a CLI run goes on leaves that run alone
        self.assertEqual(jobs.load(rec["id"])["state"], "running")

    def test_a_free_job_runs_without_the_agent_but_a_claude_job_does_not(self):
        with mock.patch.object(jobs, "agent_command", lambda: []):
            self.assertEqual(jobs.submit("rebuild")["state"], "queued")
            with self.assertRaises(ValueError) as e:
                jobs.submit("pull")
            self.assertIn("Claude Code was not found", str(e.exception))


class DailyCap(JobCase):
    def test_a_claude_job_is_refused_once_the_daily_cap_is_reached(self):
        with mock.patch.object(jobs, "daily_cap", lambda: 2), mock.patch.object(jobs, "recent", lambda n=20: [job("pull"), job("daily-brief")]):
            with self.assertRaises(ValueError) as e:
                jobs.submit("status-update")
            self.assertIn("limit of 2", str(e.exception))

    def test_a_free_job_is_never_stopped_by_the_cap(self):
        with mock.patch.object(jobs, "daily_cap", lambda: 0):
            self.assertEqual(jobs.submit("rebuild")["type"], "rebuild")

    def test_a_job_that_failed_before_any_model_output_costs_nothing(self):
        spent = job("pull", state="failed", output=0)
        counted = job("pull", state="failed", output=120)
        with mock.patch.object(jobs, "recent", lambda n=20: [spent, counted, job("rebuild")]):
            self.assertEqual(jobs.claude_today(), 1)

    def run_paid(self, jtype, arg="", **patches):
        """Run one job the way the worker does, with the CLI replaced by `patches` (subprocess.run stand-ins); never a real call."""
        import subprocess
        j = jobs.submit(jtype, arg)
        jobs._queue.clear()
        with mock.patch.object(jobs, "tripwire_on", lambda: False), mock.patch("local_config.load_strict", lambda: {}), \
                mock.patch("local_config.load", lambda: {}), mock.patch("subprocess.run", **patches):
            return jobs.run(j)

    def test_an_agent_job_that_timed_out_counts(self):
        # M11 (2026-12-29): a 40-minute run that hit the timeout recorded no usage, so it counted as free against the cap
        import subprocess
        out = self.run_paid("status-update", side_effect=subprocess.TimeoutExpired("claude", jobs.TIMEOUT))
        self.assertEqual(out["state"], "failed")
        self.assertEqual(jobs.claude_today(), 1)

    def test_an_agent_job_with_non_json_output_counts(self):
        out = self.run_paid("handover", "Sam", return_value=mock.Mock(stdout="partial text", stderr="boom", returncode=1))
        self.assertEqual(out["state"], "failed")
        self.assertEqual(jobs.claude_today(), 1)

    def test_an_ask_whose_call_timed_out_counts(self):
        import ask, subprocess
        with mock.patch.object(ask, "evidence", lambda q: "pack"), mock.patch.object(ask, "BRIEFS", Path(self.tmp.name) / "briefs"):
            out = self.run_paid("ask", "What colour are widgets?", side_effect=subprocess.TimeoutExpired("claude", 900))
        self.assertEqual(out["state"], "failed")
        self.assertEqual(jobs.claude_today(), 1)

    def test_a_cli_reply_that_says_nothing_was_used_stays_free(self):
        reply = '{"is_error": true, "result": "session limit reached", "num_turns": 0, "usage": {"output_tokens": 0}}'
        out = self.run_paid("status-update", return_value=mock.Mock(stdout=reply, stderr="", returncode=1))
        self.assertEqual(out["state"], "failed")
        self.assertEqual(jobs.claude_today(), 0)

    def test_yesterdays_jobs_do_not_count_today(self):
        with mock.patch.object(jobs, "recent", lambda n=20: [job("pull", created="2020-01-01T09:00:00")]):
            self.assertEqual(jobs.claude_today(), 0)

    def test_a_cap_setting_that_is_not_a_number_falls_back_to_25(self):
        with mock.patch("local_config.load", lambda: {"max_claude_jobs_per_day": "many"}):
            self.assertEqual(jobs.daily_cap(), 25)
        with mock.patch("local_config.load", lambda: {"max_claude_jobs_per_day": 7}):
            self.assertEqual(jobs.daily_cap(), 7)


class SettingsUnreadable(JobCase):
    """H1 (bug hunt 2026-12-29): a settings file that exists but cannot be read keeps every control in force (fail closed).
    A missing file still means defaults."""
    def setUp(self):
        super().setUp()
        import local_config
        self.bad = Path(self.tmp.name) / "settings.json"
        self.bad.write_text('{"paused_jobs": ["pull"],}', encoding="utf-8")   # one stray comma
        for target, name, value in ((local_config, "PATH", self.bad), (local_config, "RETRY_SECONDS", 0), (jobs, "paused_jobs", REAL_PAUSED_JOBS)):
            p = mock.patch.object(target, name, value, create=True)
            p.start()
            self.addCleanup(p.stop)

    def test_a_claude_job_is_refused_when_settings_exist_but_cannot_be_read(self):
        for jtype, arg in (("pull", ""), ("daily-brief", ""), ("ask", "What colour are widgets?")):
            with self.assertRaises(ValueError) as e:
                jobs.submit(jtype, arg)
            self.assertIn("settings.json", str(e.exception))
        self.assertEqual(len(jobs._queue), 0)

    def test_a_free_job_still_runs(self):
        self.assertEqual(jobs.submit("rebuild")["state"], "queued")

    def test_a_missing_settings_file_still_means_defaults(self):
        self.bad.unlink()
        self.assertEqual(jobs.paused_jobs(), set())
        self.assertEqual(jobs.daily_cap(), 25)
        self.assertEqual(jobs.submit("daily-brief")["state"], "queued")

    def test_status_shows_every_claude_job_paused_and_does_not_crash(self):
        with mock.patch.object(jobs, "inbox_counts", lambda: {}):
            st = jobs.status()
        self.assertIn("pull", st["paused"])
        self.assertIn("ask", st["paused"])
        self.assertEqual(st["cap"], 0)
        self.assertIn("settings.json", st.get("settings_error", ""))

    def test_the_tripwire_stays_on(self):
        self.assertTrue(jobs.tripwire_on())

    def test_an_agent_job_never_runs_unpinned(self):
        calls = []
        with mock.patch("subprocess.run", side_effect=lambda *a, **k: calls.append(a) or mock.Mock(stdout="{}", stderr="", returncode=0)):
            out = jobs.run({"id": "t1", "type": "refresh-card", "arg": "pricing", "state": "queued"})
        self.assertEqual(out["state"], "failed")
        self.assertIn("settings.json", out["summary"])
        self.assertEqual(calls, [])   # the CLI was never started


class LockedFiles(JobCase):
    """L5 (bug hunt 2026-12-29): a locked file is named in the failure; only the job's own record gets the status-file wording."""
    def run_ask(self, exc):
        import ask
        j = jobs.submit("ask", "What colour are widgets?")
        jobs._queue.clear()
        with mock.patch.object(ask, "answer", side_effect=exc):
            return jobs.run(j)

    def test_a_locked_answer_file_is_named_in_the_failure(self):
        out = self.run_ask(PermissionError(13, "Permission denied", str(jobs.ROOT / "mantis" / "outputs" / "briefs" / "x-answer.json")))
        self.assertEqual(out["state"], "failed")
        self.assertNotIn("job's status", out["summary"])
        self.assertIn("x-answer.json", out["summary"])
        self.assertIn("may already have run", out["summary"])

    def test_a_locked_job_record_keeps_the_status_wording(self):
        out = self.run_ask(PermissionError(13, "Permission denied", str(jobs.DIR / "x.json")))
        self.assertIn("job's status", out["summary"])


class SkipBriefKeepsAddedSuggestions(JobCase):
    """M29 (bug hunt 2026-12-29): skipping today's brief keeps the suggestions a pull or an approved card pass added today."""
    def test_an_added_suggestion_survives_skip_brief(self):
        import json
        from daily import tasks_store as T
        d = Path(self.tmp.name) / "tasks"   # apart from the job records
        d.mkdir()
        for name, value in (("DIR", d), ("TASKS", d / "tasks.json"), ("ARCHIVE", d / "archive.json"), ("SUGGEST", d / "suggestions.json"), ("LOCK", d / ".lock")):
            p = mock.patch.object(T, name, value)
            p.start()
            self.addCleanup(p.stop)
        T._write(T.SUGGEST, {"date": T.today(), "items": [{"id": f"{T.today()}-1", "title": "Approved card-pass point", "added": True, "task_id": ""},
                                                          {"id": f"{T.today()}-2", "title": "Brief point", "task_id": ""}]})
        out = jobs.run(jobs.submit("skip-brief"))
        self.assertEqual(out["state"], "done")
        st = json.loads((d / "suggestions.json").read_text(encoding="utf-8"))
        self.assertTrue(st["skipped"])
        self.assertEqual([s["title"] for s in st["items"]], ["Approved card-pass point"])


class RebuildJob(JobCase):
    def test_a_failed_rebuild_with_empty_stderr_names_the_exit_code(self):
        # L23 (2026-12-29): an empty stderr (a killed build) gave "Failed: list index out of range" and lost the exit code
        import subprocess
        with mock.patch.object(jobs.subprocess, "run", return_value=subprocess.CompletedProcess([], 3221225786, "", "")):
            j = jobs.run({"id": "t1", "type": "rebuild", "arg": "", "label": "x", "kind": "free", "state": "queued", "created": "",
                          "summary": "", "needs_you": [], "turns": 0})
        self.assertEqual(j["state"], "failed")
        self.assertIn("exit code 3221225786", j["summary"])

    def test_the_rebuild_output_is_read_as_utf8(self):
        # H10: build_map writes UTF-8; read with the locale's cp1252 its output could not be decoded
        import subprocess
        with mock.patch.object(jobs.subprocess, "run", return_value=subprocess.CompletedProcess([], 0, "", "")) as run:
            jobs.run({"id": "t2", "type": "rebuild", "arg": "", "label": "x", "kind": "free", "state": "queued", "created": "",
                      "summary": "", "needs_you": [], "turns": 0})
        self.assertEqual(run.call_args.kwargs.get("encoding"), "utf-8")


if __name__ == "__main__":
    unittest.main()
