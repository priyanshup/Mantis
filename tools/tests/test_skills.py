"""tools/skills.py: the manifest, verify, and an idempotent install that never overwrites. Fixture skills in a temp folder; the real repo's manifest is checked too."""
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import skills


def make_skill(folder, name, description="Draft something for the owner. Use when asked. Do not use for anything else.", body="body"):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n", encoding="utf-8")


class Fixture(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(); r = Path(self.tmp.name)
        self.old = (skills.ROOT, skills.MANIFEST, skills.PROJECT, skills.USER, skills.TEMPLATES, skills.SETTINGS, skills.INSTANCE)
        skills.ROOT = r; skills.MANIFEST = r / "docs" / "system" / "skills.manifest.json"; skills.PROJECT = r / ".claude" / "skills"; skills.USER = r / "home" / "skills"
        skills.TEMPLATES = r / "mantis" / "TEMPLATES"; skills.SETTINGS = r / ".claude" / "settings.local.json"; skills.INSTANCE = r / "mantis" / "config" / "skills.json"
        skills.TEMPLATES.mkdir(parents=True); (skills.TEMPLATES / "t.md").write_text("t", encoding="utf-8"); skills.MANIFEST.parent.mkdir(parents=True)
        self.r = r

    def tearDown(self):
        (skills.ROOT, skills.MANIFEST, skills.PROJECT, skills.USER, skills.TEMPLATES, skills.SETTINGS, skills.INSTANCE) = self.old; self.tmp.cleanup()

    def entry(self, name, typ="project", **kw):
        e = {"name": name, "purpose": "p", "type": typ, "source": "s", "commit": "n/a", "licence": "MIT", "attribution": "a", "local_changes": "none", "trigger": "t", "templates": ["t.md"], "checksum": "", "availability": "required"}
        e.update(kw); return e

    def write(self, entries):
        for e in entries:
            if not e["checksum"]:
                f = skills.where(e)
                if (f / "SKILL.md").exists():
                    e["checksum"] = skills.checksum(f)
        skills.MANIFEST.write_text(json.dumps({"skills": entries}), encoding="utf-8")


class Verify(Fixture):
    def test_a_clean_set_passes(self):
        make_skill(skills.PROJECT / "a", "a"); self.write([self.entry("a")])
        self.assertEqual([p for p in skills.problems() if p[0] == "fail"], [])

    def test_changed_missing_and_undeclared_skills_fail(self):
        make_skill(skills.PROJECT / "a", "a"); make_skill(skills.PROJECT / "b", "b"); self.write([self.entry("a"), self.entry("gone")])
        make_skill(skills.PROJECT / "a", "a", body="edited")
        msgs = " | ".join(m for s, m in skills.problems() if s == "fail")
        self.assertIn("a changed since the manifest", msgs); self.assertIn("gone is not installed", msgs); self.assertIn("b is in .claude/skills but not in the manifest", msgs)

    def test_a_drafting_skill_must_say_when_not_to_use_it_and_its_templates_must_exist(self):
        make_skill(skills.PROJECT / "a", "a", description="Draft something for the owner. Use when asked, always."); self.write([self.entry("a", kind="drafting", templates=["nope.md"])])
        msgs = " | ".join(m for s, m in skills.problems() if s == "fail")
        self.assertIn("when not to use it", msgs); self.assertIn("template nope.md", msgs)

    def test_an_unquoted_colon_in_the_frontmatter_fails_because_loaders_then_lose_the_name(self):
        make_skill(skills.PROJECT / "a", "a", description="Draft something for the owner: what shipped. Use when asked. Do not use for anything else."); self.write([self.entry("a")])
        self.assertTrue(any("not valid YAML" in m for s, m in skills.problems()))

    def test_the_name_in_the_file_must_match(self):
        make_skill(skills.PROJECT / "a", "other"); self.write([self.entry("a")])
        self.assertTrue(any("names itself" in m for s, m in skills.problems()))

    def test_line_endings_do_not_change_the_checksum(self):
        make_skill(skills.PROJECT / "a", "a"); c = skills.checksum(skills.PROJECT / "a")
        p = skills.PROJECT / "a" / "SKILL.md"; p.write_bytes(p.read_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))   # Windows already wrote CRLF; make sure of it
        self.assertEqual(skills.checksum(skills.PROJECT / "a"), c)


