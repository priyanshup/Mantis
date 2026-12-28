"""Content-page fixes from the 2026-12-23 review (B7): one question count per label, the Evidence table, the tab name, document images,
Library's engine documents apart, the skip link, the small-text browser check and the two search boxes. Synthetic input only."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import base64, re, tempfile, unittest
from pathlib import Path
from unittest import mock

T = Path(__file__).resolve().parent.parent
SLUG = "test-feature"
Q = {"kind": "gap", "status": "Open"}
LISTED = {**Q, "id": "TEST-GAP-1", "topic": "Listed by the card", "features": [SLUG, "other"]}
SOLE = {**Q, "id": "TEST-GAP-2", "topic": "Only this card uses its source", "features": [SLUG]}
SHARED = {**Q, "id": "TEST-GAP-3", "topic": "Through a shared source", "features": [SLUG, "other"]}


class QuestionCounts(unittest.TestCase):
    """The tab badge, the Overview, the Questions tab and Evidence all lead with the same "linked to this card" number; shared ones are named apart."""
    QS = [LISTED, SOLE, SHARED]

    def test_counts_line_leads_with_the_tabs_number_and_never_adds_the_shared_ones(self):
        from pagebuild.glance import counts_line
        self.assertEqual(counts_line(3, 14, 36), "17 linked to this card (3 listed by the card, 14 through its own sources) · 36 more only through shared sources")
        self.assertEqual(counts_line(0, 1, 17), "1 linked to this card, none listed by the card itself · 17 more only through shared sources")
        self.assertEqual(counts_line(0, 0, 17), "17 only through shared sources")
        self.assertNotIn("53", counts_line(3, 14, 36))   # the three scopes are never summed into one number

    def test_overview_and_evidence_use_the_same_number(self):
        from pagebuild.glance import evidence, glance
        f = {"slug": SLUG, "open_gaps": ["TEST-GAP-1"], "docs": [], "new_docs": [], "status_note": ""}
        ov, ev = glance(f, "In build", self.QS), evidence(f, self.QS)
        self.assertIn('<a href="#questions">2 linked to this card</a>, 1 of them listed by the card itself', ov)
        self.assertIn("2 linked to this card (1 listed by the card, 1 through its own sources)", ev)
        self.assertIn("1 more only through shared sources", ev)
        self.assertNotIn("Unresolved", ov)   # the list holds answered-looking items too; the label no longer claims they are all unresolved

    def test_questions_tab_folds_shared_ones_apart_even_when_the_card_has_none(self):
        from pagebuild import feature
        html = feature.questions_html([SHARED], "../", SLUG, [])
        self.assertIn("Only through shared sources (1)", html)
        self.assertIn("None linked to this card itself.", html)
        self.assertIn("1 only through shared sources", html)
        self.assertNotIn("Not waiting on others", html.split("<details")[0])   # the shared one is not listed as the card's own

    def test_split_questions_matches_the_scopes(self):
        from pagebuild import feature
        with mock.patch.object(feature, "feature_questions", return_value=self.QS):
            mine, shared = feature.split_questions(SLUG, ["TEST-GAP-1"])
        self.assertEqual([o["id"] for o in mine], ["TEST-GAP-1", "TEST-GAP-2"])
        self.assertEqual([o["id"] for o in shared], ["TEST-GAP-3"])


class EvidenceTable(unittest.TestCase):
    MD = ("## In one paragraph\nx\n\n<!-- GENERATED -->\n## Sources (auto)\n\n| Added | Type | Title | In short |\n|---|---|---|---|\n"
          "| 2026-12-01 | Business | A_very_long_file_name_without_spaces | Summary |\n")

    def test_the_sources_table_carries_its_own_class(self):
        from pagebuild.feature import sources_tab
        self.assertIn('<div class="tbl tbl-src"><table>', sources_tab(self.MD))
        self.assertIn('class="empty"', sources_tab("## In one paragraph\nx\n"))

    def test_the_css_fits_the_table_and_stacks_it_on_a_phone(self):
        css = (T / "site_assets" / "pages" / "css" / "feature-topic.css").read_text(encoding="utf-8")
        self.assertIn(".tbl-src td:nth-child(3), .tbl-src td:nth-child(4) { overflow-wrap: anywhere; }", css)
        self.assertRegex(css, r"@media \(max-width: 640px\) \{\s*\.tbl-src table, \.tbl-src tbody, \.tbl-src tr \{ display: block; \}")

    def test_the_rail_points_to_the_tab_by_its_name(self):
        from pagebuild import feature
        src = (T / "pagebuild" / "feature.py").read_text(encoding="utf-8")
        self.assertIn('confluence_pages(f["docs"], f["title"], tab="Evidence")', src)   # the feature page's tab is Evidence; a topic's is Sources
        self.assertEqual(feature.confluence_pages.__defaults__[-1], "Sources")


class DocumentImages(unittest.TestCase):
    def test_a_documents_own_picture_is_inlined_and_nothing_else_is_read(self):
        from pagebuild import library
        with tempfile.TemporaryDirectory() as d:
            m = Path(d) / "mantis"
            (m / "outputs" / "confluence" / "doc-images").mkdir(parents=True)
            (m / "outputs" / "confluence" / "doc-images" / "a.png").write_bytes(b"\x89PNG fake")
            (m / "secret.png").write_bytes(b"outside")
            html = ('<p><img alt="A" src="doc-images/a.png" /></p><img src="../../secret.png"><img src="https://x/y.png">'
                    '<img src="/diagrams/d.png"><img src="doc-images/missing.png">')
            with mock.patch.object(library, "M", m):
                out = library.inline_images(html, "outputs/confluence/doc.md")
        self.assertIn('src="data:image/png;base64,' + base64.b64encode(b"\x89PNG fake").decode() + '"', out)
        self.assertIn('src="../../secret.png"', out)   # outside mantis/outputs: left alone, not read
        self.assertIn('src="https://x/y.png"', out)
        self.assertIn('src="/diagrams/d.png"', out)
        self.assertIn('src="doc-images/missing.png"', out)
        self.assertEqual(library.inline_images(html, ""), html)


class LibraryEngineDocs(unittest.TestCase):
    def item(self, **kw):
        return {**{"kind": "Epic", "title": "T", "href": "x.html", "status": "", "updated": "", "where": "", "file": "outputs/epics/a.md"}, **kw}

    def test_engine_documents_are_recognised(self):
        from pagebuild.loaders import is_engine_doc
        self.assertTrue(is_engine_doc("mantis-phase2-specs", {}))
        self.assertTrue(is_engine_doc("plan", {"feature": "mantis"}))
        self.assertTrue(is_engine_doc("focus-shadow", {}))
        self.assertFalse(is_engine_doc("widget-rollout-kickoff", {"feature": "widget"}))

    def test_library_shows_three_groups_and_engine_docs_stay_reachable(self):
        from pagebuild.library import page_library
        html = page_library([self.item(), self.item(kind="Knowledge doc", title="Kickoff notes", file="outputs/prep/k.md"),
                             self.item(kind="Mantis doc", title="Engine plan", file="outputs/prep/mantis-plan.md")], "now")
        heads = re.findall(r'<section class="lib-grp" data-cat="(\w+)"><h2 class="lib-h">([^<]+)', html)
        self.assertEqual([(c, h.strip()) for c, h in heads], [("deliverable", "Company deliverables"), ("internal", "Notes and prep"), ("engine", "About Mantis")])
        self.assertIn("Engine plan", html)   # listed, and its own Type chip filters to it
        self.assertIn('data-v="About Mantis"', html)
        self.assertIn("Source summaries are not listed here", html)


class SkipLink(unittest.TestCase):
    def test_every_content_page_starts_with_a_skip_link_to_main(self):
        from sitebuild import site_shell
        with mock.patch("sitebuild.site_chrome.head_links", return_value=""), mock.patch("sitebuild.site_chrome.sidebar", return_value="<aside><a href='x'>x</a></aside>"), \
             mock.patch("sitebuild.site_chrome.topbar", return_value=""):
            html = site_shell.shell("library", "T", "<p>body</p>")
        body = html.split("<body>", 1)[1]
        self.assertTrue(body.lstrip().startswith('<a class="skip-link" href="#main">Skip to content</a>'))
        self.assertIn('<main class="wrap" id="main" tabindex="-1">', body)

    def test_the_style_is_in_the_shared_chrome_and_the_link_keeps_the_address(self):
        css = (T / "site_assets" / "chrome.css").read_text(encoding="utf-8")
        self.assertIn(".skip-link:focus, .skip-link:focus-visible { transform: none; outline: 2px solid var(--accent);", css)
        js = (T / "site_assets" / "nav.js").read_text(encoding="utf-8")
        self.assertIn('document.querySelectorAll("a.skip-link")', js)
        self.assertIn("e.preventDefault();", js)   # "#main" in the address would switch the app screen or a feature tab


class BrowserCheck(unittest.TestCase):
    def test_small_text_is_judged_and_health_is_always_opened(self):
        import guard_browser
        r = {"errors": [], "failed": False, "blank": False, "overflow": 0, "contrast": 0, "worst": [], "small": 0, "small_examples": [], "tiny": 1, "tiny_examples": ["button.face 10px"]}
        self.assertEqual(guard_browser.judge({"feature|desktop|light": r}, {}), ["feature|desktop|light: 1 kinds of text under 12px (baseline 0), for example button.face 10px"])
        self.assertEqual(guard_browser.judge({"feature|desktop|light": dict(r, tiny=0)}, {}), [])
        self.assertIn("app:health", guard_browser.targets("http://h"))
        self.assertIn("fs < 12 - 0.01", guard_browser.PROBE)

    def test_no_style_module_sets_text_under_12px(self):
        files = [*(T / "site_assets" / "pages" / "css").glob("*.css"), T / "site_assets" / "chrome.css", T / "site_assets" / "header.css",
                 T / "site_assets" / "app" / "app.css", T / "site_assets" / "app" / "work.css"]
        small = [f"{p.name}: {m.group(0)}" for p in files for m in re.finditer(r"font(?:-size)?\s*:[^;{}]*?\b(\d+(?:\.\d+)?)px", p.read_text(encoding="utf-8")) if float(m.group(1)) < 12]
        self.assertEqual(small, [])


class SearchBoxes(unittest.TestCase):
    """Ctrl K on both halves finds documents; paid Ask is a separate press with its cost said, never a result, never on plain Enter."""
    APP = (T / "site_assets" / "app" / "behaviour-tasks-palette.js").read_text(encoding="utf-8")
    PAGES = (T / "site_assets" / "pages" / "js" / "palette.js").read_text(encoding="utf-8")

    def test_the_app_searches_documents_from_the_same_index(self):
        self.assertIn('fetch("search.json"', self.APP)
        self.assertIn('"Documents"', self.APP)

    def test_the_apps_ask_only_hands_over_and_is_not_a_result(self):
        self.assertNotIn("startJob", self.APP)
        self.assertNotIn("api/jobs", self.APP)   # the app's Ctrl K never starts the paid call itself
        self.assertIn("data-askhand", self.APP)
        self.assertNotIn('data-ci="${items.length-1}"><button type="button" class="btn2" data-askhand', self.APP)
        self.assertIn("a paid model call", self.APP)
        self.assertRegex(self.APP, r'e\.key==="Enter"&&\(e\.ctrlKey\|\|e\.metaKey\)\)\{ e\.preventDefault\(\); const b=\$\("#cmdl \[data-askhand\]"\)')

    def test_the_handed_over_question_is_typed_but_not_asked(self):
        hand = self.PAGES.split('sessionStorage.getItem("mantis-ask-draft")', 1)[1].split("bus.on(", 1)[0]
        self.assertIn("openPalette(); gs.value = draft;", hand)
        self.assertNotIn("startJob", hand)
        self.assertNotIn("go(", hand)
        self.assertIn('const ROWS = ".gr:not(.gr-ask)";', self.PAGES)   # Enter and the arrows never reach the Ask row


class JobsScript(unittest.TestCase):
    def test_the_dead_job_list_is_gone_and_details_open_in_the_corner(self):
        js = (T / "site_assets" / "pages" / "js" / "jobs.js").read_text(encoding="utf-8")
        for dead in ("job-list", "job-quota", "answers-strip", "ask-q", "sources.html#jobs", "pull-box"):
            self.assertNotIn(dead, js)
        self.assertIn('<details class="jh-more"><summary>Details</summary>', js)


if __name__ == "__main__":
    unittest.main()
