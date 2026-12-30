"""Complete, reliable pulls: what the owner must be able to trust. Each test names what would go wrong without it.

1. A search read to its last page, or an error: a cap or a stalled cursor never passes for "up to date".
2. The Jira window is epoch milliseconds (the zone bug), with an overlap and an upper cutoff, so nothing falls between two runs.
3. A failed item or search leaves the checkpoint where it was, keeps what was fetched, and the next run resumes without duplicates.
4. The settings file keeps the owner's edits when a pull records its runs.
5. A filter's first run takes older items; reconcile lists every item in scope, flags the gaps and counts unique items, not filter overlaps.
6. Comments, attachments and page versions are seen as changes."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, tempfile, unittest
from contextlib import ExitStack
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

from atlassian import atl_client, atl_jira, atl_reconcile, atl_store, atl_updates

ERR = atl_client.AtlassianError


def stamp_ms(iso):
    return int(datetime.strptime(iso, "%Y-%m-%dT%H:%M:%S.%f%z").timestamp() * 1000)


def iso(local):
    """A local checkpoint-style stamp ('2026-12-16T11:00') as the UTC time Jira would report for that instant."""
    return datetime.strptime(local, "%Y-%m-%dT%H:%M").astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000+0000")


def issue(key, updated, parent=None, comments=0, attachments=0, summary="S", status="Open"):
    """A Jira issue as the search returns it; updated like '2026-12-16T10:00:00.000+0000'."""
    return {"key": key, "fields": {"summary": summary, "status": {"name": status}, "issuetype": {"name": "Task"}, "parent": {"key": parent} if parent else None,
                                   "updated": updated, "components": [{"name": "Secondary"}], "description": "d", "issuelinks": [],
                                   "comment": {"comments": [{"body": "c", "author": {"displayName": "A"}, "created": "2026-01-01T00:00:00"}] * comments, "total": comments},
                                   "attachment": [{"filename": "f", "mimeType": "x", "size": 1}] * attachments}}


class FakeJira:
    """A tiny Jira: search(jql) understands `key in (...)`, `updated >= ms`, `updated <= ms`, `parent in (...)` and the filter names; everything else selects all."""
    def __init__(self, issues=()):
        self.issues = {i["key"]: i for i in issues}
        self.queries = []
        self.fail_comments = set()

    def search(self, c, jql, fields, limit=3000, strict=False):
        import re
        self.queries.append(jql)
        rows = list(self.issues.values())
        m = re.search(r"key in \(([^)]*)\)", jql)
        if m:
            keys = [k.strip() for k in m.group(1).split(",")]
            rows = [i for i in rows if i["key"] in keys]
        m = re.search(r"parent in \(([^)]*)\)", jql)
        if m:
            keys = [k.strip() for k in m.group(1).split(",")]
            rows = [i for i in rows if (i["fields"]["parent"] or {}).get("key") in keys]
        for op, pick in ((">=", lambda a, b: a >= b), ("<=", lambda a, b: a <= b)):
            m = re.search(r"updated %s (\d+)" % op, jql)
            if m:
                rows = [i for i in rows if pick(stamp_ms(i["fields"]["updated"]), int(m.group(1)))]
        m = re.search(r"FILTER_(\w+)", jql)
        if m:
            rows = [i for i in rows if m.group(1) in i.get("in", ())] if any("in" in i for i in rows) else rows
        return rows

    def full_comments(self, c, i):
        if i["key"] in self.fail_comments:
            raise ERR("500 on comments")


class Sandbox(unittest.TestCase):
    """A private mirror and settings file; Jira replaced by FakeJira."""
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        d = Path(self.dir.name)
        for target, name, value in ((atl_store, "MIRROR", d / "mirror"), (atl_client, "CONFIG", d / "atlassian.json")):
            p = mock.patch.object(target, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.jira = FakeJira()
        for name, fn in (("search", self.jira.search), ("full_comments", self.jira.full_comments), ("field_map", lambda c: {}),
                         ("remote_pages", lambda c, k: [])):
            p = mock.patch.object(atl_jira, name, fn)
            p.start()
            self.addCleanup(p.stop)
        for name, value in (("card_of", lambda key, index, conf, extra=None: None), ("now", lambda: "2026-12-16T12:00")):
            p = mock.patch.object(atl_updates, name, value)
            p.start()
            self.addCleanup(p.stop)
        self.conf = {"scope": {"jira_projects": ["CUD"], "confluence_spaces": ["CUD"]},
                     "filters": [{"id": "f", "label": "F", "type": "jira", "value": "project = CUD AND component = Secondary", "active": True,
                                  "last_run": "2026-12-16T10:00", "last_counts": {}}]}
        atl_client.save_config(self.conf)

    def state(self, **kw):
        s = {"confluence": {}, "jira": {}, "base": {}, "roots": {"f": {"value": "project = CUD AND component = Secondary", "keys": []}}, "pending": {"confluence": {}, "jira": {}}}
        s.update(kw)
        return s

    def check(self, s, cutoff="2026-12-16T12:00", only_keys=None):
        return atl_updates.check_jira(object(), self.conf, self.conf["filters"], s, lambda *a: None, cutoff=cutoff, only_keys=only_keys)


class Pagination(unittest.TestCase):
    def pages(self, sizes, last_has_token=False):
        calls = iter(range(len(sizes)))
        def get(path, params):
            n = next(calls)
            more = n < len(sizes) - 1
            d = {"issues": [{"key": f"X-{n}-{j}"} for j in range(sizes[n])]}
            if more or last_has_token:
                d["nextPageToken"] = "t"
            else:
                d["isLast"] = True
            return d
        return mock.Mock(get=get)

    def test_a_search_is_read_to_its_last_page(self):
        self.assertEqual(len(atl_jira.search(self.pages([100, 100, 30]), "x", ["a"], strict=True)), 230)

    def test_a_cap_with_pages_left_raises_when_strict_and_truncates_only_when_asked_to(self):
        with self.assertRaises(atl_jira.SearchIncomplete):
            atl_jira.search(self.pages([100, 100, 100]), "x", ["a"], limit=200, strict=True)
        self.assertEqual(len(atl_jira.search(self.pages([100, 100, 100]), "x", ["a"], limit=200)), 200)   # the old behaviour stays for callers that want a sample

    def test_an_empty_page_with_a_cursor_still_open_is_an_error_not_a_short_list(self):
        with self.assertRaises(atl_jira.SearchIncomplete):
            atl_jira.search(self.pages([100, 0], last_has_token=True), "x", ["a"], strict=True)

    def test_confluence_follows_the_cursor_to_the_last_page(self):
        pages = {"/rest/api/content/search": {"results": [{"id": "1"}, {"id": "2"}], "_links": {"next": "/rest/api/content/search?cursor=a"}},
                 "/rest/api/content/search?cursor=a": {"results": [{"id": "3"}], "_links": {}}}
        c = mock.Mock(get=lambda path, params=None: pages[path])
        self.assertEqual([x["id"] for x in atl_updates._search(c, "q")], ["1", "2", "3"])

    def test_a_cursor_that_returns_the_first_page_again_raises_instead_of_looping_forever(self):
        """The real fault: Confluence ignores `start`, and the old paging code re-read page one again and again on any result set over 100 pages."""
        again = {"results": [{"id": "1"}, {"id": "2"}], "_links": {"next": "/rest/api/content/search?start=100"}}
        c = mock.Mock(get=lambda path, params=None: again)
        with self.assertRaises(atl_jira.SearchIncomplete):
            atl_updates._search(c, "q")

    def test_a_stalled_next_link_with_an_empty_page_raises(self):
        c = mock.Mock(get=lambda path, params=None: {"results": [], "_links": {"next": "n"}})
        with self.assertRaises(atl_jira.SearchIncomplete):
            atl_updates._search(c, "q")

    def test_the_next_link_with_the_wiki_prefix_is_followed_on_the_same_base(self):
        seen = []
        def get(path, params=None):
            seen.append(path)
            return {"results": [{"id": "1"}], "_links": {"next": "/wiki/rest/api/content/search?cursor=b"}} if len(seen) == 1 else {"results": [{"id": "2"}], "_links": {}}
        atl_updates._search(mock.Mock(get=get), "q")
        self.assertEqual(seen[1], "/rest/api/content/search?cursor=b")


class Window(Sandbox):
    def test_the_jira_window_is_epoch_milliseconds_not_a_zone_dependent_date_string(self):
        self.check(self.state())
        window = [q for q in self.jira.queries if "updated >=" in q][0]
        self.assertRegex(window, r"updated >= \d{13} AND updated <= \d{13}")
        self.assertNotIn('"', window)

    def test_the_overlap_is_ten_minutes_and_the_cutoff_is_the_run_start(self):
        a = atl_jira.epoch_ms("2026-12-16T10:00", 10)
        self.assertEqual(atl_jira.epoch_ms("2026-12-16T10:00") - a, 10 * 60 * 1000)
        self.check(self.state())
        window = [q for q in self.jira.queries if "updated >=" in q][0]
        self.assertIn(f"updated >= {atl_jira.epoch_ms('2026-12-16T10:00', 10)}", window)
        self.assertIn(f"updated <= {atl_jira.epoch_ms('2026-12-16T12:00')}", window)

    def test_an_issue_on_the_lower_boundary_is_read_and_one_a_moment_before_it_is_not(self):
        lo = datetime.fromtimestamp(atl_jira.epoch_ms("2026-12-16T10:00", 10) / 1000, timezone.utc)
        on, before = lo.strftime("%Y-%m-%dT%H:%M:%S.000+0000"), (lo - timedelta(milliseconds=1000)).strftime("%Y-%m-%dT%H:%M:%S.000+0000")
        self.jira.issues = {"CUD-1": issue("CUD-1", on), "CUD-2": issue("CUD-2", before)}
        self.assertEqual([k for k, _ in self.check(self.state())], ["CUD-1"])

    def test_a_change_made_while_the_run_was_going_is_left_for_the_next_run_and_found_there(self):
        late = (datetime.fromtimestamp(atl_jira.epoch_ms("2026-12-16T12:00") / 1000, timezone.utc) + timedelta(minutes=2)).strftime("%Y-%m-%dT%H:%M:%S.000+0000")
        self.jira.issues = {"CUD-1": issue("CUD-1", late)}
        self.assertEqual(self.check(self.state(), cutoff="2026-12-16T12:00"), [])           # after the cutoff: not this run
        self.conf["filters"][0]["last_run"] = "2026-12-16T12:00"                              # the checkpoint the first run recorded
        self.assertEqual([k for k, _ in self.check(self.state(), cutoff="2026-12-16T12:30")], ["CUD-1"])

    def test_the_confluence_window_is_utc(self):
        self.assertEqual(atl_updates.query_time("2026-12-16T12:00", timedelta(0)),
                         datetime.strptime("2026-12-16T12:00", "%Y-%m-%dT%H:%M").astimezone(timezone.utc).strftime("%Y/%m/%d %H:%M"))


class OlderItems(Sandbox):
    OLD, NEW = iso("2026-01-05T10:00"), iso("2026-12-16T11:00")

    def setUp(self):
        super().setUp()
        self.jira.issues = {"CUD-1": issue("CUD-1", self.OLD), "CUD-2": issue("CUD-2", self.NEW)}

    def test_a_filter_that_never_ran_takes_the_items_older_than_its_first_window(self):
        self.conf["filters"][0]["last_run"] = ""
        s = self.state(roots={})
        self.assertEqual(sorted(k for k, _ in self.check(s)), ["CUD-1", "CUD-2"])
        self.assertEqual(sorted(atl_store.load_index("jira")), ["CUD-1", "CUD-2"])

    def test_a_filter_that_has_run_reads_only_its_window_and_reconcile_is_what_finds_the_old_one(self):
        s = self.state()
        self.assertEqual([k for k, _ in self.check(s)], ["CUD-2"])
        remote, _ = atl_reconcile.jira_remote(object(), self.conf, self.conf["filters"])
        flags, gone = atl_reconcile.classify_jira(remote, set(), atl_store.load_index("jira"), s, self.conf)
        self.assertEqual(flags["CUD-1"], ["never_discovered", "unmapped"][:1])
        self.assertEqual(gone, [])

    def test_reconcile_fetches_exactly_the_named_items_and_they_wait_for_digest_approval(self):
        s = self.state()
        rows = self.check(s, only_keys=["CUD-1"])
        self.assertEqual([k for k, _ in rows], ["CUD-1"])
        self.assertEqual(rows[0][1]["changes"], ["new issue"])
        self.assertFalse(any("updated >=" in q for q in self.jira.queries))


class Changes(Sandbox):
    def seen(self, **kw):
        s = self.state()
        self.jira.issues = {"CUD-1": issue("CUD-1", iso("2026-12-16T11:00"), **kw)}
        self.check(s)
        self.jira.issues = {"CUD-1": issue("CUD-1", iso("2026-12-16T11:30"), **{"comments": 0, "attachments": 0, **kw})}
        return s

    def test_a_new_comment_is_a_change(self):
        s = self.seen()
        self.jira.issues["CUD-1"] = issue("CUD-1", iso("2026-12-16T11:30"), comments=2)
        (key, row), = self.check(s)
        self.assertEqual((key, row["kinds"], row["new_comments"]), ("CUD-1", ["comments"], 2))

    def test_an_attachment_change_is_a_change(self):
        s = self.seen()
        self.jira.issues["CUD-1"] = issue("CUD-1", iso("2026-12-16T11:30"), attachments=1)
        (_, row), = self.check(s)
        self.assertEqual(row["kinds"], ["attachments"])

    def test_an_update_that_changes_nothing_we_watch_is_stored_but_not_queued(self):
        s = self.seen()
        self.jira.issues["CUD-1"] = issue("CUD-1", iso("2026-12-16T11:45"))
        self.assertEqual(self.check(s), [])


class PartialFailureAndResume(Sandbox):
    def setUp(self):
        super().setUp()
        self.jira.issues = {"CUD-1": issue("CUD-1", iso("2026-12-16T11:00")), "CUD-2": issue("CUD-2", iso("2026-12-16T11:05"))}
        self.jira.fail_comments = {"CUD-2"}
        self.conn = mock.patch.object(atl_client, "connect", lambda typ: mock.Mock(calls=3))
        self.conn.start()
        self.addCleanup(self.conn.stop)
        self.conf_check = mock.patch.object(atl_updates, "check_confluence", lambda c, conf, flts, s, log=print, **k: [])
        self.conf_check.start()
        self.addCleanup(self.conf_check.stop)

    def run_check(self):
        atl_client.save_config(self.conf)
        return atl_updates.check(self.conf, log=lambda *a: None)

    def test_one_unreadable_issue_makes_the_run_incomplete_and_the_checkpoint_stays(self):
        self.run_check()
        st = atl_updates.load_state()
        self.assertFalse(st["jira"]["status"]["complete"])
        self.assertIn("CUD-2", st["jira"]["status"]["reason"])
        self.assertIn("INCOMPLETE", " ".join(atl_updates.coverage_lines(st)))
        self.assertEqual(atl_client.load_config()["filters"][0]["last_run"], "2026-12-16T10:00")
        self.assertNotIn("last_fetch", st["jira"])

    def test_what_was_fetched_is_kept_and_queued_and_the_failed_one_is_left_out_of_the_index(self):
        self.run_check()
        st = atl_updates.load_state()
        self.assertEqual(list(st["pending"]["jira"]), ["CUD-1"])
        self.assertEqual(list(atl_store.load_index("jira")), ["CUD-1"])

    def test_the_next_run_resumes_reads_the_failed_one_and_does_not_duplicate_the_first(self):
        self.run_check()
        self.jira.fail_comments = set()
        self.run_check()
        st = atl_updates.load_state()
        self.assertEqual(sorted(st["pending"]["jira"]), ["CUD-1", "CUD-2"])
        self.assertTrue(st["jira"]["status"]["complete"])
        self.assertEqual(st["jira"]["last_fetch"], "2026-12-16T12:00")
        self.assertEqual(atl_client.load_config()["filters"][0]["last_run"], "2026-12-16T12:00")
        self.assertEqual(sorted(atl_store.load_index("jira")), ["CUD-1", "CUD-2"])

    def test_a_search_that_hits_the_cap_is_incomplete_not_up_to_date(self):
        def capped(c, jql, fields, limit=3000, strict=False):
            raise atl_jira.SearchIncomplete("search stopped at 3000 issues with more pages left")
        with mock.patch.object(atl_jira, "search", capped):
            self.run_check()
        st = atl_updates.load_state()
        self.assertFalse(st["jira"]["status"]["complete"])
        self.assertEqual(atl_client.load_config()["filters"][0]["last_run"], "2026-12-16T10:00")


class SettingsAreKept(Sandbox):
    def test_an_edit_made_while_the_pull_ran_survives_recording_the_run(self):
        edited = json.loads(json.dumps(self.conf))
        edited["max_linked_pages"] = 90
        edited["filters"][0]["label"] = "Renamed by the owner"
        atl_client.save_config(edited)
        atl_updates.record_runs({"f": (self.conf["filters"][0]["value"], "2026-12-16T12:00", {"new": 2, "changed": 1})})
        cur = atl_client.load_config()
        self.assertEqual((cur["max_linked_pages"], cur["filters"][0]["label"]), (90, "Renamed by the owner"))
        self.assertEqual((cur["filters"][0]["last_run"], cur["filters"][0]["last_counts"]), ("2026-12-16T12:00", {"new": 2, "changed": 1}))

    def test_a_filter_whose_query_was_edited_meanwhile_is_not_marked_as_run(self):
        edited = json.loads(json.dumps(self.conf))
        edited["filters"][0]["value"] = "project = CUD AND component = Other"
        atl_client.save_config(edited)
        atl_updates.record_runs({"f": (self.conf["filters"][0]["value"], "2026-12-16T12:00", {})})
        self.assertEqual(atl_client.load_config()["filters"][0]["last_run"], "2026-12-16T10:00")

    def test_a_write_is_all_or_nothing(self):
        atl_store.write("x/y.txt", "one")
        with mock.patch.object(atl_store._win, "replace", side_effect=OSError("disk")):
            with self.assertRaises(OSError):
                atl_store.write("x/y.txt", "two")
        self.assertEqual(atl_store.read("x/y.txt"), "one")


class Reconcile(Sandbox):
    def test_overlapping_filters_count_each_item_once(self):
        a, b, c3 = (issue(k, iso("2026-12-16T11:00")) for k in ("CUD-1", "CUD-2", "CUD-3"))
        a["in"], b["in"], c3["in"] = ("A",), ("A", "B"), ("B",)
        self.jira.issues = {i["key"]: i for i in (a, b, c3)}
        flts = [{"id": "fa", "value": "FILTER_A", "type": "jira", "active": True}, {"id": "fb", "value": "FILTER_B", "type": "jira", "active": True}]
        remote, selected = atl_reconcile.jira_remote(object(), self.conf, flts)
        n = atl_reconcile.counts({k: [] for k in remote}, remote, selected, [])
        self.assertEqual((n["discovered"], n["sum_of_filters"], n["by_filter"]), (3, 4, {"fa": 2, "fb": 2}))
        self.assertEqual(sorted(remote["CUD-2"]["filters"]), ["fa", "fb"])

    def test_children_of_what_a_filter_selects_are_listed_at_any_depth_in_the_configured_projects(self):
        self.jira.issues = {"CUD-1": issue("CUD-1", iso("2026-12-16T11:00")), "CUD-2": issue("CUD-2", iso("2026-12-16T11:00"), parent="CUD-1"),
                            "CUD-3": issue("CUD-3", iso("2026-12-16T11:00"), parent="CUD-2")}
        flts = [{"id": "f", "value": "key in (CUD-1)", "type": "jira", "active": True}]
        remote, _ = atl_reconcile.jira_remote(object(), self.conf, flts)
        self.assertEqual(sorted(remote), ["CUD-1", "CUD-2", "CUD-3"])

    def test_each_gap_gets_its_own_flag(self):
        remote = {k: {"updated": "u1", "parent": None, "filters": ["f"]} for k in ("NEW", "OLD", "STALE", "WAIT", "LOOSE", "SKIP", "BAD")}
        index = {k: {"updated": "u1"} for k in ("STALE", "WAIT", "LOOSE", "SKIP", "BAD")}
        index["STALE"]["updated"] = "u0"
        state = {"pending": {"jira": {"WAIT": {}}}, "jira": {"failed": {"BAD": "403"}}}
        conf = {"jira_skip": ["SKIP"]}
        with mock.patch.object(atl_updates, "card_of", lambda key, idx, conf, extra=None: "a-card" if key in ("STALE", "WAIT", "SKIP", "BAD") else None):
            flags, gone = atl_reconcile.classify_jira(remote, {"OLD", "VANISHED"}, index, state, conf)
        self.assertEqual(flags["NEW"], ["never_discovered"])
        self.assertEqual(flags["OLD"], ["not_fetched"])
        self.assertEqual(flags["STALE"], ["stale"])
        self.assertEqual(flags["WAIT"], ["awaiting_digest"])
        self.assertEqual(flags["LOOSE"], ["unmapped"])
        self.assertEqual(flags["SKIP"], ["excluded"])
        self.assertEqual(flags["BAD"], ["failed"])
        self.assertEqual(gone, ["VANISHED"])   # known before, absent now: flagged, never deleted

    def test_a_new_item_no_card_owns_is_unmapped_and_one_a_card_owns_is_not(self):
        remote = {"CUD-1": {"updated": "u", "parent": None, "filters": ["f"]}, "CUD-2": {"updated": "u", "parent": None, "filters": ["f"]}}
        index = {k: {"updated": "u"} for k in remote}
        with mock.patch.object(atl_updates, "card_of", lambda key, idx, conf, extra=None: "pricing" if key == "CUD-2" else None):
            flags, _ = atl_reconcile.classify_jira(remote, set(), index, {}, {})
        self.assertEqual((flags["CUD-1"], flags["CUD-2"]), (["unmapped"], []))

    def conf_flags(self, remote, index, digests_owner=None, state=None, conf=None):
        owners = digests_owner or {}
        with mock.patch.object(atl_reconcile.atl_compare, "page_owners", lambda d: owners), mock.patch.object(atl_reconcile.atl_compare, "ours", lambda: set()), \
                mock.patch.object(atl_reconcile.atl_updates, "roadmap_terms", lambda: {}), mock.patch.object(atl_reconcile.atl_store, "read", lambda rel: "text"):
            return atl_reconcile.classify_confluence(remote, set(), index, state or {}, conf or {}, {})

    def test_a_page_in_the_mirror_at_an_old_version_is_stale_even_when_a_digest_holds_the_new_one(self):
        """Present is not current: the mirror copy must be brought up to date, whatever the digest holds."""
        remote = {"7": {"title": "Spec", "version": 2, "filters": ["f"], "comment_sig": "", "attachment_sig": ""}}
        flags, _, _ = self.conf_flags(remote, {"7": {"version": 1, "kind": "empty", "title": "Spec"}}, {"7": ("DOC-1", 2)})
        self.assertEqual(flags["7"], ["stale"])
        flags, _, _ = self.conf_flags(remote, {"7": {"version": 2, "kind": "empty", "title": "Spec"}}, {"7": ("DOC-1", 2)})
        self.assertEqual(flags["7"], [])

    def test_a_comment_or_attachment_change_with_the_same_page_version_is_stale_on_its_own(self):
        remote = {"7": {"title": "Spec", "version": 2, "filters": ["f"], "comment_sig": "c2", "attachment_sig": "a1"}}
        index = {"7": {"version": 2, "kind": "empty", "title": "Spec", "comment_sig": "c1", "attachment_sig": "a1"}}
        flags, _, _ = self.conf_flags(remote, index)
        self.assertEqual(flags["7"], ["stale_comments"])
        index["7"].update(comment_sig="c2", attachment_sig="")
        flags, _, _ = self.conf_flags(remote, index)
        self.assertEqual(flags["7"], ["stale_attachments"])

    def test_a_page_mirrored_before_fingerprints_existed_is_refreshed_once_if_it_has_comments_and_left_alone_if_it_has_none(self):
        index = {"7": {"version": 2, "kind": "empty", "title": "Spec"}}   # no stored fingerprints
        flags, _, _ = self.conf_flags({"7": {"title": "Spec", "version": 2, "filters": ["f"], "comment_sig": "c1", "attachment_sig": ""}}, index)
        self.assertEqual(flags["7"], ["stale_comments"])
        flags, _, _ = self.conf_flags({"7": {"title": "Spec", "version": 2, "filters": ["f"], "comment_sig": "", "attachment_sig": ""}}, index)
        self.assertEqual(flags["7"], [])

    def test_a_jira_issue_whose_comment_or_attachment_count_moved_is_stale_even_if_updated_did_not(self):
        remote = {"CUD-1": {"updated": "u", "parent": None, "filters": ["f"], "comments": 3, "attachments": 1}}
        index = {"CUD-1": {"updated": "u", "comments": 2, "attachments": 1}}
        with mock.patch.object(atl_updates, "card_of", lambda *a, **k: "card"):
            flags, _ = atl_reconcile.classify_jira(remote, set(), index, {}, {})
        self.assertEqual(flags["CUD-1"], ["stale_comments"])

    def test_a_page_the_space_search_cannot_fully_list_is_a_named_gap_not_endless_staleness(self):
        remote = {"7": {"title": "Spec", "version": 2, "filters": ["f"], "comment_sig": "c-search", "attachment_sig": ""}}
        index = {"7": {"version": 2, "kind": "empty", "title": "Spec", "comment_sig": "c-page-listing", "attachment_sig": ""}}
        owners = {}
        with mock.patch.object(atl_reconcile.atl_compare, "page_owners", lambda d: owners), mock.patch.object(atl_reconcile.atl_compare, "ours", lambda: set()), \
                mock.patch.object(atl_reconcile.atl_updates, "roadmap_terms", lambda: {}), mock.patch.object(atl_reconcile.atl_store, "read", lambda rel: "text"):
            flags, _, _ = atl_reconcile.classify_confluence(remote, set(), index, {}, {}, {}, known_gap={"7"})
        self.assertEqual(flags["7"], ["search_gap"])

    def test_pages_outside_the_filters_are_listed_and_never_marked_for_fetching(self):
        flags, _, _ = self.conf_flags({"9": {"title": "Elsewhere", "version": 1, "filters": [], "comment_sig": "", "attachment_sig": ""}}, {})
        self.assertEqual(flags["9"], ["outside_filters"])

    def test_a_title_with_the_word_template_is_no_longer_excluded_unless_the_owner_lists_it(self):
        """The blanket rule hid real content ('E-mail templates', 'Email template - Approach...'); only an explicit skip_titles entry excludes now."""
        remote = {"1": {"title": "E-mail templates", "version": 1, "filters": ["f"], "comment_sig": "", "attachment_sig": ""}}
        flags, _, reasons = self.conf_flags(remote, {})
        self.assertEqual((flags["1"], reasons), (["never_discovered"], {}))

    def test_every_exclusion_says_why(self):
        remote = {"1": {"title": "Internal notes", "version": 1, "filters": ["f"], "comment_sig": "", "attachment_sig": ""},
                  "2": {"title": "Owner page", "version": 1, "filters": ["f"], "comment_sig": "", "attachment_sig": ""}}
        with mock.patch.object(atl_reconcile.atl_compare, "page_owners", lambda d: {}), mock.patch.object(atl_reconcile.atl_compare, "ours", lambda: {"2"}), \
                mock.patch.object(atl_reconcile.atl_updates, "roadmap_terms", lambda: {}), mock.patch.object(atl_reconcile.atl_store, "read", lambda rel: "text"):
            flags, _, reasons = atl_reconcile.classify_confluence(remote, set(), {}, {}, {"skip_titles": ["internal"]}, {})
        self.assertEqual((flags["1"], reasons["1"]), (["excluded"], "title contains skip_titles 'internal'"))
        self.assertEqual(reasons["2"], "published from Mantis (the owner's own page)")

    def test_the_summary_reports_inventory_freshness_and_digestion_separately_and_says_what_is_not_covered(self):
        inv = {"at": "2026-12-16T17:00", "scope": {"jira_projects": ["CUD"], "confluence_spaces": ["CUD"]},
               "jira": {"complete": True, "this_run": {"fetch": True, "new": 2, "refresh": 3, "fetched": 4},
                        "counts": {"discovered": 10, "fetched": 10, "current": 7, "stale": 1, "awaiting_digest": 3, "unmapped": 2, "by_filter": {"f": 10}, "sum_of_filters": 10}}}
        text = "\n".join(atl_reconcile.summary_lines(inv))
        for needle in ("Inventory: complete", "Freshness: current 7; stale body 1", "Digestion: awaiting approval 3", "1 still open", "Attachment CONTENT is not covered", "files are never downloaded or read"):
            self.assertIn(needle, text)

    def test_an_incomplete_listing_is_reported_incomplete_and_the_earlier_inventory_is_kept(self):
        atl_store.write(atl_reconcile.INVENTORY, json.dumps({"jira": {"complete": True, "seen": {"CUD-1": "u"}, "counts": {}, "lists": {}}}))
        def capped(*a, **k):
            raise atl_jira.SearchIncomplete("stopped at 3000")
        with mock.patch.object(atl_reconcile, "jira_remote", capped), mock.patch.object(atl_reconcile, "confluence_remote", capped), \
                mock.patch.object(atl_client, "connect", lambda typ: mock.Mock(calls=1)), mock.patch.object(atl_reconcile.atl_compare, "load_digests", lambda: {}):
            inv = atl_reconcile.run(self.conf, log=lambda *a: None)
        self.assertFalse(inv["jira"]["complete"])
        self.assertEqual(inv["jira"]["seen"], {"CUD-1": "u"})
        self.assertIn("INCOMPLETE", "\n".join(atl_reconcile.summary_lines(inv)))

    def test_the_list_is_paged_and_names_what_each_item_is(self):
        keys = [f"CUD-{n}" for n in range(1, 61)]
        inv = {"jira": {"lists": {"unmapped": keys}, "titles": {"CUD-1": "First"}}}
        first = atl_reconcile.list_lines(inv, "unmapped", "jira", 1)
        self.assertEqual((len(first), first[0].endswith("page 1 of 3")), (26, True))
        self.assertIn("CUD-1  First", first[1])
        self.assertEqual(len(atl_reconcile.list_lines(inv, "unmapped", "jira", 3)), 11)
        self.assertEqual(atl_reconcile.list_lines(inv, "failed"), ["Nothing flagged 'failed'."])


class ConfluenceChanges(Sandbox):
    """check_confluence with Confluence replaced: the body, the comments and the attachments are read separately."""
    def setUp(self):
        super().setUp()
        self.fetched, self.pages, self.touch = [], {}, []
        self.digest_owner = {}
        self.base_meta = {"title": "Spec", "space": "CUD", "version": 2, "when": "2026-12-10", "by": "A", "path": [], "labels": [], "links": {},
                          "comments": [{"by": "B", "when": "2026-12-01", "text": "first"}], "attachments": [], "comment_sig": "c1", "attachment_sig": ""}
        self.meta = dict(self.base_meta)
        au = atl_updates

        def search(c, cql, expand="version"):
            if "type = comment" in cql:
                if self.fail_comment_search:
                    raise atl_jira.SearchIncomplete("comment search stalled")
                return [{"id": "k1", "container": {"type": "page", "id": "7"}}] if "comment" in self.touch else []
            if "type = attachment" in cql:
                return [{"id": "a1", "container": {"type": "page", "id": "7"}}] if "attachment" in self.touch else []
            if "lastmodified >" in cql:
                return [dict(p) for p in self.pages.get("window", [])]
            return [dict(p) for p in self.pages.get("all", [])]
        self.fail_comment_search = False

        def fetch(c, pid):
            self.fetched.append(pid)
            return "<p>b</p>", "body " * 60, dict(self.meta)
        for target, name, fn in ((au, "_search", search), (au.atl_confluence, "fetch", fetch), (au.atl_compare, "load_digests", lambda: {}),
                                 (au.atl_compare, "ours", lambda: set()), (au.atl_compare, "page_owners", lambda d: self.digest_owner),
                                 (au, "roadmap_terms", lambda: {}), (au.atl_confluence, "body_at", lambda c, pid, v: "old body")):
            p = mock.patch.object(target, name, fn)
            p.start()
            self.addCleanup(p.stop)
        atl_store.save_index("confluence", {"7": {"title": "Spec", "version": 2, "kind": "content", "root": "tree", "comment_sig": "c1", "attachment_sig": "", "comments": 1, "attachments": 0}})
        atl_store.write("confluence/pages/7.md", "# Spec\nAttachments: none\n**B, 2026-12-01:** first\n")
        self.flts = [{"id": "tree", "value": "219416883", "type": "confluence", "active": True, "last_run": "2026-12-16T10:00"}]
        self.conf.update(scope={"jira_projects": ["CUD"], "confluence_spaces": ["CUD"]})

    def run_check(self, flts=None, **kw):
        return atl_updates.check_confluence(object(), self.conf, flts or self.flts, {"confluence": {}, "base": {}, "pending": {}}, lambda *a: None, cutoff="2026-12-16T12:00", **kw)

    def add_reply(self):
        self.meta["comments"] = self.base_meta["comments"] + [{"by": "C", "when": "2026-12-15", "text": "a reply nobody saw"}]
        self.meta["comment_sig"] = "c2"
        self.touch = ["comment"]

    def test_a_new_comment_on_a_digested_page_with_the_same_version_is_found_and_queued(self):
        self.digest_owner = {"7": ("DOC-1", 2)}
        self.add_reply()
        (pid, row), = self.run_check()
        self.assertEqual((pid, row["kind"], row["kinds"], row["held"]), ("7", "changed", ["comments"], 2))
        self.assertIn("a reply nobody saw", atl_store.read("diffs/7.md"))
        self.assertEqual(atl_store.load_index("confluence")["7"]["comment_sig"], "c2")

    def test_a_new_comment_on_a_page_nobody_digested_refreshes_the_mirror_and_queues_nothing(self):
        self.add_reply()
        self.assertEqual(self.run_check(), [])
        self.assertIn("a reply nobody saw", atl_store.read("confluence/pages/7.md"))

    def test_a_new_attachment_with_the_same_page_version_is_found_by_its_own_search(self):
        self.digest_owner = {"7": ("DOC-1", 2)}
        self.meta["attachments"] = [{"name": "design.png", "type": "image/png", "size": 2048}]
        self.meta["attachment_sig"] = "a1"
        self.touch = ["attachment"]
        (pid, row), = self.run_check()
        self.assertEqual((row["kinds"], "design.png" in atl_store.read("diffs/7.md")), (["attachments"], True))

    def test_reconcile_refreshes_a_named_page_at_its_current_version_when_only_its_comments_differ(self):
        """The fault the first baseline showed: pages named by reconcile were skipped as 'already mirrored at this version', so 145 stayed stale."""
        self.pages["window"] = []
        self.pages["by_id"] = [{"id": "7", "title": "Spec", "version": {"number": 2}}]
        self.add_reply()
        self.touch = []
        real = atl_updates._search
        with mock.patch.object(atl_updates, "_search", lambda c, cql, expand="version": [{"id": "7", "title": "Spec", "version": {"number": 2}}] if cql.startswith("id in") else real(c, cql, expand)):
            self.run_check(only_ids={"7": "tree"})
        self.assertEqual(self.fetched, ["7"])
        self.assertEqual(atl_store.load_index("confluence")["7"]["comment_sig"], "c2")

    def test_a_search_gap_page_is_read_from_its_own_listing_in_the_daily_run(self):
        """The space search never shows this page's new reply, so the daily run reads the page itself (the page ids come from the last reconcile)."""
        atl_store.write("inventory.json", json.dumps({"confluence": {"lists": {"search_gap": ["7"]}}}))
        self.digest_owner = {"7": ("DOC-1", 2)}
        self.add_reply()
        self.touch = []   # the comment search returns nothing
        (pid, row), = self.run_check()
        self.assertEqual((pid, row["kinds"]), ("7", ["comments"]))

    def test_a_page_whose_comments_did_not_change_is_not_fetched_again(self):
        self.touch = []
        self.assertEqual(self.run_check(), [])
        self.assertEqual(self.fetched, [])

    def test_a_failed_comment_search_makes_the_run_incomplete_and_nothing_is_called_checked(self):
        self.fail_comment_search = True
        atl_client.save_config({"scope": self.conf["scope"], "filters": [dict(self.flts[0], type="confluence")]})
        with mock.patch.object(atl_client, "connect", lambda typ: mock.Mock(calls=1)), mock.patch.object(atl_updates, "check_jira", lambda *a, **k: []):
            atl_updates.check({"scope": self.conf["scope"], "filters": [dict(self.flts[0])]}, log=lambda *a: None)
        st = atl_updates.load_state()
        self.assertFalse(st["confluence"]["status"]["complete"])
        text = "\n".join(atl_updates.coverage_lines(st))
        self.assertIn("INCOMPLETE", text)
        self.assertIn("not established", text)

    def test_the_space_wide_filter_and_the_subtree_filter_fetch_a_page_once_and_it_belongs_to_the_subtree(self):
        self.pages["window"] = [{"id": "8", "title": "New page", "version": {"number": 1}}]
        self.meta.update(title="New page", version=1, comments=[], comment_sig="")
        wide = {"id": "cud-all", "value": 'space = "CUD"', "type": "confluence", "active": True, "last_run": "2026-12-16T10:00"}
        found = self.run_check([wide, self.flts[0]])     # the wide one is listed first on purpose
        self.assertEqual(self.fetched, ["8"])
        self.assertEqual(atl_store.load_index("confluence")["8"]["root"], "tree")
        self.assertEqual([k for k, _ in found], ["8"])

    def test_a_space_wide_filter_that_never_ran_takes_pages_the_mirror_lacks_whatever_their_age(self):
        self.pages["all"] = [{"id": "9", "title": "Old page", "version": {"number": 4}}, {"id": "7", "title": "Spec", "version": {"number": 2}}]
        self.meta.update(title="Old page", version=4, comments=[], comment_sig="")
        wide = {"id": "cud-all", "value": 'space = "CUD"', "type": "confluence", "active": True, "last_run": ""}
        self.run_check([wide])
        self.assertEqual(self.fetched, ["9"])      # 7 is mirrored at its current version: not fetched again


