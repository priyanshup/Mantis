"""Which card a ticket or page belongs to, what waits for each card, and the tickets no card owns."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import copy
from contextlib import contextmanager
from atlassian import atl_client
from atlassian import atl_compare
from atlassian import atl_store
from atlassian import atl_updates
import buildlock
from knowledge import frontmatter
import textcache
from pullkit import skipundo
from pullkit.state import NEW_ROW, ROOT, cards, cmd_skip, state


def new_sources(card):
    """[(doc, title, one-liner)] the card lists as new: linked, not yet in its summary."""
    return [(m.group(1), m.group(2).strip(), m.group(3).strip()) for m in NEW_ROW.finditer(textcache.read(card["path"]))]


def page_card(pid, row, cs, owners=None):
    """The one card a page's changes go to: its digest's tags, else the relevance check's best card."""
    doc = row.get("doc") or (owners or {}).get(str(pid), ("", None))[0]
    if doc:
        p = ROOT / "mantis" / "02_digests" / f"{doc}.md"
        tags = set(frontmatter.parse(textcache.read(p)).get("topics", [])) if p.exists() else set()
        best = max(cs, key=lambda s: (len(cs[s]["match"] & tags), cs[s]["followed"]), default=None)   # most shared tags, followed first
        if best and cs[best]["match"] & tags:
            return best
    return next((c for c in row.get("cards", []) if c in cs), "none")


def grouped(s, cs):
    """{slug: {"jira": [(key, row)], "confluence": [(pid, row)]}} for what waits, in card order, 'none' last.
    A ticket's card comes from the live mapping, so recording a mapping (POST /api/mapping, or card_jira in atlassian.json) moves it at once."""
    out = {}
    idx, conf = atl_store.load_index("jira"), atl_client.load_config()
    owners = atl_compare.page_owners(atl_compare.load_digests()) if s["pending"]["confluence"] else {}
    for key, row in sorted(s["pending"]["jira"].items()):
        card = atl_updates.card_of(key, idx, conf)
        out.setdefault(card if card in cs else "none", {"jira": [], "confluence": []})["jira"].append((key, row))
    for pid, row in s["pending"]["confluence"].items():
        out.setdefault(page_card(pid, row, cs, owners), {"jira": [], "confluence": []})["confluence"].append((pid, row))
    order = list(cs) + ["none"]
    return dict(sorted(out.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else len(order)))


def passes(s, cs):
    """The cards with a pass this pull, in order: something waits for them, or they list new sources."""
    g = grouped(s, cs)
    return [slug for slug in cs if slug in g or new_sources(cs[slug])]


def month_digest(slug, month):
    """The card's pull digest for this month, if there is one: pulls add to it instead of making a document each time."""
    for p in sorted((ROOT / "mantis" / "02_digests").glob("MANTIS-DOC-*.md"), reverse=True):
        head = textcache.read(p)[:1500]
        if f"pull_card: {slug}" in head and f"pull_month: {month}" in head:
            return p.stem
    return ""


# ------------------------------------------------------------------ tickets no card owns: the owner maps or skips them
def top(key, idx):
    seen = set()
    while idx.get(key, {}).get("parent") and key not in seen:
        seen.add(key)
        key = idx[key]["parent"]
    return key


def _groups(s, cs, idx, skips=()):
    rows = {}
    for key, _ in grouped(s, cs).get("none", {}).get("jira", []):
        r = top(key, idx)
        e = rows.setdefault(r, {"root": r, "summary": idx.get(r, {}).get("summary", ""), "type": idx.get(r, {}).get("type", ""), "keys": [],
                                "skipped": r in skips})
        e["keys"].append(key)
    return sorted(rows.values(), key=lambda e: -len(e["keys"]))


def _hints(entries, idx, cs):
    """{root: [{"slug", "title", "shared"}]}: the word-overlap hint of tools/ticketsuggest.py, only for cards that exist. A prompt, never a decision."""
    from pullkit import unmapped_review
    got = unmapped_review.suggestions(entries, idx)
    return {r: [{"slug": s, "title": cs[s].get("title", s), "shared": list(w)} for s, w in h if s in cs] for r, h in got.items()}


