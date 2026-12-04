"""skillscan --help writes nothing, and the record is written atomically under a lock (tools/skillscan.py). Temp dirs only."""
import sys; sys.dont_write_bytecode = True
import contextlib, io, json, os, subprocess, tempfile, threading, unittest
from pathlib import Path
import skillscan as sk

TOOL = Path(sk.__file__).resolve()


class Isolated(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.old = (sk.STATE_DIR, sk.STATE)
        sk.STATE_DIR = Path(self.tmp.name)
        sk.STATE = sk.STATE_DIR / "skillscan.json"

    procs = ()

    def tearDown(self):
        for p in self.procs:
            p.kill(); p.wait(); p.stdout.close()
        sk.STATE_DIR, sk.STATE = self.old
        self.tmp.cleanup()


class Help(unittest.TestCase):
    def test_help_prints_usage_and_writes_nothing(self):
        with tempfile.TemporaryDirectory() as d:
            env = {**os.environ, "LOCALAPPDATA": d, "HOME": d, "USERPROFILE": d, "APPDATA": d}
            for flag in ("--help", "-h"):
                r = subprocess.run([sys.executable, str(TOOL), flag], capture_output=True, text=True, env=env, timeout=60)
                self.assertEqual(r.returncode, 0, r.stderr)
                self.assertIn("python tools/skillscan.py", r.stdout)
                self.assertNotIn("scanned.", r.stdout)
            self.assertEqual(list(Path(d).iterdir()), [], "help must not create any file")

    def test_main_help_does_not_scan_or_save(self):
        calls = []
        old = (sk.run, sk.save, sk.scan)
        sk.run = sk.save = sk.scan = lambda *a, **k: calls.append(a)
        try:
            with contextlib.redirect_stdout(io.StringIO()):
                self.assertEqual(sk.main(["--help"]), 0)
        finally:
            sk.run, sk.save, sk.scan = old
        self.assertEqual(calls, [])


class Atomic(Isolated):
    def test_concurrent_updates_lose_nothing(self):
        errors = []

        def worker(n):
            try:
                for i in range(10):
                    sk.update(lambda st, k=f"w{n}-{i}": st.__setitem__(k, {"v": 1}))
            except Exception as e:  # pragma: no cover
                errors.append(e)
        ts = [threading.Thread(target=worker, args=(n,)) for n in range(6)]
        [t.start() for t in ts]; [t.join() for t in ts]
        self.assertEqual(errors, [])
        self.assertEqual(len(json.loads(sk.STATE.read_text(encoding="utf-8"))), 60)
        self.assertEqual(sorted(p.name for p in sk.STATE_DIR.iterdir()), ["skillscan.json", "skillscan.json.lock"], "no tmp file left behind")

    def test_update_keeps_an_acceptance_written_while_a_scan_ran(self):
        sk.save({"a": {"recommendation": "CAUTION", "fingerprint": "f"}})
        stale = sk.load()   # what a long scan loaded at its start
        sk.update(lambda st: st["a"].__setitem__("accepted", {"reason": "owner"}))
        sk.update(lambda st: st.__setitem__("b", {"recommendation": "SAFE"}))   # the scan then records another skill
        self.assertNotIn("accepted", stale["a"])
        self.assertEqual(sk.load()["a"]["accepted"], {"reason": "owner"})

    def test_failed_write_keeps_the_old_record_and_leaves_no_tmp(self):
        sk.save({"a": {"v": 1}})
        with self.assertRaises(TypeError):
            sk.save({"a": object()})
        self.assertEqual(sk.load(), {"a": {"v": 1}})
        self.assertEqual([p.name for p in sk.STATE_DIR.iterdir()], ["skillscan.json"])

    HOLDER = ("import sys,time,skillscan as sk\n"
              "from pathlib import Path\n"
              "sk.STATE_DIR=Path(sys.argv[1]); sk.STATE=sk.STATE_DIR/'skillscan.json'\n"
              "with sk.locked():\n"
              "    print('held',flush=True); time.sleep(120)\n")

    def _holder(self):
        p = subprocess.Popen([sys.executable, "-c", self.HOLDER, str(sk.STATE_DIR)], cwd=str(TOOL.parent),
                             stdout=subprocess.PIPE, text=True)
        self.assertEqual(p.stdout.readline().strip(), "held")
        self.procs = (*self.procs, p)
        return p

    def test_a_lock_held_by_a_live_process_is_never_broken_whatever_its_age(self):
        self._holder()
        lock = sk.STATE.with_name(sk.STATE.name + ".lock")
        old = os.path.getmtime(lock) - 3600   # looks an hour old
        os.utime(lock, (old, old))
        saved, sk.locked.WAIT = sk.locked.WAIT, 1
        try:
            with self.assertRaises(TimeoutError):
                sk.update(lambda st: st.__setitem__("x", 1))
        finally:
            sk.locked.WAIT = saved
        self.assertFalse(sk.STATE.exists(), "nothing may be written while a live process holds the lock")

    def test_a_lock_left_by_a_crashed_process_frees_itself(self):
        p = self._holder()
        p.kill(); p.wait()
        saved, sk.locked.WAIT = sk.locked.WAIT, 10
        try:
            sk.update(lambda st: st.__setitem__("x", 1))
        finally:
            sk.locked.WAIT = saved
        self.assertEqual(sk.load(), {"x": 1})


if __name__ == "__main__":
    unittest.main()
