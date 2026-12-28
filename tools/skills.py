"""The skills Mantis relies on: one manifest, one command to restore them on a new machine (stdlib only).

    python tools/skills.py list                 every skill in the manifest, where it lives and whether it is present and unchanged
    python tools/skills.py verify               exit 1 if a skill is missing, changed since the manifest, undeclared, or has a bad definition
    python tools/skills.py install [--dry-run]  put back what is missing: user skills from the copy in the repo or a pinned commit, and your skill settings
    python tools/skills.py checksum NAME        the checksum to record in the manifest after you have reviewed a change to that skill

The manifest (docs/system/skills.manifest.json, version-controlled) records, for each skill: name, purpose, type, source, pinned commit, licence, attribution,
local changes, trigger, the templates it depends on, and a checksum of its files. Project skills live in .claude/skills and come with a clone, so a new machine works
offline. User skills (humanizer) are kept as a copy under docs/system/vendor with their licence and copied to ~/.claude/skills when absent. A skill with a pinned
`fetch` (repo and commit) is cloned at that commit and its checksum checked before anything is installed.
Install is idempotent and never overwrites: a skill that is already there and differs is left alone and reported. Your own skill settings (mantis/config/skills.json:
{"overrides": {"<skill>": "user-invocable-only"}}) are merged into .claude/settings.local.json for keys not already set there.
SkillSpector (tools/skillscan.py) scans skills for safety; this checks that they are present and unchanged.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import hashlib
import json
import re
import shutil
import os
import subprocess
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
MANIFEST = ROOT / "docs" / "system" / "skills.manifest.json"
PROJECT = ROOT / ".claude" / "skills"
USER = Path.home() / ".claude" / "skills"
TEMPLATES = ROOT / "mantis" / "TEMPLATES"
SETTINGS = ROOT / ".claude" / "settings.local.json"
INSTANCE = ROOT / "mantis" / "config" / "skills.json"
FIELDS = ("name", "purpose", "type", "source", "commit", "licence", "attribution", "local_changes", "trigger", "templates", "checksum")


def load():
    return json.loads(MANIFEST.read_text(encoding="utf-8"))["skills"]


def checksum(folder):
    """sha256 over every file's relative path and text (line endings made equal), so a clone on any machine matches."""
    h = hashlib.sha256()
    for p in sorted(Path(folder).rglob("*")):
        if p.is_file() and "__pycache__" not in p.parts and ".git" not in p.parts:
            data = p.read_bytes().replace(b"\r\n", b"\n")
            h.update(p.relative_to(folder).as_posix().encode() + b"\0" + data + b"\0")
    return h.hexdigest()


def _frontmatter(folder):
    text = (Path(folder) / "SKILL.md").read_text(encoding="utf-8")
    m = re.match(r"---\n(.*?)\n---", text.replace("\r\n", "\n"), re.S)
    if not m:
        return {}
    out, key = {}, None
    for line in m.group(1).split("\n"):
        mm = re.match(r"^([A-Za-z_-]+):\s*(.*)$", line)
        if mm:
            key = mm.group(1); out[key] = mm.group(2).strip().strip("|").strip()
        elif key and line.strip():
            out[key] = (out[key] + " " + line.strip()).strip()
    return out


def where(e):
    return (PROJECT if e["type"] == "project" else USER) / e["name"]


def vendored(e):
    return ROOT / "docs" / "system" / "vendor" / e["name"]


def state(e):
    folder = where(e)
    if not (folder / "SKILL.md").exists():
        return "missing"
    if e.get("checksum") == "not recorded":   # a skill whose files were never pinned (optional ones): present is all that can be said
        return "ok"
    return "ok" if checksum(folder) == e.get("checksum") else "changed"


def problems():
    """[(severity, message)]: severity 'fail' fails the check, 'info' is only reported."""
    out, skills = [], load()
    names = [e["name"] for e in skills]
    for d in sorted(PROJECT.iterdir()) if PROJECT.exists() else []:
        if (d / "SKILL.md").exists() and d.name not in names:
            out.append(("fail", f"{d.name} is in .claude/skills but not in the manifest; add it to docs/system/skills.manifest.json"))
    for e in skills:
        miss = [k for k in FIELDS if k not in e]
        if miss:
            out.append(("fail", f"{e['name']}: the manifest entry lacks {', '.join(miss)}")); continue
        st = state(e)
        if st == "missing":
            if e.get("availability") == "optional":
                out.append(("info", f"optional skill {e['name']} is not installed" + (f" and cannot be: {e['install']}" if e.get("install", "").startswith("blocked") else "")))
            else:
                out.append(("fail", f"required skill {e['name']} is not installed; run python tools/skills.py install"))
            continue
        if st == "changed":
            out.append(("fail", f"{e['name']} changed since the manifest; review it, then python tools/skills.py checksum {e['name']} and record the result"))
        fm = _frontmatter(where(e))
        head = (where(e) / "SKILL.md").read_text(encoding="utf-8").replace("\r\n", "\n").split("---")[1]
        for line in head.split("\n"):   # a plain YAML value cannot hold ": " (the scanner and other loaders then lose the skill's name)
            m = re.match(r"^[A-Za-z_-]+:\s+([^\"'|>\s].*)$", line)
            if m and re.search(r":\s", m.group(1)):
                out.append(("fail", f"{e['name']}: its frontmatter is not valid YAML (an unquoted value contains ': '); quote it or use a block scalar")); break
        if fm.get("name") != e["name"]:
            out.append(("fail", f"{e['name']}: its SKILL.md names itself {fm.get('name')!r}"))
        if len(fm.get("description", "")) < 40:
            out.append(("fail", f"{e['name']}: its description must say when to use it"))
        if e.get("kind") == "drafting" and "Do not use" not in fm.get("description", ""):
            out.append(("fail", f"{e['name']}: its description must also say when not to use it"))
        for t in e.get("templates", []):
            if not (TEMPLATES / t).exists():
                out.append(("fail", f"{e['name']} depends on template {t}, which is missing from mantis/TEMPLATES"))
        notice = e.get("notice", "")
        if notice and not notice.startswith("none") and not (ROOT / notice).exists():
            out.append(("fail", f"{e['name']}: its licence notice {notice} is missing; a copy of a third-party skill must carry it"))
        if e.get("availability") not in ("required", "optional"):
            out.append(("fail", f"{e['name']}: availability must be required or optional"))
        if e["licence"] in ("", "not recorded"):
            out.append(("info", f"{e['name']}: licence not recorded"))
    return out


