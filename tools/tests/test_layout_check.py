"""tools/uitest/layout-check.js takes the site's address and fails cleanly (2026-12-27: it had port 8000 built in and crashed with a TypeError
when Sources stopped using columns). Needs node and the jsdom install in tools/uitest; skipped, not passed, without them."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, shutil, socket, subprocess, unittest
from pathlib import Path

UI = Path(__file__).resolve().parent.parent / "uitest"
SCRIPT = UI / "layout-check.js"


def _closed_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]   # closed again when the block ends: nothing answers there


class Script(unittest.TestCase):
    def test_the_address_is_an_argument_and_port_8000_is_only_the_default(self):
        t = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("process.argv[2]", t)
        self.assertEqual(t.count("localhost:8000"), 2)   # the usage comment and the default, nothing else

    @unittest.skipUnless(shutil.which("node") and (UI / "node_modules" / "jsdom").exists(), "node or jsdom (npm install in tools/uitest) is missing")
    def test_an_unreachable_site_is_a_clear_failure_not_a_crash(self):
        port = _closed_port()
        r = subprocess.run(["node", str(SCRIPT), f"http://localhost:{port}/"], capture_output=True, text=True, timeout=60, cwd=str(UI))
        self.assertEqual(r.returncode, 2, r.stderr)
        out = json.loads(r.stdout.strip().splitlines()[-1])
        self.assertIn("cannot load", out["errors"][0])
        self.assertNotIn("TypeError", r.stdout + r.stderr)


if __name__ == "__main__":
    unittest.main()
