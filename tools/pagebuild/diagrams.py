"""The diagrams view of the Library page."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import re
from pagebuild.registry import ASSETS, GRAPH, TOPICS, asset_src
from pagebuild.text import esc

GENERATED = re.compile(r"drawn by Mantis|generated|not copied from a source", re.I)   # the registry description says when Mantis drew it from evidence


def origin(a, where):
    """Where a diagram came from, as far as the registry records it. Nothing is guessed beyond that."""
    if GENERATED.search(a["description"]):
        return "Drawn by Mantis from the cited sources", "generated"
    if where:
        return "From a source document", "copied"
    return "Origin not recorded", "unknown"


def page_diagrams(built):
    """Registered knowledge assets (MANTIS-IMP-008): diagrams worth reusing, with their origin and source trail."""
    clean = lambda v: re.sub(r"\s*(?:Source: )?\(?MANTIS-[A-Z]+-\d+(?:, (?:page|slide) \d+)?\)?[.;,]?", "", v).strip()
    titles, topic_title = GRAPH.get("titles", {}), {t["slug"]: t["title"] for t in TOPICS}
    tiles = []
    for a in sorted(ASSETS, key=lambda x: (x["type"], x["title"].lower())):
        src = asset_src(a["id"])
        if a["status"] == "Superseded" or not src:
            continue
        docs = [re.sub(r"MANTIS-[A-Z]+-\d+\s*", "", titles[d]).strip() for d in a["docs"] if titles.get(d)]
        used, topics = len(a.get("referenced_by", [])), [topic_title[s] for s in a.get("topics", []) if s in topic_title]
        why, kind = origin(a, docs)
        desc = clean(a["description"]); m = re.match(r"(.+?[.!?])(?:\s+|$)", desc); lead = m.group(1) if m else desc; rest = desc[len(lead):].strip()
        trail = ("".join(f'<li>{esc(d)}</li>' for d in docs) + "".join(f'<li>Topic: {esc(t)}</li>' for t in topics)
                 + (f'<li>Used on {used} page{"s" if used != 1 else ""}</li>' if used else "")) or "<li>No source recorded</li>"
        typ = a["type"].replace("-", " ").capitalize() or "Diagram"
        tiles.append(f'<article class="lib-dia" data-view="diagrams" data-type="{esc(a["type"])}" data-q="{esc((a["title"] + " " + typ + " " + clean(a["description"])).lower())}">'
                     f'<a class="dia-img" href="{esc(src)}" target="_blank" rel="noopener" aria-label="Open {esc(a["title"])} full size, in a new tab"><img src="{esc(src)}" alt="{esc(a["title"])}" loading="lazy"></a>'
                     f'<div class="dia-body"><p class="muted small">{esc(typ)} · <span data-origin="{kind}">{esc(why)}</span></p><h3>{esc(a["title"])}</h3>'
                     f'<p>{esc(lead)}</p>'
                     f'<details class="lib-trail"><summary>Source trail{" and full description" if rest else ""}</summary>{f'<p>{esc(rest)}</p>' if rest else ""}<ul>{trail}</ul></details>'
                     f'<a class="act" href="{esc(src)}" target="_blank" rel="noopener">Open full size</a></div></article>')
    return f'<div class="dia-grid lib-rows">{"".join(tiles)}</div>' if tiles else '<p class="empty">No diagrams registered yet.</p>'
