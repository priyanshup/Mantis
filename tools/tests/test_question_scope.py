"""What "not waiting on others" (the old "For you" and "yours") really means. scope_of has no assignment to the owner: a question is either waiting on a
named person (open, someone named to answer) or it is not. A named person on a question that is not open does not make it theirs, and nothing marks a
question as assigned to the user, so no screen may say it is."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import unittest

from pagebuild.day import scope_of


def q(status="Open", ask=None, kind="question"):
    return {"kind": kind, "status": status, "ask": ask}


class Scope(unittest.TestCase):
    def test_an_open_question_with_someone_named_is_waiting_on_them(self):
        self.assertEqual(scope_of(q("Open", {"name": "Sam Rivera", "how": "named"})), "others")

    def test_an_open_question_with_no_one_named_is_not_waiting_on_others(self):
        self.assertEqual(scope_of(q("Open", None)), "you")

    def test_an_unconfirmed_question_with_a_suggested_person_is_still_not_waiting_on_others(self):
        self.assertEqual(scope_of(q("Unconfirmed", {"name": "Sam Rivera", "how": "suggested"})), "you")   # a suggestion is not a confirmed owner

    def test_names_and_terms_to_confirm_are_housekeeping(self):
        self.assertEqual(scope_of(q("Open", None, kind="name")), "tidy")

    def test_the_model_has_no_assignment_to_the_user(self):
        # the only owner field is `ask` (who can answer); there is no "assigned_to": an explicit assignment cannot be recorded today
        import entry, inspect
        self.assertNotIn("assigned_to", inspect.getsource(entry))


if __name__ == "__main__":
    unittest.main()