def unmapped(hints=False):
    """Waiting tickets no card owns, grouped under their top Jira item, biggest first: [{"root", "summary", "type", "keys", "skipped"}].
    skipped: the root is in jira_skip, so it is never queued again, but these rows were not yet shown by a packet and still wait (cmd_skip).
    hints=True adds "hint" to each: the closest cards by words (Sources shows it as a prompt; nothing is chosen for the owner)."""
    s, cs = state(), cards()
    idx = atl_store.load_index("jira")
    out = _groups(s, cs, idx, set(atl_client.load_config().get("jira_skip", [])))
    if hints:
        h = _hints(out, idx, cs)
        for e in out:
            e["hint"] = h.get(e["root"], [])
    return out


# The lock record_runs holds while it rewrites atlassian.json (atlassian/atl_updates.py). A mapping takes it too, reads the file again under
# it and changes only its own entry, so neither save overwrites the other. It is released before the skip clears rows: save_state takes the
# same lock file through its own handle, and a second handle in one process would wait for the first.
LOCK_WAIT = 30


@contextmanager
def _config_lock():
    lock = buildlock.Lock(atl_store.MIRROR / "state.lock")
    try:
        lock.acquire(wait_seconds=LOCK_WAIT)
    except buildlock.LockTimeout as e:
        raise ValueError(f"The pull settings are being saved by another step ({e}). Nothing was changed; try again in a minute.") from e
    try:
        yield
    finally:
        lock.release()


def apply_mapping(root, card):
    """Map a waiting Jira item (and everything under it) to a card, or skip it (card "skip": never queued again). Only an item waiting for a
    card, only an existing card (an archived one is not listed by cards()). Returns what changed:
        {"action": "map"|"skip", "root", "card", "card_title", "changed", "moved", "cleared", "kept", "note", "items"}
    changed: atlassian.json was written (False when the item was already skipped). moved: the waiting tickets that now go to the card (grouped()
    reads the live mapping, so they move at once; the next pull digests them there). cleared/kept: a skip clears rows only as this pull's
    packets showed them (cmd_skip); the rest stay waiting until a packet shows them. note: set when the skip was recorded but nothing could be cleared."""
    root, card = str(root or "").strip(), str(card or "").strip()
    if not root:
        raise ValueError("No Jira item was given. Nothing was changed.")
    if not card:
        raise ValueError("Choose a card, or skip. Nothing was changed.")
    cs = cards()
    if card != "skip" and card not in cs:
        raise ValueError(f"There is no card '{card}' to map to (it may have been archived or renamed). Nothing was changed.")
    idx = atl_store.load_index("jira")
    with _config_lock():
        conf = copy.deepcopy(atl_client.load_config())   # read again under the lock: a filter's checkpoint saved meanwhile is kept
        skips = conf.setdefault("jira_skip", [])
        entry = next((e for e in _groups(state(), cs, idx) if e["root"] == root), None)
        if not entry:
            raise ValueError(f"{root} is not waiting for a card (it may have been mapped or cleared already). Nothing was changed.")
        if card == "skip":
            changed = root not in skips
            if changed:
                skips.append(root)
            s0 = state()
            try:   # what this skip may clear is written down first, so its Undo can put exactly that back; if it cannot be, nothing is skipped
                skipundo.before_skip(root, s0, entry["keys"], fresh=changed)
            except (OSError, ValueError, buildlock.LockTimeout) as e:
                raise ValueError(f"The skip was not made: the record its Undo needs could not be written ({str(e)[:160]}). Nothing was changed.") from None
        else:
            if root in skips:
                raise ValueError(f"{root} is skipped. Undo the skip first, then map it. Nothing was changed.")
            items = conf.setdefault("card_jira", {}).setdefault(card, {"feature": None, "items": []}).setdefault("items", [])
            items.append(root)
            owner = atl_updates.card_of(root, idx, conf)
            if owner != card:   # another entry claims it first (a card that no longer exists, say): mapping here would change nothing
                raise ValueError(f"{root} would still not go to {cs[card].get('title', card)}: the settings list it for '{owner or 'no card'}'. Nothing was changed; settle it in the chat pull.")
            changed = True
        if changed:
            atl_client.save_config(conf)
    out = {"action": "skip" if card == "skip" else "map", "root": root, "card": card, "card_title": "" if card == "skip" else cs[card].get("title", card),
           "changed": changed, "moved": [], "cleared": [], "kept": [], "note": ""}
    if card == "skip":
        before = set(state()["pending"]["jira"])
        try:
            cmd_skip(entry["keys"])
        except (atl_updates.StateConflict, buildlock.LockTimeout) as e:
            out["note"] = f"The skip is recorded, but no waiting row was cleared: the pull state was being saved by another step ({str(e)[:160]}). They stay waiting."
        s1 = state()
        after = set(s1["pending"]["jira"])
        out["cleared"] = sorted(set(entry["keys"]) & (before - after))
        out["kept"] = sorted(set(entry["keys"]) & after)
        if not skipundo.after_skip(root, out["cleared"], (s0.get("run") or {}).get("shown", {}), s1) and out["cleared"]:
            out["note"] = (out["note"] + " " if out["note"] else "") + "The record of the cleared rows could not be completed, so Undo will not be able to put them back."
    else:
        now = {k for k, _ in grouped(state(), cs).get(card, {}).get("jira", [])}
        out["moved"] = sorted(set(entry["keys"]) & now)
    out["items"] = unmapped(hints=True)
    return out