class ConfluenceInventory(Sandbox):
    def test_the_space_listing_carries_each_pages_comment_and_attachment_fingerprints_and_its_filters(self):
        def search(c, cql, expand="version"):
            if "type = comment" in cql:
                return [{"id": "k1", "version": {"number": 1}, "container": {"type": "page", "id": "7"}}, {"id": "k2", "version": {"number": 1}, "container": {"type": "whiteboard", "id": "9"}}]
            if "type = attachment" in cql:
                return [{"id": "a1", "version": {"number": 2}, "container": {"type": "comment", "id": "k1"}}]
            if "ancestor" in cql:
                return [{"id": "7"}]
            return [{"id": "7", "title": "Spec", "version": {"number": 3, "when": "2026-12-01T10:00:00Z"}}, {"id": "8", "title": "Other", "version": {"number": 1}}]
        with mock.patch.object(atl_updates, "_search", search):
            remote, selected = atl_reconcile.confluence_remote(object(), self.conf, [{"id": "tree", "value": "123", "type": "confluence"}])
        self.assertEqual(selected, {"tree": ["7"]})
        self.assertEqual(remote["7"]["filters"], ["tree"])
        self.assertEqual(remote["8"]["filters"], [])                 # in the space, under no filter
        self.assertTrue(remote["7"]["comment_sig"])                  # a comment on the page
        self.assertEqual((remote["7"]["attachment_sig"], remote["8"]["comment_sig"]), ("", ""))   # an attachment on a comment, and a comment on a whiteboard, are not page items


