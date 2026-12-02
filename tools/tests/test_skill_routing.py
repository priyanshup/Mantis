"""Skill routing and references, checked without a model: the trigger phrases the owner uses are in exactly one skill's description, every command a skill tells Claude to
run exists with that subcommand, and every template it names is on disk. (Whether a model picks the right skill from a real prompt is not tested here.)"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import skills

ROOT = skills.ROOT
PROMPTS = [   # (what the owner says, the skill that should run)
    ("what did I achieve this week", "weekly-impact-log"), ("log my week", "weekly-impact-log"), ("what did I ship this week", "weekly-impact-log"),
    ("write this up for leadership", "executive-one-pager"), ("I need a decision from the director", "executive-one-pager"),
    ("review this PRD", "prd-reviewer"), ("check this spec", "prd-reviewer"),
    ("are we ready to launch", "premortem-release-readiness"), ("premortem for the stock upload release", "premortem-release-readiness"),
    ("who do I need to align", "stakeholder-map"), ("map the people around this", "stakeholder-map"),
    ("log this decision", "decision-record"), ("record that we decided to ship in March", "decision-record"),
    ("quarterly review", "quarterly-results-review"), ("how did the quarter go", "quarterly-results-review"),
    ("status for leadership", "stakeholder-update"), ("what should I tell the director", "stakeholder-update"),
]


def description(name):
    return skills._frontmatter(skills.PROJECT / name)["description"]


def phrases(name):
    return [q.lower() for q in re.findall(r'"([^"]+)"', description(name))]


def route(prompt):
    p = prompt.lower(); hits = []
    for e in skills.load():
        if e.get("kind") != "drafting":
            continue
        for q in phrases(e["name"]):
            core = re.sub(r"\b(x|y|z)\b", "", q).strip()
            if core and (core in p or all(w in p for w in core.split() if len(w) > 3)):
                hits.append(e["name"]); break
    return hits


class Routing(unittest.TestCase):
    def test_each_sample_prompt_reaches_exactly_its_skill(self):
        for prompt, want in PROMPTS:
            got = route(prompt)
            self.assertEqual(got, [want], f"{prompt!r} should reach only {want}, got {got}")

    def test_the_description_says_when_to_use_and_when_not_to(self):
        for e in skills.load():
            if e.get("kind") == "drafting":
                d = description(e["name"])
                self.assertIn("Use when", d, e["name"]); self.assertIn("Do not use", d, e["name"])


class References(unittest.TestCase):
    def test_every_command_a_skill_runs_exists_with_that_subcommand(self):
        for e in skills.load():
            if e["type"] != "project":
                continue
            text = (skills.PROJECT / e["name"] / "SKILL.md").read_text(encoding="utf-8")
            for tool, sub in re.findall(r"python tools/([a-z_]+)\.py(?: ([a-z-]+))?", text):
                src = ROOT / "tools" / f"{tool}.py"
                self.assertTrue(src.exists(), f"{e['name']} names tools/{tool}.py, which does not exist")
                if sub:
                    self.assertIn(sub, src.read_text(encoding="utf-8"), f"{e['name']}: tools/{tool}.py has no {sub!r}")

    def test_every_skill_points_at_the_shared_contract_and_its_template(self):
        for e in skills.load():
            if e.get("kind") != "drafting":
                continue
            text = (skills.PROJECT / e["name"] / "SKILL.md").read_text(encoding="utf-8")
            self.assertIn("docs/rules/workflow/drafting.md", text, e["name"])
            for t in e["templates"]:
                self.assertIn(t, text, f"{e['name']} should name its template {t}")
                self.assertTrue((skills.TEMPLATES / t).exists())
        self.assertTrue((ROOT / "docs" / "rules" / "workflow" / "drafting.md").exists())

    def test_no_drafting_skill_carries_company_detail_or_a_personal_name(self):
        import re
        import leakcheck   # the owner's local names (people, companies, markets) come from this instance's knowledge and config, so they are never written into the engine's tests
        terms = leakcheck.denylist()
        for e in skills.load():
            if e.get("kind") != "drafting":
                continue
            blob = (skills.PROJECT / e["name"] / "SKILL.md").read_text(encoding="utf-8")
            for t, rx in terms:
                self.assertIsNone(rx.search(blob), f"{e['name']} names a local name: company and personal detail belong in instance config")
            self.assertIsNone(re.search(r"[\w.]+@[\w.]+\.\w+|https?://(?!github\.com)", blob), f"{e['name']} holds an address or a link")

if __name__ == "__main__":
    unittest.main()
