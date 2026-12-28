"""Core files stay current (tools/corefresh.py): flags on dependency changes, source and workflow changes included, review clears them.
A temporary repository stands in; nothing real is read or written."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, os, tempfile, unittest
from pathlib import Path

import corefresh


def put(root, rel, text="x"):
    p = Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    return p


class Fresh(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        put(self.root, "README.md", "readme")
        put(self.root, "requirements.txt", "markdown")
        put(self.root, "docs/rules/workflow/README.md", "index")
        put(self.root, "docs/rules/workflow/pull.md", "pull")
        put(self.root, "docs/system/SETUP.md", "setup")
        put(self.root, "tools/site_config/layout.json", json.dumps({"tabs": [{"id": "today", "label": "Today"}, {"id": "hid", "label": "H", "visible": False}]}))
        put(self.root, "tools/jobs.py", 'JOBS = {\n    "rebuild": {"label": "Rebuild"},\n    "pull": {"label": "Pull"},\n}\n')
        put(self.root, "mantis/01_sources/DOC-1/a.pdf", "pdf")
        put(self.root, "docs/system/CORE_FILES.json", json.dumps({"core_files": [
            {"file": "README.md", "depends_on": ["fact:site_pages", "fact:job_types", "fact:source_types", "file:requirements.txt"]},
            {"file": "docs/rules/workflow/README.md", "depends_on": ["names:docs/rules/workflow/*.md"]},
            {"file": "docs/system/SETUP.md", "depends_on": ["file:requirements.txt"]},
            {"file": "docs/rules/MANTIS_CORE.md", "depends_on": ["file:README.md"]},
        ]}))

    def check(self, day="2026-11-20"):
        return corefresh.check(self.root, day)

    def test_the_first_run_records_the_present_state_and_flags_nothing(self):
        s = self.check()
        self.assertEqual(s["open"], {})
        self.assertEqual(set(s["reviewed"]), {"README.md", "docs/rules/workflow/README.md", "docs/system/SETUP.md"})

    def test_a_core_file_not_written_yet_is_not_tracked_until_it_exists(self):
        self.assertNotIn("docs/rules/MANTIS_CORE.md", self.check()["reviewed"])
        put(self.root, "docs/rules/MANTIS_CORE.md", "core")
        s = self.check()
        self.assertIn("docs/rules/MANTIS_CORE.md", s["reviewed"])
        self.assertEqual(s["open"], {})

    def test_an_unchanged_repository_stays_clean_on_every_run(self):
        self.check()
        self.assertEqual(self.check("2026-11-25")["open"], {})

    def test_a_new_site_page_flags_the_readme_and_names_the_page(self):
        self.check()
        put(self.root, "tools/site_config/layout.json", json.dumps({"tabs": [{"id": "today", "label": "Today"}, {"id": "growth", "label": "Growth"}]}))
        o = self.check()["open"]
        self.assertEqual(set(o), {"README.md"})
        self.assertIn("added growth:Growth", " ".join(o["README.md"]["changed"].values()))

    def test_a_hidden_tab_is_not_a_site_page(self):
        self.assertEqual(corefresh._fact(self.root, "site_pages"), ["today:Today"])

    def test_a_new_job_flags_the_readme(self):
        self.check()
        put(self.root, "tools/jobs.py", 'JOBS = {\n    "rebuild": {"label": "Rebuild"},\n    "pull": {"label": "Pull"},\n    "handover": {"label": "H"},\n}\n')
        self.assertIn("added handover", " ".join(self.check()["open"]["README.md"]["changed"].values()))

    def test_a_new_source_type_flags_the_readme_but_a_new_file_of_a_known_type_does_not(self):
        self.check()
        put(self.root, "mantis/01_sources/DOC-2/b.pdf", "another pdf")
        self.assertEqual(self.check()["open"], {})
        put(self.root, "mantis/01_sources/DOC-3/c.xlsx", "sheet")
        self.assertIn("added .xlsx", " ".join(self.check()["open"]["README.md"]["changed"].values()))

    def test_a_new_workflow_file_flags_the_workflow_index_without_any_build(self):
        self.check()
        put(self.root, "docs/rules/workflow/rampup.md", "new")
        o = self.check()["open"]
        self.assertEqual(set(o), {"docs/rules/workflow/README.md"})
        self.assertIn("added docs/rules/workflow/rampup.md", " ".join(o["docs/rules/workflow/README.md"]["changed"].values()))

    def test_editing_a_workflow_files_content_does_not_flag_the_index(self):
        self.check()
        put(self.root, "docs/rules/workflow/pull.md", "pull, edited")
        self.assertEqual(self.check()["open"], {})

    def test_a_shared_dependency_flags_every_file_that_names_it(self):
        self.check()
        put(self.root, "requirements.txt", "markdown\nmarkdownify")
        self.assertEqual(set(self.check()["open"]), {"README.md", "docs/system/SETUP.md"})

    def test_a_flag_keeps_the_day_it_first_appeared(self):
        self.check("2026-11-20")
        put(self.root, "requirements.txt", "changed")
        self.check("2026-11-21")
        put(self.root, "requirements.txt", "changed again")
        self.assertEqual(self.check("2026-11-25")["open"]["docs/system/SETUP.md"]["since"], "2026-11-21")

    def test_review_clears_the_flag_and_records_the_new_state(self):
        self.check()
        put(self.root, "requirements.txt", "changed")
        self.check()
        corefresh.review("docs/system/SETUP.md", self.root, "2026-11-22")
        s = self.check("2026-11-22")
        self.assertNotIn("docs/system/SETUP.md", s["open"])
        self.assertIn("README.md", s["open"])   # reviewing one file leaves the others flagged

    def test_a_flag_comes_back_when_a_dependency_changes_again_after_review(self):
        self.check()
        corefresh.review("docs/system/SETUP.md", self.root)
        put(self.root, "requirements.txt", "again")
        self.assertIn("docs/system/SETUP.md", self.check()["open"])

    def test_review_of_a_file_that_is_not_a_core_file_is_refused(self):
        with self.assertRaises(KeyError):
            corefresh.review("notes.md", self.root)

    def test_a_missing_dependency_is_flagged_not_a_crash(self):
        self.check()
        (self.root / "requirements.txt").unlink()
        self.assertIn("is gone", " ".join(self.check()["open"]["docs/system/SETUP.md"]["changed"].values()))

    def test_the_check_never_edits_a_core_file_and_writes_only_its_state(self):
        before = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.check()
        put(self.root, "requirements.txt", "changed")
        before[self.root / "requirements.txt"] = (self.root / "requirements.txt").read_bytes()
        self.check()
        after = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file() and p.name != "core_review.json"}
        self.assertEqual(before, {p: b for p, b in after.items() if p in before})

    def test_a_local_list_adds_instance_files(self):
        put(self.root, "CLAUDE.local.md", "local")
        put(self.root, "mantis/config/core_files.local.json", json.dumps({"core_files": [{"file": "CLAUDE.local.md", "depends_on": ["fact:job_types"]}]}))
        self.check()
        put(self.root, "tools/jobs.py", 'JOBS = {\n    "rebuild": {"label": "R"},\n}\n')
        self.assertIn("CLAUDE.local.md", self.check()["open"])

    def test_health_lines_show_the_age_and_the_evidence(self):
        self.check("2026-11-20")
        put(self.root, "requirements.txt", "changed")
        self.check("2026-11-20")
        lines = corefresh.problems(self.root, "2026-11-30")
        text = " ".join(m for _, m in lines)
        self.assertIn("open 10 days", text)
        self.assertIn("requirements.txt changed", text)
        self.assertIn("look at it, not that it is wrong", text)
        self.assertTrue(any(lvl == "warn" for lvl, _ in lines))   # a week old

    def test_a_young_flag_is_information_not_a_warning(self):
        self.check("2026-11-20")
        put(self.root, "requirements.txt", "changed")
        self.check("2026-11-20")
        self.assertTrue(all(lvl == "info" for lvl, _ in corefresh.problems(self.root, "2026-11-21") if "needs review" in _))

    def test_the_monthly_prompt_appears_when_nothing_was_reviewed_for_thirty_days(self):
        self.check("2026-10-01")
        self.assertTrue(any("Monthly review is due" in m for _, m in corefresh.problems(self.root, "2026-11-20")))
        self.assertFalse(any("Monthly review is due" in m for _, m in corefresh.problems(self.root, "2026-10-20")))

    def test_an_unreadable_list_is_skipped_not_fatal(self):
        put(self.root, "mantis/config/core_files.local.json", "{not json")
        self.assertIn("README.md", self.check()["reviewed"])


class ContentOfFiles(unittest.TestCase):
    """The files: kind: an edit to an existing workflow file flags the core files that depend on it, and names the file (the owner, 2026-11-20:
    a rule change can make the core stale). The older names: kind still does not flag an edit."""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for name in ("pull", "day", "ingest"):
            put(self.root, f"docs/rules/workflow/{name}.md", f"rules of {name}")
        put(self.root, "README.md", "readme")
        put(self.root, "docs/rules/workflow/README.md", "index")
        put(self.root, "docs/rules/MANTIS_CORE.md", "core")
        put(self.root, "docs/system/OTHER.md", "other")
        put(self.root, "docs/system/CORE_FILES.json", json.dumps({"core_files": [
            {"file": "docs/rules/workflow/README.md", "depends_on": ["files:docs/rules/workflow/*.md"]},
            {"file": "docs/rules/MANTIS_CORE.md", "depends_on": ["files:docs/rules/workflow/*.md", "file:README.md"]},
            {"file": "docs/system/OTHER.md", "depends_on": ["names:docs/rules/workflow/*.md"]},
        ]}))
        corefresh.check(self.root, "2026-11-20")

    def flagged(self):
        return set(corefresh.load(self.root).get("open", {}))

    def why(self, f):
        return " ".join(corefresh.load(self.root)["open"][f]["changed"].values())

    def test_editing_an_existing_workflow_file_flags_the_files_that_depend_on_its_content_and_names_it(self):
        put(self.root, "docs/rules/workflow/pull.md", "rules of pull, now changed")
        corefresh.check(self.root, "2026-11-20")
        self.assertEqual(self.flagged(), {"docs/rules/workflow/README.md", "docs/rules/MANTIS_CORE.md"})
        self.assertIn("edited docs/rules/workflow/pull.md", self.why("docs/rules/workflow/README.md"))

    def test_the_names_kind_still_does_not_flag_an_edit(self):
        put(self.root, "docs/rules/workflow/pull.md", "changed")
        corefresh.check(self.root, "2026-11-20")
        self.assertNotIn("docs/system/OTHER.md", self.flagged())

    def test_adding_and_removing_a_workflow_file_is_named_too(self):
        put(self.root, "docs/rules/workflow/rampup.md", "new")
        corefresh.check(self.root, "2026-11-20")
        self.assertIn("added docs/rules/workflow/rampup.md", self.why("docs/rules/workflow/README.md"))
        os.remove(self.root / "docs/rules/workflow/day.md")
        corefresh.check(self.root, "2026-11-20")
        self.assertIn("removed docs/rules/workflow/day.md", self.why("docs/rules/workflow/README.md"))

    def test_one_flag_names_every_kind_of_change_at_once(self):
        put(self.root, "docs/rules/workflow/pull.md", "changed")
        put(self.root, "docs/rules/workflow/rampup.md", "new")
        os.remove(self.root / "docs/rules/workflow/day.md")
        corefresh.check(self.root, "2026-11-20")
        text = self.why("docs/rules/workflow/README.md")
        for part in ("edited docs/rules/workflow/pull.md", "added docs/rules/workflow/rampup.md", "removed docs/rules/workflow/day.md"):
            self.assertIn(part, text)

    def test_an_edit_that_is_put_back_clears_the_flag_by_itself(self):
        put(self.root, "docs/rules/workflow/pull.md", "changed")
        corefresh.check(self.root, "2026-11-20")
        self.assertTrue(self.flagged())
        put(self.root, "docs/rules/workflow/pull.md", "rules of pull")
        corefresh.check(self.root, "2026-11-21")
        self.assertEqual(self.flagged(), set())

    def test_an_unrelated_file_flags_nothing(self):
        put(self.root, "docs/rules/OUTPUTS_GUIDE.md", "not a workflow file")
        put(self.root, "docs/system/OTHER.md", "edited, but it is only a core file")
        corefresh.check(self.root, "2026-11-20")
        self.assertEqual(self.flagged(), set())

    def test_a_core_file_that_also_names_another_dependency_is_flagged_for_either(self):
        put(self.root, "README.md", "readme, changed")
        corefresh.check(self.root, "2026-11-20")
        self.assertEqual(self.flagged(), {"docs/rules/MANTIS_CORE.md"})

    def test_reviewing_records_the_edit_so_only_the_next_change_flags(self):
        put(self.root, "docs/rules/workflow/pull.md", "changed")
        corefresh.check(self.root, "2026-11-20")
        corefresh.review("docs/rules/workflow/README.md", self.root, "2026-11-21")
        corefresh.review("docs/rules/MANTIS_CORE.md", self.root, "2026-11-21")
        self.assertEqual(self.flagged(), set())
        put(self.root, "docs/rules/workflow/pull.md", "changed again")
        corefresh.check(self.root, "2026-11-22")
        self.assertEqual(self.flagged(), {"docs/rules/workflow/README.md", "docs/rules/MANTIS_CORE.md"})

    def test_a_file_that_cannot_be_read_is_recorded_not_a_crash(self):
        sha, items, _ = corefresh.measure(self.root, "files:docs/rules/workflow/*.md")
        self.assertEqual(len(items), 3)
        self.assertTrue(all("@" in i for i in items))


if __name__ == "__main__":
    unittest.main()
