"""The pull state and the mirror under interruption, a second writer and a dropping network (2026-12-23 review). Each test names what went wrong without it.

1. A pull killed after any one of its disk writes loses no change: after the next pull the waiting list has every change kind, and the mirror and the
   index match Jira. The kill points are every write a real run makes (the state, the journal, each mirror file and diff, the index), one at a time.
2. A pull after a pull, before any digest, adds to a waiting row and never replaces it (a status change used to erase a waiting description change).
3. A state, index or journal file that cannot be read stops the run and is left exactly as it was (the state used to read as empty, and the next save
   wiped the waiting list).
4. Two writers: a save over a save it did not read is refused, in one process and between processes, and no update is lost.
5. A connection that drops while the answer is read is retried, then reported as an incomplete run, never a crash.
6. More than 100 comments are read page by page.
7. Two runs that save the mirror at once (a chat pull, the site's Fetch, the weekly reconcile, atl.py) keep each other's index entries, a run
   killed while it saves is finished by the next, and an older copy of an item never replaces a newer one in the index or the mirror."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import copy, http.client, json, os, subprocess, tempfile, threading, time, types, unittest
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

from atlassian import atl_client, atl_jira, atl_store, atl_updates

TOOLS = Path(__file__).resolve().parent.parent
T1, T2, T3 = "2026-12-16T09:00:00.000+0000", "2026-12-16T11:00:00.000+0000", "2026-12-16T13:00:00.000+0000"


class Crash(BaseException):
    """A kill at that point: nothing catches it and no clean-up runs."""


def issue(key, updated, status="Open", text="first text", comments=0):
    return {"key": key, "fields": {"summary": "S " + key, "status": {"name": status}, "issuetype": {"name": "Task"}, "parent": None, "updated": updated,
                                   "components": [], "description": text, "issuelinks": [], "attachment": [],
                                   "comment": {"comments": [{"body": f"c{n}", "author": {"displayName": "A"}, "created": "2026-12-16T10:00:00"} for n in range(comments)],
                                               "total": comments}}}


class World:
    """A private mirror, state and settings file; Jira replaced by self.remote. Entered on an ExitStack, gone when it closes."""
    def __init__(self, stack):
        d = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.remote = {}
        for target, name, value in ((atl_store, "MIRROR", d / "mirror"), (atl_client, "CONFIG", d / "atlassian.json"),
                                    (atl_jira, "search", lambda c, jql, fields, limit=3000, strict=False: [copy.deepcopy(i) for i in self.remote.values()]),
                                    (atl_jira, "full_comments", lambda c, i: None), (atl_jira, "field_map", lambda c: {}), (atl_jira, "remote_pages", lambda c, k: []),
                                    (atl_updates, "card_of", lambda key, index, conf, extra=None: None), (atl_updates, "check_confluence", lambda *a, **k: []),
                                    (atl_client, "connect", lambda typ: mock.Mock(calls=0))):
            stack.enter_context(mock.patch.object(target, name, value))
        atl_client.save_config({"scope": {"jira_projects": ["CUD"]}, "filters": [{"id": "f", "label": "F", "type": "jira", "value": "project = CUD",
                                                                                    "active": True, "last_run": "2026-12-16T08:00", "last_counts": {}}]})
        atl_store.write("state.json", json.dumps({"roots": {"f": {"value": "project = CUD", "keys": ["CUD-1", "CUD-2"]}}}))

    def pull(self):
        atl_updates.check(atl_client.load_config(), log=lambda *a: None)
        return atl_updates.load_state()


class Interrupted(unittest.TestCase):
    def run_with_kill(self, after=None, kill_journal_removal=False):
        """Baseline pull and digest; then a change (status, description, 2 comments, a new issue) whose pull is killed after write `after`; then a normal pull.
        Returns (writes the killed pull made or would make, final state, index, CUD-1 mirror file, CUD-1 diff, journal files left)."""
        with ExitStack() as stack:
            w = World(stack)
            w.remote["CUD-1"] = issue("CUD-1", T1)
            w.pull()
            atl_updates.mark_digested(["--all"])
            w.remote.update({"CUD-1": issue("CUD-1", T2, "Done", "second text", 2), "CUD-2": issue("CUD-2", T2)})
            real, n = atl_store.atomic_write, [0]

            def write(p, text):
                out = real(p, text)
                n[0] += 1
                if n[0] == after:
                    raise Crash(str(p))
                return out

            def drop(p):
                raise Crash("before the journal was removed")
            with mock.patch.object(atl_store, "atomic_write", write), mock.patch.object(atl_store, "_drop", drop if kill_journal_removal else atl_store._drop):
                try:
                    w.pull()
                    self.assertIsNone(after, "the kill point was never reached")
                except Crash:
                    pass
            s = w.pull()
            journal = sorted(p.name for p in (atl_store.MIRROR / "journal").glob("*")) if (atl_store.MIRROR / "journal").exists() else []
            return n[0], s, atl_store.load_index("jira"), atl_store.read("jira/issues/CUD-1.md"), atl_store.read("diffs/CUD-1.md"), journal

    def assert_complete(self, s, index, mirror, diff, journal):
        row = s["pending"]["jira"]["CUD-1"]
        self.assertLessEqual({"status", "description", "comments"}, set(row["kinds"]), row)
        self.assertEqual(row["new_comments"], 2)
        self.assertEqual(s["pending"]["jira"]["CUD-2"]["kinds"], ["new"])
        self.assertEqual(index["CUD-1"]["updated"], T2)
        self.assertIn("second text", mirror)
        self.assertIn("second text", diff)
        self.assertEqual(journal, [])

    def test_a_pull_killed_after_any_write_loses_no_change(self):
        """The old order (mirror first, rows last) lost the description change for a kill after the mirror write: the next run compared Jira with
        the new mirror file and saw no change, then overwrote the waiting row."""
        writes, *clean = self.run_with_kill()
        self.assert_complete(*clean)
        self.assertGreaterEqual(writes, 7)
        for k in range(1, writes + 1):
            with self.subTest(killed_after_write=k):
                self.assert_complete(*self.run_with_kill(after=k)[1:])
        with self.subTest(killed="before the journal was removed"):
            self.assert_complete(*self.run_with_kill(kill_journal_removal=True)[1:])

    def test_a_journal_that_cannot_be_read_stops_the_run_and_stays(self):
        with ExitStack() as stack:
            w = World(stack)
            atl_store.write("journal/jira.json", '{"files": {"jira/issues/CUD-1.md": "cut o')
            w.remote["CUD-1"] = issue("CUD-1", T1)
            with self.assertRaises(atl_store.Unreadable):
                w.pull()
            self.assertEqual(atl_store.read("journal/jira.json"), '{"files": {"jira/issues/CUD-1.md": "cut o')
            self.assertEqual(atl_store.read("jira/issues/CUD-1.md"), "")


class ConfluenceInterrupted(unittest.TestCase):
    """A new comment on a page a digest holds: the row comes from comparing Jira's comments with the mirror page, so the order matters here too."""
    META = {"title": "Spec", "space": "CUD", "version": 2, "when": "2026-12-10", "by": "A", "path": [], "labels": [], "links": {},
            "comments": [{"by": "B", "when": "2026-12-01", "text": "first"}], "attachments": [], "comment_sig": "c1", "attachment_sig": ""}

    def run_with_kill(self, after=None):
        with ExitStack() as stack:
            d = Path(stack.enter_context(tempfile.TemporaryDirectory()))
            meta = copy.deepcopy(self.META)
            au = atl_updates
            for target, name, value in ((atl_store, "MIRROR", d / "mirror"),
                                        (au, "_search", lambda c, cql, expand="version": [{"id": "k1", "container": {"type": "page", "id": "7"}}] if "type = comment" in cql else []),
                                        (au.atl_confluence, "fetch", lambda c, pid: ("<p>b</p>", "body " * 60, copy.deepcopy(meta))),
                                        (au.atl_compare, "load_digests", lambda: {}), (au.atl_compare, "ours", lambda: set()),
                                        (au.atl_compare, "page_owners", lambda dg: {"7": ("DOC-1", 2)}), (au, "roadmap_terms", lambda: {}),
                                        (au.atl_confluence, "body_at", lambda c, pid, v: "old body")):
                stack.enter_context(mock.patch.object(target, name, value))
            atl_store.save_index("confluence", {"7": {"title": "Spec", "version": 2, "kind": "content", "root": "tree", "comment_sig": "c1",
                                                      "attachment_sig": "", "comments": 1, "attachments": 0}})
            atl_store.write("confluence/pages/7.md", "# Spec\nAttachments: none\n**B, 2026-12-01:** first\n")
            meta["comments"].append({"by": "C", "when": "2026-12-15", "text": "a reply nobody saw"})
            meta["comment_sig"] = "c2"
            flts = [{"id": "tree", "value": "219416883", "type": "confluence", "active": True, "last_run": "2026-12-16T10:00"}]
            conf = {"scope": {"confluence_spaces": ["CUD"]}}

            def run():
                s = au.load_state()
                au.check_confluence(object(), conf, flts, s, lambda *a: None, cutoff="2026-12-16T12:00",
                                    persist=lambda rows: (au.queue(s, "confluence", rows), au.save_state(s)))
                return au.load_state()
            real, n = atl_store.atomic_write, [0]

            def write(p, text):
                out = real(p, text)
                n[0] += 1
                if n[0] == after:
                    raise Crash(str(p))
                return out
            with mock.patch.object(atl_store, "atomic_write", write):
                try:
                    run()
                except Crash:
                    pass
            s = run()
            return n[0], s, atl_store.read("diffs/7.md"), atl_store.load_index("confluence")["7"]["comment_sig"]

    def test_a_pull_killed_after_any_write_still_queues_the_new_comment(self):
        writes, s, diff, sig = self.run_with_kill()
        for k in range(0, writes + 1):
            with self.subTest(killed_after_write=k or "none"):
                _, s, diff, sig = self.run_with_kill(after=k or None)
                row = s["pending"]["confluence"]["7"]
                self.assertEqual((row["kind"], row["kinds"]), ("changed", ["comments"]))
                self.assertIn("a reply nobody saw", diff)
                self.assertEqual(sig, "c2")


