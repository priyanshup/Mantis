"""A crowd of newer same-topic digests must not push out the sources of the conflict the question is about
(tools/search.py topic_conflict_passages; evaluation case K10). Temporary index and register; nothing real is read."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import tempfile, unittest
from pathlib import Path

import search

OLD_A, OLD_B = ("MANTIS-" + "DOC-" + str(n) for n in (9101, 9102))
NEW = ["MANTIS-" + "DOC-" + str(n) for n in (9201, 9202, 9203)]
WORDS = ["distributor", "promotions", "november", "2026"]


class TopicConflict(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.reg = Path(self.tmp.name) / "conflicts"
        self.reg.mkdir()
        (self.reg / "MANTIS-CFL-1.md").write_text(
            f"### MANTIS-CFL-1\n\n- **Topic:** Whether distributor promotions ship in November 2026 or later\n- **Digests affected:** {OLD_A}, {OLD_B}\n", encoding="utf-8")
        (self.reg / "MANTIS-CFL-01.md").write_text(
            f"### MANTIS-CFL-01\n\n- **Topic:** Whether distributor stock is set by hand\n- **Digests affected:** {OLD_A}, {NEW[0]}\n", encoding="utf-8")
        self.con = search.connect(Path(self.tmp.name) / "s.db")
        self.addCleanup(self.con.close)
        rows = [(OLD_A, "Distributor promotions go live in November 2026"), (OLD_B, "Distributor promotions moved to Q1 2027")]
        rows += [(d, "Distributor promotions November 2026 status update, promotions distributor November") for d in NEW]
        for doc, text in rows:
            self.con.execute("INSERT INTO chunks(text, title, kind, ref, doc, path) VALUES (?, ?, 'source', ?, ?, ?)", (text, doc, doc, doc, doc))
        self.query = search.fts_query(WORDS)

    def test_both_sources_of_the_matching_conflict_are_added_when_neither_is_picked(self):
        picked = [(d, "t", "x") for d in NEW]   # newer digests filled the pack
        got = search.topic_conflict_passages(self.con, picked, self.query, WORDS, self.reg)
        self.assertEqual({d for d, _, _ in got}, {OLD_A, OLD_B})

    def test_a_source_already_picked_is_not_added_twice(self):
        got = search.topic_conflict_passages(self.con, [(OLD_A, "t", "x")], self.query, WORDS, self.reg)
        self.assertEqual([d for d, _, _ in got], [OLD_B])

    def test_a_conflict_on_another_topic_adds_nothing(self):
        got = search.topic_conflict_passages(self.con, [], search.fts_query(["pallet", "layers", "stacking"]), ["pallet", "layers", "stacking"], self.reg)
        self.assertEqual(got, [])
        # one shared word is not enough: only the stock conflict shares "distributor"
        got = search.topic_conflict_passages(self.con, [], self.query, ["distributor", "pricing", "reports", "weekly"], self.reg)
        self.assertEqual(got, [])

    def test_a_missing_register_adds_nothing(self):
        self.assertEqual(search.topic_conflict_passages(self.con, [], self.query, WORDS, Path(self.tmp.name) / "nope"), [])


if __name__ == "__main__":
    unittest.main()
