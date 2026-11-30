"""Learning from what you tell Mantis: it is filed where it belongs, only after you approve. Stdlib only.

    python tools/learn.py propose --said "<your words>" --kind fact|rule|preference|lesson|idea --text "<what to file>" [--target FILE] [--problem P --measure M]
    python tools/learn.py apply ID --approved "<where you approved it>" [--keep-both] [--no-checks]
    python tools/learn.py reject ID
    python tools/learn.py status          what waits for your approval (kinds and targets only)
    python tools/learn.py log             what was filed (kind, target, date, never the text of a private preference)

Only an explicit request from you starts it ("remember this", "make this a rule", "lesson:" and the like): `propose` refuses words that do not
ask for it, and refuses an unattended job. Nothing is filed automatically. `propose` writes nothing to the repository: it shows the exact change
and the target file. `apply` needs your approval for that one item. A contradiction with an existing rule is shown with its source and is never
overwritten; apply refuses it unless you choose --keep-both. A duplicate is shown and not added again. A preference or anything sensitive never
reaches the repository: a preference goes to your private memory only when you approve that specific change, and this tool never writes memory
itself (it prints the note for the assistant to write). The pending items and the log live in %LOCALAPPDATA%/Mantis/learn, outside the
repository and OneDrive.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import difflib, hashlib, json, os, re, subprocess
from datetime import date, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STATE = Path(os.environ.get("MANTIS_LEARN_DIR") or (Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Mantis" / "learn"))
KINDS = ("fact", "rule", "preference", "lesson", "idea")
TRIGGER = re.compile(r"(?<!\w)(remember this|remember that|make this a rule|make that a rule|lesson\s*:|add (this|that) (as )?a (rule|lesson)|"
                     r"file this|save this (as|to)|note this down|record this|learning[- ]lo{2}p (test )?candidates?)(?!\w)", re.I)
SENSITIVE = re.compile(r"\b(rating|rated|performance review|appraisal|salary|bonus|pay rise|my (manager|boss)|password|passwd|secret|api[ _-]?key|token|"
                       r"credential|\d\s*/\s*5)\b|[\w.+-]+@[\w-]+\.[\w.]+", re.I)
SECTION = {"rule": "## Rules you stated", "lesson": "## Lessons you stated"}
DEFAULT_TARGET = {"lesson": "docs/rules/DEVELOPMENT_GUIDELINES.md", "idea": "docs/project/IMPROVEMENT_BACKLOG.md"}
NEGATION = re.compile(r"\b(never|not|no|don't|do not|must not|cannot|can't|avoid|without|stop)\b", re.I)
STOP = set("the a an and or of to in on for with is are be it that this as at by from you your we our not no never always must should do does".split())
CUES = (("preference", r"\b(i prefer|my preference|i like|i don't like|i want you to)\b"), ("idea", r"\b(idea|could we|should we build|what if)\b"),
        ("lesson", r"\b(lesson|bug|mangle|broke|fails? when|root cause)\b"), ("rule", r"\b(never|always|must|rule|do not|don't)\b"))


def suggest(text):
    """A suggested kind from cues in the words. The assistant states the kind it chose; this only checks it is one of the five and offers a second opinion."""
    for k, rx in CUES:
        if re.search(rx, text, re.I):
            return k
    return "fact"


def _norm(t):
    return " ".join(re.sub(r"[^a-z0-9' ]", " ", t.lower()).split())


def _words(t):
    return {w for w in _norm(t).split() if w not in STOP and len(w) > 2}


def _read(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def _text(path):
    return Path(path).read_bytes().decode("utf-8")


def _nl(s):
    return "\r\n" if "\r\n" in s else "\n"


def conflicts(text, root=None):
    """Existing rule lines that share at least four content words with the new text and disagree in polarity (one forbids, one does not).
    Returns [{where, line, text}]. A heuristic that errs toward showing: nothing is overwritten either way."""
    root = Path(root or ROOT)
    new_w, new_neg = _words(text), bool(NEGATION.search(text))
    out = []
    files = sorted((root / "docs" / "rules").glob("*.md")) + [root / "CLAUDE.md", root / "AGENTS.md"]
    for f in files:
        if not f.exists():
            continue
        for n, line in enumerate(_text(f).splitlines(), 1):
            if len(new_w & _words(line)) >= 4 and bool(NEGATION.search(line)) != new_neg:
                out.append({"where": f"{f.relative_to(root).as_posix()}:{n}", "text": line.strip()[:200]})
    return out


def duplicate(text, target_text):
    n = _norm(text)
    return any(_norm(l.lstrip("-* ").strip()) == n for l in target_text.splitlines() if l.strip())


def similar(text, root=None):
    """Where an existing rules line (or two lines together, since a sentence wraps) already says nearly the same: at least four-fifths of the new
    text's content words, and at least two of them. Returns [{where, text}]. Shown so a rule is not filed twice in other words."""
    root = Path(root or ROOT)
    new_w = _words(text)
    out = []
    if len(new_w) < 2:
        return out
    files = sorted((root / "docs" / "rules").rglob("*.md")) + [root / "CLAUDE.md", root / "AGENTS.md"]
    for f in files:
        if not f.exists():
            continue
        lines = _text(f).splitlines()
        for n in range(len(lines)):
            if not lines[n].strip():
                continue
            win = " ".join(lines[n:n + 2])
            if len(new_w & _words(win)) >= max(2, 0.8 * len(new_w)) and bool(NEGATION.search(win)) == bool(NEGATION.search(text)):   # an opposite is a contradiction, shown as one
                out.append({"where": f"{f.relative_to(root).as_posix()}:{n + 1}", "text": win.strip()[:200]})
                break
    return out


