"""The Library and People pages: one view switch, independent filters, no row decorated with "Not assessed", honest action labels."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import re, unittest
from pathlib import Path

from pagebuild.library import doc_row, page_library

JS = Path(__file__).resolve().parent.parent / "site_assets" / "pages" / "js"


def item(**kw):
    base = {"kind": "Epic", "title": "Bulk stock upload", "href": "epics.html#x", "status": "in-jira", "updated": "2026-10-09", "where": "Bulk stock upload", "file": "outputs/epics/a.md"}
    return {**base, **kw}


class Library(unittest.TestCase):
    def test_rows_do_not_carry_a_verdict_when_nothing_is_flagged(self):
        row = doc_row(item(), {})
        self.assertNotIn("Not assessed", row)
        self.assertNotIn("Not flagged", row)
        self.assertNotIn("May need review</span>", row.split("<div class=\"lib-open\">")[0])

    def test_a_flagged_row_shows_the_warning_and_says_it_is_not_proof(self):
        row = doc_row(item(), {"outputs/epics/a.md": {"why": "The card changed"}})
        head, rest = row.split("<div class=\"lib-open\">")
        self.assertIn("May need review", head)
        self.assertIn('data-rev="review"', row)
        self.assertIn("not proof the content is wrong", rest)

    def test_no_flag_does_not_claim_the_content_is_current(self):
        self.assertIn("does not prove it is current", doc_row(item(), {}))

    def test_internal_documentation_is_kept_apart_from_deliverables(self):
        row = doc_row(item(kind="Knowledge doc", file="outputs/x.md", where=""), {})
        self.assertIn('data-cat="internal"', row)
        self.assertIn("Notes and prep", row)   # the owner's own notes; documents about Mantis itself are a third group (test_pages_b7)
        self.assertIn('data-cat="deliverable"', doc_row(item(), {}))

    def test_the_page_has_one_view_switch_and_independent_filters(self):
        html = page_library([item(), item(kind="Knowledge doc", title="Notes", where="", file="outputs/n.md", status="")], "now")
        self.assertEqual(re.findall(r'<div class="chips" id="f-lib"[^>]*>(.*?)</div>', html, re.S)[0].count("<button"), 3)
        for key in ("type", "feat", "pub", "rev"):
            self.assertIn(f'data-f="{key}"', html)
        self.assertIn('id="diagrams"', html)
        self.assertIn('id="decisions"', html)
        self.assertNotIn("Publication status and freshness are separate", html)


class OwnerFacts(unittest.TestCase):
    """M7 step 4 (2026-12-29): the owner's own stated facts (knowledge/user_knowledge.md) were on no site page. The Library lists them as one
    document under Notes and prep, opened as its own page."""

    def test_library_lists_owner_facts(self):
        import tempfile
        from unittest import mock
        from pagebuild import loaders
        with tempfile.TemporaryDirectory() as d:
            m = Path(d)
            (m / "knowledge").mkdir()
            (m / "knowledge" / "user_knowledge.md").write_text("# User Knowledge Register\n\nIntro.\n\n## A fact\n\n- **Fact:** the owner said so.\n", encoding="utf-8")
            with mock.patch.object(loaders, "M", m):
                items = loaders.library_items([], [])
        own = [it for it in items if it["file"] == "knowledge/user_knowledge.md"]
        self.assertEqual(len(own), 1, items)
        self.assertEqual(own[0]["href"], "pages/user-knowledge.html")
        self.assertIn("the owner said so", own[0]["md"])
        html = page_library(own, "now")
        self.assertIn("Owner-stated facts", html)
        self.assertIn('data-cat="internal"', html)
        from pagebuild.library import page_single
        self.assertNotIn("edit-btn", page_single(own[0], "now"), "the owner edits this file by hand, with approval; the site offers no Edit")

    def test_no_file_no_row(self):
        import tempfile
        from unittest import mock
        from pagebuild import loaders
        with tempfile.TemporaryDirectory() as d, mock.patch.object(loaders, "M", Path(d)):
            self.assertEqual(loaders.library_items([], []), [])


class People(unittest.TestCase):
    def test_follow_up_actions_are_named_for_what_they_do(self):
        js = (JS / "people-follow.js").read_text(encoding="utf-8") + (JS / "people-brief.js").read_text(encoding="utf-8")
        for label in ("Mark discussed today", "Mark done", "Remove follow-up"):
            self.assertIn(label, js)
        self.assertNotIn("Raised today", js)

    def test_the_panel_has_the_three_sections_and_truthful_labels(self):
        js = (JS / "drawer.js").read_text(encoding="utf-8")
        for title in ("Open follow-ups", "Meetings", "Profile"):
            self.assertIn(f'sec("{title}"', js)
        self.assertIn("No model is called and nothing is sent", js)
        self.assertIn("starts a Claude job", js)


if __name__ == "__main__":
    unittest.main()
