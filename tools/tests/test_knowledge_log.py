"""The knowledge history (tools/knowledge/knowledge_log.py, review B19): one whole line per change, no source content, safe with several writers, a torn line
skipped and counted, a failure to log returned as False and said in the route's own output, and Sources > History stating what the history does not
cover. Every write goes to a temp folder: knowledge_log.LOG is patched, and the routes run on made-up files."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import contextlib, io, json, os, shutil, subprocess, tempfile, threading, unittest
from pathlib import Path
from unittest import mock

from knowledge import knowledge_log

TOOLS = Path(__file__).resolve().parent.parent


class Temp(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.log = Path(self.tmp.name) / "tasks" / "knowledge-history.jsonl"
        p = mock.patch.object(knowledge_log, "LOG", self.log)
        p.start()
        self.addCleanup(p.stop)

    def lines(self):
        return [json.loads(x) for x in self.log.read_text(encoding="utf-8").splitlines() if x.strip()]


class Record(Temp):
    def test_one_entry_with_the_fields_and_no_content(self):
        ok = knowledge_log.record("site.apply", "applied the previewed digest", [str(TOOLS.parent / "mantis" / "02_digests" / "X.md"), "mantis/knowledge/features/w.md"],
                                  approval="proposal abc", detail="card w\nsecond line " + "x" * 500, outcome="ok")
        self.assertTrue(ok)
        (e,) = self.lines()
        self.assertEqual(set(e), {"time", "route", "action", "files", "approval", "detail", "outcome", "actor"})
        self.assertEqual(e["files"], ["mantis/02_digests/X.md", "mantis/knowledge/features/w.md"])   # repo-relative, forward slashes
        self.assertEqual((e["route"], e["approval"], e["outcome"], e["actor"]), ("site.apply", "proposal abc", "ok", "via site"))
        self.assertNotIn("\n", e["detail"])
        self.assertLessEqual(len(e["detail"]), knowledge_log.MAX_DETAIL)
        self.assertRegex(e["time"], r"^\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d$")   # local time with its offset

    def test_the_actor_is_the_route_never_a_person(self):
        knowledge_log.record("entry.status", "changed the status", ["a.md"])
        with mock.patch.dict(os.environ, {"MANTIS_UNATTENDED": "1"}):
            knowledge_log.record("pulldraft.apply", "wrote", [])
        self.assertEqual([e["actor"] for e in self.lines()], ["via command line", "via unattended job"])
        self.assertEqual(self.lines()[0]["approval"], None)

    def test_actor_via_site_env(self):
        """L14 (2026-12-29): the site's Undo of an automatic close runs entry.py reopen as a child; it was logged "via command line"."""
        with mock.patch.dict(os.environ, {"MANTIS_VIA_SITE": "1"}):
            knowledge_log.record("entry.reopen", "reopened an open question", ["a.md"])
        self.assertEqual(self.lines()[0]["actor"], "via site")

    def test_site_reopen_passes_the_site_hint(self):
        from webserver import inbox
        seen = {}
        def run(cmd, **kw):
            seen.update(kw.get("env") or {})
            return subprocess.CompletedProcess(cmd, 0, "", "")
        with mock.patch.object(inbox.subprocess, "run", run), mock.patch.object(inbox.threading, "Thread"):
            inbox.reopen("MANTIS" + "-GAP-001")
        self.assertEqual(seen.get("MANTIS_VIA_SITE"), "1")

    def test_an_unknown_outcome_is_not_reported_as_ok(self):
        knowledge_log.record("x.y", "did", [], outcome="great")
        self.assertEqual(self.lines()[0]["outcome"], "failed")

    def test_a_log_that_cannot_be_written_returns_false_and_leaves_a_marker(self):
        self.log.mkdir(parents=True)   # a folder where the file should be: the append fails
        self.assertFalse(knowledge_log.record("site.apply", "applied", ["a.md"]))
        self.assertFalse(knowledge_log.record("site.apply", "applied again", ["a.md"]))
        f = knowledge_log.read()["failure"]
        self.assertEqual((f["route"], f["action"], f["count"]), ("site.apply", "applied again", 2))

    def test_a_marker_that_cannot_be_written_does_not_raise(self):
        with mock.patch.object(knowledge_log, "_append", side_effect=OSError("disk full")), mock.patch.object(Path, "write_text", side_effect=OSError("no")):
            self.assertFalse(knowledge_log.record("site.apply", "applied", []))
        with mock.patch.object(knowledge_log, "entry", side_effect=TypeError("bad")):
            self.assertFalse(knowledge_log.record(None, None, None))

    def test_a_torn_line_is_skipped_counted_and_the_next_entry_stays_whole(self):
        knowledge_log.record("entry.note", "added a note", ["a.md"])
        with open(self.log, "ab") as f:
            f.write(b'{"time": "2026-12-24T10:00:00+05:30", "rou')   # a crash mid-write
        self.assertTrue(knowledge_log.record("entry.note", "added another", ["b.md"]))
        r = knowledge_log.read()
        self.assertEqual((r["total"], r["unreadable"]), (2, 1))
        self.assertEqual([e["action"] for e in r["entries"]], ["added another", "added a note"])   # newest first

    def test_read_limits_and_reports_the_start(self):
        for i in range(15):
            knowledge_log.record("entry.note", f"note {i}", [])
        r = knowledge_log.read(10)
        self.assertEqual((len(r["entries"]), r["total"], r["entries"][0]["action"]), (10, 15, "note 14"))
        self.assertTrue(r["started"])
        self.assertEqual(knowledge_log.read(0)["entries"], [])

    def test_no_log_yet(self):
        r = knowledge_log.read()
        self.assertEqual((r["entries"], r["total"], r["unreadable"], r["failure"], r["started"]), ([], 0, 0, None, None))


