"""Self-test for the Mantis engine (MANTIS-IMP-061). Run before every commit (the pre-commit hook does).

    python tools/selftest.py           every check, the unit suite included (about 3 minutes)
    python tools/selftest.py --quick   code and document checks and the unit suite, no tool runs (the pre-commit hook; about 2.5 minutes)
    python tools/selftest.py --quick --no-rule-tests   the same without the unit suite (the safety net runs that as its own check)

Checks, each one a failure that has happened before:
  code      every tool parses; every tool imports without running (a broken string once stopped the server)
  js        the site script parses (node --check), when Node is installed
  css       the stylesheet's braces balance
  docs      every "rules: <Section>" in the workflow files names a real section of RULES_AND_TERMS.md;
            every docs/ and tools/ path mentioned in the rules exists; the tool list in tools/README.md
            matches the tools on disk (python tools/toollist.py writes it)
  tools     read-only commands answer: entry.py check, answers.py, mishear.py, assets.py status,
            changes.py, graph.py, contradictions.py, estimates.py
  readiness fixed cards get the expected decision-readiness state (evidence, not filled fields)
  pull      filters parse, children find their filter, noise is told apart, unchanged files are not rewritten
  repeats   a sentence said twice is found; the summary at the top and the epic's job labels are not
  data      every generated map file is valid JSON
Exit code 1 lists every failure; nothing is changed.
"""
import ast, importlib, json, re, shutil, subprocess, sys
import noconsole; noconsole.install()   # no console windows from background work (tools/noconsole.py)
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
T = ROOT / "tools"
sys.path.insert(0, str(T))
LIBS = ("knowledge", "daily", "sitebuild", "checks")   # library packages: modules the commands import, none run by path (tools/README.md)
NO_IMPORT = {"build_map", "selftest", "peek", "session_start"}   # scripts that act on import; this file is the test
fails = []


def check(name, ok, detail=""):
    if not ok:
        fails.append(f"{name}: {detail}")