class Merging(unittest.TestCase):
    def test_a_later_pull_adds_to_a_waiting_row_and_counts_comments_from_the_first(self):
        """Without it a status change erased a waiting description change, and the comment count restarted."""
        s = {}
        a = {"updated": "2026-12-16T09:00", "kinds": ["description", "comments"], "changes": ["description +3/-1 lines", "2 new comment(s)"], "comments_base": 0, "new_comments": 2}
        b = {"updated": "2026-12-16T11:00", "kinds": ["status", "comments"], "changes": ["status Open → Done", "1 new comment(s)"], "comments_base": 2, "new_comments": 1}
        atl_updates.queue(s, "jira", [("K", a)])
        atl_updates.queue(s, "jira", [("K", b)])
        row = s["pending"]["jira"]["K"]
        self.assertEqual(row["kinds"], ["description", "comments", "status"])
        self.assertEqual(len(row["changes"]), 4)
        self.assertEqual((row["new_comments"], row["comments_base"], row["updated"]), (3, 0, "2026-12-16T11:00"))
        before = copy.deepcopy(row)
        atl_updates.queue(s, "jira", [("K", b)])   # the same row read again after an interruption
        self.assertEqual(s["pending"]["jira"]["K"], before)

    def test_a_row_queued_before_this_change_still_adds_up(self):
        old = {"updated": "2026-12-16T09:00", "kinds": ["comments"], "changes": ["2 new comment(s)"], "new_comments": 2}   # no comments_base: the 176 waiting on 2026-12-23
        s = {"pending": {"jira": {"K": old}}}
        atl_updates.queue(s, "jira", [("K", {"updated": "2026-12-16T09:00", "kinds": ["comments"], "changes": ["2 new comment(s)"], "comments_base": 5, "new_comments": 2})])
        self.assertEqual(s["pending"]["jira"]["K"]["new_comments"], 2)   # the same change read again
        atl_updates.queue(s, "jira", [("K", {"updated": "2026-12-16T11:00", "kinds": ["comments"], "changes": ["1 new comment(s)"], "comments_base": 7, "new_comments": 1})])
        self.assertEqual(s["pending"]["jira"]["K"]["new_comments"], 3)

    def test_a_confluence_row_keeps_an_earlier_real_change_and_its_size(self):
        s = {}
        atl_updates.queue(s, "confluence", [("7", {"kind": "changed", "kinds": ["comments"], "sections": ["Comments"], "added": 2, "removed": 0, "note": ""})])
        atl_updates.queue(s, "confluence", [("7", {"kind": "changed", "kinds": [], "sections": [], "added": 0, "removed": 0, "note": "formatting only"})])
        row = s["pending"]["confluence"]["7"]
        self.assertEqual((row["kinds"], row["sections"], row["added"], row["note"]), (["comments"], ["Comments"], 2, ""))

    def test_two_pulls_before_a_digest_keep_every_change(self):
        with ExitStack() as stack:
            w = World(stack)
            w.remote["CUD-1"] = issue("CUD-1", T1)
            w.pull()
            atl_updates.mark_digested(["--all"])
            w.remote["CUD-1"] = issue("CUD-1", T2, text="second text", comments=2)
            w.pull()
            w.remote["CUD-1"] = issue("CUD-1", T3, "Done", "second text", 3)
            row = w.pull()["pending"]["jira"]["CUD-1"]
            self.assertLessEqual({"description", "status", "comments"}, set(row["kinds"]))
            self.assertEqual(row["new_comments"], 3)


