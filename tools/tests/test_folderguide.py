"""Folder guide and README page (tools/folderguide.py, tools/readme_html.py): an unexplained folder fails, the generated places notice drift.
A temporary repository stands in for the real one; nothing real is read or written."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, tempfile, unittest
from pathlib import Path
from unittest import mock

import folderguide, readme_html

SRC = {"scope": [".", "mantis"], "folders": [
    {"path": "mantis", "short": "data", "role": "private", "purpose": "Your data.", "writer": "you", "vis": "mixed", "delete": "No."},
    {"path": "mantis/00_inbox", "short": "drop files", "role": "input", "purpose": "Inputs wait here.", "writer": "you", "vis": "private", "delete": "No."},
    {"path": "tools", "short": "code", "role": "engine", "purpose": "The code.", "writer": "code", "vis": "committed", "delete": "No."}]}


class GuideCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        for d in ("mantis/00_inbox", "tools"):
            (self.root / d).mkdir(parents=True)
        (self.root / "docs/system").mkdir(parents=True)
        (self.root / "docs/system/FOLDERS.json").write_text(json.dumps(SRC), encoding="utf-8")
        (self.root / "README.md").write_text("# T\n\n<!-- folder-tree:start -->\n<!-- folder-tree:end -->\n", encoding="utf-8")
        for target, value in (("ROOT", self.root), ("SOURCE", self.root / "docs/system/FOLDERS.json"), ("GUIDE", self.root / "docs/system/FOLDER_GUIDE.md"), ("README", self.root / "README.md")):
            p = mock.patch.object(folderguide, target, value)
            p.start()
            self.addCleanup(p.stop)

    def test_every_folder_explained(self):
        self.assertEqual(sorted(folderguide.problems()), sorted(["docs has no stated purpose: add it to docs/system/FOLDERS.json", "README.md has no stated purpose: add it to docs/system/FOLDERS.json"]))

    def test_new_folder_is_flagged(self):
        (self.root / "mantis" / "stray").mkdir()
        self.assertIn("mantis/stray has no stated purpose: add it to docs/system/FOLDERS.json", folderguide.problems())

    def test_cache_folders_ignored_below_root(self):
        (self.root / "mantis" / "__pycache__").mkdir()
        self.assertFalse([p for p in folderguide.problems() if "__pycache__" in p])

    def test_missing_folder_is_fine(self):
        (self.root / "tools").rmdir()
        self.assertFalse([p for p in folderguide.problems() if "tools" in p])

    def test_empty_purpose_fails(self):
        bad = json.loads(json.dumps(SRC)); bad["folders"][0]["purpose"] = " "
        self.assertIn("mantis has an empty purpose in docs/system/FOLDERS.json", folderguide.problems(bad))

    def test_write_then_nothing_stale_then_drift(self):
        folderguide.write()
        self.assertEqual(folderguide.stale(), [])
        self.assertIn("00_inbox/", (self.root / "README.md").read_text(encoding="utf-8"))
        folderguide.GUIDE.write_text("edited by hand", encoding="utf-8")
        self.assertEqual(len(folderguide.stale()), 1)

    def test_tree_nests_and_tags(self):
        tree = folderguide.tree_text(SRC)
        self.assertIn("├── mantis/", tree.splitlines()[1])
        self.assertRegex(tree, r"└── 00_inbox/\s+INPUT, private\s+drop files")


class ReviewAgeCase(unittest.TestCase):
    def test_flags_only_items_open_past_the_limit(self):
        from datetime import date
        with tempfile.TemporaryDirectory() as d:
            op = Path(d) / "open"
            for name in ("2026-10-01-old", "2026-12-01-recent", "notes-without-date"):
                (op / name).mkdir(parents=True)
            self.assertEqual(folderguide.old_open_reviews(today=date(2026, 12, 15), folder=op), [("2026-10-01-old", 75)])
            self.assertEqual(folderguide.old_open_reviews(today=date(2026, 12, 15), folder=Path(d) / "missing"), [])


class PageCase(unittest.TestCase):
    def test_links_are_rewritten_for_docs(self):
        out = readme_html._links("[a](docs/system/SETUP.md) [b](AGENTS.md) [c](https://x.org) [d](#top) ![i](docs/images/x.png)")
        self.assertEqual(out, "[a](system/SETUP.md) [b](../AGENTS.md) [c](https://x.org) [d](#top) ![i](images/x.png)")

    def test_page_names_its_source_and_draws_offline(self):
        page = readme_html.build("# T\n\n## One\n\n```mermaid\nflowchart LR\n  A-->B\n```\n")
        self.assertIn('<pre class="mermaid">', page)
        self.assertIn('href="#one"', page)
        self.assertNotIn("http://", page.replace("http://www.w3.org", ""))
        self.assertNotIn("https://cdn", page)

    def test_stale_by_content(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "README.md").write_text("# T\n\n## One\n", encoding="utf-8")
            with mock.patch.object(readme_html, "README", root / "README.md"), mock.patch.object(readme_html, "OUT", root / "page.html"):
                self.assertTrue(readme_html.stale())
                readme_html.write()
                self.assertEqual(readme_html.stale(), "")
                (root / "README.md").write_text("# T\n\n## Two\n", encoding="utf-8")
                self.assertIn("older than README.md", readme_html.stale())


if __name__ == "__main__":
    unittest.main()
