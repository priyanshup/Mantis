"""Status and health views for Today, Sources and System health (review B3, B4, B9): per-source pull facts, the health rows the owner acts on,
the live protection facts and the weekly reconcile's last run. Temporary folders and synthetic data only; nothing calls Jira or Confluence."""
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from pullkit import brief   # noqa: E402
from checks import protect_status       # noqa: E402
import reconcile_weekly     # noqa: E402
from sitebuild import site_app             # noqa: E402


def state(jira_keys=(), conf_keys=(), jira_status=None, conf_status=None, jira_err=None):
    s = {"pending": {"jira": {k: {} for k in jira_keys}, "confluence": {k: {} for k in conf_keys}},
         "jira": {"last_fetch": "2026-12-17T12:28"}, "confluence": {"last_fetch": "2026-12-17T12:28"}}
    if jira_status:
        s["jira"]["status"] = jira_status
    if conf_status:
        s["confluence"]["status"] = conf_status
    if jira_err:
        s["jira"]["last_error"] = jira_err
    return s


class PerSourceTests(unittest.TestCase):
    def test_waiting_excludes_tickets_no_card_owns(self):
        out = brief.per_source(state(["A-1", "A-2", "A-3"], ["p1", "p2"]), ["A-2", "A-3", "B-9"])
        self.assertEqual(out["jira"]["waiting"], 1)
        self.assertEqual(out["jira"]["unmapped"], 2)   # B-9 is not queued, so it is not counted
        self.assertEqual(out["confluence"]["waiting"], 2)
        self.assertEqual(out["confluence"]["unmapped"], 0)

    def test_incomplete_run_is_reported_with_reason_and_checkpoint_kept(self):
        st = {"at": "2026-12-18T09:00", "complete": False, "reason": "search capped at 1000", "found": 4}
        out = brief.per_source(state(jira_status=st, jira_err={"at": "2026-12-18T09:00", "message": "capped"}), [])
        self.assertFalse(out["jira"]["run"]["complete"])
        self.assertEqual(out["jira"]["run"]["reason"], "search capped at 1000")
        self.assertEqual(out["jira"]["last_ok"], "2026-12-17T12:28")
        self.assertEqual(out["jira"]["error"]["message"], "capped")

    def test_no_run_recorded_and_reconcile(self):
        out = brief.per_source(state(), [], {"state": "ok", "last_ok": "2026-12-21T13:25:54"})
        self.assertIsNone(out["confluence"]["run"])
        self.assertEqual(out["jira"]["verified"], "2026-12-21T13:25:54")
        self.assertEqual(brief.per_source(state(), [], None)["jira"]["verified"], "")


