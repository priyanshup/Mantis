"""Write tools/README.md, the one list of tools, from each tool's own first help line (MANTIS-IMP-062).

    python tools/toollist.py           rewrite tools/README.md if it is out of date
    python tools/toollist.py --check   exit 1 if it is out of date (selftest.py runs this)

The first line of a tool's docstring is its description everywhere, so the list cannot drift from
the code. Groups come from GROUPS below; a new tool lands under "Other" until it is placed.
Packages a tool needs are found in its imports.
"""
import ast, re, sys
from pathlib import Path

sys.dont_write_bytecode = True
T = Path(__file__).resolve().parent
OUT = T / "README.md"
GROUPS = [
    ("Everyday", ["pull", "build_map", "serve", "tasks", "followups", "brief", "briefcode", "export", "away", "schedule", "deadlines", "people", "steps", "jobs", "inbox_outcomes", "skill_suggest"]),
    ("Ingest and answers", ["extract", "mishear", "classify", "entry", "entities", "answers", "contradictions", "support", "estimates", "assets", "apply_edits", "cardpass"]),
    ("Look up", ["ask", "search", "peek", "graph", "readiness", "decisions"]),
    ("Housekeeping and setup", ["maintain", "session_start", "init", "skills", "archgraph", "leakcheck", "selftest", "toollist", "codemap", "folderguide", "readme_html", "stylelint", "unusedcss", "citations", "repeats", "evaluate", "answered", "prune_sources", "refresh_report", "algomeasure"]),
    ("Jira and Confluence (read-only)", ["atl", "tasksplit", "atl_client", "atl_confluence", "atl_jira", "atl_compare", "atl_convert", "atl_media", "atl_store", "atl_updates"]),
    ("Modules (used by the commands)", ["build_site", "theme", "layout", "wiring", "pagecheck", "sitecache", "site_v3", "changes", "index_gen",
                                        "buildlock", "textcache", "local_config", "onecall", "proctree"]),
]
PACKAGES = {"pypdf": "pypdf", "PIL": "pillow", "markdown": "markdown", "openpyxl": "openpyxl", "markdownify": "markdownify", "docx": "python-docx", "pptx": "python-pptx"}
HEAD = """# tools

Run every command from the project folder: `python tools/<name>.py`; each file's first lines
explain its options. This list is written by `python tools/toollist.py` from each tool's own first
help line, so it always matches the code; edit a tool's docstring, not this file.

## Which skill should I use?

Say what you want; the skill whose description matches runs. The drafting skills below only draft: they send nothing and change no knowledge
(contract: `docs/rules/workflow/drafting.md`). `python tools/skills.py list` shows every skill; `python tools/skill_suggest.py peek` shows what is being suggested today.

| You say | Skill | Needs |
|---|---|---|
| "what did I achieve this week", "log my week" | `weekly-impact-log` | the week's tasks, follow-ups, decisions, meeting digests |
| "log this decision" | `decision-record` | the source that says it was decided; you approve before `entry.py add dec` |
| "status for leadership", "an update for X" | `stakeholder-update` | the audience's profile, card changes |
| "write this up for leadership", "one pager for X" | `executive-one-pager` | a framed feature card |
| "review this PRD", "check this spec" | `prd-reviewer` | the document, the feature card |
| "are we ready to launch", "premortem for X" | `premortem-release-readiness` | the feature card, open items |
| "who do I need to align", "map the people around X" | `stakeholder-map` | people, cards, follow-ups |
| "quarterly review" | `quarterly-results-review` | the quarter's records and your goals |
| a feature, jobs, persona, metrics, epic, edge cases | `pm-feature-framing`, `pm-jtbd`, `pm-personas`, `pm-success-metrics`, `pm-epics-stories`, `pm-edge-cases` | see docs/system/SKILLS.md |
| prose before it is handed over | `pm-plain-writing`, then `humanizer` | the draft |
| a file in the inbox | `python tools/inbox_outcomes.py list`, or Sources > Inbox | `docs/rules/workflow/inbox.md` |
"""


def describe(p):
    try:
        tree = ast.parse(p.read_text(encoding="utf-8"))
    except SyntaxError:
        return "(does not parse)", []
    doc = (ast.get_docstring(tree) or "").strip().splitlines()
    first = re.sub(r"\s*\(MANTIS-IMP-\d+(?:[^)]*)\)", "", doc[0]).strip() if doc else "(no description)"
    first = re.sub(r"\s*\(?\b[Ss]tdlib only[^.)]*[.)]?|\s*\((?:stdlib only, )?deterministic\)\.?", "", first).strip()
    pk = sorted({PACKAGES[n.split(".")[0]] for node in ast.walk(tree) if isinstance(node, (ast.Import, ast.ImportFrom))
                 for n in ([a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""])
                 if n.split(".")[0] in PACKAGES})
    return first, pk


def render():
    tools = {p.stem: p for p in sorted(T.glob("*.py"))}
    placed = set()
    rows = [HEAD]
    for title, names in GROUPS + [("Other", sorted(set(tools) - {n for _, ns in GROUPS for n in ns}))]:
        names = [n for n in names if n in tools]
        if not names:
            continue
        rows += [f"\n## {title}\n", "| Tool | What it does | Needs |", "|---|---|---|"]
        for n in names:
            d, pk = describe(tools[n])
            rows.append(f"| `{n}.py` | {d.replace('|', '/')} | {', '.join(pk) or 'standard library'} |")
            placed.add(n)
    rows += ["\n## Files that are not commands\n", "| File | Role |", "|---|---|",
             "| `pagebuild/` | The page builders, one module per page type, and the shared parts they import |",
             "| `pullkit/` | The pull split by job: state, grouping, commands, brief, filters; `pull.py` keeps the command line |",
             "| `atlassian/` | Jira and Confluence: the client, the stores, the mirror and its updates, the rules for what a pull keeps; `atl.py` keeps the command line |",
             "| `webserver/` | The site server split by job: config, watching, inbox, focus, the request handler |",
             "| `knowledge/` | Knowledge libraries: cards, front matter, the entity graph, question links, query terms, the knowledge history, card-edit checks |",
             "| `daily/` | The owner's data files, the task store, live Today data and the daily-brief rule |",
             "| `sitebuild/` | The app and page shells, the shared chrome, the CSS walker, diagram drawing, the editable part of outputs |",
             "| `checks/` | The health history and what protects the owner's data, for Today and System health |",
             "| `site_assets/` | The site's CSS, JavaScript, logo and vendored libraries |",
             "| `githooks/pre-commit` | Runs `leakcheck.py` and `selftest.py --quick` before every commit (`git config core.hooksPath tools/githooks`) |",
             "| `classify_config.json` | Cut-offs for `classify.py` |"]
    return "\n".join(rows) + "\n"


def current():
    return OUT.exists() and OUT.read_text(encoding="utf-8") == render()


if __name__ == "__main__":
    if "--check" in sys.argv:
        sys.exit(0 if current() else 1)
    if current():
        print("tools/README.md is up to date.")
    else:
        OUT.write_text(render(), encoding="utf-8")
        print("tools/README.md rewritten.")
