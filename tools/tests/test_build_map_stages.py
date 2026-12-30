"""build_map.py stages (IMP-111 step 8b): importing it runs nothing, and a stage can be called alone on a small folder tree."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import tempfile
import unittest
from pathlib import Path

import build_map

P = "MANTIS" + "-"   # built from parts so the test text holds no real-looking knowledge id
D1, D2, G1 = P + "DOC-0001", P + "DOC-0002", P + "GAP-0001"


class Stages(unittest.TestCase):
    def setUp(self):
        self._saved = (build_map.M, build_map.OUT)
        self._tmp = tempfile.TemporaryDirectory()
        root = Path(self._tmp.name)
        build_map.M = root / "mantis"
        build_map.OUT = build_map.M / "knowledge" / "map"
        build_map.OUT.mkdir(parents=True)

    def tearDown(self):
        build_map.M, build_map.OUT = self._saved
        self._tmp.cleanup()

    def test_write_map_md_lists_one_line_per_document_newest_first(self):
        docs = {D1: {"original_title": "First", "topics": ["a"], "document_confidence": "High"},
                D2: {"original_title": "Second", "gaps_referenced": [G1]}}
        gaps = {G1: {"status": "Open"}}
        build_map.write_map_md(docs, gaps, {}, {})
        lines = (build_map.OUT / "MAP.md").read_text(encoding="utf-8").splitlines()
        self.assertIn("2 documents, 1 gaps, 0 assumptions, 0 conflicts.", lines)
        rows = [l for l in lines if l.startswith("D000")]
        self.assertEqual(rows[0], "D0002 | Second | ? |  | 1")
        self.assertEqual(rows[1], "D0001 | First | H | a | 0")

    def test_collect_edges_indexes_topics_and_links(self):
        docs = {D1: {"topics": ["x"], "related_documents": [D2 + " (same)"]}}
        edges, by_topic, _ = build_map.collect_edges(docs)
        self.assertEqual(edges, [(D1, D2, "related")])
        self.assertEqual(dict(by_topic), {"x": [D1]})


PIPED = """
import sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import build_map
if sys.argv[3] == "entry":
    build_map._utf8_output()   # what the script does first when run as python tools/build_map.py
root = Path(sys.argv[2])
build_map.M, build_map.OUTP = root / "mantis", root / "mantis" / "outputs"
build_map.read_work_items({})
"""


class PipedOutput(unittest.TestCase):
    """H10 (2026-12-29): run on a pipe (the server's watcher, the Rebuild job, Claude's Bash), Python here writes cp1252, and one printed
    name with a character outside it, such as an arrow, crashed the whole build with UnicodeEncodeError."""

    def run_piped(self, mode):
        import os, subprocess
        with tempfile.TemporaryDirectory() as d:
            story = Path(d) / "mantis" / "outputs" / "user-stories" / "f" / "s.md"
            story.parent.mkdir(parents=True)
            story.write_text("---\ntitle: S\nepic: Synthetic epic \u2192 v2\n---\n", encoding="utf-8")
            env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
            env["PYTHONUTF8"] = "0"
            return subprocess.run([sys.executable, "-c", PIPED, str(Path(build_map.__file__).resolve().parent), d, mode],
                                  capture_output=True, env=env, timeout=60)

    def test_a_piped_build_prints_a_non_cp1252_name(self):
        r = self.run_piped("entry")
        self.assertEqual(r.returncode, 0, r.stderr.decode("utf-8", "replace")[-400:])
        self.assertIn("Synthetic epic \u2192 v2", r.stdout.decode("utf-8"))

    def test_the_script_sets_its_output_up_first(self):
        src = Path(build_map.__file__).read_text(encoding="utf-8")
        main_block = src[src.index('if __name__ in ("__main__", "index_migrate"):'):]
        self.assertIn("_utf8_output()", main_block.split("main()")[0])
        import build_site
        site = Path(build_site.__file__).read_text(encoding="utf-8")
        self.assertIn("_utf8_output()", site[site.index('if __name__ == "__main__":'):])


if __name__ == "__main__":
    unittest.main()
