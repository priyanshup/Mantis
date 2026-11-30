"""Conflict-aware evidence (tools/search.py): a source in a known conflict brings its counterpart into the pack.
A temporary index and a temporary conflict register stand in; nothing real is read."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import tempfile, unittest
from pathlib import Path

import search


D1, D2, D3, D4 = ("MANTIS-" + "DOC-" + str(n) for n in (9001, 9002, 9003, 9004))   # made-up ids, built here so no literal id is in the file


def entry(folder, n, docs, topic):
    (Path(folder) / f"MANTIS-CFL-{n}.md").write_text(
        f"### MANTIS-CFL-{n}\n\n- **Topic:** {topic}\n- **Status:** Open\n- **Digests affected:** {', '.join(docs)}\n", encoding="utf-8")


class Partners(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.reg = Path(self.tmp.name) / "conflicts"
        self.reg.mkdir()
        entry(self.reg, "901", [D1, D2], "Whether the pilot distributor list includes Acme")
        entry(self.reg, "902", [D1, D3], "Which roadmap quarter holds tiered promotions")
        self.con = search.connect(Path(self.tmp.name) / "s.db")
        self.addCleanup(self.con.close)   # runs before the folder is removed
        for doc, text in ((D1, "The pilot distributors list names Acme"), (D2, "Acme is the pilot distributor in the field"),
                          (D3, "The pilot distributor roadmap puts tiered promotions in the next quarter"), (D4, "Unrelated pilot distributor text")):
            self.con.execute("INSERT INTO chunks(text, title, kind, ref, doc, path) VALUES (?, ?, 'source', ?, ?, ?)", (text, doc, doc, doc, doc))
        self.query = search.fts_query(["pilot", "distributor", "acme"])
        self.partners = search.conflict_partners(self.reg)

    def test_the_register_gives_each_documents_counterparts_and_the_conflict_topics(self):
        self.assertEqual(set(self.partners[D1]), {D2, D3})
        self.assertIn("Acme", self.partners[D1][D2])
        self.assertEqual(set(self.partners[D2]), {D1})

    def test_a_picked_source_in_a_conflict_brings_its_counterpart(self):
        got = search.partner_passages(self.con, [(D1, "t", "x")], self.query, ["pilot", "distributor", "acme"], self.partners, cap=1)
        self.assertEqual([d for d, _, _ in got], [D2])   # the conflict about Acme, not the one about quarters

    def test_a_counterpart_already_picked_is_not_added_twice(self):
        got = search.partner_passages(self.con, [(D1, "t", "x"), (D2, "t", "y")], self.query, ["acme"], self.partners, cap=2)
        self.assertEqual([d for d, _, _ in got], [D3])

    def test_the_cap_limits_how_much_is_added(self):
        got = search.partner_passages(self.con, [(D1, "t", "x")], self.query, ["pilot"], self.partners, cap=1)
        self.assertEqual(len(got), 1)
        self.assertEqual(search.partner_passages(self.con, [(D1, "t", "x")], self.query, ["pilot"], self.partners, cap=0), [])

    def test_a_source_in_no_conflict_adds_nothing(self):
        self.assertEqual(search.partner_passages(self.con, [(D4, "t", "x")], self.query, ["pilot"], self.partners), [])

    def test_a_counterpart_with_no_matching_passage_is_skipped_not_invented(self):
        q = search.fts_query(["quarter"])
        got = search.partner_passages(self.con, [(D1, "t", "x")], q, ["quarter"], self.partners)
        self.assertEqual([d for d, _, _ in got], [D3])

    def test_a_missing_register_is_an_empty_map(self):
        self.assertEqual(search.conflict_partners(Path(self.tmp.name) / "nope"), {})

    def test_the_cache_follows_the_register(self):
        entry(self.reg, "903", [D4, D1], "Another")
        self.assertIn(D4, search.conflict_partners(self.reg)[D1])


if __name__ == "__main__":
    unittest.main()
