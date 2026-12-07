"""Check an epic's BE/FE task split against its plan: lint the plan offline, then compare Jira with it (read-only).

    python tools/tasksplit.py format                       print the plan layout (copy it for the next epic)
    python tools/tasksplit.py lint <plan.txt>              offline: ids, links, cycles, criteria used at least once
    python tools/tasksplit.py check <plan.txt> --epic KEY [--component NAME] [--link-type Blocks] [--type Task]
                                                           read the epic and its children from Jira and report every difference

The plan is one text file with three parts (see `format`): a task list, a link list ("#1 blocks #2")
and a library of acceptance criteria that tasks refer to by ID. `check` matches tasks to Jira by exact
title and tests: no duplicates or stray children, parent, type, component, no assignee or labels
set, description sentence and each criterion word for word (no reworded or extra ones), every link in
the right direction and none extra, and the epic's own criteria table against the library.
Reads only (GET through tools/atlassian/atl_client.py); nothing is written to Jira or to the mirror.
Exit code 1 when a problem is found. Method and lessons: memory "BE/FE task split method".
"""
import re, sys

sys.dont_write_bytecode = True
try:
    import noconsole; noconsole.install()   # no console windows from background work (tools/noconsole.py)
except Exception:                           # imported by tests without the tools folder on the path
    pass

FORMAT = """\
TASK LIST
#1  [BE] Title exactly as it will be in Jira
Description: One or two sentences. Add "Can start with mocks." for FE tasks that can start early.
AC IDs: AC-XX-01, AC-XX-02

#2  [FE] [Storefront] Another title
Description: What this task builds.
No separate acceptance criteria.

LINK LIST (the first task blocks the second)
#1 blocks #2

ACCEPTANCE CRITERIA LIBRARY (copy word for word)
AC-XX-01 - Scenario name
Given: ...
When: ...
Then: ...

AC-XX-02 - Another scenario
Given: ...
When: ...
Then: ...
"""

TASK_RE = re.compile(r"^#(\d+)\s+(\[.+?)\s*\nDescription: (.*?)\n(?:AC IDs: (.*?)|(No separate acceptance criteria\.))[ \t]*$", re.M | re.S)
LINK_RE = re.compile(r"^#(\d+) blocks #(\d+)\s*$", re.M)
AC_RE = re.compile(r"^(AC-[A-Z]+-\d+) - (.+)\nGiven: (.+)\nWhen: (.+)\nThen: (.+)$", re.M)
MOCKS = " Can start with mocks."


def parse_plan(text):
    """{tasks: {n: {title, desc, mocks, acs}}, links: [(a, b)], lib: {id: {scn, g, w, th}}}."""
    tasks = {}
    for m in TASK_RE.finditer(text):
        desc = m.group(3).strip()
        ids = [x.strip() for x in (m.group(4) or "").split(",") if x.strip()]
        tasks[int(m.group(1))] = {"title": m.group(2).strip(), "desc": desc.replace(MOCKS, "").strip(),
                                  "mocks": "mocks" in desc.lower(), "acs": ids}
    links = [(int(a), int(b)) for a, b in LINK_RE.findall(text)]
    lib = {m[0]: {"scn": m[1], "g": m[2], "w": m[3], "th": m[4]} for m in AC_RE.findall(text)}
    return {"tasks": tasks, "links": links, "lib": lib}


def cycles(nodes, links):
    """Chains of blockers that lead back to the same task, or []."""
    out, state = [], {}
    blockers = {n: [a for a, b in links if b == n] for n in nodes}

    def walk(n, path):
        if state.get(n) == 2:
            return
        if state.get(n) == 1:
            out.append(path[path.index(n):] + [n])
            return
        state[n] = 1
        for b in blockers.get(n, []):
            walk(b, path + [n])
        state[n] = 2
    for n in nodes:
        walk(n, [])
    return out