class ReconcileStatusTests(unittest.TestCase):
    def test_none_before_first_run_and_last_ok_after(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "reconcile-weekly.json"
            with mock.patch.object(reconcile_weekly, "STATUS", p):
                self.assertIsNone(reconcile_weekly.site_status())
                p.write_text(json.dumps({"state": "failed", "last_end": "2026-12-22T10:00", "last_ok": "2026-12-14T10:00", "summary": "jira incomplete"}), encoding="utf-8")
                s = reconcile_weekly.site_status()
        self.assertEqual(s["state"], "failed")
        self.assertEqual(s["last_ok"], "2026-12-14T10:00")


class ProtectionTests(unittest.TestCase):
    def test_guard_newest_run_wins(self):
        st = {"quick": {"ran_at": "2026-12-23T10:12:00", "failed": ["rule tests"], "checks": [{"name": "rule tests", "ok": False, "detail": "2 failed"}, {"name": "x", "ok": True}]},
              "full": {"ran_at": "2026-12-22T09:00:00", "failed": [], "checks": [{"name": "x", "ok": True}]}}
        g = protect_status.guard_part(st, 36)
        self.assertEqual(g["level"], "quick")
        self.assertEqual(g["failed"], ["rule tests"])
        self.assertEqual(g["checks"], 2)
        self.assertEqual(g["full_at"], "2026-12-22T09:00:00")
        self.assertIn("2 failed", g["detail"])
        self.assertIsNone(protect_status.guard_part({}, 36))

    def test_vault_count_and_drill(self):
        self.assertEqual(protect_status.vault_part("")["missing"], 0)
        self.assertEqual(protect_status.vault_part("12 source file(s) have no second copy")["missing"], 12)
        self.assertIsNone(protect_status.vault_part("The source vault's list cannot be read (x)")["missing"])   # unknown, never "all fine"
        d = protect_status.drill_part({"when": "2026-12-15T11:00:00", "drill": {"passed": False, "unresolved": ["a", "b"], "digests_with_a_source": 9}})
        self.assertEqual((d["passed"], d["unresolved"], d["digests"]), (False, 2, 9))
        self.assertIsNone(protect_status.drill_part(None))

    def test_a_manual_drill_record_is_read_not_reported_failed(self):
        """M16: the hand-written record of a manual drill (kind, result, details.passed; no "drill" key) showed as "Failed, 0 digests"."""
        manual = {"when": "2026-12-23T19:29:58", "kind": "Manual restore drill", "result": "passed: every object rehashed clean",
                  "details": {"passed": True}}
        d = protect_status.drill_part(manual)
        self.assertTrue(d["passed"])
        self.assertTrue(d["manual"])
        self.assertIn("rehashed clean", d["summary"])
        failed = protect_status.drill_part({**manual, "result": "failed: 2 objects differ", "details": {}})
        self.assertEqual((failed["passed"], failed["manual"]), (False, True))
        self.assertIn("error", protect_status.drill_part({"when": "2026-12-23T19:29:58", "something": 1}))   # unknown: unread, never Failed
        d = protect_status.drill_part({"when": "x", "drill": {"passed": False, "left_out": ["mantis/tasks/tasks.json"]}})
        self.assertEqual(d["left_out"], 1)   # L31: a copy that left a file out

    def test_a_part_that_fails_says_so(self):
        broken = mock.MagicMock()
        broken.load.side_effect = RuntimeError("guard.json is locked")
        with mock.patch.dict(sys.modules, {"guard": broken}):
            out = protect_status.collect()
        self.assertIn("guard.json is locked", out["guard"]["error"])


def write_health(d, items, unverified=()):
    p = Path(d) / "health.json"
    p.write_text(json.dumps({"date": "2026-12-24", "items": items, "unverified": list(unverified)}), encoding="utf-8")
    return p


FRESH = "Needs review: a dependency changed"


class HealthViewTests(unittest.TestCase):
    def view(self, items, unverified=()):
        with tempfile.TemporaryDirectory() as d:
            return site_app.health_view(write_health(d, items, unverified))

    def test_dependency_findings_become_one_row_with_each_item_in_details(self):
        items = [{"area": FRESH, "level": "todo", "key": f"freshness:output:user-stories/p/0{i}-save-as-draft.md", "link": "", "label": f"user-stories/p/0{i}-save-as-draft.md",
                  "deps": ["Distributor-led promotions"], "kind": "output",
                  "msg": f"user-stories/p/0{i}-save-as-draft.md depends on Distributor-led promotions (content changed (fingerprint a to b)), which changed. `python tools/freshness.py review x`"} for i in range(3)]
        v = self.view(items)
        self.assertEqual(len(v["act"]), 1)
        row = v["act"][0]
        self.assertEqual(row["n"], 3)
        self.assertTrue(row["text"].startswith("Recheck 3 cards and pages"))
        self.assertEqual(row["items"][0]["text"], "Save as draft (depends on Distributor-led promotions)")
        self.assertIn("freshness.py", row["detail"])   # the command stays behind Details

    def test_engine_and_live_areas_are_kept_apart(self):
        items = [{"area": "Core files", "level": "warn", "msg": "AGENTS.md needs review (open 10 days): file:docs/rules/MANTIS_CORE.md changed. python tools/corefresh.py review AGENTS.md"},
                 {"area": "Core files", "level": "warn", "msg": "CLAUDE.md needs review (open 2 days): x"},
                 {"area": FRESH, "level": "todo", "key": "freshness:backlog:MANTIS-IMP-111", "msg": "MANTIS-IMP-111 Safety net depends on file:tools/guard.py (file:tools/guard.py changed (None lines before, None now)), which changed."},
                 {"area": "Safety net", "level": "warn", "msg": "Current: quick checks failed"},
                 {"area": "Backup", "level": "warn", "msg": "There is no backup of your data yet."},
                 {"area": "Inbox", "level": "warn", "msg": "a.xlsx (file to ingest) waiting 8 day(s)."},
                 {"area": "Inbox", "level": "todo", "msg": "b.csv (file to ingest) waiting 2 day(s)."}]
        v = self.view(items)
        self.assertEqual([r["text"] for r in v["act"]], ["2 files wait in the inbox for the next pull."])
        self.assertEqual(v["act"][0]["go"], "#sources")
        eng = {r["area"]: r for r in v["engine"]}
        self.assertEqual(eng["Core files"]["n"], 2)
        self.assertEqual([i["text"] for i in eng["Core files"]["items"]], ["AGENTS.md", "CLAUDE.md"])   # each core document once
        self.assertIn("engine plan entr", eng[FRESH]["text"])
        all_text = json.dumps(v)
        self.assertNotIn("Current: quick checks failed", all_text)   # safety net and backups are shown live, not twice
        self.assertNotIn("no backup of your data", all_text)

    def test_visible_lines_carry_no_paths_ids_or_commands(self):
        items = [{"area": "Wording", "level": "warn", "msg": "2 place(s) still use a word the owner corrected: mantis/knowledge/x.md:4 \"Gizmo\" (means Acme Gadget). Run `python tools/answered.py stale`."},
                 {"area": "Cards", "level": "info", "msg": "2 document(s) are linked to no card (see map/cards.md)."},
                 {"area": "Evaluation", "level": "info", "msg": "Last run 2026-12-17T14:49: 102 pass, 7 fail. python tools/evaluate.py compare"},
                 {"area": "Digests", "level": "info", "msg": "20 tags are shared by 8 or more small digests (most: 'promotions', 28)."},
                 {"area": "Registers", "level": "warn", "msg": "3 register problem(s); digests cite entries that do not exist: MANTIS-GAP-0001. Run `python tools/entry.py check`."}]
        v = self.view(items)
        for g in ("act", "later", "engine"):
            for r in v[g]:
                self.assertNotRegex(r["text"], r"python|tools/|mantis/|map/|MANTIS-|`|\(see|None lines|\(most\.?$", r["text"])
                self.assertTrue(r["text"].endswith("."), r["text"])
        texts = [r["text"] for g in ("act", "later", "engine") for r in v[g]]
        self.assertIn("2 documents are linked to no card.", texts)
        self.assertIn("Last run 17 Dec 14:49: 102 pass, 7 fail.", texts)
        self.assertIn("20 tags are shared by 8 or more small digests.", texts)

    def test_a_message_keeps_its_own_case(self):
        v = self.view([{"area": "Settings", "level": "warn", "msg": "acme Portal settings cannot be read."}])   # a name written lower case on purpose
        self.assertEqual(v["act"][0]["text"], "acme Portal settings cannot be read.")

    def test_unverified_findings_are_said_and_a_missing_report_is_an_error(self):
        v = self.view([], unverified=[{"area": "Cards", "msg": "x", "last_seen": "2026-12-20"}])
        self.assertEqual(v["unverified"], 1)
        self.assertIn("not known to be fixed", v["engine"][0]["text"])
        missing = site_app.health_view(Path(tempfile.gettempdir()) / "no-such-health-report.json")
        self.assertIn("error", missing)
        self.assertEqual(missing["act"], [])


class MaintainEvidenceTests(unittest.TestCase):
    def test_none_lines_noise_is_dropped(self):
        import maintain
        self.assertEqual(maintain._evidence("file:tools/guard.py changed (None lines before, None now)"), "")
        self.assertEqual(maintain._evidence("content changed (fingerprint a to b)"), "content changed (fingerprint a to b)")


class SkipLinkTests(unittest.TestCase):
    def test_skip_link_is_first_and_its_target_is_focusable(self):
        with mock.patch.object(site_app, "_layout", return_value="{}"):
            html = site_app.page_app("now")
        body = html.split("<body>", 1)[1].lstrip()
        self.assertTrue(body.startswith('<a class="skip-link" href="#main" data-act="skip-main">'))
        self.assertIn('<main id="main" tabindex="-1"', html)


if __name__ == "__main__":
    unittest.main()
