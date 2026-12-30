"""The limited in-app pull route (deterministic, no model): fetch, preview, then apply exactly the proposal you approved, card by card.

What this route may write, and nothing else: the approved cards' digest section (Summary sentence and Change Log line with it), the card's "Changes of <date>"
paragraph, the copy of the source packet, and the "digested" mark on the items those cover. Everything else a pull does (questions, status changes, headlines,
to-dos, new pages, cards with no digest this month) is left for the full pull in chat (docs/rules/workflow/pull.md).

Preview computes the exact bytes of each write with the same functions the chat route uses (pulldraft.digest_after, card_after) and saves them in
mantis/state/pull-proposal.json with the hash of every destination as it is now. It writes nothing else. Apply writes those saved bytes, never a regenerated draft,
and only after checking: the proposal's id and seal, its age, the source packet, each destination's hash, and that the items still wait unchanged. A card that fails a
check is refused and nothing of it is written. A backup is taken before any write; items are marked digested only after all of a card's writes are verified,
and only those still exactly as the preview showed them: a change a fetch merged into an item during the apply keeps it waiting for the next pull, named in
the card's result (atl_updates.mark_digested with expect). A failed write is rolled back where the file is still as written. Undo puts back only files still
exactly as this route wrote them, and only the items this route cleared.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import base64, contextlib, difflib, hashlib, io, json, os, threading, time, uuid
from datetime import datetime, timedelta
from pathlib import Path

from atlassian import atl_store, atl_updates
import pulldraft
from pullkit.applylog import record as _history
from pullkit.applymarks import _pending_sig, _expect, _kept_note, _cleared_marks, _resume, _retry_marks   # split out of this file (size rule); same names here

ROOT = Path(__file__).resolve().parent.parent.parent
M = ROOT / "mantis"
MAX_AGE_H, LOCK_STALE_S = 24, 600
_APPLY, _FETCH = threading.Lock(), threading.Lock()
MARK = lambda ids, expect=None: atl_updates.mark_digested(ids, expect=expect)   # replaced in tests


def _t(name):
    return M / "state" / name


def sha(b):
    return hashlib.sha256(b).hexdigest()


def _rel(p):
    return Path(p).relative_to(M).as_posix()


def _write(path, data):
    """The whole file or none of it, through a temporary file of this writer's own; a momentary hold (the sync client, a scanner) is retried (atl_store.atomic_write)."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    atl_store.atomic_write_bytes(path, data)