class Unreadable(unittest.TestCase):
    def test_a_state_file_that_cannot_be_read_stops_the_pull_and_is_left_as_it_was(self):
        """It used to read as an empty state; the pull then saved over it and the waiting list was gone."""
        for text in ('{"pending": {"jira": {"CUD-1": {"kinds": ["status"]}}', "", "[]"):
            with self.subTest(text=text[:20]), ExitStack() as stack:
                w = World(stack)
                atl_store.write("state.json", text)
                w.remote["CUD-1"] = issue("CUD-1", T1)
                with self.assertRaises(atl_updates.StateUnreadable):
                    w.pull()
                with self.assertRaises(atl_updates.StateUnreadable):
                    atl_updates.mark_digested(["--all"])
                self.assertEqual(atl_store.read("state.json"), text)

    def test_a_read_refused_for_a_moment_is_retried_and_a_lasting_refusal_is_reported(self):
        """Windows refuses a read while another process replaces the file. The two-process test below met it: the reader failed at once."""
        with ExitStack() as stack:
            World(stack)
            stack.enter_context(mock.patch.object(atl_store, "time", types.SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic)))
            real, calls = atl_store._read_once, []   # the one read every mirror reader makes (share-delete on Windows)

            def refused_twice(p):
                calls.append(Path(p).name)
                if len(calls) <= 2:
                    raise PermissionError(13, "in use")
                return real(p)

            def refused(p):
                raise PermissionError(13, "in use")
            atl_store.write("jira/index.json", "{}")
            with mock.patch.object(atl_store, "_read_once", refused_twice):
                self.assertIn("f", atl_updates.load_state()["roots"])
            self.assertEqual(calls, ["state.json"] * 3)
            with mock.patch.object(atl_store, "_read_once", refused):
                with self.assertRaises(atl_updates.StateUnreadable):
                    atl_updates.load_state()
                with self.assertRaises(atl_store.Unreadable):
                    atl_store.load_index("jira")

    def test_no_state_file_is_a_fresh_start(self):
        with ExitStack() as stack:
            World(stack)
            (atl_store.MIRROR / "state.json").unlink()
            s = atl_updates.load_state()
            self.assertEqual(s["pending"], {"confluence": {}, "jira": {}})
            atl_updates.save_state(s)
            self.assertEqual(atl_updates.load_state()["_rev"], 1)

    def test_an_index_that_cannot_be_read_stops_the_pull_and_is_left_as_it_was(self):
        with ExitStack() as stack:
            w = World(stack)
            atl_store.write("jira/index.json", '{"CUD-1": {"updated": "')
            w.remote["CUD-1"] = issue("CUD-1", T1)
            with self.assertRaises(atl_store.Unreadable):
                w.pull()
            self.assertEqual(atl_store.read("jira/index.json"), '{"CUD-1": {"updated": "')
            self.assertEqual(atl_store.read("jira/issues/CUD-1.md"), "")
            self.assertIsInstance(atl_store.Unreadable("x"), ValueError)   # display code that already catches ValueError shows nothing rather than failing


TWO_WRITERS = """
import sys, json; sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
from pathlib import Path
from atlassian import atl_store, atl_updates
atl_store.MIRROR = Path(sys.argv[2])
done = conflicts = 0
while done < int(sys.argv[3]):
    s = atl_updates.load_state()
    s.setdefault("roots", {}).setdefault("counter", {"n": 0})["n"] += 1
    try:
        atl_updates.save_state(s); done += 1
    except atl_updates.StateConflict:
        conflicts += 1
print(conflicts)
"""


class TwoWriters(unittest.TestCase):
    def test_a_save_over_a_save_it_did_not_read_is_refused_and_writes_nothing(self):
        """Both used to save, and the second silently erased the first."""
        with ExitStack() as stack:
            World(stack)
            a, b = atl_updates.load_state(), atl_updates.load_state()
            a["pending"]["jira"]["FROM-A"] = {"kinds": ["status"]}
            atl_updates.save_state(a)
            b["pending"]["jira"]["FROM-B"] = {"kinds": ["status"]}
            with self.assertRaises(atl_updates.StateConflict):
                atl_updates.save_state(b)
            self.assertEqual(set(atl_updates.load_state()["pending"]["jira"]), {"FROM-A"})
            atl_updates.save_state(a)   # the same writer saving again is fine
            self.assertFalse((atl_store.MIRROR / "state.lock").exists())

    def test_two_processes_saving_at_once_lose_no_update(self):
        with ExitStack() as stack:
            World(stack)
            procs = [subprocess.Popen([sys.executable, "-c", TWO_WRITERS, str(TOOLS), str(atl_store.MIRROR), "25"], stdout=subprocess.PIPE, text=True)
                     for _ in range(2)]
            outs = [p.communicate(timeout=120)[0] for p in procs]
            self.assertEqual([p.returncode for p in procs], [0, 0], outs)
            s = atl_updates.load_state()
            self.assertEqual(s["roots"]["counter"]["n"], 50)
            self.assertEqual(s["_rev"], 50)   # the fixture wrote the file directly, without a revision


INDEX_WRITER = """
import sys; sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
from pathlib import Path
from atlassian import atl_store
atl_store.MIRROR = Path(sys.argv[2])
me = sys.argv[3]
for k in range(int(sys.argv[4])):
    key = f"{me}-{k}"
    atl_store.commit("jira", {f"jira/issues/{key}.md": key}, {key: {"summary": key, "updated": "2026-12-16T09:00:00.000+0000"}})
"""

DIES_HOLDING_THE_LOCK = """
import os, sys; sys.path.insert(0, sys.argv[1]); sys.dont_write_bytecode = True
from pathlib import Path
from atlassian import atl_store
atl_store.MIRROR = Path(sys.argv[2])
atl_store._apply = lambda *a, **k: os._exit(3)   # killed right after its journal was written, with the index lock held
atl_store.commit("jira", {"jira/issues/CUD-1.md": "from the run that died"}, {"CUD-1": {"summary": "S", "updated": sys.argv[3]}})
"""


