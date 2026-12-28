"""Diagram drafts (tools/diagramdraft.py): check errors and warnings, kind suggestion, gather, draft writing, non-overwrite rules."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import copy, io, json, tempfile, types, unittest
from contextlib import redirect_stdout
from unittest import mock
from pathlib import Path

import diagramdraft as dd

D1, D2, D3 = "MANTIS-" + "DOC-0011", "MANTIS-" + "DOC-0012", "MANTIS-" + "DOC-0013"   # D3 exists but is not linked
C1, C2 = "MANTIS-" + "CFL-0012", "MANTIS-" + "CFL-0013"   # C1 open, C2 resolved
G1 = "MANTIS-" + "GAP-0012"

CARD = f"""---
feature: orders
title: "Order intake"
match_topics: [orders]
source_documents: [{D1}]
conflicts: [{C1}, {C2}]
gaps: [{G1}]
---

## In one paragraph

The distributor clerk enters a walk-in order into the Portal, and a manager approval step follows ({D1}).

## Unrelated

Pricing lists are maintained yearly.

{dd.MARK}

## People and systems (auto)

Dana Clerk (person, 3), Portal (system, 2).
"""


def digest(did, title, topics="orders", summary="The clerk enters orders into the Portal. A manager approves them."):
    return (f"---\ndocument_id: {did}\noriginal_title: \"{title}\"\ntopics: [{topics}]\ngenerated_on: 2026-11-01\n---\n\n"
            f"## Summary\n{summary}\n\n## Details\nLedger posting happens nightly.\n")


def make_root():
    tmp = tempfile.TemporaryDirectory()
    root = Path(tmp.name)
    m = root / "mantis"
    for d in ("knowledge/features", "knowledge/topics", "knowledge/registers/conflicts", "knowledge/registers/gaps", "02_digests", "outputs/prep"):
        (m / d).mkdir(parents=True)
    (m / "knowledge/features/orders.md").write_text(CARD, encoding="utf-8")
    (m / "02_digests" / f"{D1}.md").write_text(digest(D1, "Order intake notes"), encoding="utf-8")
    (m / "02_digests" / f"{D2}.md").write_text(digest(D2, "Approval rules", summary="Approval is needed above a limit."), encoding="utf-8")
    (m / "02_digests" / f"{D3}.md").write_text(digest(D3, "Unrelated memo", topics="other"), encoding="utf-8")
    reg = m / "knowledge/registers"
    (reg / f"conflicts/{C1}.md").write_text(
        f"### {C1}\n\n- **Topic:** Who approves\n- **Statement A:** \"The manager approves.\" — **Source:** {D1}\n"
        f"- **Statement B:** \"The director approves.\" — **Source:** {D2}\n- **Status:** Open\n", encoding="utf-8")
    (reg / f"conflicts/{C2}.md").write_text(f"### {C2}\n\n- **Topic:** Old dispute\n- **Status:** Resolved (2026-07-02)\n", encoding="utf-8")
    (reg / f"gaps/{G1}.md").write_text(f"### {G1}\n\n- **Topic:** Approval limit\n- **What's missing:** The limit is not stated.\n- **Status:** Open\n", encoding="utf-8")
    return tmp, root


def good_spec():
    return {"card": "orders", "kind": "flow", "title": "Order intake flow", "question": "How does an order get approved?",
            "direction": "LR",
            "elements": [
                {"id": "a", "label": "Dana Clerk", "type": "actor", "state": "current", "sources": [D1]},
                {"id": "b", "label": "Portal", "type": "system", "state": "current", "sources": [D1]},
                {"id": "c", "label": "Manager approval", "type": "step", "state": "proposed", "basis": "Approval is needed above a limit", "sources": [D2], "conflict": [C1]}],
            "links": [{"from": "a", "to": "b", "label": "enters order", "state": "current", "sources": [D1]},
                      {"from": "b", "to": "c", "state": "assumed", "basis": "Guess based on the approval rules", "async": True}],
            "explanation": f"Orders are entered by the clerk and approved ({D1}).", "questions": ["What is the limit?"]}


def run_cli(*argv):
    buf = io.StringIO()
    with redirect_stdout(buf):
        rc = dd.main(list(argv))
    return rc, buf.getvalue()


def snapshot(root):
    return {str(p.relative_to(root)): p.read_bytes() for p in (root / "mantis").rglob("*") if p.is_file() and "prep" not in p.parts}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp, self.root = make_root()
        self.addCleanup(self.tmp.cleanup)
        stub = types.ModuleType("sitebuild.diagramrender")
        stub.svg = lambda spec: "<svg xmlns='x'>\n\n  <g>one</g>\n\n</svg>\n"
        stub.mermaid = lambda spec: "flowchart LR\n  a --> b\n"
        import sitebuild   # diagramdraft says `from sitebuild import diagramrender`: the package attribute is read first, then sys.modules
        patches = [mock.patch.dict(sys.modules, {"sitebuild.diagramrender": stub}), mock.patch.object(sitebuild, "diagramrender", stub, create=True)]
        for p in patches:
            p.start()
            self.addCleanup(p.stop)

    def errs(self, spec):
        return dd.check(self.root, spec)[0]

    def warns(self, spec):
        return dd.check(self.root, spec)[1]


class Check(Base):
    def test_a_good_spec_has_no_errors(self):
        self.assertEqual(self.errs(good_spec()), [])

    def test_blocking_errors(self):
        cases = [
            (lambda s: s.update(card="nope"), "unknown card"),
            (lambda s: s.update(kind="pie"), "bad kind"),
            (lambda s: s.update(explanation=""), "missing explanation"),
            (lambda s: s["elements"][0].update(state="maybe"), "bad state"),
            (lambda s: s["elements"][0].update(type="blob"), "bad type"),
            (lambda s: s["elements"][1].update(id="a"), "duplicate id"),
            (lambda s: s["elements"][0].pop("id"), "missing id"),
            (lambda s: s["links"][0].update(to="zz"), "unknown element"),
            (lambda s: s["elements"][0].update(sources=[]), "needs sources"),
            (lambda s: s["links"][0].update(sources=[]), "needs sources"),
            (lambda s: s["elements"][0].update(sources=["MANTIS-" + "DOC-0099"]), "not a digest"),
            (lambda s: s["elements"][0].update(sources=[D3]), "neither linked"),
            (lambda s: s["elements"][2].pop("basis"), "needs a basis"),
            (lambda s: s["links"][1].pop("basis"), "needs a basis"),
            (lambda s: s["elements"][2].update(conflict=["MANTIS-" + "CFL-0099"]), "does not exist"),
            (lambda s: s["elements"][2].update(conflict=[C2]), "not among the card's open"),
        ]
        for edit, expect in cases:
            s = copy.deepcopy(good_spec())
            edit(s)
            self.assertTrue(any(expect in e for e in self.errs(s)), (expect, self.errs(s)))

    def test_a_source_cited_in_the_card_text_but_not_linked_is_allowed(self):
        (self.root / "mantis/02_digests" / f"{D3}.md").write_text(digest(D3, "Unrelated memo", topics="other"), encoding="utf-8")
        p = self.root / "mantis/knowledge/features/orders.md"
        p.write_text(p.read_text(encoding="utf-8").replace("yearly.", f"yearly ({D3})."), encoding="utf-8")
        s = good_spec()
        s["elements"][0]["sources"] = [D3]
        self.assertEqual(self.errs(s), [])

    def test_an_open_gap_may_be_cited(self):
        s = good_spec()
        s["elements"][2]["conflict"] = [G1]
        self.assertEqual(self.errs(s), [])

    def test_warnings(self):
        s = good_spec()
        s["elements"].append({"id": "d", "label": "Zebra Gateway", "type": "system", "state": "assumed", "basis": "guess"})
        w = " ".join(self.warns(s))
        self.assertIn("possible invention", w)
        self.assertIn("has no links", w)
        s = good_spec()
        s["elements"][2].update(label="Xyzzy plumbing", state="current")
        self.assertIn("shares no word", " ".join(self.warns(s)))
        s = good_spec()
        s["elements"][2].pop("conflict")
        self.assertIn(f"{C1}: open on the card but cited by no element", " ".join(self.warns(s)))
        self.assertNotIn(C2, " ".join(self.warns(s)))
        self.assertEqual([w for w in self.warns(good_spec()) if "invention" in w or "no links" in w or "shares no" in w], [])


class Gather(Base):
    def test_kind_suggestions(self):
        self.assertEqual(dd.suggest_kind("Which systems talk to the Portal?")[0], "context")
        self.assertEqual(dd.suggest_kind("What is the order of calls between the app and the API?")[0], "sequence")
        self.assertEqual(dd.suggest_kind("How does approval work, step by step?")[0], "flow")
        self.assertTrue(dd.suggest_kind("anything")[1])

    def test_the_pack_has_evidence_and_writes_nothing(self):
        before = snapshot(self.root)
        rc, out = run_cli("gather", "orders", "--question", "How does manager approval work?", "--root", str(self.root))
        self.assertEqual(rc, 0)
        for want in ("SUGGESTED kind: flow", "walk-in order", D1, "Order intake notes", "Approval rules", "Dana Clerk (person)", "Portal (system)",
                     f"{C1} | Who approves", "A: ", "The director approves", f"{G1} | Approval limit"):
            self.assertIn(want, out)
        self.assertNotIn("Unrelated memo", out)       # not linked
        self.assertNotIn("Old dispute", out)           # resolved
        self.assertNotIn("Pricing lists", out)         # section not relevant to the question
        self.assertEqual(snapshot(self.root), before)
        self.assertEqual(list((self.root / "mantis/outputs/prep").iterdir()), [])

    def test_an_unknown_card(self):
        self.assertIn("No card", dd.gather(self.root, "nope", "x"))


class Draft(Base):
    def spec_file(self, spec=None):
        p = self.root / "spec.json"
        p.write_text(json.dumps(spec or good_spec()), encoding="utf-8")
        return str(p)

    def prep(self):
        return sorted(p.name for p in (self.root / "mantis/outputs/prep").iterdir())

    def test_draft_writes_three_files_and_nothing_else(self):
        before = snapshot(self.root)
        rc, out = run_cli("draft", self.spec_file(), "--root", str(self.root))
        self.assertEqual(rc, 0)
        self.assertEqual(self.prep(), ["orders-flow-diagram.md", "orders-flow-diagram.mmd", "orders-flow-diagram.svg"])
        self.assertEqual(snapshot(self.root), before)
        md = (self.root / "mantis/outputs/prep/orders-flow-diagram.md").read_text(encoding="utf-8")
        fm = dd.frontmatter.parse(md)
        self.assertEqual((fm["type"], fm["feature"], fm["status"], fm["generated_by"], fm["diagram_kind"]), ("prep", "orders", "draft", "diagramdraft", "flow"))
        self.assertEqual(fm["sources"], [D1, D2])
        self.assertIn("Draft: not approved", md)
        self.assertIn("```mermaid\nflowchart LR", md)
        svg = md[md.index("<svg"):md.index("</svg>") + 6]
        self.assertNotIn("\n\n", svg)
        visible = md.replace(f"<!-- sources: {D1}, {D2} -->", "").split("---\n", 2)[2]
        self.assertNotIn("MANTIS-", visible)
        for want in ("Order intake notes", "Approval rules", "Unresolved questions", "What is the limit?", "The director approves", "Approval limit",
                     "Current and proposed", "Legend", "| Document |"):
            self.assertIn(want, md)

    def test_errors_refuse_and_write_nothing(self):
        s = good_spec()
        s["kind"] = "pie"
        rc, out = run_cli("draft", self.spec_file(s), "--root", str(self.root))
        self.assertEqual(rc, 1)
        self.assertIn("bad kind", out)
        self.assertEqual(self.prep(), [])

    def test_never_overwrites_and_numbers_instead(self):
        for _ in range(3):
            run_cli("draft", self.spec_file(), "--root", str(self.root))
        self.assertEqual([n for n in self.prep() if n.endswith(".md")],
                         ["orders-flow-diagram-2.md", "orders-flow-diagram-3.md", "orders-flow-diagram.md"])

    def test_replace_takes_only_an_untouched_draft(self):
        run_cli("draft", self.spec_file(), "--root", str(self.root))
        base = self.root / "mantis/outputs/prep/orders-flow-diagram.md"
        s = good_spec()
        s["title"] = "New title"
        run_cli("draft", self.spec_file(s), "--root", str(self.root), "--replace")
        self.assertEqual(self.prep().count("orders-flow-diagram.md"), 1)
        self.assertEqual(len(self.prep()), 3)
        self.assertIn("New title", base.read_text(encoding="utf-8"))

    def test_replace_never_touches_an_approved_or_edited_file(self):
        base = self.root / "mantis/outputs/prep/orders-flow-diagram.md"
        for text in ("---\ntype: prep\nstatus: approved\ngenerated_by: diagramdraft\n---\nmine\n",
                     "---\ntype: prep\nstatus: draft\n---\nhand written\n",
                     "no front matter, edited by hand\n"):
            base.write_text(text, encoding="utf-8")
            run_cli("draft", self.spec_file(), "--root", str(self.root), "--replace")
            self.assertEqual(base.read_text(encoding="utf-8"), text)
            self.assertTrue((self.root / "mantis/outputs/prep/orders-flow-diagram-2.md").exists())
            for p in self.root.glob("mantis/outputs/prep/orders-flow-diagram-*"):
                p.unlink()

    def test_check_command_reports_and_exit_code(self):
        rc, out = run_cli("check", self.spec_file(), "--root", str(self.root))
        self.assertEqual(rc, 0)
        s = good_spec()
        s["elements"][0]["sources"] = []
        rc, out = run_cli("check", self.spec_file(s), "--root", str(self.root))
        self.assertEqual(rc, 1)
        self.assertIn("ERROR", out)


if __name__ == "__main__":
    unittest.main()
