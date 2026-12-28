"""One-off migration of the live data folders to the layout of 2026-12 (state/, transcripts/, outputs/files/).

    python tools/folder_moves.py                    dry run: print every planned move, change nothing
    python tools/folder_moves.py --apply            do the moves
    python tools/folder_moves.py --apply --rewrite-refs    also rewrite exact old path strings in json/jsonl under mantis/tasks and mantis/state

What moves (all under mantis/):
  tasks/ to state/        pull-approval.json, pull-brief.json, pull-fetch.json, pull-proposal.json, pull-undo/, reconcile-weekly.json,
                          reconcile-weekly.log, knowledge-history.jsonl (and its -failed.json marker), applied-by-hand.json
  knowledge/ to state/    support.json, support-runs.jsonl, id_claims.json, output-sync.json, decision-sync.json, changelog.json
                          (focus.json stays: it holds the owner's choices from the site)
  *.json.bak              tasks/tasks.json.bak, followups.json.bak, archive.json.bak to state/bak/tasks/
  03_archive/transcripts/ every entry to transcripts/
  outputs/ top level      each loose file except README.md and Markdown pages (a page is reported, not moved) to outputs/files/<YYYY-MM of its
                          modification time>/
  .scratch                removed only when empty

Rules: an old path moves only if it exists and the new one does not. When both exist it is a conflict: both are left and it is reported. Running it
again moves nothing more. Afterwards it lists every line in mantis/tasks, mantis/state, mantis/knowledge (not map) and mantis/02_digests that still
names an old path. --rewrite-refs rewrites those exact strings in json/jsonl under mantis/tasks and mantis/state only; digests, cards and registers
are never rewritten, only reported. Give --apply and --rewrite-refs in the same run: the new names of loose outputs are only known while they are
being moved. With --apply each action is logged in mantis/state/folder-moves.log and the run is recorded in the knowledge
history (knowledge_log) as ok, partial or failed. A lock file of the pull (pull-apply.lock) is not moved: it is made again when needed.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import noconsole; noconsole.install()   # no console windows from background work (tools/noconsole.py)
import os, re, shutil
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

TASKS_TO_STATE = ["pull-approval.json", "pull-brief.json", "pull-fetch.json", "pull-proposal.json", "pull-undo", "reconcile-weekly.json",
                  "reconcile-weekly.log", "knowledge-history.jsonl", "knowledge-history-failed.json", "applied-by-hand.json"]
KNOWLEDGE_TO_STATE = ["support.json", "support-runs.jsonl", "id_claims.json", "output-sync.json", "decision-sync.json", "changelog.json"]
BAK_FILES = ["tasks.json.bak", "followups.json.bak", "archive.json.bak"]
SCAN_DIRS = ["tasks", "state", "knowledge", "02_digests"]
SCAN_SKIP = {"map", "__pycache__"}
SCAN_SUFFIX = (".json", ".jsonl", ".md")
REWRITE_DIRS = ["tasks", "state"]
REWRITE_SUFFIX = (".json", ".jsonl")


def static_pairs():
    """(old, new) paths relative to mantis/ for every fixed move."""
    pairs = [(f"tasks/{n}", f"state/{n}") for n in TASKS_TO_STATE]
    pairs += [(f"knowledge/{n}", f"state/{n}") for n in KNOWLEDGE_TO_STATE]
    pairs += [(f"tasks/{n}", f"state/bak/tasks/{n}") for n in BAK_FILES]
    return pairs


def plan(root=None):
    """Everything to do: (kind, old Path, new Path or None). kind is move, conflict, skip-md (a loose page), or rmdir. Pure: it changes nothing."""
    m = Path(root or ROOT) / "mantis"
    acts = []

    def add(old, new):
        if old.exists() or old.is_symlink():
            acts.append(("conflict" if new.exists() else "move", old, new))
    for o, n in static_pairs():
        add(m / o, m / n)
    tr = m / "03_archive" / "transcripts"
    if tr.is_dir():
        for p in sorted(tr.iterdir()):
            add(p, m / "transcripts" / p.name)
    out = m / "outputs"
    if out.is_dir():
        for p in sorted(out.iterdir()):
            if not p.is_file() or p.name == "README.md" or p.name.startswith("."):
                continue
            if p.suffix.lower() == ".md":
                acts.append(("skip-md", p, None))
                continue
            try:
                month = datetime.fromtimestamp(p.stat().st_mtime).strftime("%Y-%m")
            except OSError:
                continue
            add(p, out / "files" / month / p.name)
    return acts


def ref_pairs(root, acts):
    """(old, new) strings, relative to mantis/, that text may still carry: the fixed moves, each transcript and each loose output."""
    m = Path(root) / "mantis"
    pairs = list(static_pairs())
    for kind, old, new in acts:
        if new is None or kind not in ("move", "conflict"):
            continue
        if (m / "03_archive" / "transcripts") in old.parents or old.parent == m / "outputs":
            pairs.append((old.relative_to(m).as_posix(), new.relative_to(m).as_posix()))
    pairs.append(("03_archive/transcripts", "transcripts"))
    return sorted(set(pairs), key=lambda x: -len(x[0]))


def _pattern(old):
    return re.compile(r"(?<![\w.-])" + re.escape(old) + r"(?![\w-]|\.\w)")


def _scan_files(m, dirs, suffixes):
    for d in dirs:
        base = m / d
        if not base.is_dir():
            continue
        for dp, dn, fn in os.walk(base):
            dn[:] = [x for x in dn if x not in SCAN_SKIP]
            for f in sorted(fn):
                if f.endswith(suffixes):
                    yield Path(dp) / f


def find_refs(root, pairs):
    """[(file, line number, old string)] for each line that names an old path, in the scanned folders."""
    m = Path(root) / "mantis"
    pats = [(o, _pattern(o)) for o, _ in pairs]
    hits = []
    for f in _scan_files(m, SCAN_DIRS, SCAN_SUFFIX):
        if f.name == "folder-moves.log":
            continue
        try:
            text = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for i, line in enumerate(text.splitlines(), 1):
            for o, pat in pats:
                if pat.search(line):
                    hits.append((f, i, o))
                    break
    return hits


def rewrite_refs(root, pairs):
    """Rewrite the exact old strings in json/jsonl under tasks and state. Returns [(file, count)]."""
    m = Path(root) / "mantis"
    pats = [(_pattern(o), n) for o, n in pairs]
    done = []
    for f in _scan_files(m, REWRITE_DIRS, REWRITE_SUFFIX):
        if "bak" in f.relative_to(m).parts[:2]:
            continue
        try:
            text = f.read_text(encoding="utf-8")
        except (OSError, ValueError):
            continue
        new, total = text, 0
        for pat, n in pats:
            new, c = pat.subn(n.replace("\\", "\\\\"), new)
            total += c
        if total:
            tmp = f.with_name(f.name + f".{os.getpid()}.tmp")
            try:
                tmp.write_bytes(new.encode("utf-8"))
                os.replace(tmp, f)
            finally:
                tmp.unlink(missing_ok=True)
            done.append((f, total))
    return done


def _log(m, line):
    p = m / "state" / "folder-moves.log"
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as fh:
        fh.write(f"{datetime.now().astimezone().isoformat(timespec='seconds')} {line}\n")


def _show(m, p):
    return p.relative_to(m).as_posix()


def _remove_empty(m, folder, name, out, res):
    """Remove an emptied folder. Windows or OneDrive can hold a lock on it: then say so and count it as an error, never crash."""
    try:
        folder.rmdir()
        out(f"  removed   {name} (empty)")
        _log(m, f"removed empty {name}")
    except OSError as e:
        res["errors"] += 1
        out(f"  FAILED    could not remove the empty folder {name} ({e.strerror}); remove it by hand or run again later")
        _log(m, f"failed to remove empty {name}: {e}")


def run(apply=False, rewrite=False, root=None, out=print):
    """Returns a dict: moved, conflicts, errors, hits, rewritten, outcome."""
    root = Path(root or ROOT)
    m = root / "mantis"
    acts = plan(root)
    res = {"moved": 0, "conflicts": 0, "errors": 0, "hits": 0, "rewritten": 0, "pages": 0, "outcome": "ok"}
    out(("APPLY" if apply else "DRY RUN") + f": {m}")
    for kind, old, new in acts:
        if kind == "skip-md":
            res["pages"] += 1
            out(f"  left      {_show(m, old)}  (a Markdown page at the top of outputs/: not moved, decide by hand)")
        elif kind == "conflict":
            res["conflicts"] += 1
            out(f"  CONFLICT  {_show(m, old)} and {_show(m, new)} both exist; both left")
            if apply:
                _log(m, f"conflict {_show(m, old)} -> {_show(m, new)}: both exist, left as they are")
        elif not apply:
            out(f"  would move {_show(m, old)} -> {_show(m, new)}")
        else:
            try:
                new.parent.mkdir(parents=True, exist_ok=True)
                if new.exists():   # appeared since the plan: never replace
                    raise FileExistsError(str(new))
                shutil.move(str(old), str(new))
                res["moved"] += 1
                out(f"  moved     {_show(m, old)} -> {_show(m, new)}")
                _log(m, f"moved {_show(m, old)} -> {_show(m, new)}")
            except OSError as e:
                res["errors"] += 1
                out(f"  FAILED    {_show(m, old)}: {e}")
                _log(m, f"failed {_show(m, old)} -> {_show(m, new)}: {e}")
    if not acts:
        out("  nothing to move")
    tr = m / "03_archive" / "transcripts"
    if tr.is_dir():
        left = set(tr.iterdir()) - ({old for k, old, _ in acts if k == "move"} if not apply else set())
        if not left:
            if apply:
                _remove_empty(m, tr, "03_archive/transcripts", out, res)
            else:
                out("  would remove 03_archive/transcripts (empty after the moves)")
    scratch = m / ".scratch"
    if scratch.is_dir() and not any(scratch.iterdir()):
        if apply:
            _remove_empty(m, scratch, ".scratch", out, res)
        else:
            out("  would remove .scratch (empty)")
    elif scratch.is_dir():
        out("  kept      .scratch (not empty)")
    pairs = ref_pairs(root, acts)
    hits = find_refs(root, pairs)
    res["hits"] = len(hits)
    out(f"References to an old path ({len(hits)}):")
    for f, i, o in hits:
        out(f"  {_show(m, f)}:{i}  names {o}")
    if rewrite:
        if apply:
            done = rewrite_refs(root, pairs)
            res["rewritten"] = sum(c for _, c in done)
            for f, c in done:
                out(f"  rewrote   {_show(m, f)}: {c} reference(s)")
                _log(m, f"rewrote {c} reference(s) in {_show(m, f)}")
            out(f"Rewrote {res['rewritten']} reference(s) in {len(done)} file(s) (json and jsonl under tasks and state only).")
        else:
            out("Dry run: --rewrite-refs would rewrite the json/jsonl hits under tasks and state; the others stay for you to read.")
    elif hits:
        out("Nothing rewritten. --rewrite-refs rewrites the json/jsonl hits under tasks and state; digests, cards and registers are never rewritten.")
    if res["errors"]:
        res["outcome"] = "failed" if not res["moved"] else "partial"
    elif res["conflicts"]:
        res["outcome"] = "partial"
    if apply and (res["moved"] or res["conflicts"] or res["errors"] or res["rewritten"]):
        _log(m, f"run: {res['moved']} moved, {res['conflicts']} conflict(s), {res['errors']} error(s), {res['rewritten']} reference(s) rewritten: {res['outcome']}")
        try:
            from knowledge import knowledge_log
            ok = knowledge_log.record("folder_moves.apply", "moved data folders to the state, transcripts and outputs/files layout",
                                      [f"mantis/state/folder-moves.log"],
                                      detail=f"{res['moved']} moved, {res['conflicts']} conflict(s), {res['errors']} error(s), {res['rewritten']} reference(s) rewritten",
                                      outcome=res["outcome"])
            if not ok:
                out("Done, but the run could not be recorded in the knowledge history.")
        except Exception as e:   # the moves are done; a log that cannot be written must not undo or hide them
            out(f"Done, but the run could not be recorded in the knowledge history ({type(e).__name__}).")
    out(("Applied: " if apply else "Planned: ") + f"{res['moved'] if apply else sum(1 for a in acts if a[0] == 'move')} move(s), "
        f"{res['conflicts']} conflict(s), {res['errors']} error(s). Outcome: {res['outcome']}." + ("" if apply else " Run again with --apply to do them."))
    return res


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    unknown = [a for a in argv if a not in ("--apply", "--rewrite-refs")]
    if unknown:
        print(__doc__.split("\n\n")[0])
        print(f"Unknown option: {unknown[0]}")
        return 2
    res = run(apply="--apply" in argv, rewrite="--rewrite-refs" in argv)
    return 0 if res["outcome"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
