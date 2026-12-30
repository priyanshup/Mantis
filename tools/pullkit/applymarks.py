"""Marks and recovery for the in-app Apply (tools/pullkit/apply.py): which item versions a card's mark may clear, what Undo may put back,
and finishing a card that stopped part way (M1, H4, bug hunt 2026-12-29). Split out of apply.py by the file-size rule; apply.py imports
every name back, and the functions reach apply's _state, MARK, sha and M at call time, so tests that patch them on apply still work."""
import json
from atlassian import atl_updates


def _core():
    from pullkit import apply
    return apply

def _pending_sig(state, ids):
    rows = {k: state["pending"][s][k] for s in ("jira", "confluence") for k in ids if k in state["pending"][s]}
    return _core().sha(json.dumps(rows, sort_keys=True, ensure_ascii=False).encode("utf-8"))


def _expect(state, ids):
    """{key: row fingerprint} of a card's items as they wait in state: the only versions its mark may clear (atl_updates.mark_digested)."""
    return {k: atl_updates.row_sig(state["pending"][s][k]) for s in ("jira", "confluence") for k in ids if k in state["pending"][s]}


def _kept_note(expect, cleared):
    kept = [k for k in expect if k not in cleared]
    return f" {len(kept)} changed after the preview and still wait for the next pull: {', '.join(kept)}." if kept else ""


def _cleared_marks(rows, base, cleared, expect):
    """What Undo may put back: the rows and bases of the items this apply cleared, and the fingerprints a retried mark checks against."""
    return {"rows": {k: v for k, v in rows.items() if k in cleared}, "base": {k: v for k, v in base.items() if k in cleared}, "cleared": cleared, "expect": expect}


def all_written(c):
    """True when every destination of the card holds exactly the bytes this route wrote."""
    return all((_core().M / w["path"]).exists() and _core().sha((_core().M / w["path"]).read_bytes()) == w["after_sha"] for w in c["writes"])


def cleared_before(marks, state):
    """The keys of marks' rows that no longer wait: an interrupted apply's mark cleared them (a Confluence page only where its base is the row's version)."""
    out = []
    for k, row in (marks.get("rows") or {}).items():
        if k in state["pending"]["jira"] or k in state["pending"]["confluence"]:
            continue
        if k in (marks.get("base") or {}) and state["base"].get(k) != row.get("version"):
            continue
        out.append(k)
    return out


def _resume(p, slug, state):
    """Apply again on a card that stopped part way: when every file is as written, finish the marks; otherwise refuse and point to Undo."""
    a = p["applied"][slug]
    if not all_written(p["cards"][slug]):
        return {**a, "state": a["state"], "detail": "Stopped part way and its files are not all as written. Undo this card, then fetch and preview again."}
    marks = dict(a.get("marks") or {})
    if not marks.get("rows"):   # stopped before the mark's record: take the rows as they wait now
        marks = {"rows": {k: state["pending"][s][k] for s in ("jira", "confluence") for k in p["cards"][slug]["ids"] if k in state["pending"][s]},
                 "base": {k: state["base"].get(k) for k in p["cards"][slug]["ids"] if k in state["pending"]["confluence"]},
                 "cleared": [], "expect": marks.get("expect") or _expect(state, p["cards"][slug]["ids"])}
    already = cleared_before(marks, state)
    p["applied"][slug] = {**a, "marks": marks}
    r = _retry_marks(p, slug)
    if r["state"] == "applied":
        r["marks"]["cleared"] = sorted(set(r["marks"]["cleared"]) | set(already))
        r["marks"]["rows"] = {k: v for k, v in marks["rows"].items() if k in r["marks"]["cleared"]}
        r["marks"]["base"] = {k: v for k, v in marks["base"].items() if k in r["marks"]["cleared"]}
    return r


def _retry_marks(p, slug):
    c = p["cards"][slug]
    prev = p["applied"][slug].get("marks", {})
    expect = prev.get("expect")
    if expect is None:   # a failed mark recorded before marks kept their fingerprints: retry only while every item still waits as the preview showed it
        s = _core()._state()
        if _pending_sig(s, c["ids"]) != c.get("pending_sig"):
            return {"state": "written_not_marked", "marks": prev,
                    "detail": "The items changed since the preview, so none was marked digested; they wait for the next pull."}
        expect = _expect(s, c["ids"])
    if not prev.get("rows") and expect:   # the rows were not read before (the waiting list could not be read): read them now, so Undo can put back what this clears
        s = _core()._state()
        prev = {**prev, "rows": {k: s["pending"][src][k] for src in ("jira", "confluence") for k in c["ids"] if k in s["pending"][src]},
                "base": {k: s["base"].get(k) for k in c["ids"] if k in s["pending"]["confluence"]}}
    try:
        cleared = _core().MARK(list(c["ids"]), expect)
    except Exception as e:
        return {"state": "written_not_marked", "detail": f"Still could not mark the items digested ({e}).", "marks": prev}
    marks = _cleared_marks(prev.get("rows") or {}, prev.get("base") or {}, cleared, expect)
    return {"state": "applied", "detail": f"Marks retried: {len(cleared)} item(s) marked digested." + _kept_note(expect, cleared), "marks": marks}
