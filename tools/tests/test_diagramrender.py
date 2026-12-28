"""Diagram rendering (tools/sitebuild/diagramrender.py): Mermaid source and inline SVG from a validated spec, pure and deterministic."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import re
import time
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sitebuild import diagramrender as dr

KNOWLEDGE_ID = "MANTIS" + "-DOC-" + "0042"      # built from parts so the leak check does not flag the test file


def el(i, label=None, type="step", state="current", conflict=()):
    return {"id": i, "label": label or i.upper(), "type": type, "state": state, "sources": [], "basis": "", "conflict": list(conflict)}


def ln(a, b, label="", state="current", conflict=(), async_=False):
    return {"from": a, "to": b, "label": label, "state": state, "sources": [], "basis": "", "conflict": list(conflict), "async": async_}


def spec(kind="flow", elements=None, links=None, **kw):
    return dict({"card": "x", "kind": kind, "title": "T", "elements": elements or [], "links": links or [], "explanation": "", "questions": []}, **kw)


def flow_spec():
    return spec("flow", [el("s", "Start", "start"), el("d", "Ready?", "decision"), el("a", "Ship it", "step", "proposed"),
                         el("b", "Wait", "step", "assumed"), el("c", "Check", "system", "unknown", conflict=["a"]), el("e", "Done", "end")],
                [ln("s", "d"), ln("d", "a", "yes", "proposed"), ln("d", "b", "no", "assumed"), ln("b", "c", "", "unknown"),
                 ln("a", "e", "", "current", conflict=["c"]), ln("c", "e")])


def seq_spec():
    return spec("sequence", [el("u", "Driver", "actor"), el("m", "App", "system"), el("o", "Back office", "system")],
                [ln("u", "m", "open"), ln("m", "o", "sync", "proposed", async_=True), ln("o", "m", "ack", "assumed"),
                 ln("m", "m", "retry", "unknown"), ln("m", "u", "done", "current", conflict=["o"])])


def ctx_spec(n=6):
    els = [el(f"e{i}", f"System {i}", "external" if i % 3 == 0 else "system") for i in range(n)]
    return spec("context", els, [ln(f"e{i}", f"e{(i + 1) % n}", f"data {i}") for i in range(n)] + [ln("e1", "e0", "back")])


def parse(s):
    return ET.fromstring(s)


class WellFormed(unittest.TestCase):
    def test_all_three_kinds_give_clean_svg(self):
        for s in (flow_spec(), seq_spec(), ctx_spec()):
            out = dr.svg(s)
            root = parse(out)
            self.assertTrue(root.tag.endswith("svg"))
            self.assertEqual(root.get("role"), "img")
            self.assertEqual(root.get("aria-label"), "T")
            self.assertEqual(root.find("{http://www.w3.org/2000/svg}title").text, "T")
            self.assertNotIn("\n\n", out)
            self.assertNotIn("\n", out)
            self.assertNotRegex(out, r"(?i)<script|foreignObject|<image|href=|xlink")
            self.assertNotRegex(out, r"MANTIS-")

    def test_mermaid_headers(self):
        self.assertTrue(dr.mermaid(flow_spec()).splitlines()[1] == "flowchart TD")
        self.assertIn("flowchart LR", dr.mermaid(dict(flow_spec(), direction="LR")))
        self.assertIn("flowchart LR", dr.mermaid(ctx_spec()))
        self.assertIn("sequenceDiagram", dr.mermaid(seq_spec()))

    def test_node_shapes_follow_the_type(self):
        m = dr.mermaid(flow_spec())
        self.assertIn('n_d{"Ready?"}', m)
        self.assertIn('n_s(["Start"])', m)
        self.assertIn('n_c["Check ? (disputed)"]', m)

    def test_no_knowledge_ids_anywhere(self):
        s = flow_spec()
        s["elements"][0].update(label="Intake " + KNOWLEDGE_ID)
        s["title"] = "Plan " + KNOWLEDGE_ID
        for out in (dr.mermaid(s), dr.svg(s)):
            self.assertNotIn(KNOWLEDGE_ID, out)
            self.assertNotRegex(out, r"MANTIS[-_][A-Z]+[-_]\d+")
        s2 = spec("flow", [el(KNOWLEDGE_ID, "A"), el("b", "B")], [ln(KNOWLEDGE_ID, "b")])
        self.assertNotRegex(dr.mermaid(s2), r"MANTIS[-_]")


class States(unittest.TestCase):
    def test_flow_mermaid_states(self):
        m = dr.mermaid(flow_spec())
        self.assertIn("class n_a proposed", m)
        self.assertIn("class n_b assumed", m)
        self.assertIn("(assumed)", m)
        self.assertIn("class n_c disputed", m)
        self.assertIn("(disputed)", m)
        self.assertRegex(m, r"n_d -\.->\|\"yes\"\| n_a")      # proposed link is dashed
        self.assertRegex(m, r"n_s --> n_d")                    # current is solid
        self.assertIn("stroke-dasharray:6 4", m)

    def test_sequence_mermaid_arrows_and_notes(self):
        m = dr.mermaid(seq_spec())
        self.assertIn("n_u->>n_m: open", m)
        self.assertIn("n_m--)n_o: sync", m)             # proposed and async: dashed open arrow
        self.assertIn("n_o-->>n_m: ack", m)
        self.assertIn("Note over n_o,n_m: Assumed, not confirmed", m)
        self.assertIn("Note over n_m: Unknown, to confirm", m)
        self.assertIn("Note over n_m,n_u: Disputed", m)
        self.assertIn("actor n_u as Driver", m)
        self.assertIn("participant n_m as App", m)

    def test_svg_dash_styles(self):
        out = dr.svg(flow_spec())
        self.assertIn('stroke-dasharray="6 4"', out)    # proposed
        self.assertIn('stroke-dasharray="2 3"', out)    # assumed
        plain = dr.svg(spec("flow", [el("a"), el("b")], [ln("a", "b")]))
        self.assertNotIn("stroke-dasharray", plain)

    def test_unknown_and_disputed_marks_are_not_colour_alone(self):
        out = dr.svg(flow_spec())
        self.assertIn(">?</text>", out)
        self.assertIn(">!</text>", out)
        self.assertIn("disputed)</title>", out)
        self.assertIn("(disputed)", out)

    def test_async_uses_open_arrowhead(self):
        out = dr.svg(seq_spec())
        self.assertRegex(out, r'marker-end="url\(#d[0-9a-f]+bo\)"')
        self.assertRegex(dr.svg(spec("flow", [el("a"), el("b")], [ln("a", "b")])), r'marker-end="url\(#d[0-9a-f]+ai\)"')


class Escaping(unittest.TestCase):
    NASTY = 'He said "hi" <b>&amp; # one; two [x] {y} (z) | * _ ` \\ %% end\nnext line'

    def test_svg_survives_markup_in_labels(self):
        for kind in ("flow", "sequence", "context"):
            s = spec(kind, [el("a", self.NASTY, "decision"), el("b", self.NASTY)], [ln("a", "b", self.NASTY)], title=self.NASTY)
            out = dr.svg(s)
            root = parse(out)
            self.assertNotIn("<b>", out)
            self.assertNotIn("\n", out)
            self.assertEqual(len(root.findall(".//{http://www.w3.org/2000/svg}script")), 0)
            self.assertNotIn("*", re.sub(r"<[^>]*>", "", out))      # Markdown cannot see emphasis marks in the text

    def test_mermaid_labels_have_no_breaking_characters(self):
        s = spec("flow", [el("a", self.NASTY), el("b", "ok")], [ln("a", "b", self.NASTY)])
        m = dr.mermaid(s)
        node = [l for l in m.splitlines() if l.strip().startswith("n_a(")][0]
        inner = node[node.index('("') + 2:node.rindex('")')]
        self.assertNotIn('"', inner)
        self.assertNotIn("<", inner)
        self.assertNotIn(";", inner.replace("#quot;", "").replace("#35;", "").replace("#59;", "").replace("#60;", "").replace("#62;", "")
                         .replace("#124;", "").replace("#38;", "").replace("#96;", "").replace("#92;", "").replace("#37;", ""))
        self.assertNotIn("\n", inner)
        sq = dr.mermaid(spec("sequence", [el("a", self.NASTY), el("b")], [ln("a", "b", self.NASTY)]))
        for line in sq.splitlines()[2:]:
            self.assertNotIn(";", re.sub(r"#\w+;", "", line))

    def test_ids_are_sanitised_and_reserved_words_avoided(self):
        s = spec("flow", [el("end", "A"), el("a b-c", "B"), el("a_b_c", "C")], [ln("end", "a b-c")])
        m = dr.mermaid(s)
        ids = re.findall(r"^  (n\w*)[\[\(\{]", m, re.M)
        self.assertEqual(len(ids), 3)
        self.assertEqual(len(set(ids)), 3)
        self.assertTrue(all(re.fullmatch(r"[A-Za-z0-9_]+", i) for i in ids))
        self.assertNotIn("\n  end", m)

    def test_very_long_labels_are_wrapped_and_cut(self):
        long = "word " * 200
        out = dr.svg(spec("flow", [el("a", long), el("b", "x" * 400)], [ln("a", "b", long)]))
        parse(out)
        self.assertLess(len(out), 6000)
        self.assertIn("…", out)
        self.assertLess(len(dr.mermaid(spec("flow", [el("a", long)]))), 700)


class Shapes(unittest.TestCase):
    def test_a_cycle_does_not_hang(self):
        s = spec("flow", [el("a"), el("b"), el("c")], [ln("a", "b", "x"), ln("b", "c"), ln("c", "a", "cycle back"), ln("b", "b", "self")])
        t = time.time()
        parse(dr.svg(s))
        parse(dr.svg(dict(s, direction="LR")))
        dr.mermaid(s)
        self.assertLess(time.time() - t, 3)

    def test_a_pure_cycle_with_no_start_still_renders(self):
        parse(dr.svg(spec("flow", [el("a"), el("b")], [ln("a", "b"), ln("b", "a")])))

    def test_empty_links_and_empty_elements(self):
        for k in ("flow", "sequence", "context"):
            parse(dr.svg(spec(k, [el("a"), el("b")])))
            self.assertTrue(dr.mermaid(spec(k, [el("a"), el("b")])).strip())
            parse(dr.svg(spec(k)))
            dr.mermaid(spec(k))

    def test_unknown_link_ends_are_dropped(self):
        parse(dr.svg(spec("flow", [el("a")], [ln("a", "zzz")])))
        self.assertNotIn("zzz", dr.mermaid(spec("flow", [el("a")], [ln("a", "zzz")])))

    def test_25_elements_stay_a_sane_size(self):
        els = [el(f"n{i}", f"Step number {i}", "decision" if i % 5 == 0 else "step") for i in range(25)]
        links = [ln(f"n{i}", f"n{i + 1}", "next") for i in range(24)] + [ln("n3", "n20", "skip"), ln("n24", "n2", "again")]
        for kind in ("flow", "sequence", "context"):
            out = dr.svg(spec(kind, els, links))
            root = parse(out)
            self.assertLess(len(out), 120000)
            self.assertLess(int(root.get("width")), 6000)
            self.assertLess(int(root.get("height")), 6000)

    def test_top_down_grows_down_and_left_right_grows_across(self):
        s = spec("flow", [el("a"), el("b"), el("c")], [ln("a", "b"), ln("b", "c")])
        td, lr = parse(dr.svg(s)), parse(dr.svg(dict(s, direction="LR")))
        self.assertGreater(int(td.get("height")), int(td.get("width")))
        self.assertGreater(int(lr.get("width")), int(lr.get("height")))


class Determinism(unittest.TestCase):
    def test_same_spec_same_output(self):
        for s in (flow_spec(), seq_spec(), ctx_spec()):
            self.assertEqual(dr.svg(s), dr.svg(s))
            self.assertEqual(dr.mermaid(s), dr.mermaid(s))
            self.assertEqual(dr.svg(s), dr.svg(__import__("copy").deepcopy(s)))


if __name__ == "__main__":
    unittest.main()
