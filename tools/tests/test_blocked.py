"""Blocked tickets (tools/blocked.py): only explicit evidence counts, the reason is "not recorded" when Jira holds none, and quiet is never blocked."""
import sys, tempfile, unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import blocked


class Parts(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = blocked.M
        blocked.M = Path(self.tmp.name)
        self.addCleanup(setattr, blocked, "M", self.old)
        (blocked.M / "mirror" / "jira" / "issues").mkdir(parents=True)

    def issue(self, key, text):
        (blocked.M / "mirror" / "jira" / "issues" / f"{key}.md").write_text(text, encoding="utf-8")

    def test_blockers_comment_assignee_and_priority_are_read_as_evidence(self):
        self.issue("CUD-1", "# CUD-1: x\n\n- Assignee: Sam\n- Priority: High\n\n## Linked issues\n- is blocked by CUD-2: Fix the thing [In Progress]\n- is blocked by CUD-3: Old [Done]\n\n"
                          "## Comments (1)\n\n**Pat, 2026-10-15:** waiting for the vendor\n")
        ev = blocked._evidence("CUD-1")
        self.assertEqual((ev["assignee"], ev["priority"]), ("Sam", "High"))
        self.assertEqual([b["key"] for b in ev["blockers"]], ["CUD-2", "CUD-3"])
        self.assertEqual(ev["last_comment"], {"who": "Pat", "date": "2026-10-15", "text": "waiting for the vendor"})

    def test_no_link_and_no_comment_is_no_evidence_not_a_made_up_reason(self):
        self.issue("CUD-4", "# CUD-4: y\n\n- Assignee: Unassigned\n- Priority: Medium\n")
        ev = blocked._evidence("CUD-4")
        self.assertEqual((ev["blockers"], ev["last_comment"]), ([], None))
        self.assertEqual(blocked._evidence("MISSING")["blockers"], [])   # a ticket missing from the mirror says nothing

    def test_waiting_on_a_blocked_ticket_is_listed_and_other_dependencies_are_only_counted(self):
        item = lambda k, kind, st: {"key": k, "summary": "s", "kind": kind, "assignee": "", "priority": "", "updated": "2026-10-01", "card_title": "C", "last_comment": None,
                                    "blockers": [{"key": "Z", "summary": "", "status": st}] if kind == "linked" else []}
        data = {"as_of": "2026-11-30T10:21", "elsewhere": 2, "items": [item("S-1", "status", ""), item("L-1", "linked", "Blocked"), item("L-2", "linked", "To do")]}
        st, chain, rest = blocked.split(data)
        self.assertEqual(([i["key"] for i in st], [i["key"] for i in chain], [i["key"] for i in rest]), (["S-1"], ["L-1"], ["L-2"]))
        text = "\n".join(blocked.lines(data))
        self.assertIn("fetched 2026-11-30T10:21", text)   # the freshness date is in the heading
        self.assertIn("not called blocked because it has been quiet", text)
        self.assertNotIn("L-2", text)
        self.assertIn("1 more open tickets", text)
        self.assertIn("2 more on cards you do not follow", text)


if __name__ == "__main__":
    unittest.main()
