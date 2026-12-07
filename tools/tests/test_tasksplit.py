"""tasksplit.py: the plan parser, the offline lint (unknown ids, cycles, unused criteria), the word-for-word description check and the link comparison. A made-up plan and made-up Jira fields; no network."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import unittest

import tasksplit as ts

PLAN = """\
TASK LIST
#1  [BE] Add the thing
Description: Add the thing.
AC IDs: AC-XX-01

#2  [FE] [Storefront] Show the thing
Description: Show the thing. Can start with mocks.
AC IDs: AC-XX-01, AC-XX-02

#3  [BE] Data model
Description: Make the tables.
No separate acceptance criteria.

LINK LIST
#3 blocks #1
#1 blocks #2

ACCEPTANCE CRITERIA LIBRARY
AC-XX-01 - First
Given: the thing exists
When: a user opens it
Then: it is shown

AC-XX-02 - Second
Given: it is empty
When: a user opens it
Then: "Nothing yet – add one." is shown
"""


def fields(desc, comp="Secondary", typ="Task", **kw):
    f = {"components": [{"name": comp}], "issuetype": {"name": typ}, "description": desc, "assignee": None, "labels": []}
    f.update(kw)
    return f


class Parse(unittest.TestCase):
    def test_layout(self):
        p = ts.parse_plan(PLAN)
        self.assertEqual(sorted(p["tasks"]), [1, 2, 3])
        self.assertEqual(p["tasks"][2]["acs"], ["AC-XX-01", "AC-XX-02"])
        self.assertTrue(p["tasks"][2]["mocks"])
        self.assertEqual(p["tasks"][2]["desc"], "Show the thing.")
        self.assertEqual(p["tasks"][3]["acs"], [])
        self.assertEqual(p["links"], [(3, 1), (1, 2)])
        self.assertEqual(sorted(p["lib"]), ["AC-XX-01", "AC-XX-02"])

    def test_format_example_parses_and_lints_clean(self):
        p = ts.parse_plan(ts.FORMAT)
        self.assertEqual(len(p["tasks"]), 2)
        self.assertEqual(ts.lint(p), [])


class Lint(unittest.TestCase):
    def test_clean(self):
        self.assertEqual(ts.lint(ts.parse_plan(PLAN)), [])

    def test_problems(self):
        bad = PLAN.replace("AC IDs: AC-XX-01, AC-XX-02", "AC IDs: AC-XX-01, AC-XX-09").replace("#1 blocks #2", "#1 blocks #2\n#2 blocks #1\n#1 blocks #7")
        text = "\n".join(ts.lint(ts.parse_plan(bad)))
        self.assertIn("AC-XX-09 is not in the library", text)
        self.assertIn("AC-XX-02 is in the library but on no task", text)
        self.assertIn("#7: no such task", text)
        self.assertIn("cycle:", text)

    def test_empty_plan(self):
        self.assertIn("no tasks found", ts.lint(ts.parse_plan("hello"))[0])


class Description(unittest.TestCase):
    def setUp(self):
        self.p = ts.parse_plan(PLAN)

    def good(self):
        return ("Description\nShow the thing.\nFrontend can start with mocks before the blocking backend task is ready.\n\n"
                "Acceptance criteria\nAC-XX-01 - First\nGiven: the thing exists\nWhen: a user opens it\nThen: it is shown\n\n"
                "AC-XX-02 - Second\nGiven: it is empty\nWhen: a user opens it\nThen: \"Nothing yet - add one.\" is shown")

    def run_check(self, n, desc, **kw):
        return ts.check_task(n, self.p["tasks"][n], fields(desc, **kw), self.p["lib"], "Secondary", "Task")

    def test_matches(self):
        self.assertEqual(self.run_check(2, self.good()), [])

    def test_wiki_markup_and_dashes_are_ignored(self):
        self.assertEqual(self.run_check(2, self.good().replace("Description", "*Description*").replace("Show the thing.", "{{Show}} the thing.")), [])

    def test_reworded_then_is_found(self):
        out = self.run_check(2, self.good().replace("Then: it is shown", "Then: it appears"))
        self.assertEqual(out, ["AC-XX-01: the Then text is missing or reworded"])

    def test_missing_extra_and_mocks(self):
        d = self.good().replace("AC-XX-02", "AC-XX-03").replace("Frontend can start with mocks", "Frontend can wait")
        out = "\n".join(self.run_check(2, d))
        self.assertIn("AC-XX-02 is missing", out)
        self.assertIn("not planned for this task: ['AC-XX-03']", out)
        self.assertIn("mocks", out)

    def test_no_criteria_task(self):
        self.assertEqual(self.run_check(3, "Make the tables.\nNo separate acceptance criteria."), [])
        self.assertIn("No separate acceptance criteria", self.run_check(3, "Make the tables.")[0])
        self.assertTrue(any("not planned" in x for x in self.run_check(3, "Make the tables.\nAC-XX-01 - First")))

    def test_fields(self):
        out = "\n".join(self.run_check(3, "Make the tables.\nNo separate acceptance criteria.", comp="Other", typ="Story",
                                       assignee={"name": "x"}, labels=["a"]))
        for word in ("component", "type is Story", "assignee", "labels"):
            self.assertIn(word, out)

    def test_no_description(self):
        self.assertEqual(self.run_check(1, ""), ["NO DESCRIPTION"])


class Links(unittest.TestCase):
    def issues(self, links):
        return [{"key": "X-1", "fields": {"issuelinks": links}}, {"key": "X-2", "fields": {"issuelinks": []}}, {"key": "X-3", "fields": {"issuelinks": []}}]

    def test_direction_and_extras(self):
        p = ts.parse_plan(PLAN)
        key_of = {1: "X-1", 2: "X-2", 3: "X-3"}
        # X-1 is blocked by X-3 (right), X-1 is blocked by X-2 (wrong way), X-1 relates to X-2 (other type)
        iss = self.issues([{"type": {"name": "Blocks"}, "inwardIssue": {"key": "X-3"}},
                           {"type": {"name": "Blocks"}, "inwardIssue": {"key": "X-2"}},
                           {"type": {"name": "Relates"}, "outwardIssue": {"key": "X-2"}}])
        missing, extra, other = ts.compare_links(p, key_of, iss, "Blocks")
        self.assertEqual(missing, [("X-1", "X-2")])
        self.assertEqual(extra, [("X-2", "X-1")])
        self.assertEqual(other, [("X-1", "Relates", "X-2")])


class EpicTable(unittest.TestCase):
    def test_rows(self):
        lib = ts.parse_plan(PLAN)["lib"]
        table = "|AC-XX-01|First: x|the thing exists|a user opens it|it is shown|\n|AC-XX-02|Second|it is empty|a user opens it|different|"
        missing, diff = ts.check_epic_criteria(table, lib)
        self.assertEqual((missing, diff), ([], ["AC-XX-02"]))
        self.assertEqual(ts.check_epic_criteria("", lib)[0], ["AC-XX-01", "AC-XX-02"])


if __name__ == "__main__":
    unittest.main()
