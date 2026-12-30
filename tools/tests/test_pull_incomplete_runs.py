"""Incomplete runs and unlocked writers (2026-12-27 review). Each test reproduces a loss that happened before its fix, with disposable data only.

1. A new Jira filter's baseline (which issues it selects, kept in state.json "roots") was saved even when the run that read it stopped early
   (another filter's search failed, or one of the older issues could not be read). The next run then trusted the baseline, skipped the
   "older issues the mirror lacks" fetch, and those issues were never mirrored or queued.
2. pullkit/filters.set_filter read atlassian.json, then saved it without the state lock record_runs holds: a checkpoint saved in between
   was overwritten (or the filter edit was), silently.
3. atl_media: the attachment listing paged by `start`, which Confluence Cloud ignores (the same page came back for ever), and the index was
   saved whole from a copy read at the start, so two runs lost each other's entries; an unreadable index read as empty.
4. mark_digested stamped Jira's last_digest when only Confluence rows were cleared.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import copy, json, tempfile, threading, time, unittest
from contextlib import ExitStack
from pathlib import Path
from unittest import mock

from atlassian import atl_client, atl_jira, atl_media, atl_store, atl_updates

T1 = "2026-12-16T09:00:00.000+0000"


def issue(key, updated=T1):
    return {"key": key, "fields": {"summary": "S " + key, "status": {"name": "Open"}, "issuetype": {"name": "Task"}, "parent": None, "updated": updated,
                                   "components": [], "description": "text", "issuelinks": [], "attachment": [], "comment": {"comments": [], "total": 0}}}


class JiraWorld:
    """Two new Jira filters, A and B. Filter A selects OLD-1, an issue older than any window; B's search can be made to fail."""
    def __init__(self, stack):
        d = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.fail_b, self.fail_comments = False, set()
        for target, name, value in ((atl_store, "MIRROR", d / "mirror"), (atl_client, "CONFIG", d / "atlassian.json"),
                                    (atl_jira, "search", self.search), (atl_jira, "full_comments", self.comments),
                                    (atl_jira, "field_map", lambda c: {}), (atl_jira, "remote_pages", lambda c, k: []),
                                    (atl_updates, "card_of", lambda key, index, conf, extra=None: None), (atl_updates, "check_confluence", lambda *a, **k: []),
                                    (atl_client, "connect", lambda typ: mock.Mock(calls=0))):
            stack.enter_context(mock.patch.object(target, name, value))
        atl_client.save_config({"filters": [{"id": f, "label": f, "type": "jira", "value": f"project = {f.upper()}", "active": True,
                                             "last_run": "", "last_counts": {}} for f in ("a", "b")]})

    def search(self, c, jql, fields, limit=3000, strict=False):
        if "project = B" in jql and self.fail_b:
            raise atl_client.AtlassianError("503 on search: the site is busy")
        if jql == "project = A":
            return [issue("OLD-1")]          # the baseline: everything filter A selects
        if jql.startswith("key in (") and "OLD-1" in jql:
            return [issue("OLD-1")]
        return []                            # nothing changed in any window

    def comments(self, c, i):
        if i["key"] in self.fail_comments:
            raise atl_client.AtlassianError("network error: reset")

    def pull(self):
        atl_updates.check(atl_client.load_config(), log=lambda *a: None)
        return atl_updates.load_state()