def next_imp(s):
    ids = [int(m) for m in re.findall(r"MANTIS-IMP-(\d+)", s)]
    return max(ids) + 1 if ids else 1


def build_change(kind, text, target, root=None, problem="", measure=""):
    """(new full text of the target, old text). Appends one bullet under the kind's section (created at the end if missing), or one backlog entry."""
    root = Path(root or ROOT)
    old = _text(root / target)
    nl = _nl(old)
    body = old
    if kind == "idea":
        n = next_imp(old)
        entry = nl.join([f"### MANTIS-IMP-{n:03d} - {text.strip()[:80]}", "", f"**Description:** {text.strip()}", "", f"**Problem:** {problem.strip()}", "",
                         f"**How it will be measured:** {measure.strip()}", "", "**Status:** Open (proposed by the owner in a session, not yet ranked)", ""])
        return old.rstrip("\r\n") + nl + nl + "---" + nl + nl + entry, old
    bullet = f"- {text.strip()} (stated by the owner, {date.today().isoformat()})"
    head = SECTION[kind]
    if head in old:
        i = old.index(head)
        m = re.search(r"\r?\n## ", old[i + len(head):])
        end = i + len(head) + (m.start() if m else len(old) - i - len(head))
        before, after = old[:end].rstrip("\r\n"), old[end:].lstrip("\r\n")
        return before + nl + bullet + nl + ((nl + after) if after.strip() else ""), old
    return old.rstrip("\r\n") + nl + nl + head + nl + nl + bullet + nl, old


def diff(old, new, target):
    return "".join(difflib.unified_diff(old.splitlines(True), new.splitlines(True), f"a/{target}", f"b/{target}", n=2))


def _id(kind, text, target):
    return hashlib.sha1(f"{kind}|{text}|{target}".encode("utf-8")).hexdigest()[:8]


