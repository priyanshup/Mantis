"""--help and unknown arguments run nothing (the 2026-12-23 review). Each test names what went wrong without it.

guard.py ran the whole safety net for `--help` and saved the result under "--help"; maintain.py ran its cleanup, which deletes files, for any
argument it did not know; backup.py made a backup (tests/test_backup.py covers that one)."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import tempfile, unittest
from pathlib import Path
from unittest import mock

import guard
import maintain


def boom(*a, **k):
    raise AssertionError("this must not run")


class Guard(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        for name, value in (("run", boom), ("STATE", Path(self.tmp.name) / "guard.json")):
            p = mock.patch.object(guard, name, value)
            p.start()
            self.addCleanup(p.stop)

    def test_help_prints_the_usage_and_runs_no_check(self):
        with mock.patch("builtins.print") as out:
            self.assertEqual(guard.main(["--help"]), 0)
        self.assertIn("guard.py quick", out.call_args[0][0])
        self.assertFalse(guard.STATE.exists())

    def test_an_unknown_level_runs_nothing_and_records_nothing(self):
        for argv in (["--hlep"], ["fast"], ["quick", "extra"]):
            with mock.patch("builtins.print"):
                self.assertEqual(guard.main(argv), 2, argv)
        self.assertFalse(guard.STATE.exists())

    def test_the_known_levels_still_run(self):
        with mock.patch.object(guard, "run", lambda level: {"level": level, "checks": [], "failed": [], "seconds": 0}), mock.patch("builtins.print"):
            self.assertEqual(guard.main(["quick"]), 0)
            self.assertEqual(guard.main([]), 0)


class Maintain(unittest.TestCase):
    def setUp(self):
        for name in ("cleanup", "report"):
            p = mock.patch.object(maintain, name, boom)
            p.start()
            self.addCleanup(p.stop)

    def test_help_and_unknown_arguments_clean_nothing_and_write_nothing(self):
        for argv, code in ((["--help"], 0), (["-h"], 0), (["--reprot"], 2), (["--report", "now"], 2)):
            with mock.patch("builtins.print"):
                self.assertEqual(maintain.main(argv), code, argv)

    def test_report_only_never_cleans_up(self):
        with mock.patch.object(maintain, "report", lambda: []):
            self.assertEqual(maintain.main(["--report"]), 0)


if __name__ == "__main__":
    unittest.main()
