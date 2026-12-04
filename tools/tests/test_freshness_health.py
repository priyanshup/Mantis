"""Freshness findings on Health (maintain.freshness_health), the session-start line and the Health group rows.

tools/freshness.py is stubbed with a fake module on sys.modules; no real mantis/ state is read or written."""
import sys, types, unittest
from pathlib import Path
from unittest import mock

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))
import healthstate as hs
import maintain

AREA = maintain.FRESH_AREA


def finding(item="card:alpha", label="Alpha card", deps=1, link="card.html?c=alpha"):
    return {"key": f"freshness:{item}", "item": item, "label": label, "kind": "card", "reason": "Its source moved to a new version.",
            "changed": [{"dep": f"dep{n}", "label": f"Source {n}", "evidence": f"version {n + 1}", "link": "x.html"} for n in range(deps)],
            "link": link}


def fake(check=None, problems=None, boom=None):
    m = types.ModuleType("freshness")
    def _check(root=None, today=None):
        if boom:
            raise boom
        return check
    m.check = _check
    m.problems = lambda root=None: problems or []
    return m


def run_health(mod):
    """Collect the items one report() pass would add from the freshness check."""
    items, unver = [], set()
    add = lambda lvl, area, msg, key=None, **extra: items.append({"level": lvl, "area": area, "msg": msg, **({"key": key} if key else {}), **extra})
    def skipped(area, msg):
        add("info", area, msg)
        unver.add(area)
    saved = sys.modules.get("freshness")
    if mod is None:
        sys.modules["freshness"] = None   # import raises ImportError
    else:
        sys.modules["freshness"] = mod
    try:
        maintain.freshness_health(add, skipped)
    finally:
        if saved is None:
            sys.modules.pop("freshness", None)
        else:
            sys.modules["freshness"] = saved
    return items, unver


class HealthItemTests(unittest.TestCase):
    def test_finding_becomes_item_with_key_link_evidence_and_command(self):
        items, unver = run_health(fake({"findings": [finding(deps=2)], "gaps": [], "baselined": 0, "checked": 5}))
        self.assertEqual(unver, set())
        self.assertEqual(len(items), 1)
        it = items[0]
        self.assertEqual((it["area"], it["key"], it["link"]), (AREA, "freshness:card:alpha", "card.html?c=alpha"))
        for text in ("Alpha card", "Source 0", "version 1", "Source 1", "Its source moved", "card.html?c=alpha",
                     "python tools/freshness.py review card:alpha no_change|updated"):
            self.assertIn(text, it["msg"])
        self.assertNotIn("\n", it["msg"])

    def test_two_changed_dependencies_stay_one_item(self):
        items, _ = run_health(fake({"findings": [finding(deps=3)], "gaps": []}))
        self.assertEqual(len(items), 1)

    def test_gaps_give_one_info_line_not_per_item_alerts(self):
        items, _ = run_health(fake({"findings": [], "gaps": ["a", "b", "c"]}))
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["level"], "info")
        self.assertIn("3 dependency gap(s) in freshness tracking", items[0]["msg"])
        self.assertIn("Not every relationship is tracked", items[0]["msg"])
        none, _ = run_health(fake({"findings": [], "gaps": []}))
        self.assertEqual(none, [])

    def test_gap_count_change_keeps_one_identity(self):
        a, _ = run_health(fake({"findings": [], "gaps": ["a"]}))
        b, _ = run_health(fake({"findings": [], "gaps": ["a", "b", "c"]}))
        self.assertEqual(hs.identity(a[0]), hs.identity(b[0]))