def undo_mapping(root, card):
    """Take back a mapping or a skip: remove the root from card_jira[card].items, or from jira_skip. An undone skip first puts back the rows that
    skip cleared, exactly as they were, wherever nothing newer waits under the same key (pullkit/skipundo.py); a skip with no record puts back
    none and says so. Tickets a pull already digested under a card stay digested. Refused when there is nothing to take back."""
    root, card = str(root or "").strip(), str(card or "").strip()
    if not root or not card:
        raise ValueError("Say which Jira item and which card or skip to undo. Nothing was changed.")
    back = {}
    if card == "skip":
        if root not in atl_client.load_config().get("jira_skip", []):
            raise ValueError(f"{root} is not skipped; there is nothing to undo.")
        back = skipundo.restore(root, state)   # before the skip list changes, and outside its lock: save_state takes state.lock itself
    with _config_lock():
        conf = copy.deepcopy(atl_client.load_config())
        if card == "skip":
            if root not in conf.get("jira_skip", []):
                raise ValueError(f"{root} is not skipped; there is nothing to undo.")
            conf["jira_skip"].remove(root)
        else:
            m = conf.get("card_jira", {}).get(card) or {}
            if root not in m.get("items", []):
                raise ValueError(f"{root} is not mapped to '{card}'; there is nothing to undo.")
            m["items"].remove(root)
            if m == {"feature": None, "items": []}:   # the entry a mapping made, now empty
                del conf["card_jira"][card]
        atl_client.save_config(conf)
    if card == "skip" and back.get("had_record") and not skipundo.forget(root):
        back["note"] = (back.get("note", "") + " The record of this skip could not be dropped; it is harmless and is replaced by the next skip of this item.").strip()
    items = unmapped(hints=True)
    waiting = next((e["keys"] for e in items if e["root"] == root), []) if card == "skip" else []
    if card == "skip" and not back.get("had_record") and waiting:   # nothing was cleared that is missing: say so, so "none put back" is not read as a loss
        back["note"] = f"No record of this skip, so no rows were put back. Its {len(waiting)} waiting row(s) were never cleared and still wait for review."
    return {"action": "undo", "root": root, "card": card, "changed": True, **{k: back.get(k, []) for k in ("restored", "kept_newer", "unknown")},
            "had_record": back.get("had_record"), "note": back.get("note", ""), "still_waiting": waiting, "items": items}


def map_ticket(root, card):
    """Map or skip (apply_mapping) and return the tickets still waiting for a card."""
    return apply_mapping(root, card)["items"]