class BaselineOnlyAfterACompleteRun(unittest.TestCase):
    def test_a_run_stopped_by_another_filter_does_not_save_the_baseline(self):
        with ExitStack() as stack:
            w = JiraWorld(stack)
            w.fail_b = True
            s = w.pull()
            self.assertFalse(s["jira"]["status"]["complete"])
            self.assertNotIn("OLD-1", atl_store.load_index("jira"))
            w.fail_b = False
            s = w.pull()
            self.assertTrue(s["jira"]["status"]["complete"], s["jira"]["status"])
            self.assertIn("OLD-1", atl_store.load_index("jira"), "the older issue filter A selects was never fetched")
            self.assertIn("OLD-1", s["pending"]["jira"])

    def test_an_older_issue_that_could_not_be_read_is_fetched_next_run(self):
        with ExitStack() as stack:
            w = JiraWorld(stack)
            w.fail_comments = {"OLD-1"}
            s = w.pull()
            self.assertIn("OLD-1", s["jira"]["failed"])
            self.assertFalse(s["jira"]["status"]["complete"])
            w.fail_comments = set()
            s = w.pull()
            self.assertIn("OLD-1", atl_store.load_index("jira"), "a failed older issue was dropped: it lies outside every window")
            self.assertIn("OLD-1", s["pending"]["jira"])
            self.assertTrue(s["jira"]["status"]["complete"])

    def test_a_complete_run_keeps_its_baseline_and_does_not_read_it_again(self):
        with ExitStack() as stack:
            w = JiraWorld(stack)
            w.pull()
            s = atl_updates.load_state()
            self.assertEqual(s["roots"]["a"]["keys"], ["OLD-1"])
            asked = []
            real = w.search
            with mock.patch.object(atl_jira, "search", lambda c, jql, *a, **k: asked.append(jql) or real(c, jql, *a, **k)):
                w.pull()
            self.assertNotIn("project = A", asked, "a saved baseline is read again on every run")


