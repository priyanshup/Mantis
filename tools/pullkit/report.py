"""The pull report the owner reads: decisions first, then what changed and what happens next, then maintenance apart (read only).

Nothing here writes knowledge. `decisions` and `next` come from `pull.py decide` and `pull.py next`; maintenance is read live from the
checks that already exist (core files, freshness, safety net, backup), so an old report never shows an old warning as current."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import os
import re

# Impact and urgency per area, in words. Urgent means act before relying on the thing it protects; the rest can wait for a quiet moment.
IMPACT = {
    "Safety net": ("A check that compares today's pages with their saved snapshot fails, or has not run lately. Usually a deliberate page change that needs its snapshot refreshed; "
                   "if the change was not deliberate, a page may look different from before. The pull and the knowledge are not affected.", "this week"),
    "Core files": ("A rule or setup document depends on something that changed after it was last reviewed. Nothing breaks; a sentence in it may be out of date.", "not urgent"),
    "Freshness": ("A card, output or backlog item depends on something that changed. It may be out of date; it is not known to be wrong.", "not urgent"),
    "Backup": ("The daily copy of your data is not current. Without it, a bad write cannot be rolled back to last night.", "urgent: run python tools/backup.py"),
}


def jira_link(key):
    """A link to a ticket, from the Jira address in the local connection settings; the bare key when none is set (no secret is read or printed)."""
    try:
        from atlassian import atl_client
        atl_client.load_env()
        site = (os.environ.get("JIRA_URL") or "").rstrip("/")
    except Exception:
        site = ""
    return f"{site}/browse/{key}" if site and re.fullmatch(r"[A-Z][A-Z0-9]+-\d+", key) else key


def maintenance():
    """[{"area", "text", "impact", "when"}]: warnings about Mantis itself, not about the pull. Read only; a check that fails to run is listed as unchecked."""
    out = []

    def add(area, text):
        impact, when = IMPACT[area]
        out.append({"area": area, "text": text, "impact": impact, "when": when})
    try:
        import corefresh
        open_ = sorted(corefresh.check()["open"])
        if open_:
            add("Core files", f"{len(open_)} file(s) need review: {', '.join(open_[:6])}" + (" and more" if len(open_) > 6 else "") + ". Detail: python tools/corefresh.py status")
    except Exception as e:
        out.append({"area": "Core files", "text": f"not checked ({e})", "impact": "Unknown.", "when": "unknown"})
    try:
        import freshness
        found = list(freshness.problems())
        if found:
            add("Freshness", found[0][1].split(" A flag means")[0] + " Detail: python tools/freshness.py status")
    except ImportError:
        pass
    except Exception as e:
        out.append({"area": "Freshness", "text": f"not checked ({e})", "impact": "Unknown.", "when": "unknown"})
    try:
        import guard
        for lvl, msg in guard.problems():
            if lvl == "warn":
                add("Safety net", msg)
    except Exception as e:
        out.append({"area": "Safety net", "text": f"not checked ({e})", "impact": "Unknown.", "when": "unknown"})
    try:
        import backup
        p = backup.problem()
        if p:
            add("Backup", p)
    except Exception as e:
        out.append({"area": "Backup", "text": f"not checked ({e})", "impact": "Unknown.", "when": "unknown"})
    return out


def render(b, when, maint=None, link=jira_link):
    """The report as a list of lines. b is the stored brief; when() formats a stamp; maint is the live maintenance list (None reads it now)."""
    L = []
    decisions = b.get("decisions") or []
    needs = b.get("needs") or []
    L.append(f"Pull report: since {when(b['since'])} to {when(b['at'])}")
    L.append("")
    L.append("1. Decisions needing you" + (f" ({len(decisions) + len(needs)})" if decisions or needs else ""))
    if not decisions and not needs:
        L.append("   None.")
    for i, d in enumerate(decisions, 1):
        L.append(f"   {i}. {d['question']}")
        for o in d.get("options", []):
            L.append(f"      - {o['label']}" + (f": {o['evidence']}" if o.get("evidence") else ""))
            if o.get("consequence"):
                L.append(f"        If chosen: {o['consequence']}")
        if d.get("recommend"):
            L.append(f"      Recommended: {d['recommend']}")
        if d.get("unsure"):
            L.append(f"      Uncertain: {d['unsure']}")
        if d.get("source"):
            L.append("      Source: " + ", ".join(link(k) for k in d["source"]))
    for n in needs:
        L.append(f"   - {n}")
    L.append("")
    L.append("2. What changed")
    for c in b["cards"]:
        L.append(f"   {c['title']}")
        for line in c["lines"]:
            L.append(f"   - {line}")
        refs = []
        if c.get("digest"):
            refs.append(f"digest {c['digest']}")
        if c.get("tickets"):
            shown = c["tickets"][:4]
            refs.append(", ".join(link(k) for k in shown) + (f" and {len(c['tickets']) - 4} more" if len(c["tickets"]) > 4 else ""))
        if refs:
            L.append("     Sources: " + "; ".join(refs))
    if not b["cards"]:
        L.append("   Nothing new for any card.")
    extra = []
    if b.get("status_moves"):
        extra.append(f"{len(b['status_moves'])} ticket(s) moved status or parent only")
    if b.get("formatting"):
        extra.append(f"{len(b['formatting'])} page(s) had formatting-only edits")
    if extra:
        L.append("   Set aside as noise: " + "; ".join(extra) + ".")
    if b.get("closed"):
        L.append("   Closed automatically (undo: python tools/entry.py reopen <ID>):")
        L += [f"   - {x['id']}: {x['topic']}" for x in b["closed"]]
    L.append("")
    L.append("3. What happens next")
    nxt = b.get("next") or []
    L += [f"   - {n}" for n in nxt] or ["   - Nothing is queued by this pull."]
    loose = b.get("unmapped", 0)
    if loose:
        L.append(f"   - {loose} ticket(s) no card owns wait for you; not mapped or skipped. Review them in groups: python tools/pull.py unmapped")
    waiting = b.get("waiting", 0) - loose if loose and b.get("waiting", 0) >= loose else b.get("waiting", 0)
    if waiting > 0:
        L.append(f"   - {waiting} other item(s) still wait for the next pull.")
    m = maint if maint is not None else maintenance()
    L.append("")
    L.append("4. Maintenance (about Mantis itself, not this pull)")
    if not m:
        L.append("   Nothing to report.")
    for x in m:
        L.append(f"   - {x['area']} ({x['when']}): {x['text']}")
        L.append(f"     Impact: {x['impact']}")
    return L
