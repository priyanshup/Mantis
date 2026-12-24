"""Read-only review of the tickets no card owns, in manageable groups. It maps nothing and skips nothing (the owner decides in the chat pull; Sources has no control for it).

    python tools/pull.py unmapped                  the Jira items waiting, GROUP_SIZE per page, each with its ticket count, status mix and the closest cards (words only)
    python tools/pull.py unmapped --page 2         the next page of items
    python tools/pull.py unmapped CUD-4442         one item's tickets, TICKETS_PER_PAGE at a time, newest first
    python tools/pull.py unmapped CUD-4442 --page 2
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
from collections import Counter

GROUP_SIZE = 4
TICKETS_PER_PAGE = 12


def pages(n, size):
    return max(1, -(-n // size))


def suggestions(entries, idx):
    """{root: [(slug, shared words)]}: the same word-overlap hint as tools/ticketsuggest.py. A prompt only; a failure just means no hint."""
    try:
        import json
        from pathlib import Path
        from atlassian import ticketsuggest as ts
        mp = Path(__file__).resolve().parent.parent.parent / "mantis" / "knowledge" / "map"
        load = lambda n, d: json.loads((mp / n).read_text(encoding="utf-8")) if (mp / n).exists() else d
        cards = load("features.json", []) + load("topics.json", [])
        rows = ts.run(entries, cards, load("card-keys.json", {}), idx)
        return {r[0]: [(slug, shared) for slug, _score, shared in r[3]] for r in rows}
    except Exception:
        return {}


def overview(entries, idx, page=1, out=print):
    n = pages(len(entries), GROUP_SIZE)
    page = min(max(1, page), n)
    chunk = entries[(page - 1) * GROUP_SIZE: page * GROUP_SIZE]
    hints = suggestions(chunk, idx)
    total = sum(len(e["keys"]) for e in entries)
    out(f"{total} ticket(s) no card owns, under {len(entries)} Jira item(s). Page {page} of {n}. Nothing here is mapped or skipped.")
    for e in chunk:
        status = Counter(idx.get(k, {}).get("status", "?") for k in e["keys"])
        out(f"\n{e['root']} ({e['type'] or 'item'}): {e['summary'] or '(no summary)'}")
        out(f"  {len(e['keys'])} ticket(s); " + ", ".join(f"{c} {s}" for s, c in status.most_common(4)))
        h = hints.get(e["root"])
        out("  Closest card: " + "; ".join(f"{slug} (shares {', '.join(w)})" for slug, w in h) if h else "  Closest card: none found by words (a new epic or card may be needed, or skip)")
        out(f"  Tickets: python tools/pull.py unmapped {e['root']}")
    if page < n:
        out(f"\nNext page: python tools/pull.py unmapped --page {page + 1}")
    out("The owner decides each mapping or skip; the suggestion is a prompt, not a decision.")


def one(entries, root, idx, page=1, out=print):
    e = next((x for x in entries if x["root"] == root), None)
    if not e:
        out(f"{root} is not waiting for a card.")
        return 1
    keys = sorted(e["keys"], key=lambda k: idx.get(k, {}).get("updated", ""), reverse=True)
    n = pages(len(keys), TICKETS_PER_PAGE)
    page = min(max(1, page), n)
    out(f"{root}: {e['summary']}. {len(keys)} ticket(s), page {page} of {n}.")
    for k in keys[(page - 1) * TICKETS_PER_PAGE: page * TICKETS_PER_PAGE]:
        r = idx.get(k, {})
        out(f"  {k} [{r.get('type', '?')}, {r.get('status', '?')}] {r.get('summary', '')[:90]}")
    if page < n:
        out(f"Next page: python tools/pull.py unmapped {root} --page {page + 1}")
    return 0