class MirrorCase(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.mirror = Path(d.name)
        p = mock.patch.object(atl_store, "MIRROR", self.mirror)
        p.start()
        self.addCleanup(p.stop)

    def leftovers(self):
        """Lock files, temporary files and journals still in the mirror."""
        return sorted(p.relative_to(self.mirror).as_posix() for p in self.mirror.rglob("*")
                      if p.is_file() and (p.suffix in (".lock", ".tmp") or p.parent.name == "journal"))


class IndexWriters(MirrorCase):
    def test_two_processes_saving_at_once_lose_no_index_entry(self):
        """Each run read the index, added its entries and saved it whole: the later save dropped every entry the other saved in between."""
        atl_store.save_index("jira", {f"OLD-{k}": {"summary": "x" * 250, "updated": T1} for k in range(1500)})   # about the real index's size, so a save takes as long
        procs = [subprocess.Popen([sys.executable, "-c", INDEX_WRITER, str(TOOLS), str(self.mirror), who, "30"], stderr=subprocess.PIPE, text=True)
                 for who in "AB"]
        errs = [p.communicate(timeout=180)[1] for p in procs]
        self.assertEqual([p.returncode for p in procs], [0, 0], errs)
        index = atl_store.load_index("jira")
        self.assertEqual([f"{who}-{k}" for who in "AB" for k in range(30) if f"{who}-{k}" not in index], [])
        self.assertEqual(len(index), 1560)
        self.assertEqual([k for k in index if k[0] in "AB" and atl_store.read(f"jira/issues/{k}.md") != k], [])
        self.assertEqual(self.leftovers(), [])

    def test_a_run_killed_while_it_holds_the_lock_is_finished_by_the_next(self):
        """A commit wrote its own journal over the one a dead run had left, so the dead run's mirror changes were never applied."""
        def die():
            r = subprocess.run([sys.executable, "-c", DIES_HOLDING_THE_LOCK, str(TOOLS), str(self.mirror), T2], capture_output=True, text=True, timeout=60)
            self.assertEqual(r.returncode, 3, r.stderr)
            self.assertEqual(self.leftovers(), ["jira/index.lock", "journal/jira.json"])   # the lock file stays; the lock ended with the process
        die()
        kept = atl_store.commit("jira", {"jira/issues/CUD-2.md": "next run"}, {"CUD-2": {"summary": "S", "updated": T3}})
        index = atl_store.load_index("jira")
        self.assertEqual((index.get("CUD-1", {}).get("updated"), index["CUD-2"]["updated"]), (T2, T3))
        self.assertEqual((atl_store.read("jira/issues/CUD-1.md"), atl_store.read("jira/issues/CUD-2.md")), ("from the run that died", "next run"))
        self.assertEqual((kept, self.leftovers()), (set(), []))
        with self.subTest("recover() alone, as the next pull starts"):
            (self.mirror / "jira" / "index.json").unlink()
            die()
            self.assertTrue(atl_store.recover("jira"))
            self.assertEqual(atl_store.load_index("jira")["CUD-1"]["updated"], T2)
            self.assertFalse(atl_store.recover("jira"))
            self.assertEqual(self.leftovers(), [])

    def test_recover_waits_for_a_commit_in_progress_and_applies_nothing_twice(self):
        """A run starting while another committed read that run's journal and applied it at the same time."""
        started = threading.Event()
        files, entries = {"jira/issues/CUD-1.md": "theirs"}, {"CUD-1": {"summary": "S", "updated": T2}}

        def committing():   # a run between writing its journal and removing it
            with atl_store.index_lock("jira"):
                atl_store.write("journal/jira.json", json.dumps({"files": files, "index": entries}))
                started.set()
                time.sleep(0.6)
                atl_store._apply("jira", files, entries)
        t = threading.Thread(target=committing)
        t.start()
        self.assertTrue(started.wait(10))
        t0 = time.monotonic()
        recovered = atl_store.recover("jira")
        waited = time.monotonic() - t0
        t.join()
        self.assertFalse(recovered, "the run holding the lock finished its own journal")
        self.assertGreater(waited, 0.3)
        self.assertEqual(atl_store.load_index("jira")["CUD-1"]["updated"], T2)
        self.assertEqual(self.leftovers(), [])

    def test_an_older_copy_never_replaces_a_newer_one(self):
        """A run that read an issue before another run read it again could finish last and put the older copy back, in the index and the mirror."""
        atl_store.commit("jira", {"jira/issues/CUD-1.md": "newer", "diffs/CUD-1.md": "newer diff"}, {"CUD-1": {"summary": "S", "updated": T2}})
        kept = atl_store.commit("jira", {"jira/issues/CUD-1.md": "older", "diffs/CUD-1.md": "older diff", "jira/issues/CUD-2.md": "two"},
                                {"CUD-1": {"summary": "S", "updated": T1}, "CUD-2": {"summary": "S", "updated": T1}})
        index = atl_store.load_index("jira")
        self.assertEqual((index["CUD-1"]["updated"], index["CUD-2"]["updated"]), (T2, T1))
        self.assertEqual([atl_store.read(p) for p in ("jira/issues/CUD-1.md", "diffs/CUD-1.md", "jira/issues/CUD-2.md")], ["newer", "newer diff", "two"])
        self.assertEqual(kept, {"CUD-1"})
        for _ in range(2):   # a newer copy replaces it; the same copy again (a journal finished twice) is applied, not kept out
            self.assertEqual(atl_store.commit("jira", {"jira/issues/CUD-1.md": "newest"}, {"CUD-1": {"summary": "S", "updated": T3}}), set())
        self.assertEqual((atl_store.read("jira/issues/CUD-1.md"), atl_store.load_index("jira")["CUD-1"]["updated"]), ("newest", T3))
        self.assertEqual(atl_store.commit("jira", {}, {"CUD-1": {"summary": "S", "updated": "2026-12-16T13:30:00.000+0100"}}), {"CUD-1"},
                         "12:30 UTC is earlier than 13:00 UTC, although the text sorts after it")

    def test_a_confluence_page_is_ordered_by_its_version(self):
        atl_store.commit("confluence", {"confluence/pages/7.md": "v3"}, {"7": {"title": "Spec", "version": 3, "comment_sig": "c1"}})
        kept = atl_store.commit("confluence", {"confluence/pages/7.md": "v2"}, {"7": {"title": "Spec", "version": 2}})
        self.assertEqual((atl_store.load_index("confluence")["7"]["version"], atl_store.read("confluence/pages/7.md")), (3, "v3"))
        self.assertEqual(kept, {"7"})
        # the same version with a new comment (comments and attachments leave the version alone) is applied
        self.assertEqual(atl_store.commit("confluence", {"confluence/pages/7.md": "v3, one reply"}, {"7": {"title": "Spec", "version": 3, "comment_sig": "c2"}}), set())
        # a placeholder for a page that could not be read never replaces a mirrored page, and is added for a page the index lacks
        self.assertEqual(atl_store.update_index("confluence", {"7": {"title": "(could not read)", "kind": "unreadable"},
                                                               "8": {"title": "(no access)", "kind": "no access"}}), {"7"})
        # a patch without a version (a page's place in the tree) is added to the entry there
        self.assertEqual(atl_store.update_index("confluence", {"7": {"path": ["Space", "Moved"]}}, merge=True), set())
        index = atl_store.load_index("confluence")
        self.assertEqual(index["7"], {"title": "Spec", "version": 3, "comment_sig": "c2", "path": ["Space", "Moved"]})
        self.assertEqual(index["8"]["kind"], "no access")
        self.assertEqual(atl_store.read("confluence/pages/7.md"), "v3, one reply")

    def test_a_lock_held_too_long_stops_the_run_with_a_message_and_writes_nothing(self):
        with mock.patch.object(atl_store, "INDEX_WAIT_S", 0.5), atl_store.index_lock("jira"):   # another step's save that does not end
            for call in (lambda: atl_store.commit("jira", {"jira/issues/CUD-1.md": "x"}, {"CUD-1": {"updated": T1}}),
                         lambda: atl_store.update_index("jira", {"CUD-1": {"updated": T1}})):
                with self.assertRaises(atl_store.Busy) as e:
                    call()
                self.assertIn("run this step again", str(e.exception))
        self.assertIsInstance(e.exception, ValueError)   # pull.py and the site show a ValueError as a message, not a traceback
        self.assertEqual((atl_store.read("jira/issues/CUD-1.md"), atl_store.read("journal/jira.json"), atl_store.load_index("jira")), ("", "", {}))
        self.assertEqual(self.leftovers(), [])


class CrawlsKeepWhatAPullSaved(MirrorCase):
    """atl.py sync-jira and sync-confluence read the index when they start and saved it whole when they ended, minutes later."""

    def test_a_jira_sync_keeps_what_a_pull_saved_while_it_ran(self):
        import atl
        atl_store.save_index("jira", {"CUD-1": {"summary": "S CUD-1", "updated": T1}})
        atl_store.write("jira/issues/CUD-1.md", "one")

        def comments(c, i):   # while the sync reads CUD-2, a pull saves a new issue and a later copy of CUD-2
            if i["key"] == "CUD-2":
                atl_store.commit("jira", {"jira/issues/CUD-7.md": "seven", "jira/issues/CUD-2.md": "two, from the pull"},
                                 {"CUD-7": {"summary": "S CUD-7", "updated": T2}, "CUD-2": {"summary": "S CUD-2", "updated": T3}})
        with ExitStack() as stack:
            for target, name, value in ((atl.atl_client, "connect", lambda kind: mock.Mock(calls=0)), (atl, "cfg", lambda: {"scope": {"jira_projects": ["CUD"]}}),
                                        (atl, "jira_query", lambda conf, value: "project = CUD"), (atl_jira, "jql_for", lambda c, q: q),
                                        (atl, "jira_fields", lambda c, conf: ({}, [])),
                                        (atl_jira, "search", lambda c, jql, fields, **k: [issue("CUD-1", T1), issue("CUD-2", T2)]),
                                        (atl_jira, "with_children", lambda c, roots, fields: roots), (atl_jira, "full_comments", comments),
                                        (atl_jira, "remote_pages", lambda c, k: []), (atl_jira, "render", lambda i, n, c, r=(): f"{i['key']} at {i['fields']['updated']}"),
                                        (atl, "write_jira_report", lambda *a: None), (atl, "say", lambda *a: None)):
                stack.enter_context(mock.patch.object(target, name, value))
            atl.cmd_sync_jira([])
        index = atl_store.load_index("jira")
        self.assertEqual(sorted(index), ["CUD-1", "CUD-2", "CUD-7"])
        self.assertEqual((index["CUD-2"]["updated"], atl_store.read("jira/issues/CUD-2.md")), (T3, "two, from the pull"))
        self.assertEqual(self.leftovers(), [])

    def test_a_folder_sync_keeps_what_a_pull_saved_while_it_ran(self):
        from atlassian import atl_confluence
        atl_store.save_index("confluence", {"1": {"title": "One", "version": 1, "comment_sig": "a", "root": "old"}, "2": {"title": "Two", "version": 1, "root": "old"}})
        atl_store.write("confluence/pages/1.md", "one")
        atl_store.write("confluence/pages/2.md", "two v1")
        page = lambda title, v: {"title": title, "type": "page", "parent": "F", "path": ["Space"], "version": v, "when": "2026-12-16", "children": 0}
        nodes = {"1": page("One", 1), "2": page("Two", 2), "F": {"title": "Folder", "type": "folder", "parent": None, "path": [], "version": 1, "when": "", "children": 2}}
        meta = {"title": "Two", "space": "CUD", "version": 2, "when": "2026-12-16", "by": "A", "path": ["Space"], "labels": [], "comments": [], "attachments": [],
                "comment_sig": "", "attachment_sig": "", "links": {}}

        def fetch(c, pid):   # while the sync reads page 2, a pull saves a reply on page 1, a later version of page 2 and a new page 9
            atl_store.commit("confluence", {"confluence/pages/1.md": "one, with a reply", "confluence/pages/2.md": "two v3", "confluence/pages/9.md": "nine"},
                             {"1": {"title": "One", "version": 1, "comment_sig": "b", "root": "old"}, "2": {"title": "Two", "version": 3, "root": "old"},
                              "9": {"title": "Nine", "version": 1}})
            return "<p>two</p>", "two v2 " * 30, dict(meta)
        with mock.patch.object(atl_confluence, "tree", lambda c, root: nodes), mock.patch.object(atl_confluence, "fetch", fetch), \
                mock.patch.object(atl_confluence, "render", lambda pid, md, meta: md):
            counts = atl_confluence.sync(mock.Mock(calls=0), "F", "tree", log=lambda *a: None)
        self.assertEqual((counts["fetched"], counts["unchanged"]), (1, 1))
        index = atl_store.load_index("confluence")
        self.assertEqual(index["9"]["title"], "Nine")
        self.assertEqual((index["2"]["version"], atl_store.read("confluence/pages/2.md")), (3, "two v3"))
        self.assertEqual((index["1"]["comment_sig"], index["1"]["root"], atl_store.read("confluence/pages/1.md")), ("b", "tree", "one, with a reply"))
        self.assertEqual(index["_folders"]["F"]["root"], "tree")
        self.assertEqual(self.leftovers(), [])


class SameStampChanges(MirrorCase):
    """A Confluence comment or attachment leaves the page's version as it was, so two copies of one page can share a version and differ.
    'The same stamp is applied' let the copy saved last win, even when it was read first: a crawl that read a page before a pull did,
    and saved its batch after the pull, put back the older comment and attachment list. Read times now order such copies."""
    R1, R2 = "2026-12-23T10:00:00.000000+00:00", "2026-12-23T10:05:00.000000+00:00"

    def test_a_new_comment_or_attachment_at_the_same_stamp_replaces_the_copy_there(self):
        atl_store.commit("confluence", {"confluence/pages/7.md": "v3"},
                         {"7": {"title": "Spec", "version": 3, "comments": 1, "comment_sig": "a", "attachment_sig": "", "read_at": self.R1}})
        self.assertEqual(atl_store.commit("confluence", {"confluence/pages/7.md": "v3, a reply and a file"},
                                          {"7": {"title": "Spec", "version": 3, "comments": 2, "comment_sig": "b", "attachments": 1,
                                                 "attachment_sig": "f", "read_at": self.R2}}), set())
        e = atl_store.load_index("confluence")["7"]
        self.assertEqual((e["comment_sig"], e["attachment_sig"], e["comments"], atl_store.read("confluence/pages/7.md")), ("b", "f", 2, "v3, a reply and a file"))
        # Jira: a comment or an attachment moves `updated`; if one ever does not, the copy read later still replaces the one there
        atl_store.commit("jira", {"jira/issues/CUD-1.md": "one file"}, {"CUD-1": {"updated": T2, "attachments": 0, "read_at": self.R1}})
        self.assertEqual(atl_store.commit("jira", {"jira/issues/CUD-1.md": "two files"}, {"CUD-1": {"updated": T2, "attachments": 1, "read_at": self.R2}}), set())
        self.assertEqual((atl_store.load_index("jira")["CUD-1"]["attachments"], atl_store.read("jira/issues/CUD-1.md")), (1, "two files"))

    def test_a_copy_read_before_a_comment_never_replaces_one_read_after_it(self):
        atl_store.commit("confluence", {"confluence/pages/7.md": "v3, a reply"}, {"7": {"title": "Spec", "version": 3, "comment_sig": "b", "read_at": self.R2}})
        kept = atl_store.commit("confluence", {"confluence/pages/7.md": "v3", "diffs/7.md": "older diff"},
                                {"7": {"title": "Spec", "version": 3, "comment_sig": "a", "read_at": self.R1}})
        self.assertEqual(kept, {"7"})
        self.assertEqual((atl_store.load_index("confluence")["7"]["comment_sig"], atl_store.read("confluence/pages/7.md"), atl_store.read("diffs/7.md")),
                         ("b", "v3, a reply", ""))
        # a sync's merge patch read earlier is kept out too; a patch without a version (a page's place in the tree) still applies
        self.assertEqual(atl_store.update_index("confluence", {"7": {"version": 3, "comment_sig": "a", "read_at": self.R1}}, merge=True), {"7"})
        self.assertEqual(atl_store.update_index("confluence", {"7": {"path": ["Space", "Moved"]}}, merge=True), set())
        self.assertEqual(atl_store.load_index("confluence")["7"],
                         {"title": "Spec", "version": 3, "comment_sig": "b", "read_at": self.R2, "path": ["Space", "Moved"]})
        atl_store.commit("jira", {"jira/issues/CUD-1.md": "two files"}, {"CUD-1": {"updated": T2, "attachments": 1, "read_at": self.R2}})
        self.assertEqual(atl_store.commit("jira", {"jira/issues/CUD-1.md": "one file"}, {"CUD-1": {"updated": T2, "attachments": 0, "read_at": self.R1}}), {"CUD-1"})
        self.assertEqual(atl_store.read("jira/issues/CUD-1.md"), "two files")

    def test_without_read_times_the_copy_written_now_wins_as_before(self):
        """Entries saved before read_at existed, and a writer still running older code (the site server until it restarts)."""
        atl_store.commit("confluence", {}, {"7": {"title": "Spec", "version": 3, "comment_sig": "a"}})
        self.assertEqual(atl_store.commit("confluence", {}, {"7": {"title": "Spec", "version": 3, "comment_sig": "b", "read_at": self.R1}}), set())
        self.assertEqual(atl_store.commit("confluence", {}, {"7": {"title": "Spec", "version": 3, "comment_sig": "c"}}), set())
        self.assertEqual(atl_store.load_index("confluence")["7"]["comment_sig"], "c")

    def test_a_folder_sync_that_read_a_page_before_a_pull_does_not_put_back_its_older_comments(self):
        """The real sync: it reads page 2 at version 2 with one comment; before it saves, a pull reads page 2 again, still version 2,
        with a reply, and saves it; the sync saves its batch afterwards."""
        from atlassian import atl_confluence
        atl_store.save_index("confluence", {"2": {"title": "Two", "version": 1, "root": "old"}})
        atl_store.write("confluence/pages/2.md", "two v1")
        nodes = {"2": {"title": "Two", "type": "page", "parent": None, "path": ["Space"], "version": 2, "when": "2026-12-16", "children": 0}}

        def fetch(c, pid):
            meta = {"title": "Two", "space": "CUD", "version": 2, "when": "2026-12-16", "by": "A", "path": ["Space"], "labels": [],
                    "comments": [{"by": "A", "when": "2026-12-16", "text": "first"}], "attachments": [], "comment_sig": "a", "attachment_sig": "",
                    "links": {}, "read_at": self.R1}
            atl_store.commit("confluence", {"confluence/pages/2.md": "two v2, first and a reply"},
                             {"2": {"title": "Two", "version": 2, "comments": 2, "comment_sig": "b", "root": "old", "read_at": self.R2}})
            return "<p>two</p>", "two v2 " * 30, meta
        with mock.patch.object(atl_confluence, "tree", lambda c, root: nodes), mock.patch.object(atl_confluence, "fetch", fetch), \
                mock.patch.object(atl_confluence, "render", lambda pid, md, meta: "two v2, first only"):
            atl_confluence.sync(mock.Mock(calls=0), "F", "tree", log=lambda *a: None)
        e = atl_store.load_index("confluence")["2"]
        self.assertEqual((e["comment_sig"], e["comments"], atl_store.read("confluence/pages/2.md")), ("b", 2, "two v2, first and a reply"))
        self.assertEqual(self.leftovers(), [])

    def test_reads_record_the_time_before_their_request(self):
        from atlassian import atl_confluence
        before = atl_store.read_time()
        page = {"title": "T", "version": {"number": 4, "when": "2026-12-16"}, "body": {"storage": {"value": "<p>x</p>"}}}
        with mock.patch.object(atl_confluence, "_all", lambda c, url, params: []):
            meta = atl_confluence.fetch(mock.Mock(get=lambda url, params=None: page), "4")[2]
        found = atl_jira.search(mock.Mock(get=lambda url, params: {"issues": [{"key": "CUD-1", "fields": {"updated": T1}}], "isLast": True}),
                                "key = CUD-1", ["updated"])
        entry = atl_jira.index_entry(found[0], "md", [], ["CUD"])
        after = atl_store.read_time()
        for t in (meta["read_at"], entry["read_at"]):
            self.assertTrue(before <= t <= after, t)


class Network(unittest.TestCase):
    def client(self, behaviours):
        """A client whose every request plays the next behaviour: an exception raised while connecting, one raised by read(), or the body."""
        plays = iter(behaviours)

        class Resp:
            def __init__(self, b):
                self.b = b

            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

            def read(self):
                if isinstance(self.b, BaseException):
                    raise self.b
                return self.b

        def urlopen(req, timeout=60):
            b = next(plays)
            if isinstance(b, tuple):   # raised while connecting
                raise b[0]
            return Resp(b)
        for target, name, value in ((atl_client.urllib.request, "urlopen", urlopen),
                                    (atl_client, "time", types.SimpleNamespace(sleep=lambda s: None, monotonic=time.monotonic))):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        return atl_client.Client("jira", "https://jira.example.invalid", "e", "t")   # never reached: urlopen is replaced

    def test_a_connection_dropped_while_the_answer_is_read_is_retried(self):
        """A reset or a cut-off answer escaped as a plain exception; check() catches only AtlassianError, so the whole pull crashed."""
        c = self.client([ConnectionResetError(10054, "reset"), http.client.IncompleteRead(b"{"), (TimeoutError("timed out"),),
                         http.client.RemoteDisconnected("closed"), b'{"ok": 1}'])
        self.assertEqual(c.get("/rest/api/2/myself"), {"ok": 1})
        self.assertEqual(c.calls, 5)

    def test_when_the_retries_run_out_it_is_an_AtlassianError(self):
        c = self.client([ConnectionResetError(10054, "reset")] * (atl_client.RETRIES + 1))
        with self.assertRaises(atl_client.AtlassianError) as e:
            c.get("/rest/api/2/myself")
        self.assertIn("ConnectionResetError", str(e.exception))

    def test_a_pull_whose_connection_keeps_dropping_is_incomplete_and_keeps_its_checkpoint(self):
        with ExitStack() as stack:
            w = World(stack)
            def search(c, jql, fields, limit=3000, strict=False):
                raise atl_client.AtlassianError("network error: ConnectionResetError: reset")
            stack.enter_context(mock.patch.object(atl_jira, "search", search))
            s = w.pull()
            self.assertFalse(s["jira"]["status"]["complete"])
            self.assertNotIn("last_fetch", s["jira"])
            self.assertEqual(atl_client.load_config()["filters"][0]["last_run"], "2026-12-16T08:00")


class Comments(unittest.TestCase):
    def test_more_than_100_comments_are_read_page_by_page(self):
        """Only the first 100 were read: the newest comments, which come last, were missing and a new one was never noticed."""
        calls = []

        def get(path, params):
            calls.append(params["startAt"])
            return {"comments": [{"body": f"c{n}"} for n in range(params["startAt"], min(250, params["startAt"] + 100))], "total": 250}
        i = {"key": "CUD-9", "fields": {"comment": {"comments": [{"body": "c0"}] * 20, "total": 250}}}
        atl_jira.full_comments(types.SimpleNamespace(get=get), i)
        self.assertEqual((len(i["fields"]["comment"]["comments"]), calls), (250, [0, 100, 200]))
        self.assertEqual(i["fields"]["comment"]["comments"][-1]["body"], "c249")

    def test_a_page_that_stops_short_is_an_error_not_a_short_list(self):
        i = {"key": "CUD-9", "fields": {"comment": {"comments": [], "total": 250}}}
        get = lambda path, params: {"comments": [{"body": "c"}] * 100 if params["startAt"] == 0 else [], "total": 250}
        with self.assertRaises(atl_client.SearchIncomplete):
            atl_jira.full_comments(types.SimpleNamespace(get=get), i)


class AtomicWrite(unittest.TestCase):
    def test_two_writers_and_readers_of_one_file_never_mix_their_bytes(self):
        """Both writers used the same temporary name, so one could replace the file with the other's half-written bytes. Then, on Windows,
        a writer's replace was refused while the other thread read the file back (os.replace fails while any handle is open on the target),
        and about one run in three ended in PermissionError. Every write and every read must succeed, each read must see one writer's
        text whole, and the folder must hold only the file."""
        with tempfile.TemporaryDirectory() as d:
            p, texts, bad, errors, stop = Path(d) / "index.json", ["A" * 400_000, "B" * 300_000], [], [], threading.Event()
            atl_store.atomic_write(p, texts[0])

            def check():
                got = atl_store.read_text(p)   # the mirror's own reader, as load_index and skipundo read
                if got not in texts:
                    bad.append(len(got))

            def guard(fn):
                def run(*a):
                    try:
                        fn(*a)
                    except Exception as e:   # a thread's exception would otherwise vanish
                        errors.append(repr(e))
                return run

            @guard
            def writer(t):
                for _ in range(25):
                    atl_store.atomic_write(p, t)
                    check()

            @guard
            def reader():
                while not stop.is_set():
                    check()
            ws = [threading.Thread(target=writer, args=(t,)) for t in texts]
            rs = [threading.Thread(target=reader) for _ in range(2)]
            for t in ws + rs:
                t.start()
            for t in ws:
                t.join()
            stop.set()
            for t in rs:
                t.join()
            self.assertEqual((bad, errors), ([], []))
            self.assertIn(p.read_text(encoding="utf-8"), texts)
            self.assertEqual(sorted(x.name for x in Path(d).iterdir()), ["index.json"])

    @unittest.skipUnless(os.name == "nt", "Windows file sharing")
    def test_a_file_held_by_another_program_fails_the_write_visibly_and_keeps_the_old_text(self):
        """A handle without share-delete (Python's open() elsewhere, a scanner) blocks the replace. After REPLACE_WAIT_S the write raises,
        naming the file; the file keeps its old text and no temporary file is left."""
        with tempfile.TemporaryDirectory() as d, mock.patch.object(atl_store, "REPLACE_WAIT_S", 0.3):
            p = Path(d) / "state.json"
            atl_store.atomic_write(p, "old")
            with open(p, encoding="utf-8"):
                t0 = time.monotonic()
                with self.assertRaises(PermissionError) as e:
                    atl_store.atomic_write(p, "new")
                self.assertGreaterEqual(time.monotonic() - t0, 0.3)
            self.assertIn("state.json could not be replaced", str(e.exception))
            self.assertEqual(atl_store.read_text(p), "old")
            self.assertEqual(sorted(x.name for x in Path(d).iterdir()), ["state.json"])
            atl_store.atomic_write(p, "new")   # once the handle is closed the write goes through
            self.assertEqual(atl_store.read_text(p), "new")

    @unittest.skipUnless(os.name == "nt", "Windows file sharing")
    def test_a_reader_holding_the_file_does_not_block_a_write_and_reads_the_old_text_whole(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "index.json"
            atl_store.atomic_write(p, "old" * 1000)
            with mock.patch.object(atl_store.time, "sleep", side_effect=AssertionError("the replace was refused")):
                h = atl_store._win._open(p, 0x80000000)   # held the way read_text holds it
                try:
                    atl_store.atomic_write(p, "new")
                    import msvcrt
                    with open(msvcrt.open_osfhandle(h, os.O_RDONLY), encoding="utf-8") as f:
                        h = None
                        self.assertEqual(f.read(), "old" * 1000)
                finally:
                    if h is not None:
                        atl_store._win.k32.CloseHandle(h)
            self.assertEqual(atl_store.read_text(p), "new")

    @unittest.skipUnless(os.name == "nt", "Windows file sharing")
    def test_where_posix_rename_is_not_supported_the_classic_replace_is_used(self):
        win = atl_store._Win()
        with tempfile.TemporaryDirectory() as d, mock.patch.object(win.k32, "SetFileInformationByHandle", return_value=0), \
                mock.patch.object(win.ctypes, "get_last_error", return_value=87):   # ERROR_INVALID_PARAMETER
            p, tmp = Path(d) / "a.json", Path(d) / "a.json.tmp"
            p.write_text("old", encoding="utf-8")
            tmp.write_text("new", encoding="utf-8")
            win.replace(tmp, p)
            self.assertFalse(win.posix_rename)
            self.assertEqual((p.read_text(encoding="utf-8"), tmp.exists()), ("new", False))


def _desc_issue(desc, updated):
    return {"key": "PR-1", "fields": {"summary": "S", "status": {"name": "Open"}, "issuetype": {"name": "Task"}, "parent": None, "updated": updated,
                                      "components": [], "description": desc, "issuelinks": [], "attachment": [], "comment": {"comments": [], "total": 0}}}


class DescriptionDiffSinceDigest(unittest.TestCase):
    """H3 (2026-12-29 bug hunt): the Jira description diff was taken against the previous fetch and overwritten, so a second edit before the card
    pass hid the first. It now starts from the description as it was when the ticket started waiting."""

    def world(self, st):
        d = Path(st.enter_context(tempfile.TemporaryDirectory()))
        self.cur = _desc_issue("Line one\nScope: ten outlets", "2026-12-01T09:00:00.000+0000")
        for target, name, value in ((atl_store, "MIRROR", d / "mirror"), (atl_client, "CONFIG", d / "atlassian.json"),
                                    (atl_jira, "search", lambda c, jql, fields, limit=3000, strict=False: [self.cur] if "PR-1" in jql or "project = PR" in jql else []),
                                    (atl_jira, "full_comments", lambda c, i: None), (atl_jira, "field_map", lambda c: {}),
                                    (atl_jira, "remote_pages", lambda c, k: []), (atl_updates, "card_of", lambda key, index, conf, extra=None: None),
                                    (atl_updates, "check_confluence", lambda *a, **k: []), (atl_client, "connect", lambda typ: mock.Mock(calls=0))):
            st.enter_context(mock.patch.object(target, name, value))
        atl_client.save_config({"filters": [{"id": "a", "label": "A", "type": "jira", "value": "project = PR", "active": True, "last_run": "", "last_counts": {}}]})

    def pull(self):
        atl_updates.check(atl_client.load_config(), log=lambda *a: None)
        return atl_updates.load_state()

    def test_two_undigested_description_changes_both_reach_the_packet(self):
        with ExitStack() as st:
            self.world(st)
            self.pull()
            atl_updates.mark_digested(["PR-1"])                     # digested as "ten outlets"
            self.cur = _desc_issue("Line one\nScope: forty outlets", "2026-12-10T09:00:00.000+0000")
            self.pull()                                             # change 1 waits
            self.cur = _desc_issue("Line one\nScope: forty outlets\nOwner: team B", "2026-12-20T09:00:00.000+0000")
            s = self.pull()                                         # change 2 lands before the card pass
            diff = atl_store.read("diffs/PR-1.md")
            self.assertIn("ten", diff, "the scope change ten -> forty outlets never reaches the packet")
            self.assertIn("team B", diff)
            self.assertEqual(sum(1 for c in s["pending"]["jira"]["PR-1"]["changes"] if c.startswith("description")), 2)

    def test_after_a_digest_the_next_diff_starts_from_the_digested_text(self):
        with ExitStack() as st:
            self.world(st)
            self.pull()
            self.cur = _desc_issue("Line one\nScope: forty outlets", "2026-12-10T09:00:00.000+0000")
            self.pull()
            atl_updates.mark_digested(["PR-1"])                     # digested as "forty outlets"
            self.cur = _desc_issue("Line one\nScope: fifty outlets", "2026-12-20T09:00:00.000+0000")
            self.pull()
            diff = atl_store.read("diffs/PR-1.md")
            self.assertIn("forty", diff)
            self.assertNotIn("ten", diff, "a change already digested is shown again")


class FetchDiscardedByAnyOtherSave(unittest.TestCase):
    """M2 (2026-12-29 bug hunt): any other save of the pull state during a fetch (a Sources skip, a done, a site apply's marks) made the fetch's own
    save fail with StateConflict after all the network work, and nothing it fetched was kept."""

    def test_a_skip_saved_during_the_fetch_throws_the_fetch_away(self):
        from tests.test_pull_incomplete_runs import JiraWorld, issue
        with ExitStack() as st:
            w = JiraWorld(st)
            w.pull()
            real = w.search

            def search(c, jql, fields, limit=3000, strict=False):
                if jql.startswith("(project = A) AND updated"):
                    s2 = atl_updates.load_state()       # another step saves the pull state now
                    s2.setdefault("run", {})["skipped"] = ["X-1"]
                    atl_updates.save_state(s2)
                    return [issue("OLD-1", "2026-12-28T09:00:00.000+0000")]
                return real(c, jql, fields, limit, strict)
            with mock.patch("atlassian.atl_jira.search", search):
                try:
                    w.pull()
                    err = None
                except atl_updates.StateConflict as e:
                    err = e
            s = atl_updates.load_state()
            self.assertIsNone(err, "the whole fetch failed because another step saved the state meanwhile")
            self.assertEqual(s["run"]["skipped"], ["X-1"], "the other step's save is kept")
            self.assertEqual(atl_store.load_index("jira")["OLD-1"]["updated"], "2026-12-28T09:00:00.000+0000")
            self.assertTrue(s["jira"]["status"]["complete"])

    def test_a_conflict_on_one_product_is_an_incomplete_run_and_the_other_product_still_runs(self):
        from tests.test_pull_incomplete_runs import JiraWorld
        with ExitStack() as st:
            w = JiraWorld(st)
            with mock.patch.object(atl_updates, "check_confluence", mock.Mock(side_effect=atl_updates.StateConflict("saved by another step"))):
                try:
                    atl_updates.check(atl_client.load_config(), log=lambda *a: None)
                    err = None
                except atl_updates.StateConflict as e:
                    err = e
            s = atl_updates.load_state()
            self.assertIsNone(err, "a conflict on Confluence stopped the Jira fetch too")
            self.assertFalse(s["confluence"]["status"]["complete"])
            self.assertIn("another step", s["confluence"]["status"]["reason"])
            self.assertIn("OLD-1", atl_store.load_index("jira"))


class UnreadableIndexAdvice(unittest.TestCase):
    """L19 (2026-12-29 bug hunt): the advice for an unreadable index named a restore that backup.py refuses (one file of the pull-state set)."""

    def test_an_unreadable_index_advises_the_whole_pull_state_restore(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(atl_store, "MIRROR", Path(d) / "mirror"):
            p = Path(d) / "mirror" / "jira" / "index.json"
            p.parent.mkdir(parents=True)
            p.write_text("{not json", encoding="utf-8")
            with self.assertRaises(atl_store.Unreadable) as e:
                atl_store.load_index("jira")
            whole = atl_store.rel(atl_store.MIRROR / "state.json")   # mantis/mirror/state.json on the live folder
        self.assertIn(f"backup.py restore {whole}", str(e.exception))
        self.assertNotIn("restore " + str(p), str(e.exception))


if __name__ == "__main__":
    unittest.main()
