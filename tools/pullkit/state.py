"""Where a pull keeps things, the pull state and the cards it can pass."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
from atlassian import atl_updates
from knowledge import frontmatter
import json
import re
import textcache
from pathlib import Path


ROOT = Path(__file__).resolve().parent.parent.parent


K = ROOT / "mantis" / "knowledge"


INBOX = ROOT / "mantis" / "00_inbox"


BRIEF = ROOT / "mantis" / "state" / "pull-brief.json"


PACKETS = "packets"            # under mantis/mirror/


CAP_ITEM, CAP_PACKET = 6000, 24000   # characters of diff per item and per packet; the rest is pointed to


NEW_ROW = re.compile(r"(?m)^\| (MANTIS-DOC-\d{4}) \| [^|]*\(new\) \| ([^|]*) \| ([^|]*) \|")


def say(msg=""):
    print(msg, flush=True)


def state():
    s = atl_updates.load_state()
    run = s.setdefault("run", {})
    for k, v in (("noise", {"jira": {}, "confluence": {}}), ("done", {}), ("headlines", {}), ("needs", []), ("decisions", []), ("next", []), ("skipped", [])):
        run.setdefault(k, v)
    return s


# ------------------------------------------------------------------ cards
def cards():
    """{slug: {"title", "path", "match", "followed"}}, followed cards first in the owner's order."""
    focus = json.loads((K / "focus.json").read_text(encoding="utf-8")) if (K / "focus.json").exists() else {}
    order = focus.get("following", [])
    out = {}
    for folder in ("features", "topics"):
        for p in sorted((K / folder).glob("*.md")):
            if p.name == "README.md" or p.stem in focus.get("archived", []):
                continue
            fm = frontmatter.parse(textcache.read(p))
            out[p.stem] = {"title": fm.get("title") or p.stem, "path": p, "match": set(fm.get("match_topics", [])),
                           "followed": p.stem in order}
    rank = {s: i for i, s in enumerate(order)}
    return dict(sorted(out.items(), key=lambda kv: (rank.get(kv[0], 999), kv[0])))


def _inbox_names():
    if not INBOX.exists():
        return []
    return sorted(p.name for p in INBOX.iterdir() if p.is_file() and not p.name.startswith(("answers-", "edit-", ".")))


def deferred_names():
    """File names the owner set aside on purpose ("deferred_inbox" in mantis/config/settings.json). A pull does not read them until the owner lifts the setting."""
    import local_config
    v = local_config.load().get("deferred_inbox", [])
    return {str(x) for x in v} if isinstance(v, list) else set()


def inbox_files():
    """Files a pull will read: the inbox without the ones deferred on purpose, dismissed, used as reference, snoozed or ignored (tools/inbox_outcomes.py)."""
    import inbox_outcomes
    d = deferred_names()
    return [n for n in inbox_outcomes.waiting_names(write=False) if n not in d]


def deferred_files():
    d = deferred_names()
    return [n for n in _inbox_names() if n in d]


def waiting_keys(s):
    return set(s["pending"]["jira"]) | set(s["pending"]["confluence"])


def kept_after(s, ids, cleared, before):
    """The items asked for that still wait after a clear (s read after it): no packet of this pull showed them, or they changed after it did."""
    asked = sorted(before) if ids == ["--all"] else list(dict.fromkeys(ids))
    return [k for k in asked if k in waiting_keys(s) and k not in cleared]


def cmd_skip(ids):
    """Clear items that need no digest, but only as this pull's packets showed them (run.shown, pullkit/commands.py cmd_packet). One no packet
    showed, or one that changed after its packet, stays waiting and is named: show it first. The mapping route's skip comes here too."""
    s = state()
    before = waiting_keys(s)
    cleared = atl_updates.mark_digested(ids, expect=s["run"].get("shown", {}))
    s = state()
    s["run"]["skipped"] = sorted(set(s["run"]["skipped"]) | set(cleared))
    atl_updates.save_state(s)
    kept = kept_after(s, ids, cleared, before)
    say(f"Skipped {len(cleared)} item(s)." + (f" Kept {len(kept)} waiting that no packet of this pull showed as they are now: {', '.join(kept)}. "
                                              "Show them first: python tools/pull.py packet <card>, or packet none for items with no card." if kept else ""))
