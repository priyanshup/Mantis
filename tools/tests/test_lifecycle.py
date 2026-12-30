"""Starting and stopping the site server (tools/serve.py, tools/webserver/lifecycle.py). Real child processes of this test only, a temp
pidfile and free ports: the live server and its pidfile are never touched."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import functools, http.server, json, os, socket, subprocess, tempfile, time, unittest
from pathlib import Path
from unittest import mock

import serve
from webserver import config, lifecycle

SLEEPER = "import time; time.sleep(60)"
LISTENER = "import socket, sys, time; s = socket.socket(); s.bind(('127.0.0.1', int(sys.argv[1]))); s.listen(); print('up', flush=True); time.sleep(60)"


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def alive(p):
    return p.poll() is None


class ExclusivePort(unittest.TestCase):
    @unittest.skipUnless(os.name == "nt", "SO_REUSEADDR lets two servers share a port on Windows only")
    def test_a_second_server_cannot_bind_the_same_port(self):
        # H7 (2026-12-29): two servers started 3 s apart both listened on one port; the pidfile named the one that served nothing
        port = free_port()
        handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=tempfile.gettempdir())
        first = serve.Server(("127.0.0.1", port), handler)
        try:
            with self.assertRaises(OSError):
                second = serve.Server(("127.0.0.1", port), handler)
                second.server_close()
        finally:
            first.server_close()


class Stop(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.pidfile = Path(self.tmp.name) / "serve.pid"
        self.port = free_port()
        for target, value in ((lifecycle, "PIDFILE"), (lifecycle, "PORT")):
            p = mock.patch.object(target, value, self.pidfile if value == "PIDFILE" else self.port)
            p.start()
            self.addCleanup(p.stop)
        self.procs = []

    def child(self, code, *args):
        p = subprocess.Popen([sys.executable, "-c", code, *map(str, args)], stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True)
        self.procs.append(p)
        self.addCleanup(lambda: (p.kill(), p.wait()) if alive(p) else None)
        if code is LISTENER:
            p.stdout.readline()
        return p

    def stop(self, **kw):
        out = lifecycle.stop(**kw)
        return out[0] if isinstance(out, tuple) else out

    def test_a_reused_pid_is_not_killed(self):
        # M20: a stale pidfile (crash, reboot) names a pid Windows has given to another program; --stop killed it
        other = self.child(SLEEPER)
        self.pidfile.write_text(str(other.pid))
        self.stop()
        time.sleep(0.5)
        self.assertTrue(alive(other), "an unrelated process was killed")

    def test_a_reused_pid_in_the_new_format_is_not_killed(self):
        other = self.child(SLEEPER)
        self.pidfile.write_text(json.dumps({"pid": other.pid, "created": 1, "root": str(config.ROOT)}))
        self.assertFalse(self.stop())
        time.sleep(0.5)
        self.assertTrue(alive(other))

    def test_the_recorded_server_is_stopped(self):
        server = self.child(LISTENER, self.port)
        lifecycle.record(server.pid)
        self.assertTrue(self.stop())
        server.wait(timeout=10)
        self.assertFalse(alive(server))
        self.assertFalse(self.pidfile.exists())

    def test_stop_from_another_root_is_refused(self):
        # M27: serve.py --stop from a worktree stopped the live server
        server = self.child(LISTENER, self.port)
        lifecycle.record(server.pid, root=Path(self.tmp.name) / "elsewhere")
        out = lifecycle.stop()
        self.assertFalse(out[0])
        self.assertIn("elsewhere", out[1])
        time.sleep(0.5)
        self.assertTrue(alive(server))
        self.assertTrue(lifecycle.stop(force=True)[0])


class Checkout(unittest.TestCase):
    def test_a_worktree_or_partial_copy_is_not_the_main_checkout(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            self.assertFalse(config.main_checkout(root))                  # no knowledge base
            (root / "mantis" / "knowledge").mkdir(parents=True)
            self.assertTrue(config.main_checkout(root))
            (root / ".git").write_text("gitdir: elsewhere")
            self.assertFalse(config.main_checkout(root))                  # a git worktree
            self.assertIn("worktree", config.checkout_problem(root))


if __name__ == "__main__":
    unittest.main()