class AdditionalScope(Sandbox):
    def test_a_filter_that_selects_a_root_issue_lists_it_with_its_children_and_nothing_else(self):
        root = issue("DOTEAZLE-1", iso("2026-12-16T11:00"))
        kid = issue("CUD-5", iso("2026-12-16T11:00"), parent="DOTEAZLE-1")
        other = issue("CUD-6", iso("2026-12-16T11:00"))
        for i, member in ((root, ("R",)), (kid, ()), (other, ("X",))):
            i["in"] = member
        self.jira.issues = {i["key"]: i for i in (root, kid, other)}
        remote, _ = atl_reconcile.jira_remote(object(), self.conf, [{"id": "r", "value": "FILTER_R", "type": "jira", "active": True}])
        self.assertEqual(sorted(remote), ["CUD-5", "DOTEAZLE-1"])


class ConfluenceWorld:
    """A digested page (DOC-1 holds page 111 at version 3), outside every active tree, mirrored at version 3. 2026-12-29 bug hunt (H2, H3)."""
    PID = "111"

    def __init__(self, stack, comment_hit=True, search_gap=False, new_comment=True):
        from atlassian import atl_compare, atl_confluence
        d = Path(stack.enter_context(tempfile.TemporaryDirectory()))
        self.calls, pid = [], self.PID
        stack.enter_context(mock.patch.object(atl_store, "MIRROR", d / "mirror"))
        stack.enter_context(mock.patch.object(atl_client, "CONFIG", d / "atlassian.json"))
        stack.enter_context(mock.patch.object(atl_compare, "load_digests", lambda: {"MANTIS-DOC-0001": {"page_id": pid, "page_version": 3}}))
        stack.enter_context(mock.patch.object(atl_compare, "ours", lambda: {}))
        stack.enter_context(mock.patch.object(atl_updates, "roadmap_terms", lambda: {}))
        atl_store.save_index("confluence", {pid: {"title": "Spec", "version": 3, "root": "elsewhere", "kind": "content"}})
        atl_store.write(f"confluence/pages/{pid}.md", "# Spec\n\n---\n\nOld body line\n")
        if search_gap:
            atl_store.write("inventory.json", json.dumps({"confluence": {"lists": {"search_gap": [pid]}}}))
        self.comment_hit, self.new_comment = comment_hit, new_comment

        def search(c, path, params):
            cql = params["cql"]
            self.calls.append(cql)
            if cql.startswith("type = comment") and self.comment_hit:
                return [{"id": "c9", "container": {"type": "page", "id": pid}}]
            if cql.startswith("id in (") and "lastmodified" in cql:
                return [{"id": pid, "title": "Spec", "version": {"number": 4}}]   # the body really moved to version 4
            return []
        stack.enter_context(mock.patch.object(atl_confluence, "_all", search))

        def fetch(c, p):
            comments = [{"by": "X", "when": "2026-12-28", "text": "A new comment"}] if self.new_comment else []
            meta = {"title": "Spec", "space": "S", "version": 4, "when": "2026-12-28", "by": "X", "path": [], "labels": [],
                    "comments": comments, "attachments": [], "comment_sig": "", "attachment_sig": "", "read_at": None, "links": {}}
            return "", "New body line that matters\n", meta
        stack.enter_context(mock.patch.object(atl_confluence, "fetch", fetch))
        stack.enter_context(mock.patch.object(atl_confluence, "body_at", lambda c, p, n: "Old body line\n"))
        self.conf = {"scope": {"confluence_spaces": ["S"]}}
        self.flts = [{"id": "tree", "label": "T", "type": "confluence", "value": "999", "active": True, "last_run": "2026-12-27T10:00"}]

    def run(self):
        s = atl_updates.load_state()
        found = atl_updates.check_confluence(mock.Mock(), self.conf, self.flts, s, log=lambda *a: None, cutoff="2026-12-28T10:00",
                                             persist=lambda rows: (atl_updates.queue(s, "confluence", rows), atl_updates.save_state(s)))
        return found, s