def propose(said, kind, text, target=None, problem="", measure="", root=None, state=None, even_if_similar=False):
    """Show what would be filed and where; write nothing to the repository. Returns a dict with 'status' and the reasons."""
    root, state = Path(root or ROOT), Path(state or STATE)
    if os.environ.get("MANTIS_UNATTENDED"):
        sys.exit("Refused: an unattended job cannot file anything.")
    if not TRIGGER.search(said or ""):
        sys.exit('Not filed: only an explicit request starts this ("remember this", "make this a rule", "lesson: ..."). Nothing is filed automatically.')
    if kind not in KINDS:
        sys.exit(f"Kind must be one of: {', '.join(KINDS)}.")
    if len(_norm(text).split()) < 4:
        return {"status": "question", "ask": "That is too short to file. What exactly should be remembered, and when does it apply?"}
    if SENSITIVE.search(text) and kind != "preference":
        return {"status": "refused", "why": "This looks sensitive (a rating, a manager or colleague detail, a credential or an address). It never goes to the repository. "
                "If you want it kept, file it as a preference: it then goes to your private memory only, on your approval of that exact note."}
    if kind == "idea" and not (problem.strip() and measure.strip()):
        return {"status": "question", "ask": "An idea about Mantis needs its problem and how it will be measured (--problem, --measure)."}
    pid = _id(kind, text, target or "")
    r = {"id": pid, "kind": kind, "suggested_kind": suggest(text), "said_at": datetime.now().isoformat(timespec="seconds"), "conflicts": [], "duplicate": False}
    if kind == "preference":
        r.update(status="proposed", target="your private memory (outside the repository and OneDrive); the assistant writes it only after you approve this exact note",
                 diff=f"+ {text.strip()}")
    elif kind == "fact":
        r.update(status="proposed", target="the normal flow: a digest, a card line or a question, cited to a source or flagged as an assumption", diff=f"+ {text.strip()}")
    else:
        target = target or DEFAULT_TARGET.get(kind)
        if not target:
            return {"status": "question", "ask": "Which rules file should it go in? (--target docs/rules/<file>.md)"}
        tp = (root / target).resolve()
        rel = tp.relative_to(root.resolve()).as_posix() if str(tp).startswith(str(root.resolve())) else ""
        if not rel or not tp.exists() or (kind == "rule" and not rel.startswith("docs/rules/")) or (kind == "lesson" and not rel.startswith("docs/")) \
                or (kind == "idea" and rel != DEFAULT_TARGET["idea"]):
            return {"status": "refused", "why": f"{target} is not a file this kind may go in."}
        old = _text(tp)
        if kind != "idea" and duplicate(text, old):
            return {"status": "duplicate", "why": f"Already in {rel}; not added again."}
        sim = [] if kind == "idea" or even_if_similar else similar(text, root)
        if sim:
            return {"status": "duplicate", "why": "Something like it is already there, so it is not added again: " + "; ".join(f"{x['where']}: {x['text']}" for x in sim[:3])
                    + ". Say so with --even-if-similar if it is a different rule."}
        new, old = build_change(kind, text, rel, root, problem, measure)
        r.update(status="proposed", target=rel, diff=diff(old, new, rel), base_sha=hashlib.sha1(old.encode("utf-8")).hexdigest(), conflicts=conflicts(text, root) if kind != "idea" else [])
    r["text"] = text.strip()
    r["problem"], r["measure"] = problem.strip(), measure.strip()
    pend = _read(state / "pending.json", {})
    pend[pid] = r
    _write(state / "pending.json", pend)
    return r


def show(r):
    if r.get("status") in ("question", "refused", "duplicate"):
        print(r.get("ask") or r.get("why"))
        return
    print(f"Proposed ({r['id']}): {r['kind']}" + (f" (the words look like a {r['suggested_kind']}; you chose {r['kind']})" if r["suggested_kind"] != r["kind"] else ""))
    print(f"Target: {r['target']}\nExact change:\n{r['diff']}")
    for c in r["conflicts"]:
        print(f"Possible contradiction, shown and not overwritten: {c['where']}: {c['text']}")
    print("Nothing is written. To file it: python tools/learn.py apply " + r["id"] + ' --approved "<where you approved it>"'
          + (" --keep-both" if r["conflicts"] else ""))