class ReconcileTests(unittest.TestCase):
    def reconcile(self, prev, mod, day):
        items, unver = run_health(mod)
        return hs.reconcile(prev, items, unver, day)

    def test_absent_after_a_run_that_checked_moves_to_history(self):
        s1, _ = self.reconcile(None, fake({"findings": [finding()], "gaps": []}), "2026-12-01")
        s2, sp = self.reconcile(s1, fake({"findings": [], "gaps": []}), "2026-12-02")
        self.assertEqual(len(sp["resolved"]), 1)
        self.assertEqual(s2["findings"][f"{AREA}|freshness:card:alpha"]["status"], "resolved")

    def test_still_returned_stays_current_once(self):
        s1, _ = self.reconcile(None, fake({"findings": [finding()], "gaps": []}), "2026-12-01")
        s2, sp = self.reconcile(s1, fake({"findings": [finding(deps=2)], "gaps": []}), "2026-12-02")
        self.assertEqual((len(sp["current"]), sp["resolved"]), (1, []))
        self.assertEqual(s2["findings"][f"{AREA}|freshness:card:alpha"]["first_seen"], "2026-12-01")

    def test_check_that_raises_leaves_it_unverified_not_resolved(self):
        s1, _ = self.reconcile(None, fake({"findings": [finding()], "gaps": []}), "2026-12-01")
        s2, sp = self.reconcile(s1, fake(boom=RuntimeError("state unreadable")), "2026-12-02")
        self.assertEqual(sp["resolved"], [])
        rec = s2["findings"][f"{AREA}|freshness:card:alpha"]
        self.assertEqual((rec["status"], rec["last_seen"]), ("unverified", "2026-12-01"))

    def test_missing_module_leaves_it_unverified_not_resolved(self):
        s1, _ = self.reconcile(None, fake({"findings": [finding()], "gaps": []}), "2026-12-01")
        items, unver = run_health(None)
        self.assertEqual(unver, {AREA})
        self.assertIn("skipped", items[0]["msg"])
        s2, sp = hs.reconcile(s1, items, unver, "2026-12-02")
        self.assertEqual((sp["resolved"], len(sp["unverified"])), ([], 1))


class SessionLineTests(unittest.TestCase):
    """The hook is a script that runs on import, so its freshness block is executed on its own."""
    @staticmethod
    def block():
        src = (TOOLS / "session_start.py").read_text(encoding="utf-8")
        a = src.index("try:   # items whose dependency changed")
        b = src.index("try:   # every skill goes through SkillSpector")
        return src[a:b]

    def run_block(self, mod):
        notes = []
        saved = sys.modules.get("freshness")
        sys.modules["freshness"] = mod
        try:
            exec(self.block(), {"sys": sys, "ROOT": TOOLS.parent, "notes": notes})
        finally:
            if saved is None:
                sys.modules.pop("freshness", None)
            else:
                sys.modules["freshness"] = saved
        return notes

    def test_line_with_findings(self):
        notes = self.run_block(fake(problems=[("info", "2 items may be out of date: a; b. python tools/freshness.py status")]))
        self.assertEqual(len(notes), 1)
        self.assertIn("2 items may be out of date", notes[0])
        self.assertIn("python tools/freshness.py status", notes[0])
        self.assertIn("Tell the owner in one line", notes[0])

    def test_no_line_without_findings(self):
        self.assertEqual(self.run_block(fake(problems=[])), [])

    def test_never_raises_when_missing_or_broken(self):
        self.assertEqual(self.run_block(None), [])
        bad = fake()
        bad.problems = mock.Mock(side_effect=RuntimeError("boom"))
        self.assertEqual(self.run_block(bad), [])


class GroupRowTests(unittest.TestCase):
    def test_item_with_link_shows_in_needs_group(self):
        import json, tempfile
        import site_app
        items, _ = run_health(fake({"findings": [finding()], "gaps": ["g"]}))
        with tempfile.TemporaryDirectory() as d:
            m = Path(d)
            (m / "knowledge" / "map").mkdir(parents=True)
            (m / "knowledge" / "map" / "health.json").write_text(json.dumps({"items": items}), encoding="utf-8")
            with mock.patch.object(site_app, "M", m):
                groups = site_app.health_groups_json()
        self.assertEqual([g["group"] for g in groups], ["needs", "quality"])   # the gap note is readable too, but not urgent
        row = groups[0]["items"][0]
        self.assertEqual(row["link"], "card.html?c=alpha")
        self.assertTrue(row["text"].startswith("Alpha card depends on Source 0"))
        self.assertIn("freshness.py review", row["detail"])


if __name__ == "__main__":
    unittest.main()