def lint(plan):
    """Problems in the plan itself, without Jira."""
    t, links, lib = plan["tasks"], plan["links"], plan["lib"]
    p = []
    if not t:
        return ["no tasks found: check the layout with 'format'"]
    titles = [x["title"] for x in t.values()]
    p += [f"title used twice: {x}" for x in sorted({x for x in titles if titles.count(x) > 1})]
    used = set()
    for n, x in sorted(t.items()):
        for a in x["acs"]:
            used.add(a)
            if a not in lib:
                p.append(f"#{n}: {a} is not in the library")
    p += [f"{a} is in the library but on no task" for a in sorted(set(lib) - used)]
    for a, b in links:
        if a not in t or b not in t:
            p.append(f"link #{a} blocks #{b}: no such task")
        if a == b:
            p.append(f"link #{a} blocks itself")
    p += [f"duplicate link #{a} blocks #{b}" for a, b in sorted({l for l in links if links.count(l) > 1})]
    p += ["cycle: " + " > ".join(f"#{n}" for n in c) for c in cycles(list(t), links)]
    return p


def norm(s):
    s = re.sub(r"\{\{|\}\}|\*|\{[a-z:#0-9]+\}|(?<![\w])_|_(?![\w])", "", s or "")
    s = s.replace("→", "->").replace("–", "-").replace("—", "-").replace("−", "-")
    return re.sub(r"\s+", " ", s).strip().lower()


def check_task(n, e, f, lib, component, issue_type):
    """Differences between plan task e and the Jira fields f (a dict as the API returns them)."""
    p = []
    comps = [c["name"] for c in f.get("components") or []]
    if component and comps != [component]:
        p.append(f"component is {comps}, expected [{component!r}]")
    if issue_type and (f.get("issuetype") or {}).get("name") != issue_type:
        p.append(f"type is {(f.get('issuetype') or {}).get('name')}, expected {issue_type}")
    if f.get("assignee"):
        p.append("an assignee is set (not part of the plan)")
    if f.get("labels"):
        p.append(f"labels are set: {f['labels']}")
    raw = f.get("description") or ""
    desc = norm(raw)
    if not desc:
        return p + ["NO DESCRIPTION"]
    if norm(e["desc"]) not in desc:
        p.append("the description sentence is not there word for word")
    if e["mocks"] and "mocks" not in desc:
        p.append("the 'can start with mocks' line is missing")
    for a in e["acs"]:
        c = lib.get(a)
        if not c:
            continue
        if a.lower() not in desc:
            p.append(f"{a} is missing")
            continue
        for k, label in (("g", "Given"), ("w", "When"), ("th", "Then")):
            if norm(c[k]) not in desc:
                p.append(f"{a}: the {label} text is missing or reworded")
    extra = sorted(set(re.findall(r"AC-[A-Z]+-\d+", raw)) - set(e["acs"]))
    if extra:
        p.append(f"criteria that are not planned for this task: {extra}")
    if not e["acs"] and "no separate acceptance criteria" not in desc:
        p.append("it should say 'No separate acceptance criteria'")
    return p


def compare_links(plan, key_of, issues, link_type):
    """(missing, extra, other-type) as (blocker key, blocked key) pairs from the issues' issuelinks."""
    exp = {(key_of[a], key_of[b]) for a, b in plan["links"] if a in key_of and b in key_of}
    got, other = set(), []
    for i in issues:
        for l in i["fields"].get("issuelinks") or []:
            typ = (l.get("type") or {}).get("name")
            far = (l.get("outwardIssue") or l.get("inwardIssue") or {}).get("key")
            if typ != link_type:
                other.append((i["key"], typ, far))
            elif "outwardIssue" in l:
                got.add((i["key"], far))      # this issue blocks far
            else:
                got.add((far, i["key"]))      # far blocks this issue
    return sorted(exp - got), sorted(got - exp), other


def check_epic_criteria(description, lib):
    """Epic table rows against the library: (missing ids, ids whose Given/When/Then differ)."""
    rows = {m[0]: m[1:] for m in re.findall(r"^\|(AC-[A-Z]+-\d+)\|(.+?)\|(.+?)\|(.+?)\|(.+)\|\s*$", description or "", re.M)}
    missing = sorted(set(lib) - set(rows))
    diff = sorted(a for a in lib if a in rows and [norm(x) for x in rows[a][1:]] != [norm(lib[a][k]) for k in ("g", "w", "th")])
    return missing, diff