def apply(pid, approved, keep_both=False, root=None, state=None, checks=True):
    root, state = Path(root or ROOT), Path(state or STATE)
    if os.environ.get("MANTIS_UNATTENDED"):
        sys.exit("Refused: an unattended job cannot file anything.")
    if not (approved or "").strip():
        sys.exit('Refused: filing needs your approval of this item: --approved "<where you approved it>".')
    pend = _read(state / "pending.json", {})
    r = pend.get(pid)
    if not r:
        sys.exit(f"No pending item {pid}. python tools/learn.py status")
    if r["conflicts"] and not keep_both:
        sys.exit("Refused: this contradicts an existing rule (shown by propose). Settle it first, or choose --keep-both to file it beside the existing line.")
    out = {"id": pid, "kind": r["kind"], "target": r["target"]}
    if r["kind"] in ("rule", "lesson", "idea"):
        tp = root / r["target"]
        old = _text(tp)
        if hashlib.sha1(old.encode("utf-8")).hexdigest() != r["base_sha"]:
            sys.exit(f"Refused: {r['target']} changed since this was proposed. Propose again so you see the exact change.")
        new, _ = build_change(r["kind"], r["text"], r["target"], root, r["problem"], r["measure"])
        tp.write_bytes(new.encode("utf-8"))
        out["wrote"] = r["target"]
    elif r["kind"] == "preference":
        out["note_for_memory"] = r["text"]   # printed for the assistant; this tool never writes memory
    else:
        out["next"] = "File it through the normal flow (digest, card line or question), cited to a source or flagged as an assumption."
    entry = {"date": date.today().isoformat(), "id": pid, "kind": r["kind"], "target": r["target"] if r["kind"] != "preference" else "private memory",
             "approved": approved.strip()[:120]}   # kinds and targets only: never the text of a private preference
    state.mkdir(parents=True, exist_ok=True)
    with open(state / "log.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    pend.pop(pid, None)
    _write(state / "pending.json", pend)
    out["checks"] = run_checks(root) if checks and out.get("wrote") else []
    return out


def run_checks(root=None):
    """Core-file freshness and the quick self-test, after a write. Anything they flag is reported, never hidden."""
    root = Path(root or ROOT)
    res = []
    for name, cmd in (("core-file freshness", ["corefresh.py", "status"]), ("self-test (quick)", ["selftest.py", "--quick"])):
        try:
            p = subprocess.run([sys.executable, str(root / "tools" / cmd[0])] + cmd[1:], cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
            res.append({"check": name, "ok": p.returncode == 0, "output": (p.stdout + p.stderr).strip()[-600:]})
        except (OSError, subprocess.TimeoutExpired) as e:
            res.append({"check": name, "ok": False, "output": f"could not run: {e}"})
    return res


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    a = list(argv)

    def opt(name, default=""):
        if name in a:
            i = a.index(name)
            v = a[i + 1]
            del a[i:i + 2]
            return v
        return default
    cmd = a.pop(0) if a else ""
    if cmd == "propose":
        keep_sim = "--even-if-similar" in a
        a = [x for x in a if x != "--even-if-similar"]
        r = propose(opt("--said"), opt("--kind"), opt("--text"), opt("--target") or None, opt("--problem"), opt("--measure"), even_if_similar=keep_sim)
        show(r)
        return 0 if r.get("status") == "proposed" else 2
    if cmd == "apply" and a:
        keep, nochk = "--keep-both" in a, "--no-checks" in a
        a = [x for x in a if x not in ("--keep-both", "--no-checks")]
        pid = a.pop(0)
        r = apply(pid, opt("--approved"), keep, checks=not nochk)
        print(f"Filed ({r['kind']}) {('in ' + r['wrote']) if r.get('wrote') else ''}".strip())
        if r.get("note_for_memory"):
            print("Note for your private memory (the assistant writes it, because you approved this exact note):\n  " + r["note_for_memory"])
        if r.get("next"):
            print(r["next"])
        for c in r["checks"]:
            print(f"  {c['check']}: {'ok' if c['ok'] else 'FLAGGED'}" + ("" if c["ok"] else "\n    " + c["output"].replace("\n", "\n    ")))
        return 0 if all(c["ok"] for c in r["checks"]) else 1
    if cmd == "reject" and a:
        pend = _read(STATE / "pending.json", {})
        print("Dropped." if pend.pop(a[0], None) else "No such pending item.")
        _write(STATE / "pending.json", pend)
        return 0
    if cmd == "status":
        pend = _read(STATE / "pending.json", {})
        print("\n".join(f"{p['id']}: {p['kind']} -> {p['target'] if p['kind'] != 'preference' else 'private memory'}" for p in pend.values()) or "Nothing is waiting.")
        return 0
    if cmd == "log":
        p = STATE / "log.jsonl"
        for l in (p.read_text(encoding="utf-8").splitlines() if p.exists() else []):
            e = json.loads(l)
            print(f"{e['date']} {e['kind']} -> {e['target']} ({e['id']})")
        return 0
    sys.exit(__doc__)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
