"""The main navigation on the content pages (people, library, features...): the header's links are hidden on narrow screens, so the same
destinations must be in a menu a burger button opens. The tabs, Library and People are named once, in site_config/layout.json."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import re, unittest
from pathlib import Path

import layout
from sitebuild import site_shell


class Menu(unittest.TestCase):
    def test_the_menu_lists_every_destination_the_header_does(self):
        html = site_shell.header("", "people")
        nav = re.search(r'<nav id="nav"[^>]*>(.*?)</nav>', html, re.S).group(1)
        menu = re.search(r'<div class="menu" id="menu"[^>]*>(.*?)</div>', html, re.S).group(1)
        links = lambda part: re.findall(r'href="([^"]+)"[^>]*>(?:<span class="ni">.*?</span>)?<span class="nt">([^<]+)</span>', part)
        self.assertEqual(links(menu), links(nav))
        self.assertEqual([t for _, t in links(menu)], ["Today", "Tasks", "Meetings", "Questions", "Features", "Library", "People", "Growth", "Sources", "System health"])

    def test_a_burger_button_controls_a_hidden_menu_and_people_is_marked_current(self):
        html = site_shell.header("", "people")
        self.assertIn('id="b-menu"', html)
        self.assertIn('aria-controls="menu"', html)
        self.assertRegex(html, r'<div class="menu" id="menu"[^>]*hidden>')
        self.assertRegex(html, r'href="people.html"[^>]*aria-current="page"')

    def test_links_point_at_the_real_pages_from_a_subfolder(self):
        html = site_shell.header("../", "features")
        self.assertIn('href="../library.html"', html)
        self.assertIn('href="../index.html#sources"', html)

    def test_destinations_are_labelled_by_group_in_both_the_sidebar_and_the_menu(self):
        html = site_shell.header("", "tasks")
        for group in ("Your day", "Knowledge", "Keep it right"):
            self.assertIn(f'>{group}</p>', html)
        self.assertEqual(html.count('data-t="tasks"'), 3)   # the sidebar, the menu and the phone bar
        self.assertEqual(html.count('class="ni"'), 25)   # every destination has one outline icon in the sidebar and the menu (10 each), plus the phone bar's five
        self.assertRegex(html, r'data-t="tasks" aria-current="page"')

    def test_system_health_is_in_the_rail_under_keep_it_right_and_still_in_the_utility_menu(self):
        html = site_shell.header("", "today")
        nav = re.search(r'<nav id="nav"[^>]*>(.*?)</nav>', html, re.S).group(1)
        keep = nav.split('>Keep it right</p>', 1)[1]
        self.assertIn('<span class="nt">Sources</span>', keep)
        self.assertIn('<span class="nt">System health</span>', keep)
        self.assertRegex(html, r'<details class="util" id="util">.*href="index.html#health"')

    def test_the_phone_bar_holds_the_five_destinations_layout_names(self):
        html = site_shell.header("", "library")
        bar = re.search(r'<nav class="phonebar"[^>]*>(.*?)</nav>', html, re.S).group(1)
        self.assertEqual(re.findall(r'data-t="(\w+)"', bar), ["today", "tasks", "library", "sources", "health"])
        self.assertRegex(bar, r'data-t="library" aria-current="page"')
        self.assertIn('<span class="nt">Health</span>', bar)

    def test_the_theme_button_is_icon_only_in_the_top_bar_and_not_in_the_settings_menu(self):
        html = site_shell.header("", "today")
        menu = re.search(r'<details class="util".*?</details>', html, re.S).group(0)
        self.assertNotIn('class="ic th"', menu)
        self.assertRegex(html, r'<button type="button" class="ic th" id="theme" aria-label="Switch to dark theme">')
        self.assertIn("th-sun", html); self.assertIn("th-moon", html)

    def test_the_navigation_can_collapse_and_keeps_every_name(self):
        html = site_shell.header("", "today")
        self.assertIn('id="navtoggle"', html); self.assertIn('aria-pressed="false"', html)
        self.assertEqual(len(re.findall(r'<a [^>]*data-t="[a-z]+"[^>]*><span class="ni">.*?</span><span class="nt">', html)), 25)   # the labels stay in the page, so a collapsed rail still names every destination

    def test_search_capture_and_one_utility_menu_are_in_the_header(self):
        html = site_shell.header("", "today")
        self.assertIn('id="kbar"', html)
        self.assertIn('id="b-capture"', html)
        self.assertIn('id="util"', html)

    def test_layout_names_library_and_people_as_links_not_tabs(self):
        lay = layout.load()
        self.assertEqual({l["id"] for l in lay["links"]}, {"library", "people"})
        self.assertFalse({l["id"] for l in lay["links"]} & {t["id"] for t in lay["tabs"]})

    def _active(self, html):
        """The destinations a page marks as current, in the sidebar and in the menu."""
        nav = re.search(r'<nav id="nav"[^>]*>(.*?)</nav>', html, re.S).group(1)
        menu = re.search(r'<div class="menu" id="menu"[^>]*>(.*?)</div>', html, re.S).group(1)
        return (re.findall(r'data-t="(\w+)" aria-current="page"', nav), re.findall(r'data-t="(\w+)" aria-current="page" class=on', menu))

    def test_the_library_page_and_a_library_document_mark_library_current_in_sidebar_and_menu(self):
        from pagebuild.library import page_library, page_single
        pages = {"library": page_library([], "test"),
                 "document": page_single({"title": "A doc", "md": "Text"}, "test")}
        for name, html in pages.items():
            with self.subTest(page=name):
                self.assertEqual(self._active(html), (["library"], ["library"]))
                self.assertEqual(html.count('aria-current="page"'), 3)   # sidebar, menu and phone bar

    def test_every_page_kind_marks_exactly_one_destination_in_each_of_sidebar_and_menu(self):
        from sitebuild import site_shell
        for kind, active in (("people", "people"), ("library", "library"), ("feature", "features"), ("topic", "features"), ("work", "features"), ("changes", "sources")):
            with self.subTest(kind=kind):
                html = site_shell.shell(kind, "T", "<p>x</p>", "", active, "now")
                self.assertEqual(self._active(html), ([active], [active]))

    def test_the_inbox_count_sits_on_every_sources_link_hidden_until_the_script_knows_it(self):
        html = site_shell.header("", "library")
        self.assertNotIn('id="b-inbox"', html)   # the header Inbox button was dropped: Sources carries the count
        self.assertEqual(len(re.findall(r'data-t="sources"[^>]*>.*?<span class="badge" data-ibadge hidden></span></a>', html)), 3)

    def test_the_badge_script_reads_the_apps_two_sources_with_get_only(self):
        js = (Path(__file__).resolve().parent.parent / "site_assets" / "nav.js").read_text(encoding="utf-8")
        self.assertIn("api/pull-brief", js); self.assertIn("api/answers/pending", js)
        self.assertNotIn("POST", js)


if __name__ == "__main__":
    unittest.main()
