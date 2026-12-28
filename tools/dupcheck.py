"""Possible duplicates before something new is created: a task, a follow-up, a register entry or a card. Code only, no AI.

    python tools/dupcheck.py task "Title" [--group NAME] [--contact NAME] [--due YYYY-MM-DD] [--json]
    python tools/dupcheck.py followup PERSON "Topic" [--json]
    python tools/dupcheck.py entry gap|asm|cfl|dec FILE [--json]      FILE holds '### MANTIS-...' blocks, as for entry.py add
    python tools/dupcheck.py card "Title" [--tags a,b] [--json]

Read only: nothing is written, merged, closed or skipped, and the task list is read without its daily rollover. Each match says
why it matched and how sure the check is:
    likely    the same title, or at least 60% of the meaningful words shared (tasks_store.SAME, the rule growth and tasks use)
    possible  two or more shared words (one for a card title) and a combined score of at least 0.34, where structural
              signals add to the word overlap: the same group or card, contact, a due date within a week, a cited source,
              a match_topics tag. A structural signal alone never makes a match: every task in a group shares the group.
When the data cannot be read, the answer is "checked": false with the reason, never an empty list that looks like "no duplicates".

What it cannot see: synonyms and paraphrase ("chase" and "follow up", "OMS" and "order system"), a different language, a task
added on the site but not saved yet, and items kept somewhere it does not read (Jira, Confluence, the archive of done tasks).
A "no match" is therefore "no similar wording found", not proof that nothing similar exists.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, re
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from daily import tasks_store

ROOT = Path(__file__).resolve().parent.parent
K = ROOT / "mantis" / "knowledge"
REG = K / "registers"
CARDS = {"features": K / "features", "topics": K / "topics"}
LIKELY = tasks_store.SAME
POSSIBLE = 0.34
TOP = 5
ENTRY_FOLDERS = {"gap": ("gaps", "assumptions", "conflicts"), "asm": ("gaps", "assumptions", "conflicts"),
                 "cfl": ("gaps", "assumptions", "conflicts"), "dec": ("decisions",)}
SETTLED = re.compile(r"^\s*(Closed|Promoted|Resolved|Confirmed|Corrected|Deferred|Superseded)\b", re.I)
LIMITS = ("Matches by shared wording and structure only: synonyms, paraphrase and items not saved yet are not seen, "
          "so no match does not prove there is no duplicate.")


def words(text, extra=()):
    return tasks_store._words(text) - set(extra)


def norm(text):
    return " ".join(re.findall(r"[a-z0-9]+", str(text).lower()))


def answer(kind, matches=(), checked=True, reason="", note=""):
    ranked = sorted(matches, key=lambda m: (m["confidence"] == "likely", m["open"], m["score"]), reverse=True)[:TOP]
    return {"kind": kind, "checked": checked, "reason": reason, "note": note, "limits": LIMITS, "matches": ranked}


def unchecked(kind, why):
    return answer(kind, checked=False, reason=f"Could not check for duplicates: {why}")


def compare(new_w, old_w, new_text, old_text, bonus=(), min_shared=2):
    """One candidate: (confidence or None, score, reasons). bonus: [(points, reason)] from structural signals."""
    shared = new_w & old_w
    exact = bool(norm(new_text)) and norm(new_text) == norm(old_text)
    same_words = not exact and bool(new_w) and new_w == old_w
    j = len(shared) / len(new_w | old_w) if new_w | old_w else 0.0
    if not exact and not same_words and len(shared) < min_shared:
        return None, 0.0, []
    score = min(1.0, j + sum(p for p, _ in bonus))
    reasons = (["the same wording"] if exact else [f"the same meaningful words: {', '.join(sorted(shared)[:8])}"] if same_words
               else [f"shares the words: {', '.join(sorted(shared)[:8])} ({round(j * 100)}% of the words)"])
    exact = exact or same_words
    reasons += [r for _, r in bonus]
    if exact or (j >= LIKELY and len(shared) >= 2):
        return "likely", max(score, j), reasons
    if score >= POSSIBLE:
        return "possible", score, reasons
    return None, score, []


def near(a, b, days=7):
    try:
        return abs((date.fromisoformat(a) - date.fromisoformat(b)).days) <= days
    except (TypeError, ValueError):
        return False


def tasks(title, group="", contact="", due=""):
    """Tasks on the list that `title` may repeat. Deleted tasks are left out; done ones are shown, ranked below open ones."""
    try:
        st = tasks_store._read(tasks_store.TASKS, None)   # not load(): that runs the daily rollover, which writes
    except OSError as e:
        return unchecked("task", str(e))
    if st is None:
        return answer("task", note="There is no task list yet, so there is nothing to repeat.")
    if not isinstance(st, dict) or not isinstance(st.get("tasks"), list):
        return unchecked("task", "the task list is not in the expected shape")
    groups = {g.get("id"): g for g in st.get("groups", []) if isinstance(g, dict)}
    new_w, out = words(title), []
    for t in st["tasks"]:
        if not isinstance(t, dict):
            continue
        status = tasks_store.migrate_status(t)
        if status == "deleted":
            continue
        g = groups.get(t.get("group"), {})
        bonus = []
        if group and group != "Other tasks" and group.lower() in (str(g.get("name", "")).lower(), str(g.get("card", "")).lower()):
            bonus.append((0.15, f"the same group: {g.get('name') or group}"))
        if contact and contact.lower() == str(t.get("contact", "")).lower():
            bonus.append((0.1, f"the same contact: {t['contact']}"))
        when = t.get("due") or t.get("day")
        if due and when and near(due, when):
            bonus.append((0.05, f"dates within a week: {when}"))
        conf, score, reasons = compare(new_w, words(t.get("title", "")), title, t.get("title", ""), bonus)
        if conf:
            reasons.append(f"status: {tasks_store.LABEL.get(status, status)}" + (f" on {t['done_at']}" if status == "done" and t.get("done_at") else ""))
            out.append({"id": t.get("id", ""), "title": t.get("title", ""), "status": status, "open": status in tasks_store.OPEN,
                        "group": g.get("name", ""), "confidence": conf, "score": round(score, 2), "reasons": reasons})
    return answer("task", out, note=short_note(new_w))


def short_note(new_w):
    return "The wording has fewer than two meaningful words, so only the same wording can be found." if len(new_w) < 2 else ""


def followups(person, topic):
    """Follow-ups that `topic` for `person` may repeat; the same person counts as a signal, never alone."""
    try:
        import followups as F
        st = F._read()
        who = F.canonical(person)
    except (OSError, ImportError) as e:
        return unchecked("followup", str(e))
    new_w, out = words(topic), []
    for f in st.get("items", []) if isinstance(st, dict) else []:
        if not isinstance(f, dict) or f.get("status") == "deleted":
            continue
        bonus = [(0.15, f"the same person: {f.get('person')}")] if f.get("person") == who else []
        conf, score, reasons = compare(new_w, words(f.get("topic", "")), topic, f.get("topic", ""), bonus)
        if conf:
            reasons.append(f"status: {f.get('status', 'open')}")
            out.append({"id": f.get("id", ""), "title": f.get("topic", ""), "person": f.get("person", ""), "status": f.get("status", "open"),
                        "open": f.get("status") == "open", "confidence": conf, "score": round(score, 2), "reasons": reasons})
    return answer("followup", out, note=short_note(new_w))


FIELD = re.compile(r"(?m)^- \*\*(Topic|Decision|Status):\*\*\s*(.+)$")
SOURCE_ID = re.compile(r"MANTIS-DOC-\d{4}")


def entry_parts(body):
    f = {k: v.strip() for k, v in FIELD.findall(body)}
    head = f.get("Topic") or f.get("Decision") or body.strip().splitlines()[0][:200] if body.strip() else ""
    return head, f.get("Status", ""), set(SOURCE_ID.findall(body))


def entries(text, kind, include_settled=True, exclude=(), reg=None):
    """Register entries that the '### ID' blocks in `text` may repeat: {new id: answer}. gap, asm and cfl are compared with all
    three registers (a new gap can repeat an open conflict); dec with the decisions. Topic (or Decision) wording counts most;
    a cited source in common adds to it. Settled entries are listed with their status unless include_settled is False."""
    if kind not in ENTRY_FOLDERS:
        return {"": unchecked("entry", f"no duplicate check for kind {kind!r}")}
    blocks = re.findall(r"(?ms)^### (\S+)\s*$(.*?)(?=^### |\Z)", text)
    folders = [(reg or REG) / f for f in ENTRY_FOLDERS[kind]]
    if not any(f.is_dir() for f in folders):
        return {rid: unchecked("entry", "the register folders are missing") for rid, _ in blocks}
    old = []
    try:
        for f in folders:
            for p in sorted(f.glob("MANTIS-*.md")) if f.is_dir() else []:
                old.append((p.stem, p.read_text(encoding="utf-8")))
    except (OSError, UnicodeDecodeError) as e:
        return {rid: unchecked("entry", f"a register entry could not be read ({e})") for rid, _ in blocks}
    skip = set(exclude) | {rid for rid, _ in blocks}
    out = {}
    for rid, body in blocks:
        head, _, srcs = entry_parts(body)
        new_w, found = words(head), []
        for oid, otext in old:
            if oid in skip:
                continue
            ohead, ostatus, osrcs = entry_parts(otext)
            settled = bool(SETTLED.match(ostatus))
            if settled and not include_settled:
                continue
            both = sorted(srcs & osrcs)
            bonus = [(0.15, f"cites the same source: {', '.join(both[:3])}")] if both else []
            conf, score, reasons = compare(new_w, words(ohead), head, ohead, bonus)
            if conf:
                reasons.append(f"status: {ostatus[:60] or 'not stated'}")
                found.append({"id": oid, "title": ohead[:200], "status": ostatus[:60], "open": not settled,
                              "confidence": conf, "score": round(score, 2), "reasons": reasons})
        out[rid] = answer("entry", found, note=short_note(new_w))
    return out


def cards(title, tags=()):
    """Feature and topic cards a new card called `title` may repeat. Brand prefixes from the local settings are left out of the
    wording (two cards differing only by a brand word are the same subject); one shared word is enough, as card titles are short."""
    import local_config; from knowledge import frontmatter
    if not any(d.is_dir() for d in CARDS.values()):
        return unchecked("card", "the card folders are missing")
    brands = {w for b in local_config.load().get("brand_prefixes", []) for w in words(b)}
    new_w, tags, out = words(title, brands), {str(t).strip().lower() for t in tags if str(t).strip()}, []
    try:
        files = [(kind, p) for kind, d in CARDS.items() if d.is_dir() for p in sorted(d.glob("*.md")) if p.name != "README.md"]
        for kind, p in files:
            fm = frontmatter.parse(p.read_text(encoding="utf-8"))
            otitle, slug = str(fm.get("title") or p.stem), str(fm.get("feature") or fm.get("topic") or p.stem)
            otags = {str(t).lower() for t in (fm.get("match_topics") or []) if t} if isinstance(fm.get("match_topics"), list) else set()
            both = sorted(tags & otags)
            bonus = [(0.15 * min(len(both), 2), f"shares the match_topics tags: {', '.join(both[:5])}")] if both else []
            conf, score, reasons = compare(new_w, words(otitle, brands), title, otitle, bonus, min_shared=1)
            if norm(slug.replace("-", " ")) == norm(title) and conf != "likely":
                conf, score, reasons = "likely", 1.0, [f"the same name as the card's file name: {slug}"] + reasons
            elif not conf and len(both) >= 2:
                conf, score, reasons = "possible", 0.3, [f"shares the match_topics tags: {', '.join(both[:5])}"]
            if conf:
                reasons.append(f"a {kind[:-1]} card, status: {fm.get('status') or 'not stated'}")
                out.append({"id": slug, "title": otitle, "status": str(fm.get("status") or ""), "open": True, "folder": kind,
                            "confidence": conf, "score": round(score, 2), "reasons": reasons})
    except (OSError, UnicodeDecodeError) as e:
        return unchecked("card", f"a card could not be read ({e})")
    return answer("card", out, note="The wording has no meaningful word, so only the same name can be found." if not new_w else "")


def lines(res, label=""):
    """The answer as plain lines for a terminal."""
    if not res["checked"]:
        return [res["reason"] + ". Nothing was blocked: it can still be created."]
    if not res["matches"]:
        return [f"No similar {label or res['kind']} found by wording." + (f" {res['note']}" if res["note"] else "") + " " + LIMITS]
    out = [f"Possible duplicates{' of ' + label if label else ''} (check them before creating; create anyway if it is different):"]
    for m in res["matches"]:
        out.append(f"  [{m['confidence']}] {m['id']}: {m['title'][:120]}")
        out += [f"      - {r}" for r in m["reasons"]]
    return out + ([res["note"]] if res["note"] else [])


def _arg(a, name, default=""):
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else default


def main(a):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    as_json = "--json" in a
    if a[:1] == ["task"] and len(a) > 1:
        res = {"": tasks(a[1], _arg(a, "--group"), _arg(a, "--contact"), _arg(a, "--due"))}
    elif a[:1] == ["followup"] and len(a) > 2:
        res = {"": followups(a[1], a[2])}
    elif a[:1] == ["card"] and len(a) > 1:
        res = {"": cards(a[1], [t for t in _arg(a, "--tags").split(",") if t])}
    elif a[:1] == ["entry"] and len(a) > 2:
        res = entries(Path(a[2]).read_text(encoding="utf-8"), a[1])
    else:
        print(__doc__)
        return 2
    if as_json:
        print(json.dumps(res[""] if list(res) == [""] else res, indent=1))
    else:
        for rid, r in res.items():
            print("\n".join(lines(r, rid)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
