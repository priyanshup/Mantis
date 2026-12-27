"""What a skip on Sources cleared, so its Undo can put exactly those rows back (pullkit/grouping.py apply_mapping, undo_mapping).

A skip clears waiting rows of one Jira item as this pull's packets showed them. Before anything is changed, the rows that may be cleared are
written to mantis/mirror/skip-undo.json; after the clear, the record keeps only the rows really cleared, each exactly as it was. Undo puts a
row back only where the waiting list has nothing under that key now: a row queued since (a newer change) is kept and named, never overwritten.
A skip made before this record existed, or in chat or by editing atlassian.json, has no record: its Undo takes the item off the skip list and
says that no rows can be put back. The record holds ticket keys and the queued change rows only (what the pull state already holds).
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import copy, json
from datetime import datetime

from atlassian import atl_store
from atlassian import atl_updates
import buildlock

NAME = "skip-undo.json"
TRIES = 3   # a save the pull state refuses (another step saved meanwhile) is read again and retried


def _path():
    return atl_store.MIRROR / NAME


def _lock():
    return buildlock.Lock(atl_store.MIRROR / "skip-undo.lock")   # its own lock: state.lock is taken by save_state and by the settings writers


def load():
    """{root: record}. A record that cannot be read raises ValueError, so nothing is skipped or undone on a guess."""
    try:
        d = json.loads(atl_store.read_text(_path()))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        raise ValueError(f"The record of what skips cleared ({atl_store.rel(_path())}) cannot be read ({type(e).__name__}). Nothing was changed.") from None
    return d if isinstance(d, dict) else {}


def _update(fn):
    lock = _lock()
    lock.acquire(wait_seconds=30)
    try:
        d = load()
        fn(d)
        atl_store.atomic_write(_path(), json.dumps(d, indent=1, ensure_ascii=False, sort_keys=True))
    finally:
        lock.release()


def before_skip(root, s, keys, fresh=True):
    """Write down the rows a skip of root may clear, before anything changes. Raises (OSError, ValueError) when it cannot: the skip then stops.
    fresh: the item was not skipped until now, so any record left for it (one a restore brought back, or one whose skip was taken back in chat)
    is dropped rather than added to; a repeated skip of an item still skipped adds to its record."""
    rows = {k: copy.deepcopy(s["pending"]["jira"][k]) for k in keys if k in s["pending"]["jira"]}
    run = s.get("run") or {}

    def put(d):
        old = {} if fresh else (d.get(root) or {})
        d[root] = {"at": old.get("at") or datetime.now().astimezone().isoformat(timespec="seconds"), "complete": False,
                   "rows": old.get("rows") or {}, "candidates": rows, "run_started": run.get("started"),
                   "skipped_before": sorted(set(run.get("skipped") or [])), "added_to_run": old.get("added_to_run") or [],
                   "last_digest_before": old.get("last_digest_before", (s.get("jira") or {}).get("last_digest")), "last_digest_after": None}
    _update(put)


def after_skip(root, cleared, expect, s_after):
    """Keep only the rows really cleared, each as it was. Returns False when the record could not be completed (the Undo then says so)."""
    def put(d):
        r = d.get(root)
        if not r:
            return
        for k in cleared:
            row = r["candidates"].get(k)
            if row is not None and atl_updates.row_sig(row) == expect.get(k):   # the row cleared is the one written down, byte for byte
                r["rows"][k] = row
            else:
                r.setdefault("unknown", []).append(k)
        r["added_to_run"] = sorted(set(r["added_to_run"]) | (set(cleared) - set(r["skipped_before"])))
        r["last_digest_after"] = (s_after.get("jira") or {}).get("last_digest")
        r["complete"] = True
        r.pop("candidates", None)
    try:
        _update(put)
        return True
    except (OSError, ValueError, buildlock.LockTimeout):
        return False


def restore(root, state_fn):
    """Put back the rows the skip of root cleared. Returns {"restored", "kept_newer", "unknown", "had_record", "note"}; raises ValueError when the
    pull state could not be saved (nothing was put back then)."""
    rec = load().get(root)
    out = {"restored": [], "kept_newer": [], "unknown": [], "had_record": bool(rec), "note": ""}
    if not rec:
        out["note"] = "No record of the rows this skip cleared (it was made before Sources kept one, or in chat), so none were put back."
        return out
    if not rec.get("complete"):
        out["unknown"] = sorted(rec.get("candidates") or {})
        out["note"] = "The record of this skip was not completed, so it is not known which rows it cleared. None were put back."
        return out
    if rec.get("restored"):
        out["restored"] = sorted(rec["rows"])
        return out
    for _ in range(TRIES):
        s = state_fn()
        pend = s["pending"]["jira"]
        restored = [k for k in rec["rows"] if k not in pend]
        kept = [k for k in rec["rows"] if k in pend]
        for k in restored:
            pend[k] = copy.deepcopy(rec["rows"][k])
        run = s.setdefault("run", {})
        if run.get("started") == rec.get("run_started") and run.get("skipped"):
            run["skipped"] = [k for k in run["skipped"] if k not in set(rec.get("added_to_run") or []) or k not in restored]
        if restored and (s.get("jira") or {}).get("last_digest") == rec.get("last_digest_after"):
            s["jira"]["last_digest"] = rec.get("last_digest_before")
        try:
            if restored:
                atl_updates.save_state(s)
            break
        except atl_updates.StateConflict:
            continue
        except buildlock.LockTimeout as e:
            raise ValueError(f"The pull state is being saved by another step ({str(e)[:120]}). Nothing was put back or changed; try again.") from None
    else:
        raise ValueError("The pull state kept changing while the rows were put back. Nothing was put back or changed; try again.")
    out.update(restored=sorted(restored), kept_newer=sorted(kept), unknown=sorted(rec.get("unknown") or []))
    try:
        _update(lambda d: d.get(root, {}).update(restored=True))
    except (OSError, ValueError, buildlock.LockTimeout):
        pass   # the rows are back; forget() drops the record once the skip list is saved. Should that fail too, a second Undo finds them waiting and names them as kept
    return out


def forget(root):
    """Drop the record once the Undo is complete (the item is off the skip list). Returns False when it could not be dropped."""
    try:
        _update(lambda d: d.pop(root, None))
        return True
    except (OSError, ValueError, buildlock.LockTimeout):
        return False