def code():
    for p in [*sorted(T.glob("*.py")), *sorted((T / "pagebuild").glob("*.py")), *sorted((T / "webserver").glob("*.py")), *sorted((T / "pullkit").glob("*.py")), *sorted((T / "atlassian").glob("*.py")), *[p for k in LIBS for p in sorted((T / k).glob("*.py"))], *sorted((T / "site_assets" / "pages" / "js").glob("*.js"))]:
        bad = re.search(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", p.read_text(encoding="utf-8"))
        if bad:   # a control character in code: the mark of a shell-quoting accident ("\b" becoming a backspace)
            line = p.read_text(encoding="utf-8")[:bad.start()].count("\n") + 1
            check("code", False, f"{p.name} line {line} contains control character {bad.group(0)!r}")
    import pagecheck
    for problem in pagecheck.check():   # page builders: names resolve, nothing unused, no cycles, small modules
        check("pagebuild", False, problem)
    for p in [*sorted(T.glob("*.py")), *sorted((T / "pagebuild").glob("*.py")), *sorted((T / "webserver").glob("*.py")), *sorted((T / "pullkit").glob("*.py")), *sorted((T / "atlassian").glob("*.py")), *[p for k in LIBS for p in sorted((T / k).glob("*.py"))]]:
        try:
            ast.parse(p.read_text(encoding="utf-8"), filename=p.name)
        except SyntaxError as e:
            check("code", False, f"{p.name} line {e.lineno}: {e.msg}")
            continue
        if p.stem not in NO_IMPORT:
            try:
                importlib.import_module((p.parent.name + "." if p.parent.name in ("pagebuild", "webserver", "pullkit", "atlassian", *LIBS) else "") + p.stem)
            except SystemExit:
                pass
            except Exception as e:
                check("code", False, f"{p.name} does not import: {type(e).__name__}: {e}")


def node_syntax(paths):
    """{path: message} for scripts that do not parse. One Node process for all of them (one per file took about a second each)."""
    r = subprocess.run(["node", str(T / "uitest" / "syntax-check.js"), *map(str, paths)], capture_output=True, text=True)
    try:
        return json.loads(r.stdout or "{}")
    except ValueError:
        return {str(p): f"syntax checker failed: {r.stderr.strip()[:200]}" for p in paths}


def js_css():
    if shutil.which("node"):   # each page type's script is joined from site_assets/pages/js at build time; check every joined whole
        import tempfile, site_pages
        joined = {}
        for t in site_pages.config()["types"]:
            with tempfile.NamedTemporaryFile("wb", suffix=f"-{t}.js", delete=False) as f:
                f.write(site_pages.bundle_js(t))
            joined[t] = f.name
        bad = node_syntax(list(joined.values()))
        for t, name in joined.items():
            Path(name).unlink(missing_ok=True)
            check("js", name not in bad, f"{t}: {bad.get(name, '')}")


def theme_and_style():
    """One theme file feeds every page; no new raw colours; every var(--x) names a token (MANTIS-IMP-107)."""
    import theme, stylelint, layout, site_pages, wiring
    for problem in theme.check():
        check("theme", False, problem)
    for problem in layout.check():
        check("layout", False, problem)
    for problem in site_pages.check():
        check("pages", False, problem)
    for problem in wiring.check()[0]:   # a control that is drawn but connected to nothing
        check("wiring", False, problem)
    colours, inline, undefined = stylelint.scan()
    base = json.loads(stylelint.BASELINE.read_text(encoding="utf-8"))
    for f, names in undefined.items():
        check("style", False, f"{f} uses undefined {', '.join(names)}")
    for kind, found in (("colours", {k: len(v) for k, v in colours.items()}), ("inline_styles", inline), ("repeated_selectors", stylelint.repeated())):
        for f, n in found.items():
            check("style", n <= base.get(kind, {}).get(f, 0), f"{f} has {n} {kind.replace('_', ' ')}, {base.get(kind, {}).get(f, 0)} allowed; use tokens in site_config/theme.json")
    site = Path.home() / "AppData" / "Local" / "Mantis" / "site"
    if site.exists():   # a rule whose class nothing writes is dead weight: python tools/unusedcss.py --apply removes it
        import unusedcss
        for sheet, (rules, dead) in unusedcss.run(False, site).items():
            check("css", dead == 0, f"{sheet} has {dead} rule(s) no page or script uses; run python tools/unusedcss.py --apply")
    for p in sorted((T / "site_assets").rglob("*.css")):
        css = re.sub(r"/\*.*?\*/", "", p.read_text(encoding="utf-8"), flags=re.S)
        check("css", css.count("{") == css.count("}"), f"{p.name}: {css.count('{')} opening and {css.count('}')} closing braces")
    if shutil.which("node"):
        files = sorted([*(T / "site_assets" / "app").glob("*.js"), *(T / "site_assets" / "pages" / "js").glob("*.js")])
        bad = node_syntax(files)
        for p in files:
            check("js", str(p) not in bad, f"{p.name}: {bad.get(str(p), '')}")


def _local_only(path):
    """True for a path the allow-list .gitignore keeps out of the repository on purpose (the owner's private docs): docs/project/ and any file it names under docs/."""
    ig = [l.strip() for l in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")]
    if not path.startswith("docs/"):
        return False
    top = "/" + "/".join(path.split("/")[:2])
    if "/docs/*" in ig and "!" + top + "/" not in ig and "!" + top not in ig:
        return True   # ignored by /docs/* and not re-included (docs/project/)
    return "/" + path in ig


def docs():
    rules = (ROOT / "docs" / "rules" / "RULES_AND_TERMS.md").read_text(encoding="utf-8")
    heads = {h.strip().lower() for h in re.findall(r"(?m)^#{2,4} (.+)$", rules)}
    wf = [ROOT / "docs" / "rules" / "workflow" / "README.md", *sorted((ROOT / "docs" / "rules" / "workflow").glob("*.md"))]
    for f in wf:
        for ref in re.findall(r"rules: ([^)\n;]+)", f.read_text(encoding="utf-8")):
            for name in re.split(r",| and ", ref):
                name = name.strip().strip("`.").strip()
                if name and not any(h.startswith(name.lower()) or name.lower() in h for h in heads):
                    check("docs", False, f"{f.name} points to 'rules: {name}', not a section of RULES_AND_TERMS.md")
    for f in [ROOT / "CLAUDE.md", ROOT / "AGENTS.md", *(ROOT / "docs").rglob("*.md")]:
        if "project" in f.parts:
            continue
        for path in set(re.findall(r"`((?:tools|docs)/[\w/.-]+\.(?:py|md|json))`", f.read_text(encoding="utf-8"))):
            if _local_only(path):   # a private file the docs point to on purpose; a clone does not have it
                continue
            check("docs", (ROOT / path).exists(), f"{f.relative_to(ROOT).as_posix()} mentions {path}, which does not exist")
    size = len((ROOT / "CLAUDE.md").read_bytes())
    check("docs", size <= 5000, f"CLAUDE.md is {size} bytes (budget 5000): it is read every session, move detail into docs/ (IMP-109)")
    import toollist
    check("docs", toollist.current(), "tools/README.md does not list the tools on disk; run python tools/toollist.py")
    import folderguide, readme_html
    for problem in folderguide.problems() + folderguide.stale():
        check("docs", False, problem)
    check("docs", not readme_html.stale(), readme_html.stale() or "")


def incremental():
    """The incremental site build (sitecache.py): reuse only when nothing changed, and rebuild on any doubt."""
    import sitecache, tempfile
    a, b = sitecache.fingerprint(), sitecache.fingerprint()
    check("incremental", a == b, "the input fingerprint differs between two reads; a file that changes on every build is being counted (sitecache.SKIP_FILES)")
    with tempfile.TemporaryDirectory() as d:
        site = Path(d)
        (site / "x.html").write_text("x", encoding="utf-8")
        st = {"sig": "s", "files": ["x.html"], "counts": {}}
        check("incremental", sitecache.reusable(st, "s", site), "same inputs and every page present must be reused")
        check("incremental", not sitecache.reusable(st, "t", site), "changed inputs must rebuild the pages")
        check("incremental", not sitecache.reusable({**st, "files": ["x.html", "gone.html"]}, "s", site), "a missing page must rebuild the pages")
        check("incremental", not sitecache.reusable({}, "s", site), "no saved state must rebuild the pages")


def skills():
    """Project skills are present, unchanged and declared in docs/system/skills.manifest.json (python tools/skills.py install restores them).
    The optional SkillSpector scan (tools/skillscan.py) is manual and is not part of this check (owner decision, 2026-12-16)."""
    import skills as manifest
    for sev, msg in manifest.problems():
        if sev == "fail":
            check("skills", False, msg)


def requirements():
    """Every third-party import in tools/ is listed in requirements.txt (IMP-112 item 3), so a fresh machine can build."""
    dist = {"PIL": "pillow", "docx": "python-docx", "markdown": "markdown", "markdownify": "markdownify", "pypdf": "pypdf", "openpyxl": "openpyxl", "pptx": "python-pptx"}
    local = {p.stem for p in T.glob("*.py")} | {"pagebuild", "webserver", "pullkit", "atlassian", *LIBS}
    listed = {re.split(r"[=<>~! #]", l.strip(), maxsplit=1)[0].lower() for l in (ROOT / "requirements.txt").read_text(encoding="utf-8").splitlines() if l.strip() and not l.startswith("#")}
    for p in [*T.glob("*.py"), *(T / "pagebuild").glob("*.py"), *(T / "webserver").glob("*.py"), *[p for k in LIBS for p in (T / k).glob("*.py")]]:
        if p.stem == "guard_browser":   # runs under the Playwright tool's own interpreter (tools/uitest/README.md), not this one
            continue
        for n in ast.walk(ast.parse(p.read_text(encoding="utf-8"))):
            mods = [a.name.split(".")[0] for a in n.names] if isinstance(n, ast.Import) else [n.module.split(".")[0]] if isinstance(n, ast.ImportFrom) and n.module and n.level == 0 else []
            for m in mods:
                if m not in sys.stdlib_module_names and m not in local:
                    check("requirements", dist.get(m, m).lower() in listed, f"{p.name} imports {m}, which requirements.txt does not list")


def broad_excepts():
    """A broad `except Exception` (or a bare except) hides a failure unless it reports it or says why not (IMP-112 item 4).
    Allowed: the handler uses the exception (prints, records or returns it), or the except line carries a comment saying why."""
    for p in [*T.glob("*.py"), *(T / "pagebuild").glob("*.py"), *(T / "webserver").glob("*.py"), *[p for k in LIBS for p in (T / k).glob("*.py")]]:
        src = p.read_text(encoding="utf-8")
        lines = src.splitlines()
        for n in ast.walk(ast.parse(src)):
            if not isinstance(n, ast.ExceptHandler):
                continue
            broad = n.type is None or (isinstance(n.type, ast.Name) and n.type.id in ("Exception", "BaseException"))
            if not broad:
                continue
            uses = n.name and any(isinstance(x, ast.Name) and x.id == n.name for b in n.body for x in ast.walk(b))
            reraises = any(isinstance(x, ast.Raise) for b in n.body for x in ast.walk(b))
            commented = "#" in lines[n.lineno - 1].split("except", 1)[-1]
            check("except", bool(uses or reraises or commented), f"{p.name} line {n.lineno}: a broad except that neither reports the error nor says why on the same line; narrow it, report it, or add a comment")


def rule_tests():
    """The business-rule tests in tools/tests (IMP-112 item 5): growth, jobs, filters, questions. They use temp folders and stubs only."""
    import io, unittest
    suite = unittest.defaultTestLoader.discover(str(T / "tests"), top_level_dir=str(T))
    out = io.StringIO()
    res = unittest.TextTestRunner(stream=out, verbosity=0).run(suite)
    for t, tb in [*res.failures, *res.errors]:
        check("rules", False, f"{t.id().split('.', 1)[-1]}: {tb.strip().splitlines()[-1][:200]}")
    check("rules", res.testsRun > 0, "no rule tests were found")


def readiness_rules():
    """Decision readiness judges evidence, not filled fields (MANTIS-IMP-074 to 076): fixed cards, expected states."""
    import tempfile, readiness
    po = "## Problem and outcome\n- **Work type:** {wt}\n- **Problem:**\n{ev}\n- **Next decision:** {nd}\n\n"
    full = ("## Measurement\n- **Primary: Orders with promotion**: share of orders\n  - Data source: analytics (instrumented: yes)\n"
            "  - Baseline: *Unknown*: get it from the order report\n  - Target: *Proposed:* 10%, because pilot\n"
            "- **Decision rule:** scale if above 10%; roll back if below 2%\n")
    obs, opi = "  - *Observed:* agents re-key orders daily (DOC-1)", "  - *Opinion:* Sam says it is slow (DOC-2)"
    cases = [  # (front matter, curated body, expected state)
        ("status: build", "## In one paragraph\nText.\n", "not-framed"),
        ("status: discovery", po.format(wt="discretionary", ev=opi, nd="Fund discovery"), "unvalidated"),
        ("status: discovery", (ROOT / "mantis" / "TEMPLATES" / "feature-card.md").read_text(encoding="utf-8").split("---", 2)[2], "unvalidated"),
        ("status: discovery", po.format(wt="discretionary", ev=obs, nd="Fund discovery"), "ready"),
        ("status: discovery", po.format(wt="discretionary", ev=obs + "\n  - *Unknown:* volume\n  - *Unknown:* cost", nd="Interviews"), "unvalidated"),
        ("status: refinement", po.format(wt="discretionary", ev=obs, nd="Approve MVP") + "## Metrics\n| Metric | Baseline | Target | Source |\n|---|---|---|---|\n| Orders | unknown | 10 | DOC-1 |\n", "no-plan"),
        ("status: build", po.format(wt="discretionary", ev=obs, nd="Go-live date") + full, "ready"),
        ("status: build", po.format(wt="mandatory: tax rule (DOC-3)", ev="", nd="Sign-off") + "## Measurement\n- **Obligation:** e-invoice by July (DOC-3)\n- **Acceptance:** audit passes\n", "ready"),
        ("status: refinement", po.format(wt="approved commitment: steering (DOC-4)", ev="", nd="Sprint plan") + full, "ready"),
        ("status: live", po.format(wt="discretionary", ev=obs, nd="-") + full, "live-no-review"),
        ("status: live\nreview_on: 2000-01-01", po.format(wt="discretionary", ev=obs, nd="-") + full, "review-overdue"),
        ("status: live\nreview_on: 2999-01-01", po.format(wt="discretionary", ev=obs, nd="-") + full, "measuring"),
        ("status: live\nreview_on: 2000-01-01", full + "## Launch review\n- **Result:** *Measurement gap:* no tracking\n- **Interpretation:** looks fine\n", "reviewed-no-data"),
    ]
    with tempfile.TemporaryDirectory() as d:
        for i, (fm, body, want) in enumerate(cases):
            p = Path(d) / f"case{i}.md"
            p.write_text(f"---\nfeature: case{i}\n{fm}\n---\n{body}\n<!-- GENERATED -->\n## Sources (auto)\n", encoding="utf-8")
            got = readiness.read_card(p, "2026-10-10")
            check("readiness", got["state"] == want, f"case {i}: expected {want}, got {got['state']} ({got['why']})")


def decision_watch():
    """A decision is flagged when something it rests on changes, and only then (MANTIS-IMP-080)."""
    import decisions
    ds = decisions.decisions()
    if not ds or not ds[0]["rests_on"]:
        return
    d, dep = ds[0]["id"], ds[0]["rests_on"][0]
    now = {x: "Open" for x in ds[0]["rests_on"]}
    sync = decisions.record({d}, sync={}, state_of=lambda x: now.get(x, "Open"), today="2026-01-01")
    flagged = lambda: [c for dd, c in decisions.scan(sync, state_of=lambda x: now.get(x, "Open")) if dd["id"] == d][0]
    check("decisions", flagged() == [], "an unchanged basis was flagged")
    now[dep] = "Corrected"
    check("decisions", [c[0] for c in flagged()] == [dep], f"a changed basis was not flagged: {flagged()}")
    sync = decisions.record({d}, sync=sync, state_of=lambda x: now.get(x, "Open"))
    check("decisions", flagged() == [], "marking it reviewed did not clear the flag")


def search_index():
    """The search index picks up a new, a changed and a deleted source, and finds words by their stem (MANTIS-IMP-086)."""
    import tempfile, search
    old = (search.M, search.K)
    with tempfile.TemporaryDirectory() as d:
        m = Path(d) / "mantis"
        (m / "02_digests").mkdir(parents=True)
        (m / "knowledge" / "features").mkdir(parents=True)
        doc = m / "02_digests" / "MANTIS-DOC-0001.md"
        doc.write_text("---\noriginal_title: \"Fixture\"\n---\n## Summary\n\nDistributors create their own promotions every month in the pilot markets.\n", encoding="utf-8")
        search.M, search.K = m, m / "knowledge"
        try:
            con = search.connect(Path(d) / "s.db")
            check("search", search.update(con) == (1, 0), "a new source was not indexed")
            hits = lambda w: con.execute("SELECT count(*) FROM chunks WHERE chunks MATCH ?", (f'"{w}"',)).fetchone()[0]
            check("search", hits("promotion") == 1, "stemming: 'promotion' did not find 'promotions'")
            check("search", search.update(con) == (0, 0), "an unchanged source was indexed again")
            doc.write_text(doc.read_text(encoding="utf-8").replace("promotions", "price lists"), encoding="utf-8")
            check("search", search.update(con)[0] == 1 and hits("promotion") == 0 and hits("price") == 1, "a changed source was not re-indexed")
            doc.unlink()
            check("search", search.update(con)[1] == 1 and hits("price") == 0, "a deleted source stayed in the index")
            con.close()
        finally:
            search.M, search.K = old


def pull_logic():
    """The pull reads only changes: filters parse, children find their filter, noise is told apart (MANTIS-IMP-094)."""
    import tempfile, pull, textcache
    from atlassian import atl_updates as U
    check("pull", U.without_order("project = CUD AND x = 1 ORDER BY updated DESC") == "project = CUD AND x = 1", "ORDER BY not stripped")
    check("pull", U.projects_of("project in (CUD, ABC) AND component = Y", {}) == ["CUD", "ABC"], "project list not read")
    check("pull", U.projects_of('project = "CUD" AND issuetype = Feature', {}) == ["CUD"], "single project not read")
    check("pull", U.tree_root("219416883") == "219416883" and U.tree_root('space = CUD and title ~ "x"') == "", "tree vs CQL")
    parents = {"S-3": "E-2", "E-2": "F-1", "X-9": None}
    check("pull", U.filter_of("S-3", parents, {"feat": {"F-1"}}) == "feat" and U.filter_of("X-9", parents, {"feat": {"F-1"}}) is None,
          "a child did not find its filter through the parent chain")
    check("pull", {"status", "attachments"} <= U.NOISE and not {"status", "comments"} <= U.NOISE, "noise rule")
    check("pull", U.filter_of("S-3", parents, {"skip": {"E-2"}}) == "skip", "a skipped item did not take its children with it")
    from pagebuild import day as site_day
    scope = lambda **o: site_day.scope_of({"kind": "gap", "status": "Open", **o})
    check("pull", scope(kind="term") == "tidy" and scope(ask={"name": "A"}) == "others" and scope() == "you"
          and scope(status="Unconfirmed", kind="conflict", ask={"name": "A"}) == "you", "Questions sides")
    md = "# K-1\n\n## Comments (3)\n\n**A B, 2026-10-01:** one\n\n**C D, 2026-10-02:** two\n\n**E F, 2026-10-03:** three\n"
    check("pull", pull.comments_tail(md, 1) == "**E F, 2026-10-03:** three", f"new comments: {pull.comments_tail(md, 1)!r}")
    with tempfile.TemporaryDirectory() as d:   # a rebuild that changes nothing writes nothing (nonstop rebuilds until 2026-10-27)
        f = Path(d) / "x.json"
        check("pull", textcache.write(f, "a") and not textcache.write(f, "a") and textcache.write(f, "b"), "write-if-changed")


def repeats_rule():
    """Each fact once (MANTIS-IMP-094): a repeat is found, a summary at the top and the epic's job labels are not."""
    import repeats
    page = ("## At a glance\nDistributors upload all stock levels at once from one spreadsheet file.\n\n"
            "## Problem\nDistributors type every stock level by hand, product by product, every week.\n\n"
            "## Scope\nDistributors type every stock level by hand, product by product, each week.\n")
    found = repeats.check(repeats.units_md(page))
    check("repeats", len(found) == 1 and found[0][1] == "Problem / Scope", f"page: {found}")
    epic = ("**Jobs to be done**\n1. Download a stock upload template with sample or real stock data\n\n"
            "**Acceptance criteria**\nMVP JTBD 1: Download a stock upload template with sample or real stock data\n")
    check("repeats", repeats.check(repeats.units_md(epic)) == [], "the epic's job label was taken for a repeat")


def tools():
    runs = [["entry.py", "check"], ["mishear.py", str(ROOT / "README.md")], ["assets.py", "status"], ["changes.py", "1"],
            ["answers.py"], ["contradictions.py"], ["estimates.py"], ["graph.py", "--help"],
            ["citations.py"], ["support.py", "report"], ["readiness.py"], ["decisions.py"],
            ["pull.py", "filters"], ["pull.py", "plan"], ["pull.py", "brief"]]
    for r in runs:
        p = subprocess.run([sys.executable, str(T / r[0]), *r[1:]], capture_output=True, text=True, encoding="utf-8",
                           errors="replace", cwd=ROOT, timeout=120)
        crashed = "Traceback (most recent call last)" in (p.stderr + p.stdout)
        check("tools", not crashed, f"{' '.join(r)} crashed: {(p.stderr or p.stdout).strip().splitlines()[-1:]}")


def data():
    for f in (ROOT / "mantis" / "knowledge" / "map").glob("*.json"):
        try:
            json.loads(f.read_text(encoding="utf-8"))
        except ValueError as e:
            check("data", False, f"{f.name} is not valid JSON: {e}")


def main(argv):
    """Run the checks; exit 1 listing every failure. --no-rule-tests leaves the unit suite out: the safety net (tools/guard.py) runs it
    as its own check, and running it here too pushed the quick self-test past guard's limit (H5, 2026-12-29)."""
    quick = "--quick" in argv
    code(); js_css(); theme_and_style(); docs(); incremental(); skills(); requirements(); broad_excepts()
    if "--no-rule-tests" not in argv:
        rule_tests()
    readiness_rules(); decision_watch(); search_index(); pull_logic(); repeats_rule()
    if not quick:
        tools(); data()
    if fails:
        print(f"Self-test failed ({len(fails)}):\n" + "\n".join("  - " + f for f in fails))
        sys.exit(1)
    print("Self-test passed" + (" (quick)" if quick else "") + ".")


if __name__ == "__main__":
    main(sys.argv[1:])