class TouchedDigestedPage(unittest.TestCase):
    """H2: a digested page reached through the comment search or the search_gap list was handled at the index's old version, so a body edit
    was mirrored but never diffed or queued."""

    def test_comment_plus_body_edit_on_digested_page_outside_filters(self):
        with ExitStack() as st:
            w = ConfluenceWorld(st)
            found, s = w.run()
            row = dict(found).get(w.PID)
            self.assertIsNotNone(row, "no row queued at all")
            self.assertIn("New body line", atl_store.read(f"diffs/{w.PID}.md"), "the body change from version 3 to 4 is not in the diff")
            self.assertEqual((row["held"], row["version"]), (3, 4))

    def test_search_gap_page_body_edit_without_new_comment(self):
        with ExitStack() as st:
            w = ConfluenceWorld(st, comment_hit=False, search_gap=True, new_comment=False)
            found, s = w.run()
            self.assertIn(w.PID, dict(found), "body edit 3->4 of a digested search_gap page was not queued, but the mirror moved to version 4")
            self.assertIn("New body line", atl_store.read(f"diffs/{w.PID}.md"))


class CommentsAcrossTwoFetches(unittest.TestCase):
    """H3: comments were worked out against the previous fetch, so a second fetch before the card pass replaced the first comment in the diff."""

    def test_first_new_comment_still_in_packet_after_a_second_fetch(self):
        from atlassian import atl_confluence
        with ExitStack() as st:
            w = ConfluenceWorld(st)
            comments = [{"by": "X", "when": "2026-12-27", "text": "First comment: launch moves to March"}]

            def fetch(c, pid):   # body unchanged at version 3; only comments move
                meta = {"title": "Spec", "space": "S", "version": 3, "when": "2026-12-20", "by": "X", "path": [], "labels": [],
                        "comments": list(comments), "attachments": [], "comment_sig": str(len(comments)), "attachment_sig": "", "read_at": None, "links": {}}
                return "", "Old body line\n", meta
            st.enter_context(mock.patch.object(atl_confluence, "fetch", fetch))
            w.run()
            comments.append({"by": "Y", "when": "2026-12-28", "text": "Second comment: agreed"})
            found, s = w.run()
            diff = atl_store.read(f"diffs/{w.PID}.md")
            self.assertIn("launch moves to March", diff, "the first, still undigested comment is no longer in what the card pass sees")
            self.assertIn("Second comment", diff)

    def test_after_a_digest_the_next_comment_starts_from_the_digested_page(self):
        from atlassian import atl_confluence
        with ExitStack() as st:
            w = ConfluenceWorld(st)
            comments = [{"by": "X", "when": "2026-12-27", "text": "First comment"}]

            def fetch(c, pid):
                meta = {"title": "Spec", "space": "S", "version": 3, "when": "2026-12-20", "by": "X", "path": [], "labels": [],
                        "comments": list(comments), "attachments": [], "comment_sig": str(len(comments)), "attachment_sig": "", "read_at": None, "links": {}}
                return "", "Old body line\n", meta
            st.enter_context(mock.patch.object(atl_confluence, "fetch", fetch))
            w.run()
            atl_updates.mark_digested([w.PID])
            comments.append({"by": "Y", "when": "2026-12-28", "text": "Second comment"})
            w.run()
            diff = atl_store.read(f"diffs/{w.PID}.md")
            self.assertIn("Second comment", diff)
            self.assertNotIn("First comment", diff, "a comment already digested is shown again")


