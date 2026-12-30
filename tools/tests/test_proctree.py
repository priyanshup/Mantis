"""A job's whole process tree dies with the site server and at the job's timeout (tools/proctree.py, used by tools/jobs.py).
A stub agent stands in for Claude Code: it starts a child that writes a file a few seconds later, the way a tool the agent ran would.
No model is called; everything runs in temp folders."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import os, subprocess, tempfile, textwrap, time, unittest
from pathlib import Path
from unittest import mock

import jobs
import proctree

TOOLS = Path(jobs.__file__).resolve().parent
STUB = textwrap.dedent("""
    import subprocess, sys, time
    late, ready = sys.argv[1], sys.argv[2]
    subprocess.Popen([sys.executable, "-c", "import sys, time; time.sleep(3); open(sys.argv[1], 'w').write('late write')", late])
    open(ready, "w").write("started")
    time.sleep(40)
""")
FAKE_SERVER = textwrap.dedent("""
    import sys
    sys.path.insert(0, sys.argv[1])
    import jobs
    stub, late, ready = sys.argv[2:5]
    jobs.agent_command = lambda: [sys.executable, stub, late, ready]
    jobs.tripwire_on = lambda: False
    import local_config
    local_config.load_strict = lambda: {}
    local_config.load = lambda: {}
    jobs._run_agent({"id": "t1", "type": "status-update", "arg": "", "state": "running"})
""")


@unittest.skipUnless(os.name == "nt", "the Job Object is Windows only")
class Tree(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, ignore_errors=True))
        self.stub = self.tmp / "stub.py"
        self.stub.write_text(STUB, encoding="utf-8")
        self.late, self.ready = self.tmp / "late.txt", self.tmp / "ready.txt"

    def wait_ready(self):
        for _ in range(100):
            if self.ready.exists():
                return
            time.sleep(0.1)
        self.fail("the stub agent never started")

    def test_killing_the_server_kills_the_agents_children(self):
        # H8 (2026-12-29): taskkill /F on the server left the agent running; its later writes escaped the tripwire
        server = subprocess.Popen([sys.executable, "-c", FAKE_SERVER, str(TOOLS), str(self.stub), str(self.late), str(self.ready)],
                                  stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        self.addCleanup(lambda: server.poll() is None and server.kill())
        self.wait_ready()
        subprocess.run(["taskkill", "/PID", str(server.pid), "/F"], capture_output=True)
        time.sleep(5)
        self.assertFalse(self.late.exists(), "a process the agent started wrote after the server was killed")

    def test_a_timeout_kills_the_agents_children_before_returning(self):
        # S3: the 40-minute timeout killed only the agent; what it had started went on writing after the tripwire's check
        t = time.time()
        with mock.patch.object(jobs, "agent_command", lambda: [sys.executable, str(self.stub), str(self.late), str(self.ready)]), \
                mock.patch.object(jobs, "tripwire_on", lambda: False), mock.patch.object(jobs, "TIMEOUT", 2), \
                mock.patch("local_config.load_strict", lambda: {}), mock.patch("local_config.load", lambda: {}):
            with self.assertRaises(subprocess.TimeoutExpired):
                jobs._run_agent({"id": "t2", "type": "status-update", "arg": "", "state": "running"})
        took = time.time() - t
        time.sleep(4)
        self.assertFalse(self.late.exists(), "a process the agent started wrote after the timeout")
        self.assertLess(took, 2.9, "the runner waited for the agent's children after the timeout")


class Identity(unittest.TestCase):
    def test_a_pid_and_its_creation_time_name_one_process(self):
        p = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(30)"])
        self.addCleanup(lambda: p.poll() is None and p.kill())
        when = proctree.created(p.pid)
        self.assertIsNotNone(when)
        self.assertTrue(proctree.same_process(p.pid, when))
        self.assertFalse(proctree.same_process(p.pid, when + 1))
        p.kill()
        p.wait()
        self.assertFalse(proctree.same_process(p.pid, when))

    def test_a_mocked_subprocess_run_is_honoured(self):
        # tests that replace subprocess.run must never start a real program (a real agent would be a paid call)
        with mock.patch("subprocess.run", return_value=subprocess.CompletedProcess(["x"], 0, "ok", "")) as run:
            r = proctree.run(["definitely-not-a-program"], timeout=5)
        self.assertEqual(r.stdout, "ok")
        run.assert_called_once()



class ImportedUnderAMock(unittest.TestCase):
    def test_a_mock_active_when_proctree_is_first_imported_is_still_honoured(self):
        # jobs imports proctree lazily; if that first import happens inside a test's mock of subprocess.run, the mock must
        # still be used and no real program (an agent is a paid call) may start. Lead regression, 2026-12-30.
        import importlib, sys as _sys
        fake = mock.Mock(return_value=subprocess.CompletedProcess(['x'], 0, '', ''))
        saved = _sys.modules.pop('proctree')
        try:
            with mock.patch.object(subprocess, 'run', fake):
                fresh = importlib.import_module('proctree')
                fresh.run(['definitely-not-a-real-program-xyz'], 5)
            fake.assert_called_once()
        finally:
            _sys.modules['proctree'] = saved


if __name__ == "__main__":
    unittest.main()
