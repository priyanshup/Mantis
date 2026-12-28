"""Task statuses (tools/daily/tasks_store.py): New, In progress, Blocked and Done are the owner's own choices, they persist, old tasks map onto them
without being rewritten, and nothing outside the task list (Jira tickets, questions, knowledge) changes with them.
Files live in a temp folder; dates are relative to today."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, tempfile, unittest
from datetime import date, timedelta
from pathlib import Path
from unittest import mock

from daily import tasks_store as T


def days_ago(n):
    return (date.today() - timedelta(days=n)).isoformat()


def task(title, **kw):
    return {"id": kw.pop("id", title[:8]), "title": title, **kw}


class StatusCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        d = Path(self.tmp.name)
        for name, value in (("DIR", d), ("TASKS", d / "tasks.json"), ("ARCHIVE", d / "archive.json"), ("SUGGEST", d / "suggestions.json"), ("LOCK", d / ".lock")):
            p = mock.patch.object(T, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.file = d / "tasks.json"

    def seed(self, tasks, **kw):
        self.file.write_text(json.dumps({"rev": 3, "rollover": T.today(), "dismissed": [], "tasks": tasks, **kw}), encoding="utf-8")


class Migration(StatusCase):
    def test_the_four_statuses_and_their_labels_exist(self):
        self.assertEqual([T.LABEL[s] for s in ("todo", "doing", "blocked", "done")], ["New", "In progress", "Blocked", "Done"])
        self.assertEqual(T.OPEN, ("todo", "doing", "blocked"))

    def test_an_open_task_with_no_richer_status_is_new_and_a_completed_one_is_done(self):
        self.assertEqual(T.migrate_status({"title": "a"}), "todo")
        self.assertEqual(T.migrate_status({"title": "a", "status": ""}), "todo")
        self.assertEqual(T.migrate_status({"title": "a", "done_at": days_ago(2)}), "done")
        self.assertEqual(T.migrate_status({"title": "a", "status": "unheard-of", "done_at": days_ago(1)}), "done")

    def test_a_richer_status_is_never_overwritten(self):
        for s in ("doing", "blocked", "parked", "done", "todo"):
            self.assertEqual(T.migrate_status({"status": s, "done_at": days_ago(1) if s != "done" else ""}), s)

    def test_migration_is_repeatable(self):
        for t in ({"title": "a"}, {"title": "b", "done_at": days_ago(3)}, {"title": "c", "status": "doing"}):
            once = T.migrate_status(t)
            self.assertEqual(T.migrate_status({**t, "status": once}), once)
            self.assertEqual(T.clean_task(T.clean_task(t))["status"], once)

    def test_reading_the_list_never_rewrites_it(self):
        self.seed([task("old", status="todo"), task("legacy done", done_at=days_ago(0)), task("started", status="doing")])
        before = self.file.read_bytes()
        loaded = T.load()
        self.assertEqual([t["status"] for t in loaded["tasks"]], ["todo", "done", "doing"])   # read as migrated, in memory
        self.assertEqual(self.file.read_bytes(), before)                                        # the stored file is untouched

    def test_order_and_every_other_field_survive_a_save_with_a_status_change(self):
        self.seed([task("first", status="todo", order=-2, priority="high", group="g1", comments=[{"at": "2026-11-01", "text": "note"}], pin=0),
                   task("second", status="todo", order=-1, contact="Sam", due="2026-12-24")])
        st = T.load()
        tasks = json.loads(json.dumps(st["tasks"]))
        tasks[0]["status"] = "doing"
        T.save(tasks, st["rev"])
        back = T.load()["tasks"]
        self.assertEqual([t["title"] for t in back], ["first", "second"])
        a = back[0]
        self.assertEqual((a["status"], a["order"], a["priority"], a["group"], a["pin"], a["comments"][0]["text"]), ("doing", -2, "high", "g1", 0, "note"))
        self.assertEqual((back[1]["status"], back[1]["contact"], back[1]["due"]), ("todo", "Sam", "2026-12-24"))


class Persistence(StatusCase):
    def test_each_status_survives_a_save_and_a_reload(self):
        self.seed([])
        rows = [task(f"t-{s}", status=s, done_at=T.today() if s == "done" else "") for s in ("todo", "doing", "blocked", "done", "parked")]
        T.save(rows, 3)
        self.assertEqual({t["title"]: t["status"] for t in T.load()["tasks"]}, {f"t-{s}": s for s in ("todo", "doing", "blocked", "done", "parked")})
        self.assertEqual({t["status"] for t in json.loads(self.file.read_text(encoding="utf-8"))["tasks"]}, {"todo", "doing", "blocked", "done", "parked"})

    def test_a_stale_save_is_refused_so_a_change_is_not_shown_as_saved(self):
        self.seed([task("a", status="todo")])
        with self.assertRaises(RuntimeError):
            T.save([task("a", status="doing")], 1)   # the list is at rev 3: another tab saved meanwhile
        self.assertEqual(T.load()["tasks"][0]["status"], "todo")

    def test_a_status_can_be_corrected_without_losing_anything(self):
        self.seed([task("a", status="todo", priority="high", group="g", comments=[{"at": "x", "text": "keep me"}])])
        for new in ("done", "doing", "blocked", "todo"):
            st = T.load()
            ts = json.loads(json.dumps(st["tasks"]))
            ts[0]["status"], ts[0]["done_at"] = new, T.today() if new == "done" else ""
            T.save(ts, st["rev"])
        t = T.load()["tasks"][0]
        self.assertEqual((t["status"], t["done_at"], t["priority"], t["group"], t["comments"][0]["text"]), ("todo", "", "high", "g", "keep me"))


class Consumers(StatusCase):
    def test_in_progress_and_blocked_tasks_stay_on_the_plan_and_are_never_archived(self):
        self.seed([task("a", status="doing", group="g", day=days_ago(2)), task("b", status="blocked", group="g"), task("c", status="done", done_at=days_ago(1), group="g")],
                  rollover=days_ago(1), groups=[{"id": "g", "name": "G", "card": "", "pin": None, "collapsed": False}])
        st = T.load()
        self.assertEqual(sorted(t["title"] for t in st["tasks"]), ["a", "b"])
        self.assertEqual([g["id"] for g in st["groups"]], ["g"])   # the group lives while a doing or blocked task is in it
        self.assertEqual([a["title"] for a in json.loads((Path(self.tmp.name) / "archive.json").read_text(encoding="utf-8"))], ["c"])

    def test_the_command_line_counts_and_context_see_in_progress_tasks(self):
        import io, contextlib, tasks
        self.seed([T.clean_task(task(n, status=st, day=T.today())) for n, st in (("n", "todo"), ("w", "doing"), ("b", "blocked"))])
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            tasks.cmd_list()
        first = out.getvalue().splitlines()[0]
        self.assertIn("1 in progress", first)
        self.assertIn("1 blocked", first)

    def test_every_reader_of_open_tasks_uses_the_one_list(self):
        root = Path(__file__).resolve().parent.parent
        for name in ("away.py", "brief.py", "deadlines.py", "daily/extra.py", "session_start.py", "tasks.py"):
            text = (root / name).read_text(encoding="utf-8")
            self.assertNotIn('("todo", "blocked")', text, name + " still lists the open statuses by hand")

    def test_the_cards_task_list_script_shows_in_progress_tasks(self):
        js = (Path(__file__).resolve().parent.parent / "site_assets" / "pages" / "js" / "card-tasks.js").read_text(encoding="utf-8")
        self.assertIn('"doing"', js)


class BlockedIsTheOwnersWord(StatusCase):
    def test_age_and_inactivity_never_make_a_task_blocked(self):
        self.seed([task("old", status="todo", created=days_ago(200), day=days_ago(90), comments=[{"at": days_ago(150), "text": "waiting on DEL-12 which is Blocked"}])])
        t = T.load()["tasks"][0]
        self.assertEqual(t["status"], "todo")

    def test_the_jira_blocked_view_does_not_touch_the_task_list(self):
        root = Path(__file__).resolve().parent.parent
        self.assertNotIn("tasks_store", (root / "blocked.py").read_text(encoding="utf-8"))
        store = (root / "daily/tasks_store.py").read_text(encoding="utf-8")
        for module in ("import blocked", "atl", "mirror"):
            self.assertNotIn(module, store.split('"""', 2)[2], module)   # the store reads no Jira data, so it cannot set "blocked" from it

    def test_a_task_status_save_writes_only_the_task_file(self):
        self.seed([task("a", status="todo")])
        before = {p.name for p in Path(self.tmp.name).iterdir()}
        st = T.load()
        T.save([task("a", status="blocked")], st["rev"])
        after = {p.name for p in Path(self.tmp.name).iterdir()}
        self.assertLessEqual(after - before, {"archive.json", "tasks.json.bak"})   # at most the rollover's file and the store's own backup copy; no question, mirror or knowledge file is written


if __name__ == "__main__":
    unittest.main()