def _load(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _seal(p):
    return sha(json.dumps({k: v for k, v in p.items() if k not in ("seal", "applied")}, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def _diff(a, b):
    return "\n".join(list(difflib.unified_diff(a.decode("utf-8", "replace").splitlines(), b.decode("utf-8", "replace").splitlines(), "now", "after apply", n=1, lineterm=""))[:160])


# ------------------------------------------------------------------ preview
def plan_card(slug, packet_text, day, mantis=None):
    """What this route would write for one card, exactly, or why it will not (left for chat)."""
    mantis = Path(mantis or M)
    left = lambda why: {"eligible": False, "reason": why}
    doc = pulldraft.pull_digest(packet_text)
    if not doc:
        return left("No pull digest for this card this month: a new one is written in chat.")
    items = pulldraft.parse(packet_text)
    if not items:
        return left("Nothing here this route can draft (new pages and changes it cannot read stay for chat).")
    dp, cp = mantis / "02_digests" / f"{doc}.md", pulldraft.card_path(slug, mantis)
    dest = mantis / "01_sources" / doc / f"{day}.md"
    if not cp or not dp.exists():
        return left("The card or its digest was not found.")
    if dest.exists():
        return left("This packet was already copied to the sources; nothing is overwritten.")
    try:
        d0, c0 = dp.read_bytes(), cp.read_bytes()
        d1 = pulldraft.digest_after(d0, packet_text, day)
        c1 = pulldraft.card_after(c0, d1, day, doc, cp.name)
    except (ValueError, OSError) as e:
        return left(str(e))
    pk = packet_text.encode("utf-8")
    w = lambda kind, path, before, after: {"kind": kind, "path": _rel(path), "before_sha": sha(before) if before is not None else None, "after_sha": sha(after),
                                           "after_b64": base64.b64encode(after).decode("ascii")}
    return {"eligible": True, "doc": doc, "day": day, "packet_sha": sha(pk),
            "ids": [d["key"][5:] if d["key"].startswith("page ") else d["key"] for d in items],
            "items": [{"key": d["key"], "title": d["title"][:90]} for d in items],
            "writes": [w("packet_copy", dest, None, pk), w("digest", dp, d0, d1), w("card_note", cp, c0, c1)],
            "diff": {"digest": _diff(d0, d1), "card": _diff(c0, c1)}}


def make_preview():
    """Build packets for the cards with something waiting, plan each, and save the proposal. Writes the packets (mirror) and the proposal file only."""
    from pullkit.commands import cmd_packet
    from pullkit.grouping import grouped
    from pullkit.state import cards, state
    lp = _t("pull-apply.lock")
    if lp.exists() and time.time() - lp.stat().st_mtime < LOCK_STALE_S:   # a new proposal now would replace the one the apply records into
        raise ValueError("An apply was running, so no new preview was made. Fetch again when it has finished.")
    s, cs = state(), cards()
    g, day = grouped(s, cs), atl_updates.now()[:10]
    out = {}
    for slug in [k for k in cs if k in g]:
        with contextlib.redirect_stdout(io.StringIO()):
            cmd_packet(slug, record=False)   # apply checks its own rows (pending_sig, _expect); the chat pass's record stays as it is
        pp = M / "mirror" / "packets" / f"{day}-{slug}.md"
        plan = plan_card(slug, pp.read_text(encoding="utf-8"), day)
        waiting = len(g[slug]["jira"]) + len(g[slug]["confluence"])
        plan.update({"title": cs[slug]["title"], "waiting": waiting, "left_for_chat": waiting - len(plan.get("ids", []))})
        if plan["eligible"]:
            plan["pending_sig"] = _pending_sig(s, plan["ids"])
        out[slug] = plan
    now = datetime.now()
    p = {"id": uuid.uuid4().hex[:12], "created": now.isoformat(timespec="seconds"), "expires": (now + timedelta(hours=MAX_AGE_H)).isoformat(timespec="seconds"),
         "day": day, "cards": out, "applied": {}}
    p["seal"] = _seal(p)
    _write(_t("pull-proposal.json"), json.dumps(p, indent=1, ensure_ascii=False).encode("utf-8"))
    return p


# ------------------------------------------------------------------ apply
def _check_card(p, slug, state):
    """"" when every input is as it was at the preview, else the reason to refuse this card."""
    c = p["cards"].get(slug)
    if not c or not c.get("eligible"):
        return "Not eligible for this route: left for chat."
    pp = M / "mirror" / "packets" / f"{c['day']}-{slug}.md"
    if not pp.exists() or sha(pp.read_bytes()) != c["packet_sha"]:
        return "The source packet changed since the preview."
    for w in c["writes"]:
        path = M / w["path"]
        if w["before_sha"] is None:
            if path.exists():
                return f"{w['path']} now exists; the preview expected it not to."
        elif not path.exists() or sha(path.read_bytes()) != w["before_sha"]:
            return f"{w['path']} changed since the preview."
    if _pending_sig(state, c["ids"]) != c["pending_sig"]:
        return "The items waiting for this card changed since the preview (another fetch?)."
    return ""


def _lock():
    lp = _t("pull-apply.lock")
    lp.parent.mkdir(parents=True, exist_ok=True)
    for _ in range(2):
        try:
            os.close(os.open(lp, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
            return lp
        except FileExistsError:
            if time.time() - lp.stat().st_mtime < LOCK_STALE_S:
                raise ValueError("Another apply is running. Wait for it to finish.") from None
            lp.unlink(missing_ok=True)
    raise ValueError("Another apply is running.")


def _state():
    return atl_updates.load_state()


def _write_card(p, slug, undo_dir, expect, record=lambda rec: None):
    """All of one card's writes, verified, then the digested mark for the items still as expect (_expect, taken when the card was checked).
    record(rec) saves the card's progress in the proposal: "marking" with what the mark may clear, before the mark, so a stop after it can be undone.
    Returns the card's result record."""
    c, done = p["cards"][slug], []
    from knowledge import cards
    try:
        with cards.card_lock():   # a rebuild writing the card's generated part cannot land between these writes and overwrite them (M8)
            for i, w in enumerate(c["writes"]):
                path, after = M / w["path"], base64.b64decode(w["after_b64"])
                if path.exists():
                    _write(undo_dir / slug / f"{i}.before", path.read_bytes())
                _write(path, after)
                done.append(w)
                if sha(path.read_bytes()) != w["after_sha"]:
                    raise OSError(f"{w['path']} did not read back as written")
    except Exception as e:
        return _rollback(c, done, undo_dir, slug, str(e))
    try:
        s = _state()
        rows = {k: s["pending"][src][k] for src in ("jira", "confluence") for k in c["ids"] if k in s["pending"][src]}
        base = {k: s["base"].get(k) for k in c["ids"] if k in s["pending"]["confluence"]}
    except Exception as e:   # the files are written: say so, never lose that record
        return {"state": "written_not_marked", "detail": f"The files were written and verified but the waiting list could not be read ({e}). Apply this card again to retry the marks.",
                "marks": {"rows": {}, "base": {}, "cleared": [], "expect": expect}}
    record({"state": "marking", "detail": INTERRUPTED, "marks": {"rows": rows, "base": base, "cleared": [], "expect": expect}})
    try:
        cleared = MARK(list(c["ids"]), expect)
    except Exception as e:
        return {"state": "written_not_marked", "detail": f"The files were written and verified but the items could not be marked digested ({e}). Apply this card again to retry the marks.",
                "marks": {"rows": rows, "base": base, "cleared": [], "expect": expect}}
    return {"state": "applied", "detail": f"{len(c['writes'])} files written, {len(cleared)} item(s) marked digested." + _kept_note(expect, cleared),
            "marks": _cleared_marks(rows, base, cleared, expect)}


def _rollback(c, done, undo_dir, slug, why):
    left = []
    for w in reversed(done):
        path, i = M / w["path"], c["writes"].index(w)
        if not path.exists() or sha(path.read_bytes()) != w["after_sha"]:
            left.append(w["path"])   # changed since it was written: never overwritten
            continue
        before = undo_dir / slug / f"{i}.before"
        try:
            _write(path, before.read_bytes()) if before.exists() else path.unlink()
        except OSError:
            left.append(w["path"])
    if left:
        return {"state": "failed_partial", "detail": f"A write failed ({why}). These files could not be put back and are left as they are: {', '.join(left)}. Nothing was marked digested."}
    return {"state": "failed", "detail": f"A write failed ({why}). Everything of this card was put back. Nothing was marked digested."}


def apply_proposal(pid, slugs):
    """Apply the approved cards of the saved proposal. Returns {slug: result}. Raises ValueError when the proposal as a whole cannot be used."""
    if not _APPLY.acquire(blocking=False):
        raise ValueError("Another apply is running. Wait for it to finish.")
    lock = None
    try:
        lock = _lock()
        if _FETCH.locked():   # the fetch's preview would replace the proposal this apply records into, or the reverse
            raise ValueError("A fetch is running. Wait for it to finish, then apply.")
        p = _load(_t("pull-proposal.json"))
        if not p or p.get("id") != pid:
            raise ValueError("That preview is not the saved one. Fetch and preview again.")
        if _seal(p) != p.get("seal"):
            raise ValueError("The saved proposal does not match its seal. Fetch and preview again.")
        if datetime.now() > datetime.fromisoformat(p["expires"]):
            raise ValueError(f"The preview is older than {MAX_AGE_H} hours. Fetch and preview again.")
        state, results, todo = _state(), {}, []
        for slug in dict.fromkeys(slugs):
            prev = p["applied"].get(slug, {}).get("state")
            if prev == "applied":
                results[slug] = {"state": "already_applied", "detail": "Already applied; nothing written again."}
            elif prev == "written_not_marked":
                results[slug] = _retry_marks(p, slug)
            elif prev in ("writing", "marking"):   # stopped part way (the server stopped, the PC slept)
                results[slug] = _resume(p, slug, state)
            elif (why := _check_card(p, slug, state)):
                results[slug] = {"state": "refused", "detail": why}
            else:
                todo.append(slug)
        if todo:
            import backup
            try:
                made = backup.make()   # (zip path, file count)
                left_out = set(backup.skipped_in(made[0])) if made else set()   # files another program held while the copy was made (BACKUP-SKIPPED.txt)
            except Exception as e:
                raise ValueError(f"The backup could not be made ({e}). Nothing was written.") from None
            held = sorted({f"mantis/{w['path']}" for slug in todo for w in p["cards"][slug]["writes"]} & left_out)
            if held:   # the copy has no version of a file about to be replaced, so the write could not be undone from it
                raise ValueError(f"The backup left out {', '.join(held[:3])}: another program held it. Nothing was written. Close it (or wait for OneDrive) and apply again.")
            for slug in todo:   # the items as they were when the card was checked: a change merged in during the backup or the writes is not cleared
                rec = lambda r, slug=slug: _record(p, slug, r)   # each step is in the proposal before it starts, so a stop leaves Undo and a retry
                rec({"state": "writing", "detail": INTERRUPTED})
                results[slug] = _write_card(p, slug, _t("pull-undo") / pid, _expect(state, p["cards"][slug]["ids"]), rec)
                rec(results[slug])
        for slug, r in results.items():
            _history(p, pid, slug, r)
        recorded = False
        for slug, r in results.items():
            if r["state"] not in ("already_applied", "refused"):
                p["applied"][slug], recorded = {**r, "at": datetime.now().isoformat(timespec="seconds")}, True
        if recorded:   # a refusal or a repeat changes nothing, not even the proposal file
            _write(_t("pull-proposal.json"), json.dumps(p, indent=1, ensure_ascii=False).encode("utf-8"))
        return results
    finally:
        if lock:
            lock.unlink(missing_ok=True)
        _APPLY.release()


INTERRUPTED = "Stopped part way (the server stopped, or the PC slept?). Undo puts back what was written; Apply again finishes it."


def _record(p, slug, r):
    """Save one card's result or progress in the proposal now, not only after every card."""
    p["applied"][slug] = {**r, "at": datetime.now().isoformat(timespec="seconds")}
    _write(_t("pull-proposal.json"), json.dumps(p, indent=1, ensure_ascii=False).encode("utf-8"))
