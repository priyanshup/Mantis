"""Core files stay current (improvement plan, IMP-121 step 5). Stdlib only.

    python tools/corefresh.py check            compare each core file's dependencies with the last reviewed state; flag what changed
    python tools/corefresh.py status           open "needs review" items with their age, and any monthly prompt
    python tools/corefresh.py review FILE      you have looked at FILE: record its dependencies as reviewed and clear its flag
    python tools/corefresh.py list             the core files and what each depends on

A core file is a document that describes the system (the README, the vision, the architecture, the workflow index, setup, the
adapters). Each one lists what it depends on in docs/system/CORE_FILES.json (engine) and mantis/config/core_files.local.json
(this instance, never committed). A dependency is one of:
    file:PATH      the file's content
    names:GLOB     which files match (a new or removed file counts as a change; their content does not)
    files:GLOB     which files match AND what is in them: an edit to any one of them counts too, and the evidence names it. Used where a rule
                   change in those files can make the core file stale (the workflow files, the workflow index, the core)
    fact:NAME      site_pages (the tabs in layout.json), job_types (the button jobs), source_types (file types in the sources)
When a dependency has changed since the file was last reviewed, the file is flagged "needs review" with the evidence. A flag
means "look at this", not "this is wrong". Nothing here edits a core file or blocks a build: a change to a rule or a document
is shown as a diff and waits for approval. The check runs after every build (so after a pull, an ingest of a source or a saved
meeting, which all end in a build), at the start of a session, and whenever you run it. The first run records the present state
as reviewed, so nothing is flagged for what already exists. State: mantis/config/core_review.json.
"""
import hashlib, json, os, re, sys, time
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
LISTS = ["docs/system/CORE_FILES.json", "mantis/config/core_files.local.json"]
STATE = "mantis/config/core_review.json"
MONTHLY_DAYS = 30


def _sha(data):
    return hashlib.sha256(data if isinstance(data, bytes) else data.encode("utf-8")).hexdigest()


def _names(root, pattern):
    return sorted(p.relative_to(root).as_posix() for p in Path(root).glob(pattern) if not p.name.startswith(".") and p.name not in ("__pycache__", "README.md"))


def _fact(root, name):
    root = Path(root)
    if name == "site_pages":
        p = root / "tools/site_config/layout.json"
        try:
            return sorted(f"{t.get('id')}:{t.get('label')}" for t in json.loads(p.read_text(encoding="utf-8")).get("tabs", []) if t.get("visible", True))
        except (OSError, ValueError):
            return None
    if name == "job_types":
        p = root / "tools/jobs.py"
        try:
            block = re.search(r"(?ms)^JOBS = \{(.*?)^\}", p.read_text(encoding="utf-8")).group(1)
        except (OSError, AttributeError):
            return None
        return sorted(set(re.findall(r'(?m)^    "([a-z-]+)": \{"label"', block)))
    if name == "source_types":
        out = set()
        for base in ("mantis/01_sources", "mantis/03_archive/sources"):
            for p in (root / base).rglob("*") if (root / base).is_dir() else []:
                if p.is_file():
                    out.add(p.suffix.lower() or "(none)")
        return sorted(out)
    return None


def measure(root, dep):
    """(fingerprint, items, lines) for one dependency; items is the list for names and facts, lines the length of a file."""
    root = Path(root)
    kind, _, arg = dep.partition(":")
    if kind == "file":
        p = root / arg
        try:
            data = p.read_bytes()
        except OSError:
            return "missing", None, None
        return _sha(data), None, data.count(b"\n") + 1
    if kind == "names":
        items = _names(root, arg)
        return _sha("\n".join(items)), items, None
    if kind == "files":
        items = []
        for rel in _names(root, arg):
            try:
                items.append(f"{rel}@{_sha((Path(root) / rel).read_bytes())[:12]}")
            except OSError:
                items.append(f"{rel}@unreadable")
        return _sha("\n".join(items)), items, None
    if kind == "fact":
        items = _fact(root, arg)
        return ("missing" if items is None else _sha("\n".join(items))), items, None
    return "unknown", None, None


def core_files(root=None):
    """{file: [dependencies]} from the engine list and the local list."""
    root = Path(root or ROOT)
    out = {}
    for rel in LISTS:
        p = root / rel
        if p.exists():
            try:
                for e in json.loads(p.read_text(encoding="utf-8")).get("core_files", []):
                    out.setdefault(e["file"], [])
                    out[e["file"]] += [d for d in e.get("depends_on", []) if d not in out[e["file"]]]
            except (OSError, ValueError, KeyError):
                pass   # an unreadable list is reported by status, never fatal
    return out


def load(root=None):
    p = Path(root or ROOT) / STATE
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"reviewed": {}, "open": {}}


