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

from atlassian import atl_updates
import pulldraft
from pullkit.applylog import record as _history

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
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_bytes(data)
    os.replace(tmp, path)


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


def _pending_sig(state, ids):
    rows = {k: state["pending"][s][k] for s in ("jira", "confluence") for k in ids if k in state["pending"][s]}
    return sha(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def _expect(state, ids):
    """{key: row fingerprint} of a card's items as they wait in state: the only versions its mark may clear (atl_updates.mark_digested)."""
    return {k: atl_updates.row_sig(state["pending"][s][k]) for s in ("jira", "confluence") for k in ids if k in state["pending"][s]}


def _kept_note(expect, cleared):
    kept = [k for k in expect if k not in cleared]
    return f" {len(kept)} changed after the preview and still wait for the next pull: {', '.join(kept)}." if kept else ""


def _cleared_marks(rows, base, cleared, expect):
    """What Undo may put back: the rows and bases of the items this apply cleared, and the fingerprints a retried mark checks against."""
    return {"rows": {k: v for k, v in rows.items() if k in cleared}, "base": {k: v for k, v in base.items() if k in cleared}, "cleared": cleared, "expect": expect}


def make_preview():
    """Build packets for the cards with something waiting, plan each, and save the proposal. Writes the packets (mirror) and the proposal file only."""
    from pullkit.commands import cmd_packet
    from pullkit.grouping import grouped
    from pullkit.state import cards, state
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


def _write_card(p, slug, undo_dir, expect):
    """All of one card's writes, verified, then the digested mark for the items still as expect (_expect, taken when the card was checked).
    Returns the card's result record."""
    c, done = p["cards"][slug], []
    try:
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
    s = _state()
    rows = {k: s["pending"][src][k] for src in ("jira", "confluence") for k in c["ids"] if k in s["pending"][src]}
    base = {k: s["base"].get(k) for k in c["ids"] if k in s["pending"]["confluence"]}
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
            path.write_bytes(before.read_bytes()) if before.exists() else path.unlink()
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
                results[slug] = _write_card(p, slug, _t("pull-undo") / pid, _expect(state, p["cards"][slug]["ids"]))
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


def _retry_marks(p, slug):
    c = p["cards"][slug]
    prev = p["applied"][slug].get("marks", {})
    expect = prev.get("expect")
    if expect is None:   # a failed mark recorded before marks kept their fingerprints: retry only while every item still waits as the preview showed it
        s = _state()
        if _pending_sig(s, c["ids"]) != c.get("pending_sig"):
            return {"state": "written_not_marked", "marks": prev,
                    "detail": "The items changed since the preview, so none was marked digested; they wait for the next pull."}
        expect = _expect(s, c["ids"])
    try:
        cleared = MARK(list(c["ids"]), expect)
    except Exception as e:
        return {"state": "written_not_marked", "detail": f"Still could not mark the items digested ({e}).", "marks": prev}
    marks = _cleared_marks(prev.get("rows") or {}, prev.get("base") or {}, cleared, expect)
    return {"state": "applied", "detail": f"Marks retried: {len(cleared)} item(s) marked digested." + _kept_note(expect, cleared), "marks": marks}