def _always_failing_world(stack):
    T = "2026-12-28T09:00:00.000+0000"

    def issue(key):
        return {"key": key, "fields": {"summary": "S " + key, "status": {"name": "Open"}, "issuetype": {"name": "Story"}, "parent": None,
                                       "updated": T, "components": [], "description": "x", "issuelinks": [], "attachment": [],
                                       "comment": {"comments": [], "total": 0}}}

    def comments(c, i):
        if i["key"] == "P-2":
            raise atl_client.AtlassianError("403 forbidden")
    d = Path(stack.enter_context(tempfile.TemporaryDirectory()))
    for target, name, value in ((atl_store, "MIRROR", d / "mirror"), (atl_client, "CONFIG", d / "atlassian.json"),
                                (atl_jira, "search", lambda c, jql, f, limit=3000, strict=False: [issue("P-1"), issue("P-2")]),
                                (atl_jira, "full_comments", comments), (atl_jira, "field_map", lambda c: {}),
                                (atl_jira, "remote_pages", lambda c, k: []),
                                (atl_updates, "card_of", lambda key, index, conf, extra=None: None),
                                (atl_updates, "check_confluence", lambda *a, **k: []),
                                (atl_client, "connect", lambda typ: mock.Mock(calls=0))):
        stack.enter_context(mock.patch.object(target, name, value))
    atl_client.save_config({"filters": [{"id": "a", "label": "A", "type": "jira", "value": "project = P", "active": True, "last_run": "", "last_counts": {}}]})


