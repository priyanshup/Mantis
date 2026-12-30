"""guard_browser: the sideways-scroll pass covers every built page, and document code blocks scroll inside their own box (bug hunt 2026-12-29: M22, L34)."""
import sys, tempfile, unittest
from pathlib import Path

TOOLS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(TOOLS))


class EveryPageIsChecked(unittest.TestCase):
    def test_all_pages_lists_every_html_page_not_one_per_type(self):
        import guard_browser
        with tempfile.TemporaryDirectory() as d:
            site = Path(d)
            for rel in ("index.html", "people.html", "pages/a.html", "pages/b.html", "pages/c.html", "features/x.html", "features/y.html"):
                (site / rel).parent.mkdir(parents=True, exist_ok=True)
                (site / rel).write_text("<html></html>", encoding="utf-8")
            (site / "pages" / "notes.txt").write_text("x", encoding="utf-8")
            old, guard_browser.SITE = guard_browser.SITE, site
            try:
                pages = guard_browser.all_pages()
            finally:
                guard_browser.SITE = old
        self.assertEqual(pages, ["features/x.html", "features/y.html", "index.html", "pages/a.html", "pages/b.html", "pages/c.html", "people.html"])

    def test_a_page_that_scrolls_sideways_is_a_problem_at_either_width(self):
        import guard_browser
        ok = {"errors": [], "failed": False, "blank": False, "overflow": 0, "contrast": 0, "small": 0, "tiny": 0, "worst": []}
        wide = dict(ok, overflow=4462)
        problems = guard_browser.judge({"overflow:pages/a.html|desktop": wide, "overflow:pages/b.html|phone": ok}, {})
        self.assertEqual(problems, ["overflow:pages/a.html|desktop: scrolls sideways by 4462px"])


class CodeBlocksStayInTheirBox(unittest.TestCase):
    def test_document_pre_scrolls_inside_its_box(self):
        css = (TOOLS / "site_assets" / "pages" / "css" / "common.css").read_text(encoding="utf-8")
        rule = [ln for ln in css.splitlines() if ".doc pre" in ln]
        self.assertTrue(rule, "no .doc pre rule: long code lines run off the page")
        self.assertIn("overflow-x: auto", rule[0])
        self.assertIn("max-width: 100%", rule[0])


if __name__ == "__main__":
    unittest.main()
