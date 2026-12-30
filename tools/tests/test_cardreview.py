"""Reviewed, no change needed, per card and tied to the digest's fingerprint. Disposable fixtures only; never the real knowledge."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import os, tempfile, unittest
from pathlib import Path
from unittest import mock

from knowledge import cards
import cardreview
from knowledge import frontmatter

D = "MANTIS" + "-DOC-"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.dig, self.feat, self.top = root / "dig", root / "features", root / "topics"
        for p in (self.dig, self.feat, self.top):
            p.mkdir()
        for name, target in (("DIGESTS", self.dig), ("FOLDERS", {"features": self.feat, "topics": self.top})):
            m = mock.patch.object(cards, name, target)
            m.start()
            self.addCleanup(m.stop)
        m = mock.patch.object(cardreview, "_backup", lambda *a: None)
        m.start()
        self.addCleanup(m.stop)
        os.environ.pop("MANTIS_UNATTENDED", None)
        self.addCleanup(os.environ.pop, "MANTIS_UNATTENDED", None)
        self.digest(1, "first")
        self.digest(2, "second")
        self.card_path = self.feat / "sample.md"
        self.card()

    def digest(self, n, body):
        (self.dig / f"{D}{n:04d}.md").write_text(
            f"---\ntopics: [t1]\ngenerated_on: 2026-01-01\n---\n## Summary\nSummary {body}. More.\n\n## Detail\n{body}\n", encoding="utf-8", newline="\n")

    def card(self, extra="", covered=()):
        self.card_path.write_text(
            f"---\nfeature: sample\ntitle: Sample\nsource_documents: [{', '.join(covered)}]\nmatch_topics: [t1]\n{extra}---\nCurated text.\n\n{cards.MARK}\n\nold\n",
            encoding="utf-8", newline="\n")

    def linked(self):
        docs, summ = cardreview._docs()
        (c,) = cards.link(cards.load(frontmatter.parse), docs, summ)
        return c, docs, summ

    def mark(self, n, reason=""):
        cardreview.mark("sample", f"{D}{n:04d}", reason)


class Marking(Base):
    def test_both_start_new(self):
        c, *_ = self.linked()
        self.assertEqual(c["new"], [f"{D}0002", f"{D}0001"])

    def test_mark_writes_under_the_card_lock(self):
        """M8 (2026-12-29): reviewed_documents is read, changed and written while the card-write lock is held."""
        import contextlib
        state, seen, real_lock, real_replace = {"in": False}, [], cards.card_lock, os.replace

        @contextlib.contextmanager
        def spy(wait=30):
            with real_lock(wait):
                state["in"] = True
                try:
                    yield
                finally:
                    state["in"] = False

        def replace(src, dst):
            if Path(dst) == self.card_path:
                seen.append(state["in"])
            return real_replace(src, dst)

        with mock.patch.object(cards, "card_lock", spy), mock.patch.object(os, "replace", replace):
            self.mark(1)
        self.assertEqual(seen, [True])

    def test_marked_doc_is_not_new_and_says_so(self):
        self.mark(1, "nothing changes")
        c, docs, summ = self.linked()
        self.assertEqual((c["new"], c["reviewed"], c["changed"]), ([f"{D}0002"], [f"{D}0001"], []))
        gen = cards.block(c, docs, summ, {}, [], lambda s: True)
        self.assertIn(f"Reviewed, no change needed: {D}0001.", gen)
        self.assertNotRegex(gen, rf"\| {D}0001 \|[^|]*\(new\)")
        self.assertRegex(gen, rf"\| {D}0002 \|[^|]*\(new\)")

    def test_front_matter_format_and_nothing_else_changes(self):
        before = self.card_path.read_text(encoding="utf-8")
        self.mark(1)
        after = self.card_path.read_text(encoding="utf-8")
        fp = cards.doc_fingerprint(f"{D}0001")
        self.assertEqual(frontmatter.parse(after)["reviewed_documents"], [f"{D}0001@{fp}"])
        self.assertEqual(len(fp), 12)
        self.assertEqual([x for x in after.splitlines() if not x.startswith("reviewed_documents")], before.splitlines())

    def test_changed_content_resurfaces_as_new(self):
        self.mark(1)
        self.digest(1, "first, now different")
        c, docs, summ = self.linked()
        self.assertIn(f"{D}0001", c["new"])
        self.assertEqual((c["reviewed"], c["changed"]), ([], [f"{D}0001"]))
        gen = cards.block(c, docs, summ, {}, [], lambda s: True)
        self.assertIn("changed since reviewed", gen)
        self.assertRegex(gen, rf"\| {D}0001 \|[^|]*\(new\) \|")   # the pull pass reads this row

    def test_line_endings_and_trailing_space_do_not_change_the_fingerprint(self):
        self.assertEqual(cards.fingerprint("a  \r\nb\r\n"), cards.fingerprint("a\nb"))

    def test_remarking_a_changed_doc_replaces_the_fingerprint(self):
        self.mark(1)
        self.digest(1, "changed")
        self.mark(1)
        v = frontmatter.parse(self.card_path.read_text(encoding="utf-8"))["reviewed_documents"]
        self.assertEqual(v, [f"{D}0001@{cards.doc_fingerprint(f'{D}0001')}"])
        self.assertEqual(self.linked()[0]["changed"], [])

    def test_exclude_documents_is_distinct_and_unchanged(self):
        self.card(extra=f"exclude_documents: [{D}0001]\n")
        c, *_ = self.linked()
        self.assertEqual((c["linked"], c["reviewed"], c["changed"]), ([f"{D}0002"], [], []))
        with self.assertRaises(SystemExit):
            self.mark(1)

    def test_covered_doc_is_unaffected_and_cannot_be_marked(self):
        self.card(covered=[f"{D}0001"], extra=f"reviewed_documents: [{D}0001@000000000000]\n")
        c, *_ = self.linked()
        self.assertEqual((c["reviewed"], c["changed"], c["covered"]), ([], [], [f"{D}0001"]))
        with self.assertRaises(SystemExit):
            self.mark(1)

    def test_record_for_unlinked_doc_is_ignored(self):
        self.card(extra=f"reviewed_documents: [{D}0777@abcdefabcdef]\n")
        c, *_ = self.linked()
        self.assertEqual((c["reviewed"], c["changed"]), ([], []))

    def test_unattended_is_refused_and_writes_nothing(self):
        before = self.card_path.read_bytes()
        os.environ["MANTIS_UNATTENDED"] = "1"
        for call in (lambda: self.mark(1), lambda: cardreview.unmark("sample", f"{D}0001")):
            with self.assertRaises(SystemExit) as e:
                call()
            self.assertIn("unattended", str(e.exception))
        self.assertEqual(self.card_path.read_bytes(), before)

    def test_mark_refuses_a_doc_that_is_not_new(self):
        self.mark(1)
        for n in (1, 9):   # already reviewed; not linked, no digest
            with self.assertRaises(SystemExit):
                self.mark(n)

    def test_unmark_restores_new_and_drops_the_line(self):
        self.mark(1)
        cardreview.unmark("sample", f"{D}0001")
        self.assertNotIn("reviewed_documents", self.card_path.read_text(encoding="utf-8"))
        self.assertIn(f"{D}0001", self.linked()[0]["new"])
        with self.assertRaises(SystemExit):
            cardreview.unmark("sample", f"{D}0001")

    def test_list_shows_reviewed_stale_and_new(self):
        self.mark(1)
        self.digest(1, "changed")
        self.mark(2)
        self.digest(3, "third")
        import io
        from contextlib import redirect_stdout
        buf = io.StringIO()
        with redirect_stdout(buf):
            cardreview.listing("sample")
        out = buf.getvalue()
        self.assertIn(f"stale (changed since reviewed): {D}0001", out)
        self.assertIn(f"reviewed: {D}0002", out)
        self.assertIn(f"new: {D}0003", out)


if __name__ == "__main__":
    unittest.main()