def save(state, root=None):
    p = Path(root or ROOT) / STATE
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(state, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def _snapshot(root, deps):
    return {d: dict(zip(("sha", "items", "lines"), measure(root, d))) for d in deps}


def _evidence(dep, old, new):
    if new["sha"] == "missing":
        return f"{dep} is gone"
    if old["sha"] == "missing":
        return f"{dep} now exists"
    if dep.startswith("files:") and new.get("items") is not None and old.get("items") is not None:
        was = dict(i.rsplit("@", 1) for i in old["items"])
        now = dict(i.rsplit("@", 1) for i in new["items"])
        parts = []
        for label, names in (("edited", sorted(n for n in now if n in was and was[n] != now[n])), ("added", sorted(set(now) - set(was))), ("removed", sorted(set(was) - set(now)))):
            if names:
                parts.append(f"{label} {', '.join(names[:5])}{' and more' if len(names) > 5 else ''}")
        return f"{dep}: " + ("; ".join(parts) or "changed")
    if new.get("items") is not None and old.get("items") is not None:
        add = sorted(set(new["items"]) - set(old["items"]))
        gone = sorted(set(old["items"]) - set(new["items"]))
        bits = ([f"added {', '.join(add[:5])}{' and more' if len(add) > 5 else ''}"] if add else []) + ([f"removed {', '.join(gone[:5])}{' and more' if len(gone) > 5 else ''}"] if gone else [])
        return f"{dep}: " + ("; ".join(bits) or "changed")
    return f"{dep} changed ({old.get('lines')} lines before, {new.get('lines')} now)"


def check(root=None, today=None):
    """Compare, flag, save. Returns the state. The first time a core file is seen its present dependencies are recorded as reviewed."""
    root = Path(root or ROOT)
    today = today or time.strftime("%Y-%m-%d")
    state = load(root)
    state.setdefault("reviewed", {})
    state.setdefault("open", {})
    for f, deps in core_files(root).items():
        if not (root / f).exists():
            continue   # a core file not written yet: nothing to review
        now = _snapshot(root, deps)
        if f not in state["reviewed"]:
            state["reviewed"][f] = {"at": today, "deps": now}
            continue
        base = state["reviewed"][f]["deps"]
        changed = {}
        for d, cur in now.items():
            old = base.get(d)
            if old is None:
                changed[d] = f"{d} is a new dependency"
            elif old["sha"] != cur["sha"]:
                changed[d] = _evidence(d, old, cur)
        for d in set(base) - set(now):
            changed[d] = f"{d} is no longer a dependency"
        if changed:
            since = state["open"].get(f, {}).get("since", today)
            state["open"][f] = {"since": since, "changed": changed}
        else:
            state["open"].pop(f, None)
    state["last_check"] = today
    save(state, root)
    return state


def review(f, root=None, today=None):
    """You looked at the file: its present dependencies become the reviewed state and its flag clears."""
    root = Path(root or ROOT)
    today = today or time.strftime("%Y-%m-%d")
    deps = core_files(root).get(f)
    if deps is None:
        raise KeyError(f"{f} is not a core file")
    state = load(root)
    state.setdefault("reviewed", {})
    state.setdefault("open", {})
    state["reviewed"][f] = {"at": today, "deps": _snapshot(root, deps)}
    state["open"].pop(f, None)
    save(state, root)
    return state


def _age(since, today):
    try:
        return max(0, (time.mktime(time.strptime(today, "%Y-%m-%d")) - time.mktime(time.strptime(since, "%Y-%m-%d"))) // 86400)
    except ValueError:
        return 0


def problems(root=None, today=None):
    """[(level, text)] for the Health page: each open flag with its age and evidence, and the monthly prompt."""
    root = Path(root or ROOT)
    today = today or time.strftime("%Y-%m-%d")
    state = load(root)
    out = []
    for f, o in sorted(state.get("open", {}).items()):
        age = int(_age(o["since"], today))
        out.append(("warn" if age >= 7 else "info",
                    f"{f} needs review (open {age} day{'s' if age != 1 else ''}): " + "; ".join(list(o["changed"].values())[:3])
                    + ". A flag means look at it, not that it is wrong: python tools/corefresh.py review " + f))
    rev = [v["at"] for v in state.get("reviewed", {}).values()]
    if rev and int(_age(max(rev), today)) >= MONTHLY_DAYS:
        out.append(("info", f"Monthly review is due: no core file has been reviewed for {int(_age(max(rev), today))} days ({len(rev)} core files)."))
    return out


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if argv[:1] == ["check"]:
        s = check()
        print(f"Core files checked: {len(s['reviewed'])} tracked, {len(s['open'])} need review.")
        for lvl, msg in problems():
            print(" -", msg)
    elif argv[:1] == ["status"]:
        for lvl, msg in problems() or [("ok", "No core file needs review.")]:
            print(" -", msg)
    elif argv[:2] == ["review", argv[1] if len(argv) > 1 else ""] and len(argv) == 2:
        review(argv[1])
        print(f"{argv[1]} marked as reviewed against today's dependencies.")
    elif argv[:1] == ["list"]:
        for f, deps in core_files().items():
            print(f"{f}: {', '.join(deps)}")
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