class Concurrent(Temp):
    def test_threads_keep_every_line_whole(self):
        def many(t):
            for i in range(25):
                knowledge_log.record("entry.note", f"thread {t} note {i}", [f"f{t}.md"], detail="x" * 150)
        ts = [threading.Thread(target=many, args=(t,)) for t in range(8)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        r = knowledge_log.read(1000)
        self.assertEqual((r["total"], r["unreadable"]), (200, 0))

    def test_processes_keep_every_line_whole(self):
        code = ("import sys; sys.path.insert(0, sys.argv[1]); from knowledge import knowledge_log\n"
                "for i in range(30): assert knowledge_log.record('entry.note', 'proc note %d' % i, ['a.md'], detail='y' * 150)")
        env = {**os.environ, "MANTIS_KNOWLEDGE_LOG": str(self.log)}
        ps = [subprocess.Popen([sys.executable, "-c", code, str(TOOLS)], env=env) for _ in range(4)]
        self.assertEqual([p.wait(timeout=120) for p in ps], [0, 0, 0, 0])
        r = knowledge_log.read(1000)
        self.assertEqual((r["total"], r["unreadable"]), (120, 0))


class Routes(Temp):
    """The supported write routes log after the write, and say so in their own output when the history could not take it."""

    def pullapply(self):
        from tests import test_pullapply
        case = test_pullapply.Base("run")
        case.setUp()
        self.addCleanup(case.doCleanups)
        p = mock.patch.object(knowledge_log, "LOG", self.log)   # Base patches LOG to its own folder; this test reads ours
        p.start()
        self.addCleanup(p.stop)
        case.proposal()
        return case

    def test_site_apply_logs_one_entry_without_the_content(self):
        from pullkit import apply
        from tests.test_pulldraft import PACKET
        self.pullapply()
        res = apply.apply_proposal("abc123", ["widgets"])["widgets"]
        self.assertEqual((res["state"], res["history"]), ("applied", True))
        (e,) = self.lines()
        self.assertEqual((e["route"], e["outcome"], e["approval"]), ("site.apply", "ok", "proposal abc123"))
        self.assertEqual(len(e["files"]), 3)
        self.assertTrue(all(f.startswith("mantis/") for f in e["files"]))
        raw = self.log.read_text(encoding="utf-8")
        for line in [l for l in PACKET.splitlines() if len(l.strip()) > 25][:10]:   # no packet text reaches the history
            self.assertNotIn(line.strip(), raw)

    def test_site_apply_says_so_when_the_history_fails(self):
        from pullkit import apply
        self.pullapply()
        with mock.patch.object(knowledge_log, "record", return_value=False):
            res = apply.apply_proposal("abc123", ["widgets"])["widgets"]
        self.assertEqual(res["state"], "applied")
        self.assertFalse(res["history"])
        self.assertIn("Written, but not recorded in the history.", res["detail"])

    def test_a_failed_site_apply_is_logged_failed(self):
        from pullkit import apply
        self.pullapply()
        real, n = apply._write, []

        def flaky(path, data):
            n.append(1)
            if len(n) == 2:
                raise OSError("disk full")
            real(path, data)
        with mock.patch.object(apply, "_write", flaky):
            res = apply.apply_proposal("abc123", ["widgets"])["widgets"]
        self.assertIn(res["state"], ("failed", "failed_partial"))
        self.assertIn(self.lines()[0]["outcome"], ("failed", "partial"))

    def test_a_refused_card_is_not_logged(self):
        from pullkit import apply
        case = self.pullapply()
        case.card().write_bytes(case.card().read_bytes() + b"\nedited\n")
        self.assertEqual(apply.apply_proposal("abc123", ["widgets"])["widgets"]["state"], "refused")
        self.assertFalse(self.log.exists())

    def test_site_undo_logs_what_it_put_back(self):
        from pullkit import apply, appview
        self.pullapply()
        apply.apply_proposal("abc123", ["widgets"])
        res = appview.undo("abc123")["widgets"]
        self.assertEqual((res["state"], res["history"]), ("undone", True))
        e = self.lines()[-1]
        self.assertEqual((e["route"], e["outcome"], e["approval"], len(e["files"])), ("site.undo", "ok", "proposal abc123", 3))

    def entry_case(self):
        from tests import test_entry_gate
        case = test_entry_gate.Gate("run")
        case.setUp()
        self.addCleanup(case.doCleanups)
        p = mock.patch.object(knowledge_log, "LOG", self.log)
        p.start()
        self.addCleanup(p.stop)
        return case, test_entry_gate.run

    def test_entry_logs_a_write_and_not_a_refusal(self):
        case, run = self.entry_case()
        run("note", "MANTIS-GAP-001", "Context", "a short note")
        run("close", "MANTIS-GAP-001", "the deck sets it", "MANTIS-DOC-0001")   # refused: no approval, nothing written
        (e,) = self.lines()
        self.assertEqual((e["route"], e["outcome"], e["files"][0].endswith("MANTIS-GAP-001.md")), ("entry.note", "ok", True))
        self.assertNotIn("a short note", json.dumps(e))   # the note's text is not copied

    def test_entry_says_so_when_the_history_fails(self):
        case, run = self.entry_case()
        with mock.patch.object(knowledge_log, "record", return_value=False):
            _, out = run("note", "MANTIS-GAP-001", "Context", "a short note")
        self.assertIn("written, but not recorded in the history", out)

    def test_entry_apply_that_stops_part_way_logs_partial(self):
        case, run = self.entry_case()
        bad = Path(case.tmp.name) / "knowledge" / "registers" / "conflicts" / "MANTIS-CFL-001.md"
        bad.write_text("### MANTIS-CFL-001\n\n- **Topic:** two sources\n", encoding="utf-8")   # no Status line: the batch stops there
        batch = Path(case.tmp.name) / "batch.md"
        batch.write_text("## MANTIS-GAP-001\nnote Context: first\n## MANTIS-CFL-001\nstatus: Potential Resolution (a)\n", encoding="utf-8")
        msg, _ = run("apply", str(batch))
        self.assertIn("stopped", msg)
        (e,) = self.lines()
        self.assertEqual((e["route"], e["outcome"], len(e["files"])), ("entry.apply", "partial", 1))

    def test_pulldraft_reports_a_history_failure(self):
        import pulldraft
        from pullkit import approval
        import pullkit.state

        def fake_apply(card, day, mantis=None):
            pulldraft.WRITTEN.append(TOOLS.parent / "mantis" / "02_digests" / "MANTIS-DOC-0001.md")
            return "MANTIS-DOC-0001"
        out = io.StringIO()
        with mock.patch.object(pulldraft, "apply", fake_apply), mock.patch.object(approval, "require", lambda *a, **k: None), \
                mock.patch.object(approval, "paused", lambda *a: False), mock.patch.object(pullkit.state, "state", lambda: {"run": {}, "pending": {}}), \
                mock.patch.object(knowledge_log, "record", return_value=False), contextlib.redirect_stdout(out):
            self.assertEqual(pulldraft.main(["apply", "widgets"]), 0)
        self.assertIn("written, but not recorded in the history", out.getvalue())


class Endpoint(Temp):
    def test_the_get_route_returns_entries_without_contents(self):
        from webserver import handler
        knowledge_log.record("site.apply", "applied", ["mantis/02_digests/X.md"], approval="proposal p1", detail="card w")
        r = handler.knowledge_history("/api/knowledge-history?limit=5")
        self.assertEqual(r["total"], 1)
        e = r["entries"][0]
        self.assertEqual(set(e) - {"more_files"}, {"time", "route", "action", "files", "approval", "detail", "outcome", "actor"})
        self.assertEqual(e["files"], ["mantis/02_digests/X.md"])
        json.dumps(r)   # serialisable as it is
        self.assertEqual(len(handler.knowledge_history("/api/knowledge-history?limit=abc")["entries"]), 1)
        for _ in range(3):
            knowledge_log.record("site.apply", "applied", [])
        self.assertEqual(len(handler.knowledge_history("/api/knowledge-history?limit=0")["entries"]), 1)   # at least one
        self.assertLessEqual(handler.HISTORY_MAX, 200)


WIDGET = r"""
const fs = require("fs");
global.window = {}; global.location = { hash: "#sources" };
global.MONTHS = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
global.esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" }[c]));
const reg = {}, acts = {};
global.UI = { widget: (id, f) => { reg[id] = f; }, action: (n, f) => { acts[n] = f; }, cardHead: (t, o) => `<h2>${t}</h2>`, empty: (t) => `<p>${t}</p>` };
global.show = () => {};
global.Api = { get: () => new Promise(() => {}) };
eval(fs.readFileSync(process.argv[2], "utf8") + "\n;global.KH = KH;");
const data = JSON.parse(fs.readFileSync(process.argv[3], "utf8"));
KH.data = data; KH.at = Date.now();
const out = { first: reg["sources.khistory"]() };
acts["khistory-more"](); out.all = reg["sources.khistory"]();
KH.data = { entries: [], total: 0, unreadable: 0, failure: null, started: null }; out.empty = reg["sources.khistory"]();
console.log(JSON.stringify(out));
"""


@unittest.skipUnless(shutil.which("node"), "node is not installed")
class Widget(unittest.TestCase):
    def render(self, data):
        with tempfile.TemporaryDirectory() as d:
            js, dj = Path(d) / "w.js", Path(d) / "d.json"
            js.write_text(WIDGET, encoding="utf-8")
            dj.write_text(json.dumps(data), encoding="utf-8")
            r = subprocess.run(["node", str(js), str(TOOLS / "site_assets" / "app" / "widgets-history.js"), str(dj)], capture_output=True, text=True, timeout=60)
        self.assertEqual(r.returncode, 0, r.stderr)
        return json.loads(r.stdout)

    def entries(self, n):
        return [{"time": f"2026-12-24T10:{i:02d}:00+05:30", "route": "site.apply", "action": f"applied card {i}", "files": ["mantis/x.md"], "approval": "proposal p1",
                 "detail": "card w", "outcome": "ok" if i % 2 else "partial", "actor": "via site"} for i in range(n, 0, -1)]

    def test_it_states_the_coverage_limits_and_keeps_a_budget(self):
        out = self.render({"entries": self.entries(14), "total": 14, "unreadable": 0, "failure": None, "started": "2026-12-24T10:01:00+05:30", "log": "x"})
        for text in ("Starts when this history was added", "Earlier changes", "edited directly by hand or by an assistant", "not a verified person"):
            self.assertIn(text, out["first"])
            self.assertIn(text, out["empty"])
        self.assertEqual(out["first"].count("<li"), 10)
        self.assertIn("Show all 14", out["first"])
        self.assertEqual(out["all"].count("<li"), 14)
        self.assertIn("approval: proposal p1", out["first"])
        self.assertIn("Partly written", out["first"])
        self.assertIn("Apply on Sources", out["first"])
        self.assertIn("Nothing recorded yet", out["empty"])

    def test_it_warns_about_a_failed_record_and_unreadable_lines(self):
        out = self.render({"entries": self.entries(2), "total": 2, "unreadable": 3, "started": "2026-12-24T10:01:00+05:30",
                           "failure": {"time": "2026-12-24T11:00:00+05:30", "route": "site.apply", "action": "applied", "count": 1}})
        self.assertIn("The last change could not be recorded", out["first"])
        self.assertIn("3 lines of the history could not be read", out["first"])
        self.assertIn('role="alert"', out["first"])


if __name__ == "__main__":
    unittest.main()


class Coverage(unittest.TestCase):
    """The coverage lists on Sources > History match the code: no route is claimed that does not write an entry, and none is missing."""
    def writers(self):
        out = set()
        for p in TOOLS.rglob("*.py"):
            rel = p.relative_to(TOOLS).as_posix()
            if rel.startswith(("tests/", "uitest/")) or rel == "knowledge/knowledge_log.py" or "node_modules" in rel:
                continue
            t = p.read_text(encoding="utf-8", errors="replace")
            if "knowledge_log.record(" in t:
                out.add(rel)
        return out

    def test_every_module_that_writes_an_entry_is_listed_as_covered(self):
        covered = {m for m, _ in knowledge_log.COVERED}
        self.assertEqual(self.writers() - covered, set())
        self.assertEqual(covered - self.writers(), set())   # nothing is claimed that writes no entry

    def test_no_module_listed_as_not_covered_writes_an_entry(self):
        for m, _ in knowledge_log.NOT_COVERED:
            if m:
                self.assertTrue((TOOLS / m).exists(), m)
                self.assertNotIn("knowledge_log.record(", (TOOLS / m).read_text(encoding="utf-8", errors="replace"), m)

    def test_site_undo_not_listed_as_not_covered(self):
        """L14: the site's Undo of an automatic close is recorded (entry.py reopen), so it is not listed as not covered."""
        self.assertFalse(any("Undo of an automatic close" in w for _, w in knowledge_log.NOT_COVERED))
        self.assertTrue(any("automatic close" in w for m, w in knowledge_log.COVERED if m == "entry.py"))

    def test_the_page_gets_both_lists(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(knowledge_log, "LOG", Path(d) / "h.jsonl"):
            r = knowledge_log.read(1)
        self.assertTrue(r["covered"] and r["not_covered"])
        self.assertTrue(any("edited directly" in x for x in r["not_covered"]))