def _copy(src, dst):
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__", ".git"))


def git_env():
    """The environment for a git child that works on its own folder: without the GIT_DIR, GIT_INDEX_FILE and
    GIT_WORK_TREE a commit hook passes down, which would point it at the Mantis repo itself (it once set core.bare there)."""
    return {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}


def _fetch(e, tmp):
    f = e["fetch"]
    d = Path(tmp) / e["name"]
    for cmd in (["git", "clone", "--quiet", f["repo"], str(d)], ["git", "-C", str(d), "checkout", "--quiet", f["commit"]]):
        r = subprocess.run(cmd, capture_output=True, text=True, env=git_env())
        if r.returncode:
            raise RuntimeError(f"{e['name']}: could not fetch {f['repo']} at {f['commit']}: {(r.stderr or r.stdout).strip()[:200]}")
    src = d / f.get("path", "")
    shutil.rmtree(d / ".git", ignore_errors=True)
    return src


def install(dry=False):
    """Returns (lines, failed). Never overwrites a skill that is already present."""
    lines, failed = [], False
    for e in load():
        folder = where(e)
        if (folder / "SKILL.md").exists():
            lines.append(f"{e['name']}: already there" + ("" if state(e) == "ok" else " (differs from the manifest; left alone)")); continue
        if e["type"] == "project":
            lines.append(f"{e['name']}: MISSING from .claude/skills; restore it with git checkout -- .claude/skills/{e['name']}"); failed = True; continue
        src = vendored(e)
        try:
            if not (src / "SKILL.md").exists() and e.get("fetch"):
                if dry:
                    lines.append(f"{e['name']}: would fetch {e['fetch']['repo']} at {e['fetch']['commit'][:10]}"); continue
                with tempfile.TemporaryDirectory() as tmp:
                    got = _fetch(e, tmp)
                    if checksum(got) != e["checksum"]:
                        raise RuntimeError(f"{e['name']}: the fetched files do not match the recorded checksum; nothing installed")
                    _copy(got, folder)
                lines.append(f"{e['name']}: installed from the pinned commit"); continue
            if not (src / "SKILL.md").exists():
                lines.append(f"{e['name']}: " + ("optional, not installed (no copy is kept in the repo; its source is in the manifest)" if (e.get("availability") == "optional") else "no copy in the repo and no pinned commit to fetch"))
                failed = failed or not (e.get("availability") == "optional"); continue
            if checksum(src) != e["checksum"]:
                raise RuntimeError(f"{e['name']}: the copy in docs/system/vendor does not match the recorded checksum; nothing installed")
            if dry:
                lines.append(f"{e['name']}: would copy from docs/system/vendor"); continue
            folder.parent.mkdir(parents=True, exist_ok=True); _copy(src, folder)
            lines.append(f"{e['name']}: installed from the copy in the repo")
        except (RuntimeError, OSError) as ex:
            lines.append(str(ex)); failed = True
    # the owner's own skill settings, from this instance's config: keys already set are kept
    if INSTANCE.exists():
        try:
            want = json.loads(INSTANCE.read_text(encoding="utf-8")).get("overrides", {})
            cur = json.loads(SETTINGS.read_text(encoding="utf-8")) if SETTINGS.exists() else {}
            ov = cur.setdefault("skillOverrides", {}); add = {k: v for k, v in want.items() if k not in ov}
            if add and not dry:
                ov.update(add); SETTINGS.parent.mkdir(parents=True, exist_ok=True); SETTINGS.write_text(json.dumps(cur, indent=2), encoding="utf-8")
            lines.append(f"skill settings: {len(add)} restored from mantis/config/skills.json" + (" (dry run)" if dry and add else ""))
        except (OSError, ValueError) as ex:
            lines.append(f"skill settings: mantis/config/skills.json could not be read ({ex})"); failed = True
    return lines, failed


def main(argv):
    cmd = argv[0] if argv else "list"
    if cmd == "list":
        for e in load():
            print(f"{e['name']:30s} {e['type']:8s} {state(e):8s} {e['purpose'][:70]}")
        return 0
    if cmd == "verify":
        ps = problems()
        for sev, msg in ps:
            print(("FAIL " if sev == "fail" else "info ") + msg)
        bad = [m for s, m in ps if s == "fail"]
        print(f"Skills: {'ok' if not bad else str(len(bad)) + ' problem(s)'} ({len(load())} in the manifest)")
        return 1 if bad else 0
    if cmd == "install":
        lines, failed = install("--dry-run" in argv)
        print("\n".join(lines)); print("Skills install: " + ("incomplete, see above" if failed else "done"))
        return 1 if failed else 0
    if cmd == "checksum" and len(argv) > 1:
        e = next((x for x in load() if x["name"] == argv[1]), None)
        if not e or state(e) == "missing":
            print("no such skill"); return 1
        print(checksum(where(e))); return 0
    print(__doc__); return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