class SettingsWriters(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        d = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(mock.patch.object(atl_store, "MIRROR", d / "mirror"))
        stack.enter_context(mock.patch.object(atl_client, "CONFIG", d / "atlassian.json"))
        atl_client.save_config({"filters": [{"id": "a", "label": "A", "type": "jira", "value": "project = A", "active": True, "last_run": "", "last_counts": {}}]})

    def test_a_filter_edit_and_a_checkpoint_saved_at_once_both_stay(self):
        """set_filter reads the settings, a pull's record_runs saves a checkpoint, set_filter saves: before the fix the checkpoint was lost."""
        from pullkit import filters
        read, real = threading.Event(), atl_updates.filters

        def slow_filters(conf):   # set_filter has read the settings; give the checkpoint writer its chance
            out = real(conf)
            read.set()
            time.sleep(0.6)
            return out
        done = []
        t = threading.Thread(target=lambda: (read.wait(5), atl_updates.record_runs({"a": ("project = A", "2026-12-27T10:00", {"new": 1})}), done.append(1)))
        t.start()
        with mock.patch.object(atl_updates, "filters", slow_filters):
            filters.set_filter("add", label="B", value="project = B", typ="jira")
        t.join(10)
        self.assertEqual(done, [1])
        conf = atl_client.load_config()
        by = {f["id"]: f for f in conf["filters"]}
        self.assertEqual(sorted(by), ["a", "b"], "the filter edit was lost")
        self.assertEqual(by["a"]["last_run"], "2026-12-27T10:00", "the checkpoint was lost")

    def test_the_cloud_id_is_saved_without_losing_a_checkpoint(self):
        """use_gateway read the settings, asked the site for its cloud id (a network call), then saved its copy over whatever was saved meanwhile."""
        c = atl_client.Client("jira", "https://example.invalid", "a@example.invalid", "t")

        def tenant(url, accept="application/json"):
            atl_updates.record_runs({"a": ("project = A", "2026-12-27T11:00", {})})   # a pull finishes while the site answers
            return b'{"cloudId": "abc"}'
        with mock.patch.object(c, "_open", tenant):
            c.use_gateway()
        conf = atl_client.load_config()
        self.assertEqual(conf["cloud_id"], "abc")
        self.assertEqual(conf["filters"][0]["last_run"], "2026-12-27T11:00", "the checkpoint was lost")
        self.assertIn("/ex/jira/abc", c.base)


class Fake:
    """A Confluence client for attachments: answers by path; `start` is ignored, as Confluence Cloud does."""
    def __init__(self, pages):
        self.pages, self.calls = pages, 0

    def get(self, path, params=None):
        self.calls += 1
        if self.calls > 20:
            raise AssertionError("the listing never ends")
        return self.pages[path]

    def get_bytes(self, path, params=None):
        return path.encode()


def att(n):
    return {"id": f"att{n}", "title": f"pic{n}.png", "version": {"number": 1}, "extensions": {"mediaType": "image/png", "fileSize": 10},
            "_links": {"download": f"/download/att{n}"}}


class Attachments(unittest.TestCase):
    def setUp(self):
        stack = ExitStack()
        self.addCleanup(stack.close)
        self.d = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        stack.enter_context(mock.patch.object(atl_store, "MIRROR", self.d / "mirror"))

    def test_a_listing_over_two_pages_follows_the_cursor_and_ends(self):
        c = Fake({"/rest/api/content/1/child/attachment": {"results": [att(1)], "size": 1, "_links": {"next": "/wiki/rest/api/content/1/child/attachment?cursor=x"}},
                  "/rest/api/content/1/child/attachment?cursor=x": {"results": [att(2)], "size": 1, "_links": {}}})
        self.assertEqual([a["id"] for a in atl_media.listing(c, "1")], ["att1", "att2"])

    def test_two_runs_saving_the_index_keep_each_others_entries(self):
        mine, theirs = atl_media.load(), atl_media.load()
        c1 = Fake({"/rest/api/content/1/child/attachment": {"results": [att(1)], "size": 1, "_links": {}}})
        c2 = Fake({"/rest/api/content/2/child/attachment": {"results": [att(2), att(1)], "size": 2, "_links": {}}})
        atl_media.fetch_page(c1, "1", mine)
        atl_media.fetch_page(c2, "2", theirs)
        atl_media.save(theirs)
        atl_media.save(mine)
        idx = atl_media.load()
        self.assertEqual(sorted(idx["_seen"]), ["att1@1", "att2@1"], "a run's entries were lost")
        shared = idx[idx["_seen"]["att1@1"]]
        self.assertEqual(sorted(shared["pages"]), ["1", "2"])

    def test_an_index_that_cannot_be_read_is_not_replaced(self):
        p = atl_store.path("attachments", "index.json")
        p.write_text("{broken", encoding="utf-8")
        with self.assertRaises(atl_store.Unreadable):
            atl_media.load()
        with self.assertRaises(atl_store.Unreadable):
            atl_media.save({"_seen": {}})
        self.assertEqual(p.read_text(encoding="utf-8"), "{broken")


class Paging(unittest.TestCase):
    """A Jira search whose cursor stops moving: the non-strict search (atl.py, the reconcile's samples) looped for ever on empty pages."""
    class Stuck:
        def __init__(self, issues=()):
            self.n, self.issues = 0, list(issues)

        def get(self, path, params=None):
            self.n += 1
            if self.n > 50:
                raise AssertionError("the search never ends")
            return {"issues": copy.deepcopy(self.issues), "nextPageToken": "same"}

    def test_an_empty_page_with_an_open_cursor_ends_the_search(self):
        self.assertEqual(atl_jira.search(self.Stuck(), "x", ["summary"]), [])
        with self.assertRaises(atl_client.SearchIncomplete):
            atl_jira.search(self.Stuck(), "x", ["summary"], strict=True)

    def test_a_cursor_that_returns_the_same_token_is_reported_not_repeated(self):
        c = self.Stuck([issue("A-1")])
        with self.assertRaises(atl_client.SearchIncomplete):
            atl_jira.search(c, "x", ["summary"], strict=True)
        self.assertLessEqual(c.n, 2)
        self.assertEqual([i["key"] for i in atl_jira.search(self.Stuck([issue("A-1")]), "x", ["summary"])], ["A-1"])


class Retries(unittest.TestCase):
    def test_a_retry_after_given_as_a_date_is_still_retried_then_reported(self):
        import email.message, io, urllib.error
        h = email.message.Message()
        h["Retry-After"] = "Wed, 21 Oct 2026 07:28:00 GMT"
        err = urllib.error.HTTPError("https://example.invalid/a", 429, "busy", h, io.BytesIO(b""))
        c, waits = atl_client.Client("jira", "https://example.invalid", "a@example.invalid", "t"), []
        with mock.patch("urllib.request.urlopen", side_effect=err), mock.patch.object(atl_client.time, "sleep", waits.append):
            with self.assertRaises(atl_client.AtlassianError):
                c.get("/rest/api/2/myself")
        self.assertEqual(c.calls, atl_client.RETRIES + 1)
        self.assertTrue(all(0 <= w <= atl_client.MAX_WAIT for w in waits), waits)


class LastDigest(unittest.TestCase):
    def test_clearing_only_a_page_leaves_jiras_last_digest_alone(self):
        with tempfile.TemporaryDirectory() as d, mock.patch.object(atl_store, "MIRROR", Path(d)):
            s = atl_updates.load_state()
            s["pending"]["confluence"]["1"] = {"kind": "changed", "version": 2}
            s["pending"]["jira"]["X-1"] = {"summary": "x"}
            atl_updates.save_state(s)
            atl_updates.mark_digested(["1"])
            s = atl_updates.load_state()
            self.assertIn("last_digest", s["confluence"])
            self.assertNotIn("last_digest", s["jira"])


class GrandchildUnderUnmirroredEpic(unittest.TestCase):
    """M4 (2026-12-29 bug hunt): children "at any depth" were linked to a filter only through the mirror's parent chain, so a story under an epic
    the mirror never held was dropped while the run said complete. The missing ancestors are now fetched."""

    def test_story_change_under_stale_epic_is_queued(self):
        T_OLD, T_NEW = "2026-10-01T09:00:00.000+0000", "2026-12-28T09:00:00.000+0000"

        def it(key, typ, parent, updated):
            return {"key": key, "fields": {"summary": "S " + key, "status": {"name": "Open"}, "issuetype": {"name": typ},
                                           "parent": {"key": parent} if parent else None, "updated": updated, "components": [],
                                           "description": "text", "issuelinks": [], "attachment": [], "comment": {"comments": [], "total": 0}}}
        changed = {"story": False}

        def search(c, jql, fields, limit=3000, strict=False):
            feat, epic = it("PP-1", "Feature", None, T_OLD), it("PP-2", "Epic", "PP-1", T_OLD)
            story = it("PP-3", "Story", "PP-2", T_NEW if changed["story"] else T_OLD)
            if jql == "project = PP AND issuetype = Feature":
                return [feat]
            if jql.startswith("key in ("):
                return [i for i in (feat, epic, story) if i["key"] in jql]
            if jql.startswith("project in (PP)") and changed["story"]:
                return [story]
            return []
        with ExitStack() as st:
            d = Path(st.enter_context(tempfile.TemporaryDirectory()))
            for target, name, value in ((atl_store, "MIRROR", d / "mirror"), (atl_client, "CONFIG", d / "atlassian.json"),
                                        (atl_jira, "search", search), (atl_jira, "full_comments", lambda c, i: None),
                                        (atl_jira, "field_map", lambda c: {}), (atl_jira, "remote_pages", lambda c, k: []),
                                        (atl_updates, "card_of", lambda key, index, conf, extra=None: None),
                                        (atl_updates, "check_confluence", lambda *a, **k: []),
                                        (atl_client, "connect", lambda typ: mock.Mock(calls=0))):
                st.enter_context(mock.patch.object(target, name, value))
            atl_client.save_config({"filters": [{"id": "a", "label": "A", "type": "jira", "value": "project = PP AND issuetype = Feature",
                                                 "active": True, "last_run": "", "last_counts": {}}]})
            atl_updates.check(atl_client.load_config(), log=lambda *a: None)   # first run: the Feature is mirrored, the Epic is not
            changed["story"] = True
            atl_updates.check(atl_client.load_config(), log=lambda *a: None)
            s = atl_updates.load_state()
            self.assertIn("PP-3", s["pending"]["jira"], "the story's change was dropped although the run says complete")
            self.assertEqual(s["pending"]["jira"]["PP-3"]["filter"], "a")
            self.assertIn("PP-2", atl_store.load_index("jira"), "the epic between them is mirrored now")


if __name__ == "__main__":
    unittest.main()