class Install(Fixture):
    def vendored(self, name="u"):
        v = self.r / "docs" / "system" / "vendor" / name; make_skill(v, name); (v / "LICENSE").write_text("MIT", encoding="utf-8"); return v

    def test_a_user_skill_is_copied_from_the_repo_once_and_never_overwritten(self):
        v = self.vendored(); self.write([self.entry("u", "user", checksum=skills.checksum(v))])
        lines, failed = skills.install(); self.assertFalse(failed); self.assertTrue((skills.USER / "u" / "SKILL.md").exists()); self.assertIn("installed from the copy", lines[0])
        (skills.USER / "u" / "SKILL.md").write_text("---\nname: u\ndescription: my own version of it, do not lose it\n---\nmine\n", encoding="utf-8")
        lines, failed = skills.install()
        self.assertIn("already there", lines[0]); self.assertIn("left alone", lines[0]); self.assertIn("mine", (skills.USER / "u" / "SKILL.md").read_text(encoding="utf-8"))

    def test_a_copy_that_does_not_match_its_checksum_is_refused(self):
        self.vendored(); self.write([self.entry("u", "user", checksum="0" * 64)])
        lines, failed = skills.install(); self.assertTrue(failed); self.assertIn("does not match", lines[0]); self.assertFalse((skills.USER / "u").exists())

    def test_a_pinned_commit_is_fetched_and_checked(self):
        src = self.r / "remote"; make_skill(src, "g"); (src / "LICENSE").write_text("MIT", encoding="utf-8")
        good = skills.checksum(src)   # before git adds its own folder
        run = lambda *a: subprocess.run(["git", "-C", str(src), "-c", "user.name=t", "-c", "user.email=t@t", *a], capture_output=True, text=True, check=True, env=skills.git_env())
        try:
            run("init", "-q"); run("add", "."); run("commit", "-qm", "x"); commit = run("rev-parse", "HEAD").stdout.strip()
        except (OSError, subprocess.CalledProcessError):
            self.skipTest("git is not available")
        self.write([self.entry("g", "user", checksum=good, fetch={"repo": str(src), "commit": commit})])
        lines, failed = skills.install(); self.assertFalse(failed, lines); self.assertTrue((skills.USER / "g" / "SKILL.md").exists())
        shutil.rmtree(skills.USER / "g"); self.write([self.entry("g", "user", checksum="1" * 64, fetch={"repo": str(src), "commit": commit})])
        lines, failed = skills.install(); self.assertTrue(failed); self.assertIn("do not match", lines[0]); self.assertFalse((skills.USER / "g").exists())
        self.write([self.entry("g", "user", checksum=good, fetch={"repo": str(src), "commit": "0" * 40})])
        lines, failed = skills.install(); self.assertTrue(failed); self.assertIn("could not fetch", lines[0])

    def test_git_children_do_not_inherit_a_hooks_repo(self):
        from unittest import mock
        with mock.patch.dict("os.environ", {"GIT_DIR": "x", "GIT_INDEX_FILE": "y", "GIT_WORK_TREE": "z", "PATH_KEEP": "1"}):
            env = skills.git_env()
        self.assertFalse([k for k in env if k.startswith("GIT_")]); self.assertEqual(env["PATH_KEEP"], "1")

    def test_a_missing_project_skill_is_reported_and_an_optional_user_skill_is_not_a_failure(self):
        self.write([self.entry("p"), self.entry("opt", "user", availability="optional", checksum="not recorded")])
        lines, failed = skills.install(); self.assertTrue(failed); self.assertIn("MISSING", lines[0]); self.assertIn("optional", lines[1])

    def test_the_owners_skill_settings_are_restored_without_overwriting_what_is_set(self):
        self.write([]); skills.INSTANCE.parent.mkdir(parents=True)
        skills.INSTANCE.write_text(json.dumps({"overrides": {"a": "user-invocable-only", "b": "off"}}), encoding="utf-8")
        skills.SETTINGS.parent.mkdir(parents=True, exist_ok=True); skills.SETTINGS.write_text(json.dumps({"skillOverrides": {"b": "on"}, "other": 1}), encoding="utf-8")
        skills.install(); got = json.loads(skills.SETTINGS.read_text(encoding="utf-8"))
        self.assertEqual(got["skillOverrides"], {"b": "on", "a": "user-invocable-only"}); self.assertEqual(got["other"], 1)
        skills.install(); self.assertEqual(json.loads(skills.SETTINGS.read_text(encoding="utf-8")), got, "a second run changes nothing")


class RealRepo(unittest.TestCase):
    def test_the_real_manifest_verifies_and_covers_every_project_skill(self):
        bad = [m for s, m in skills.problems() if s == "fail"]
        self.assertEqual(bad, [], bad)

    def test_the_new_drafting_skills_are_all_present_with_their_templates(self):
        want = {"weekly-impact-log", "decision-record", "stakeholder-update", "executive-one-pager", "prd-reviewer", "premortem-release-readiness", "stakeholder-map", "quarterly-results-review"}
        got = {e["name"]: e for e in skills.load()}
        self.assertTrue(want <= set(got))
        for n in want:
            self.assertEqual(got[n]["kind"], "drafting"); self.assertTrue(got[n]["templates"])


if __name__ == "__main__":
    unittest.main()
