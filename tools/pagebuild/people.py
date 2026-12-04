"""The People page and the side panel's people list."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import hashlib
import json
import re
from datetime import datetime
from pagebuild.frame import shell
from pagebuild.markup import plain
from pagebuild.paths import M
from pagebuild.registry import DRAFTS, OPEN
from pagebuild.text import esc


def page_people(built):
    """The directory: name, recorded role and open count, one row per person. A row opens the same side panel as a name anywhere on the site."""
    import people as people_mod
    strip = lambda v: re.sub(r"\s*\([^()]*(?:MANTIS-|User knowledge|Confluence|Owner)[^()]*\)", "", v or "").replace("*proposed:*", "").replace("*", "").strip()
    first = lambda v: "" if re.match(r"(?i)unknown$", strip(v)) else re.split(r"[;(:]", strip(v))[0].strip()
    rows = []
    for p in people_mod.load():
        role, team = first(p["role"]), first(p["team"])
        sub = " · ".join(x for x in (role, team if team and team.lower() not in role.lower() else "") if x)
        rows.append(f'<li class="person" id="{esc(p["slug"])}" data-name="{esc(p["name"])}"><button type="button" class="pr-head" data-person="{esc(p["name"])}">'
                    f'<span class="pr-name">{esc(p["name"])}</span><span class="pr-sub">{esc(sub or "Role not recorded")}</span>'
                    f'<span class="pp-n nocopy" hidden></span><span class="pr-chev" aria-hidden="true"></span></button></li>')
    body = f"""<div class="page-h"><div><h1>People</h1><p class="lead">Everyone you work with. A row opens their open follow-ups, meetings and profile in a side panel.</p></div>
<div class="toolbar"><input type="search" id="pp-filter" placeholder="Filter people…" aria-label="Filter people"><button type="button" class="act" id="pp-open" aria-pressed="false">With open items</button><span class="muted" id="pp-count" role="status" aria-live="polite"></span></div></div>
<script type="application/json" id="draft-data">{json.dumps(DRAFTS, ensure_ascii=False).replace("</", "<\\/")}</script>
<ul class="people-grid">{"".join(rows) or '<li class="empty">No people yet. Add them to mantis/knowledge/people.md.</li>'}</ul>
<div class="empty" id="pp-empty" role="status" hidden><p>No one matches that name or role.</p><button type="button" class="act" id="pp-clear">Clear the filter</button></div>"""
    return shell("People", body, active="people", built=built, kind="people")


def people_data():
    """Everyone, for the side panel (MANTIS-IMP-094): the knowledge-base fields with citations kept off the page,
    the questions each can answer, and the drafts behind Draft a message. Live parts come from GET /api/extra."""
    import people as people_mod
    out = []
    for p in people_mod.load():
        f = lambda v: (re.sub(r"\s*\([^()]*(?:MANTIS-|User knowledge|Confluence|Owner)[^()]*\)", "", v or "").replace("*proposed:*", "").strip(),
                       (v or "").strip().startswith("*proposed:*"))
        can = [{"q": plain(re.sub(r" ?[(]MANTIS-[^)]*[)]", "", o["topic"]), 140), "k": hashlib.sha1(o["id"].encode("utf-8")).hexdigest()[:10],
                "named": o["ask"]["how"] == "named"} for o in OPEN if (o.get("ask") or {}).get("name") == p["name"]]
        out.append({"name": p["name"], "slug": p["slug"], "aliases": p["aliases"],
                    **{k: f(p[k])[0] for k in ("role", "team", "channel", "briefing", "notes")},
                    "proposed": [k for k in ("role", "team", "channel", "briefing", "notes") if f(p[k])[1]], "can": can, "draft": DRAFTS.get(p["name"])})
    return out


def auto_closed(days=30):
    """Open questions a source closed automatically in the last `days` days, newest first (MANTIS-IMP-094)."""
    since = (datetime.now().date().toordinal() - days)
    out = []
    for p in (M / "knowledge" / "registers" / "gaps").glob("MANTIS-GAP-*.md"):
        t = p.read_text(encoding="utf-8")
        m = re.search(r"(?m)^- \*\*Status:\*\* Closed \(auto, (\d{4}-\d{2}-\d{2}): (.*?); source (MANTIS-DOC-\d{4})\)", t)
        if m and datetime.strptime(m.group(1), "%Y-%m-%d").date().toordinal() >= since:
            topic = re.search(r"(?m)^- \*\*Topic:\*\*\s*(.+)$", t)
            out.append({"id": p.stem, "date": m.group(1), "why": m.group(2), "topic": (topic.group(1) if topic else "").strip()})
    return sorted(out, key=lambda x: x["date"], reverse=True)