class AlwaysFailing(unittest.TestCase):
    """S1 (2026-12-29 bug hunt): one item that fails every run kept its product incomplete for good, so the window only grew. Now an item that
    failed 3 runs in a row is stuck: it no longer holds the checkpoint, is named on every run, and is still retried."""

    def test_checkpoint_moves_eventually(self):
        with ExitStack() as st:
            _always_failing_world(st)
            runs = []
            for _ in range(5):
                atl_updates.check(atl_client.load_config(), log=lambda *a: None)
                s = atl_updates.load_state()
                runs.append((atl_client.load_config()["filters"][0]["last_run"], s["jira"]["status"]["complete"]))
            self.assertTrue(any(lr for lr, _ in runs), f"five runs, one always-failing item: the checkpoint never moved {runs}")
            self.assertEqual([c for _, c in runs][:2], [False, False], "a new failure still holds the checkpoint")
            s = atl_updates.load_state()
            self.assertIn("P-2", s["jira"]["status"].get("stuck", {}), "the stuck item is named, not hidden")
            self.assertTrue(any("P-2" in line for line in atl_updates.coverage_lines(s)))
            self.assertIn("P-2", s["jira"]["failed"], "it is still tried every run")
            from pullkit import brief
            self.assertEqual(brief.per_source(s, [])["jira"]["run"]["stuck"], ["P-2"], "Sources and Today get the stuck item")

    def test_an_item_that_reads_again_is_no_longer_stuck(self):
        with ExitStack() as st:
            _always_failing_world(st)
            for _ in range(3):
                atl_updates.check(atl_client.load_config(), log=lambda *a: None)
            with mock.patch.object(atl_jira, "full_comments", lambda c, i: None):
                atl_updates.check(atl_client.load_config(), log=lambda *a: None)
            s = atl_updates.load_state()
            self.assertEqual(s["jira"].get("failing", {}), {})
            self.assertFalse(s["jira"]["status"].get("stuck"))
            self.assertTrue(s["jira"]["status"]["complete"])
            self.assertIn("P-2", atl_store.load_index("jira"))


if __name__ == "__main__":
    unittest.main()
