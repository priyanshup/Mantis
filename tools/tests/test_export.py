"""export.py: a Markdown page becomes an editable Word file or deck, locally, without overwriting and with leak warnings. Temp dirs only."""
import sys; sys.dont_write_bytecode = True
import contextlib, io, tempfile, unittest
from pathlib import Path
import export as ex

PAGE = """---
title: "[Kickoff] Demo"
status: draft   # draft / review
---
<!-- template note, never exported -->
# [Kickoff] Demo

**Product owner:** Sam | **Date:** today

## 1. Objective
Help distributors **order faster**.
- First point
  - nested point
1. Step one
2. Step two

## 2. Compare
| This is | This is not |
|---|---|
| a list | a portal |
"""


class Export(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.page = self.dir / "demo.md"
        self.page.write_text(PAGE, encoding="utf-8")

    def tearDown(self):
        self.tmp.cleanup()

    def run_main(self, *args):
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            code = ex.main([str(a) for a in args])
        return code, buf.getvalue()

    def test_parse_drops_comments_and_separator_rows(self):
        _, body = ex.strip_front_matter(PAGE)
        blocks = ex.parse(body)
        self.assertNotIn("template note", str(blocks))
        table = [b for b in blocks if b[0] == "table"][0][1]
        self.assertEqual(table, [["This is", "This is not"], ["a list", "a portal"]])
        self.assertEqual([b[2] for b in blocks if b[0] == "li"], [False, False, True, True])

    def test_docx_keeps_headings_bold_lists_and_tables(self):
        from docx import Document
        out = self.dir / "demo.docx"
        code, msg = self.run_main("docx", self.page, "-o", out)
        self.assertEqual(code, 0, msg)
        d = Document(str(out))
        styles = [p.style.name for p in d.paragraphs]
        self.assertIn("Title", styles); self.assertIn("Heading 1", styles)
        self.assertIn("List Bullet 2", styles); self.assertIn("List Number", styles)
        self.assertTrue(any(r.bold and r.text == "order faster" for p in d.paragraphs for r in p.runs))
        self.assertEqual(d.tables[0].cell(1, 1).text, "a portal")

    def deck_text(self, slide):
        return " ".join(sh.text_frame.text for sh in slide.shapes if sh.has_text_frame)

    def test_pptx_one_slide_per_h2_with_a_real_table_and_the_planned_layout(self):
        from pptx import Presentation
        out = self.dir / "demo.pptx"
        code, msg = self.run_main("pptx", self.page, "-o", out)
        self.assertEqual(code, 0, msg)
        prs = Presentation(str(out))
        self.assertEqual(len(prs.slides), 3)   # cover + two H2
        self.assertIn("[Kickoff] Demo", self.deck_text(prs.slides[0]))
        self.assertIn("Objective", self.deck_text(prs.slides[1]))
        self.assertNotIn("1. Objective", self.deck_text(prs.slides[1]))   # the number is not part of a message
        self.assertTrue(any(sh.has_table for sh in prs.slides[2].shapes))
        self.assertIn("Slides as built", msg)

    def test_a_slide_plan_directive_chooses_the_layout_and_adds_notes(self):
        from pptx import Presentation
        page = self.dir / "plan.md"
        page.write_text("\n".join(["# Deck", "", "## Distributors cannot price promotions in the app today",
                                   "<!-- slide: layout=cards | subtitle=Where it hurts | notes=Say this slowly -->",
                                   "- **One:** first", "- **Two:** second", "- **Three:** third", ""]), encoding="utf-8")
        out = self.dir / "plan.pptx"
        code, msg = self.run_main("pptx", page, "-o", out)
        self.assertEqual(code, 0, msg)
        self.assertIn("cards", msg)
        self.assertNotIn("no slide plan", msg)
        prs = Presentation(str(out))
        self.assertEqual(prs.slides[1].notes_slide.notes_text_frame.text, "Say this slowly")
        self.assertIn("Where it hurts", self.deck_text(prs.slides[1]))

    def test_slides_without_a_plan_are_inferred_and_say_so(self):
        page = self.dir / "noplan.md"
        page.write_text("\n".join(["# Deck", "", "## Objective", "One short line.", ""]), encoding="utf-8")
        code, msg = self.run_main("pptx", page, "-o", self.dir / "n.pptx")
        self.assertIn("no slide plan", msg)
        self.assertIn("looks like a label", msg)

    def test_both_files_say_that_edits_do_not_flow_back(self):
        from docx import Document
        from pptx import Presentation
        code, msg = self.run_main("docx", self.page, "-o", self.dir / "d.docx")
        self.assertIn("do not update the Mantis page", msg)
        self.assertIn("do not update", Document(str(self.dir / "d.docx")).sections[0].footer.paragraphs[0].text)
        self.run_main("pptx", self.page, "-o", self.dir / "d.pptx")
        self.assertIn("do not update", Presentation(str(self.dir / "d.pptx")).slides[0].notes_slide.notes_text_frame.text)

    def test_an_existing_file_is_not_overwritten_without_force(self):
        out = self.dir / "demo.docx"
        out.write_bytes(b"keep me")
        code, msg = self.run_main("docx", self.page, "-o", out)
        self.assertEqual(code, 2)
        self.assertEqual(out.read_bytes(), b"keep me")
        self.assertEqual(self.run_main("docx", self.page, "-o", out, "--force")[0], 0)

    def test_leaks_placeholders_images_and_dense_slides_are_reported(self):
        page = self.dir / "leaky.md"
        page.write_text("# T\n\n## S\nSee MANTIS-IMP-036 and mantis/outputs/x.md for <Feature name>.\n![d](d.png)\n" +
                        "".join(f"- line {i}\n" for i in range(14)), encoding="utf-8")
        code, msg = self.run_main("pptx", page, "-o", self.dir / "l.pptx")
        self.assertEqual(code, 0)
        for needle in ("MANTIS-IMP-036", "mantis/outputs/x.md", "<Feature name>", "image not carried", "is dense"):
            self.assertIn(needle, msg)

    def test_help_and_bad_input_write_nothing(self):
        before = list(self.dir.iterdir())
        self.assertEqual(self.run_main("--help")[0], 0)
        self.assertEqual(self.run_main("docx", self.dir / "missing.md")[0], 2)
        self.assertEqual(list(self.dir.iterdir()), before)


if __name__ == "__main__":
    unittest.main()
