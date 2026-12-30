"""IMP-101: four faults that hid real content from the owner. Each test describes what the owner must see.
1. A card that starts with a byte-order mark is read like any other, and the lint names it.
2. `atl.py issue` puts the issue in the index, so the Jira tab sees it without a full sync.
3. A Jira Feature shared by two cards is reported, and a story that names its card is mapped there.
4. A feature with stories but no page or epic opens its first story under Drafts, not an empty placeholder."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import tempfile, unittest
from pathlib import Path
from unittest import mock

import atl, entry; from knowledge import frontmatter
from atlassian import atl_updates
from atlassian import atl_jira
from pagebuild import feature

BOM = "﻿"


class ByteOrderMark(unittest.TestCase):
    CARD = "---\ntitle: Promotions\njira: CUD-1\n---\nBody line\n"

    def test_a_card_with_a_leading_bom_is_read_like_one_without(self):
        self.assertEqual(frontmatter.parse(BOM + self.CARD), frontmatter.parse(self.CARD))
        self.assertEqual(frontmatter.parse(BOM + self.CARD)["jira"], "CUD-1")

    def test_the_body_after_a_bom_card_is_unchanged(self):
        self.assertEqual(frontmatter.split(BOM + self.CARD)[1], "Body line\n")

    def test_a_bom_in_the_middle_of_a_file_is_left_alone(self):
        self.assertEqual(frontmatter.split(self.CARD + BOM + "x")[1], "Body line\n" + BOM + "x")

    def test_the_lint_names_every_file_that_starts_with_a_bom_and_no_other(self):
        with tempfile.TemporaryDirectory() as d:
            bad, good = Path(d) / "bad.md", Path(d) / "good.md"
            bad.write_text(BOM + self.CARD, encoding="utf-8")
            good.write_text(self.CARD, encoding="utf-8")
            self.assertEqual(entry.files_with_bom([bad, good]), [bad])


class QuotedValues(unittest.TestCase):
    """L10 and L11 (2026-12-29): a quoted value keeps " #" and commas; an unquoted one keeps the old comment and comma rules."""

    def test_quoted_value_keeps_hash(self):
        self.assertEqual(frontmatter.parse('---\noriginal_title: "Release #2 plan"\n---\nbody\n')["original_title"], "Release #2 plan")

    def test_quoted_value_then_comment_drops_the_comment(self):
        self.assertEqual(frontmatter.parse('---\ntitle: "A #1" # note\n---\n')["title"], "A #1")

    def test_unquoted_value_still_drops_a_trailing_comment(self):
        self.assertEqual(frontmatter.parse("---\nversion: 3 # bumped\n---\n")["version"], "3")

    def test_quoted_comma_stays_in_one_list_item(self):
        self.assertEqual(frontmatter.parse('---\nkey_entities: ["Smith, John", OMS, \'a, b\']\n---\n')["key_entities"], ["Smith, John", "OMS", "a, b"])

    def test_plain_list_unchanged(self):
        self.assertEqual(frontmatter.parse("---\ntopics: [a, b , c,]\n---\n")["topics"], ["a", "b", "c"])
        self.assertEqual(frontmatter.parse("---\ntopics: []\n---\n")["topics"], [])


class IssueIndex(unittest.TestCase):
    ISSUE = {"key": "CUD-9", "fields": {"summary": "Odd one", "issuetype": {"name": "Task"}, "status": {"name": "Open"}, "parent": {"key": "CUD-1"},
                                        "updated": "2026-11-12T10:00:00.000+0000", "comment": {"comments": [{}, {}]}, "attachment": [{}]}}

    def test_an_index_entry_holds_what_the_jira_tab_needs(self):
        e = atl_jira.index_entry(self.ISSUE, "# CUD-9\nSee page 12345", [{"url": "https://x/y"}], ["CUD"])
        self.assertEqual((e["summary"], e["type"], e["status"], e["parent"]), ("Odd one", "Task", "Open", "CUD-1"))
        self.assertEqual((e["updated"], e["comments"], e["attachments"], e["remote"]), ("2026-11-12T10:00:00.000+0000", 2, 1, [{"url": "https://x/y"}]))
        self.assertTrue(e["hash"])

    def test_reading_one_issue_saves_it_and_puts_it_in_the_index(self):
        fake = mock.Mock(calls=0)
        with tempfile.TemporaryDirectory() as d, mock.patch.object(atl.atl_store, "MIRROR", Path(d)), \
                mock.patch.object(atl.atl_client, "connect", lambda kind: fake), mock.patch.object(atl, "cfg", lambda: {"scope": {"jira_projects": ["CUD"]}}), \
                mock.patch.object(atl, "jira_fields", lambda c, conf: ({}, [])), mock.patch.object(atl_jira, "search", lambda c, jql, fields, **k: [dict(self.ISSUE)]), \
                mock.patch.object(atl_jira, "full_comments", lambda c, i: None), mock.patch.object(atl_jira, "remote_pages", lambda c, k: []), \
                mock.patch.object(atl_jira, "render", lambda i, n, c, r=(): "# CUD-9\n"), mock.patch.object(atl, "say", lambda *a: None):
            atl.atl_store.save_index("jira", {"CUD-1": {"summary": "Epic"}})
            atl.cmd_issue(["CUD-9"])
            index = atl.atl_store.load_index("jira")
            self.assertEqual(atl.atl_store.read("jira/issues/CUD-9.md"), "# CUD-9\n")
            self.assertEqual(index["CUD-9"]["parent"], "CUD-1")
            self.assertIn("CUD-1", index, "the issues already in the index stay")


class SharedFeatures(unittest.TestCase):
    CONF = {"card_jira": {"pricing": {"feature": "CUD-3815", "items": []}, "promotions": {"feature": "CUD-3815", "items": ["CUD-4001"]}, "analytics": {"feature": "CUD-4078", "items": []}}}

    def test_a_feature_two_cards_share_is_reported_with_both_cards(self):
        self.assertEqual(atl_updates.shared_features(self.CONF), {"CUD-3815": ["pricing", "promotions"]})

    def test_no_shared_feature_means_nothing_to_report(self):
        self.assertEqual(atl_updates.shared_features({"card_jira": {"a": {"feature": "X-1"}, "b": {"feature": "X-2"}}}), {})
        self.assertEqual(atl_updates.shared_features({}), {})

    def test_a_story_that_names_its_card_maps_there_and_a_shared_feature_alone_maps_nowhere(self):
        index = {"CUD-3815": {"parent": ""}, "CUD-4500": {"parent": "CUD-3815"}}
        self.assertIsNone(atl_updates.card_of("CUD-4500", index, self.CONF, extra={}))   # ambiguous: stays unmapped, no first-card-wins
        self.assertIsNone(atl_updates.card_of("CUD-3815", index, self.CONF, extra={}))
        self.assertEqual(atl_updates.card_of("CUD-4500", index, self.CONF, extra={"CUD-4500": "promotions"}), "promotions")

    def test_an_explicit_item_under_a_shared_feature_still_maps(self):
        index = {"CUD-3815": {"parent": ""}, "CUD-4001": {"parent": "CUD-3815"}, "CUD-4002": {"parent": "CUD-4001"}}
        self.assertEqual(atl_updates.card_of("CUD-4002", index, self.CONF, extra={}), "promotions")

    def test_a_child_of_a_story_that_names_its_card_follows_it(self):
        index = {"CUD-3815": {"parent": ""}, "CUD-4500": {"parent": "CUD-3815"}, "CUD-4501": {"parent": "CUD-4500"}}
        self.assertEqual(atl_updates.card_of("CUD-4501", index, self.CONF, extra={"CUD-4500": "promotions"}), "promotions")

    def test_story_owners_come_from_the_jira_and_feature_lines_of_mantis_stories(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "epics").mkdir()
            (root / "epics" / "a.md").write_text("---\nfeature: promotions\njira: CUD-4500\n---\nbody\n", encoding="utf-8")
            (root / "epics" / "b.md").write_text("---\nfeature: analytics\n---\nno jira key\n", encoding="utf-8")
            (root / "epics" / "c.md").write_text("---\njira: CUD-4600\n---\nno card named\n", encoding="utf-8")
            (root / "epics" / "d.md").write_text("---\nfeature: telesales\njira: none\n---\nnot in Jira yet\n", encoding="utf-8")
            self.assertEqual(atl_updates.story_owners([root / "epics"]), {"CUD-4500": "promotions"})


if __name__ == "__main__":
    unittest.main()