def run_check(plan, epic, component, link_type, issue_type, out=print):
    """Read Jira and report; returns the number of problems."""
    sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
    from atlassian import atl_client, atl_jira
    c = atl_client.connect("jira")
    out(f"Logged in as {c.whoami()}. Reading {epic} and its children (read-only).")
    fields = ["summary", "status", "issuetype", "components", "parent", "labels", "assignee", "description", "issuelinks"]
    epic_issue = atl_jira.search(c, f"key = {epic}", fields)
    kids = atl_jira.search(c, f"parent = {epic}", fields)
    problems = []

    def bad(who, msg):
        problems.append(f"{who}: {msg}")

    if not epic_issue:
        bad(epic, "not found")
    by_title = {}
    for k in kids:
        by_title.setdefault(k["fields"]["summary"], []).append(k)
    key_of, matched = {}, []
    for n, e in sorted(plan["tasks"].items()):
        hit = by_title.get(e["title"], [])
        if not hit:
            bad(f"#{n}", f"no child of {epic} has the title {e['title']!r}")
            continue
        if len(hit) > 1:
            bad(f"#{n}", f"duplicate: {[h['key'] for h in hit]}")
        key_of[n] = hit[0]["key"]
        matched.append(hit[0])
        for msg in check_task(n, e, hit[0]["fields"], plan["lib"], component, issue_type):
            bad(f"#{n} {hit[0]['key']}", msg)
    planned = {e["title"] for e in plan["tasks"].values()}
    for k in kids:
        if k["fields"]["summary"] not in planned:
            bad(k["key"], f"child of {epic} that is not in the plan: {k['fields']['summary']!r}")
    missing, extra, other = compare_links(plan, key_of, matched, link_type)
    for a, b in missing:
        bad("link", f"missing: {a} should block {b}")
    for a, b in extra:
        bad("link", f"not in the plan: {a} blocks {b}")
    for k, typ, far in other:
        bad("link", f"{k} has a {typ!r} link to {far} (the plan only uses {link_type!r})")
    if epic_issue:
        ef = epic_issue[0]["fields"]
        m, d = check_epic_criteria(ef.get("description"), plan["lib"])
        if m:
            bad(epic, f"criteria missing from the epic's tables: {m}")
        if d:
            bad(epic, f"criteria in the epic that differ from the library: {d}")
        left = re.findall(r"\[Confluence link\]|\[link\]|TBD", ef.get("description") or "")
        if left:
            bad(epic, f"{len(left)} placeholder(s) left in the description")
        out(f"Epic: {ef['summary']} ({(ef.get('issuetype') or {}).get('name')})")
    out(f"Tasks: {len(kids)} under {epic}, {len(plan['tasks'])} planned, {len(matched)} matched by title.")
    out(f"Links: {len(plan['links'])} planned.")
    for p in problems:
        out("  PROBLEM  " + p)
    out("RESULT: OK, Jira matches the plan." if not problems else f"RESULT: {len(problems)} problem(s).")
    return len(problems)


def show(problems, limit=15):
    for p in problems[:limit]:
        print("  PROBLEM  " + p)
    if len(problems) > limit:
        print(f"  ... and {len(problems) - limit} more")


def main(argv):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):   # not a real text stream (captured output): leave it as it is
        pass
    if not argv or argv[0] not in ("format", "lint", "check"):
        print(__doc__)
        return 2
    if argv[0] == "format":
        print(FORMAT)
        return 0
    if len(argv) < 2:
        print("give the plan file")
        return 2
    plan = parse_plan(open(argv[1], encoding="utf-8").read())
    if argv[0] == "lint":
        probs = lint(plan)
        print(f"{len(plan['tasks'])} tasks, {len(plan['links'])} links, {len(plan['lib'])} criteria.")
        show(probs)
        print("RESULT: OK, the plan is consistent." if not probs else f"RESULT: {len(probs)} problem(s).")
        return 1 if probs else 0
    opt = {"--epic": None, "--component": None, "--link-type": "Blocks", "--type": "Task"}
    rest = argv[2:]
    for i, a in enumerate(rest):
        if a in opt and i + 1 < len(rest):
            opt[a] = rest[i + 1]
    if not opt["--epic"]:
        print("give --epic KEY")
        return 2
    pre = lint(plan)
    if pre:
        print("The plan itself has problems; fix them first:")
        show(pre)
        return 1
    return 1 if run_check(plan, opt["--epic"], opt["--component"], opt["--link-type"], opt["--type"]) else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
