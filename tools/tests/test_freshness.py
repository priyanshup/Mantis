"""Cross-card freshness. Disposable temp roots with synthetic cards, digests, outputs and backlog; never the real mantis/."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import os, tempfile, unittest
from pathlib import Path
from unittest import mock

import freshness

D1 = "MANTIS" + "-DOC-0901"
D2 = "MANTIS" + "-DOC-0902"
ENTRY = "MANTIS" + "-IMP-900"


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)

    def put(self, rel, text):
        p = self.root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")

    def digest(self, d, body, updated="2026-01-01"):
        self.put(f"mantis/02_digests/{d}.md", f"---\ntitle: Digest {d[-4:]}\nupdated: {updated}\n---\n\n## Summary\n{body}\n")

    def card(self, slug, body, sources=(), extra="", folder="features"):
        key = "feature" if folder == "features" else "topic"
        self.put(f"mantis/knowledge/{folder}/{slug}.md",
                 f"---\n{key}: {slug}\ntitle: Card {slug}\nsource_documents: [{', '.join(sources)}]\n{extra}updated: 2026-01-01\n---\n\n{body}\n")

    def output(self, rel, feature=None, body="Draft text.", extra=""):
        fm = (f"feature: {feature}\n" if feature else "") + extra
        self.put(f"mantis/outputs/{rel}", f"---\n{fm}status: draft\ngenerated_by:\n  tool: x\n---\n\n{body}\n")

    def check(self, **kw):
        return freshness.check(self.root, today="2026-12-01", **kw)

    def keys(self, r):
        return sorted(f["item"] for f in r["findings"])

    def world(self):
        self.digest(D1, "Source one says A.")
        self.digest(D2, "Source two says B.")
        self.card("alpha", "# Alpha\nAlpha summary.", [D1])
        self.card("beta", "# Beta\nBeta summary.", [D2])
        self.output("confluence/alpha.md", "alpha")
        self.output("confluence/beta.md", "beta")


class TestFreshness(Base):
    def test_first_run_baselines_without_flagging(self):
        self.world()
        r = self.check()
        self.assertEqual(r["findings"], [])
        self.assertGreater(r["baselined"], 0)
        self.assertEqual(self.check()["baselined"], 0)

    def test_changed_source_flags_its_card_only(self):
        self.world()
        self.check()
        self.digest(D1, "Source one now says something else.")
        r = self.check()
        self.assertEqual(self.keys(r), ["card:alpha"])
        f = r["findings"][0]
        self.assertEqual(f["key"], "freshness:card:alpha")
        self.assertEqual(f["kind"], "card")
        self.assertEqual(f["changed"][0]["dep"], f"source:{D1}")
        self.assertTrue(f["reason"].endswith("since it was last reviewed."))

    def test_changed_card_flags_its_draft_not_unrelated(self):
        self.world()
        self.check()
        self.card("alpha", "# Alpha\nAlpha summary rewritten with new facts.", [D1])
        r = self.check()
        self.assertEqual(self.keys(r), ["output:confluence/alpha.md"])
        self.assertEqual(r["findings"][0]["changed"][0]["dep"], "card:alpha")
        self.assertEqual(r["findings"][0]["changed"][0]["link"], "features/alpha.html")

    def test_formatting_and_timestamp_edits_do_not_flag(self):
        self.world()
        self.check()
        self.digest(D1, "Source   **one**   says\n\nA.", updated="2027-05-05")
        self.card("alpha", "# Alpha\n\n*Alpha*   summary.", [D1], extra="")
        self.assertEqual(self.check()["findings"], [])

    def test_repeat_changes_coalesce_into_one_finding(self):
        self.world()
        self.check()
        self.digest(D1, "Change one.")
        self.check()
        self.digest(D1, "Change two.")
        r = self.check()
        self.assertEqual(len(r["findings"]), 1)
        self.assertEqual(len(r["findings"][0]["changed"]), 1)

    def test_changed_source_label_uses_original_title(self):
        """L13 (2026-12-29): digests carry original_title, not title; the label named the bare id."""
        self.put(f"mantis/02_digests/{D1}.md", "---\noriginal_title: Source one\n---\n\nThe pilot runs in three markets.\n")
        self.card("alpha", "# Alpha\nAlpha summary.", [D1])
        self.check()
        self.put(f"mantis/02_digests/{D1}.md", "---\noriginal_title: Source one\n---\n\nThe pilot runs in five markets.\n")
        r = self.check()
        self.assertEqual(r["findings"][0]["changed"][0]["label"], f"{D1} Source one")

    def rename_after_change(self):
        self.world()
        self.check()
        self.digest(D1, "Source one now says something else.")
        self.assertEqual(self.keys(self.check()), ["card:alpha"])
        (self.root / "mantis/knowledge/features/alpha.md").unlink()
        self.card("alpha-renamed", "# Alpha\nAlpha summary.", [D1])   # renamed; nothing was reviewed

    def test_flag_kept_when_card_renamed(self):
        """L8 (2026-12-29): only review clears a flag; a renamed or unlinked item keeps it, marked as gone."""
        self.rename_after_change()
        r = self.check()
        self.assertIn("card:alpha", self.keys(r))
        f = next(x for x in r["findings"] if x["item"] == "card:alpha")
        self.assertTrue(f["gone"])
        self.assertIn("renamed or no longer linked", f["reason"])

    def test_review_clears_orphaned_flag(self):
        self.rename_after_change()
        self.check()
        out = freshness.review("card:alpha", "no_change", self.root, today="2026-12-02")
        self.assertEqual(out["cleared"], 1)
        self.assertNotIn("card:alpha", self.keys(self.check()))

    def test_review_clears_until_dependency_changes_again(self):
        self.world()
        self.check()
        self.digest(D1, "Change one.")
        self.assertEqual(self.keys(self.check()), ["card:alpha"])
        out = freshness.review("card:alpha", "no_change", self.root, today="2026-12-02")
        self.assertEqual(out["cleared"], 1)
        self.assertEqual(self.check()["findings"], [])
        self.digest(D1, "Change two.")
        self.assertEqual(self.keys(self.check()), ["card:alpha"])
        freshness.review("alpha", "updated", self.root)   # a bare slug resolves
        self.assertEqual(self.check()["findings"], [])

    def test_check_never_clears(self):
        self.world()
        self.check()
        self.digest(D1, "Change one.")
        a = self.check()
        b = self.check()
        self.assertEqual(a["findings"], b["findings"])
        self.digest(D1, "Source one says A.")   # even reverting the source does not clear by itself
        self.assertEqual(self.keys(self.check()), ["card:alpha"])

    def test_review_refused_when_unattended(self):
        self.world()
        self.check()
        self.digest(D1, "Change one.")
        self.check()
        with mock.patch.dict(os.environ, {"MANTIS_UNATTENDED": "1"}):
            with self.assertRaises(PermissionError):
                freshness.review("card:alpha", "no_change", self.root)
        self.assertEqual(self.keys(self.check()), ["card:alpha"])

    def test_cycle_terminates_and_flags_direct_dependents_only(self):
        self.digest(D1, "One.")
        self.card("a", "# A\nText a.", [D1], extra="related_cards: [b]\n")
        self.card("b", "# B\nText b.", [], extra="related_cards: [a]\n")
        self.card("c", "# C\nText c.", [], extra="related_cards: [b]\n")
        self.check()
        self.digest(D1, "One, changed.")
        r = self.check()
        self.assertEqual(self.keys(r), ["card:a"])   # a changed source flags a; a unchanged card flags nobody
        self.card("a", "# A\nText a, rewritten.", [D1], extra="related_cards: [b]\n")
        r = self.check()
        self.assertEqual(self.keys(r), ["card:a", "card:b"])   # b depends on a directly; c does not depend on a

    def test_code_file_change_flags_backlog_entry_without_editing_it(self):
        self.put("tools/thing.py", "x = 1\n")
        backlog = (f"# Backlog\n\n### {ENTRY} - Build the thing\n\n**Description:** text.\n"
                   f"**Depends on:** file:tools/thing.py, files:tools/more/*.py\n\n**Status:** open.\n")
        self.put(freshness.BACKLOG, backlog)
        self.check()
        self.put("tools/thing.py", "x = 2\n")
        self.put("tools/more/new.py", "y = 1\n")
        r = self.check()
        self.assertEqual(self.keys(r), [f"backlog:{ENTRY}"])
        self.assertEqual(r["findings"][0]["kind"], "backlog")
        self.assertEqual(len(r["findings"][0]["changed"]), 2)
        self.assertEqual((self.root / freshness.BACKLOG).read_text(encoding="utf-8"), backlog)
        self.assertNotIn("done", (self.root / freshness.BACKLOG).read_text(encoding="utf-8").lower())

    def test_no_knowledge_file_is_modified_and_state_is_the_only_write(self):
        self.world()
        self.put(freshness.BACKLOG, f"### {ENTRY} - X\n**Depends on:** file:a.txt\n")
        self.put("a.txt", "1")
        files = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        self.check()
        self.digest(D1, "Changed.")
        files[self.root / f"mantis/02_digests/{D1}.md"] = (self.root / f"mantis/02_digests/{D1}.md").read_bytes()
        self.check()
        freshness.review("card:alpha", "updated", self.root)
        after = {p: p.read_bytes() for p in self.root.rglob("*") if p.is_file()}
        state = self.root / freshness.STATE
        self.assertEqual({p: b for p, b in after.items() if p != state}, files)
        self.assertEqual([p.name for p in self.root.rglob("*.part")], [])

    def test_gaps_and_problems(self):
        self.world()
        self.output("prep/loose.md", None)
        self.card("lonely", "# Lonely\nNo sources.", [])
        r = self.check()
        text = " ".join(r["gaps"])
        self.assertIn("prep/loose.md", text)
        self.assertIn("lonely", text)
        self.assertIn("No card links to another card", text)
        self.assertEqual(freshness.problems(self.root), [])
        self.digest(D1, "Changed.")
        self.check()
        p = freshness.problems(self.root)
        self.assertEqual(len(p), 1)
        self.assertIn("1 item", p[0][1])

    def test_parent_depends_on_its_children(self):
        self.card("kid", "# Kid\nKid text.", [], extra="parent: top\n")
        self.card("top", "# Top\nTop text.", [])
        self.check()
        self.card("kid", "# Kid\nKid text, new facts.", [], extra="parent: top\n")
        self.assertEqual(self.keys(self.check()), ["card:top"])


if __name__ == "__main__":
    unittest.main()
