"""The session-start hook (tools/session_start.py) stays inside Claude Code's 30-second limit and does nothing to the shared state
from a worktree. Every module the hook imports is replaced by a stand-in and no subprocess runs: nothing real is read or written,
apart from the day stamp in a temp LOCALAPPDATA."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import io, json, os, runpy, subprocess, tempfile, time, unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parent.parent
HOOK = TOOLS / "session_start.py"
STUBBED = ["local_config", "inbox_outcomes", "corefresh", "freshness", "backup", "buildlock", "guard", "followups", "schedule", "steps",
           "people", "readiness", "daily", "daily.tasks_store", "daily.briefcheck", "brief", "skill_suggest"]
SLOW = 3   # seconds each slow step takes in these tests (maintenance, backup); the real ones took up to 60 and 120


class HookCase(unittest.TestCase):
    def run_hook(self, main_checkout=True):
        calls, started = [], []

        def fake_run(cmd, *a, **k):
            calls.append([str(c) for c in cmd])
            if any(n in str(c) for c in cmd for n in ("maintain.py", "backup.py")):
                time.sleep(SLOW)
            return subprocess.CompletedProcess(cmd, 0, "", "")

        def fake_popen(cmd, *a, **k):
            started.append([str(c) for c in cmd])
            return mock.MagicMock()

        out = io.StringIO()
        with tempfile.TemporaryDirectory() as lad:
            mods = {n: mock.MagicMock() for n in STUBBED}
            mods["local_config"].load.return_value = {}
            mods["inbox_outcomes"].waiting_names.return_value = []
            mods["corefresh"].check.return_value = {"open": []}
            mods["freshness"].problems.return_value = []
            mods["backup"].problem.return_value = None
            mods["buildlock"].failure.return_value = None
            mods["guard"].problems.return_value = []
            mods["schedule"].meetings.return_value = []
            mods["skill_suggest"].due.return_value = []
            import webserver.config as config
            with mock.patch.dict(sys.modules, mods), mock.patch.dict(os.environ, {"LOCALAPPDATA": lad}), \
                    mock.patch.object(subprocess, "run", fake_run), mock.patch.object(subprocess, "Popen", fake_popen), \
                    mock.patch.object(config, "main_checkout", lambda root=None: main_checkout, create=True), redirect_stdout(out):
                t = time.time()
                try:
                    runpy.run_path(str(HOOK), run_name="__main__")
                except SystemExit as e:   # the worktree path ends early, on purpose
                    self.assertIn(e.code, (0, None))
                secs = time.time() - t
            self.lad_files = sorted(p.name for p in (Path(lad) / "Mantis").glob("*")) if (Path(lad) / "Mantis").exists() else []
        text = out.getvalue().strip()
        return secs, calls, started, (json.loads(text) if text else {})


class Fast(HookCase):
    def test_slow_steps_do_not_hold_the_hook(self):
        # H11 (2026-12-29): maintenance (60 s limit) and backup (120 s) ran inline under a 30 s hook limit, so the first session of the
        # week lost its notes and maintenance was cut off
        secs, calls, started, _ = self.run_hook()
        self.assertLess(secs, SLOW, f"the hook waited {secs:.1f} s for slow steps")
        launched = " ".join(" ".join(c) for c in started)
        self.assertIn("maintain.py", launched)
        self.assertIn("backup.py", launched)

    def test_the_day_stamp_is_written(self):
        self.run_hook()
        self.assertIn("hook-day.txt", self.lad_files)


class Worktree(HookCase):
    def test_a_worktree_session_starts_nothing_that_shares_live_state(self):
        # M27: from a worktree the hook started the site and ran maintenance and the backup against the worktree's empty mantis/,
        # which replaced the day's backup with an almost empty zip
        secs, calls, started, out = self.run_hook(main_checkout=False)
        ran = " ".join(" ".join(c) for c in calls + started)
        for name in ("serve.py", "maintain.py", "backup.py"):
            self.assertNotIn(name, ran)
        self.assertIn("worktree", out["hookSpecificOutput"]["additionalContext"])
        self.assertNotIn("hook-day.txt", self.lad_files)   # the live day stamp is not used up by a worktree session


class MaintenanceResult(HookCase):
    def test_the_last_maintenance_result_is_told_once(self):
        with tempfile.TemporaryDirectory() as lad:
            (Path(lad) / "Mantis").mkdir()
            f = Path(lad) / "Mantis" / "maintain-last.txt"
            f.write_text("Removed 2 junk files.", encoding="utf-8")
            with mock.patch.dict(os.environ, {"LOCALAPPDATA": lad}):
                # run_hook makes its own LOCALAPPDATA; here the hook reads this one
                with mock.patch.object(tempfile, "TemporaryDirectory", return_value=_Same(lad)):
                    _, _, _, out = self.run_hook()
            self.assertIn("Weekly maintenance ran: Removed 2 junk files.", out["hookSpecificOutput"]["additionalContext"])


class _Same:
    def __init__(self, path):
        self.path = path

    def __enter__(self):
        return self.path

    def __exit__(self, *exc):
        return False


if __name__ == "__main__":
    unittest.main()
