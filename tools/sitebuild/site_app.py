"""The front end (2026-11-11): the approved mock's own screens, run on live data.

The six tabs are one page (index.html) that renders from the mock's scripts in assets/app/. What does not change while the
site runs (features, open questions, recent documents, health) is written here as assets/app/static.json at build time;
what does (tasks, meetings, follow-ups, Growth, filters, the pull brief) is fetched from tools/serve.py by assets/app/boot.js.
The old pages stay at their addresses; the old Today is classic.html.
"""
import hashlib
import json
import re
from datetime import datetime

import layout
from sitebuild import site_chrome
from pagebuild.paths import M
from pagebuild.registry import FOCUS, OPEN, TOPICS, archived

STAGE = {"discovery": 0, "refinement": 1, "build": 2}


def _plain(s, n=320):
    s = re.sub(r"\*\*|`|\[([^\]]*)\]\([^)]*\)", lambda m: m.group(1) or "", str(s or ""))
    s = re.sub(r" ?[(]MANTIS-[A-Z]+-[0-9]+(?:[,;] ?MANTIS-[A-Z]+-[0-9]+)*[)]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[: n - 1].rstrip() + "…" if len(s) > n else s


def _short(t):
    return re.sub(r"\s*\([^)]*\)\s*$", "", str(t)).split(":")[0]


def _story(md):
    """A story or epic file's text split into the labelled parts the reader shows (no Mantis IDs, no comments)."""
    body = re.sub(r"<!--.*?-->", "", md or "", flags=re.S)
    body = re.sub(r"^---\n.*?\n---\n", "", body, flags=re.S)
    parts = {}
    marks = ["Background and problem statement", "Acceptance criteria", "Edge cases", "Out of scope", "Open questions"]
    pat = r"\*\*(" + "|".join(re.escape(m) for m in marks) + r")\*\*\n(.*?)(?=\n\*\*(?:" + "|".join(re.escape(m) for m in marks) + r")\*\*|\nEpic:|\Z)"
    for m in re.finditer(pat, body, re.S):
        parts[m.group(1)] = m.group(2).strip()
    head = body.split("**Background")[0]
    story = " ".join(l.strip() for l in head.splitlines() if l.strip().startswith(("As a", "I want", "So that")))
    bl = lambda s: [l.lstrip("- ").strip() for l in (s or "").splitlines() if l.strip().startswith("-")]
    return {"story": story, "bg": _plain(parts.get("Background and problem statement", ""), 900), "ac": bl(parts.get("Acceptance criteria")),
            "edge": bl(parts.get("Edge cases")), "oos": bl(parts.get("Out of scope")), "oq": bl(parts.get("Open questions"))}


def _own_q(f):
    from pagebuild.feature import split_questions   # the same rule as the card's Questions tab, so the list and the tab agree
    return split_questions(f["slug"], f.get("open_gaps", []))


def features_json(features):
    follow = set(FOCUS.get("following", []))
    out = []
    for f in features:
        stories = [{"key": s.get("jira") or "", "title": s["title"], **_story(s.get("md", ""))} for s in f.get("stories", [])]
        epics = [{"key": e.get("jira") or "", "title": e["title"], **_story(e.get("md", ""))} for e in f.get("epics", [])]
        out.append({"slug": f["slug"], "title": f["title"], "stage": STAGE.get(f.get("status", ""), 0), "status": f.get("status", ""), "priority": f.get("priority", "") if f.get("priority") in ("P1", "P2", "P3") else "",
                    "sources": len(f.get("docs", [])), "summary": _plain(f.get("summary", ""), 600), "jira": f.get("jira") or "", "estimate": f.get("estimate") or "",
                    "q_own": len(_own_q(f)[0]), "q_shared": len(_own_q(f)[1]), "new_docs": len(f.get("new_docs", [])),
                    "following": f["slug"] in follow, "archived": bool(archived(f["slug"])), "stories": stories, "epics": epics, "page": (f.get("page_md") or "")[:9000],
                    "preps": [{"title": p["title"], "updated": p["updated"], "md": p["md"][:9000]} for p in f.get("preps", [])]})
    out.sort(key=lambda x: (not x["following"], x["priority"] or "P9", x["title"].lower()))
    return out


def topics_json():
    follow = set(FOCUS.get("following", []))
    return sorted(({"slug": t["slug"], "title": t["title"], "sources": len(t.get("docs", [])), "following": t["slug"] in follow, "archived": bool(archived(t["slug"]))} for t in TOPICS),
                  key=lambda x: (x["archived"], not x["following"], x["title"].lower()))


def questions_json(features):
    from pagebuild.day import scope_of, topic_text
    from knowledge.assoc import card_gaps, classify
    names = {f["slug"]: f["title"] for f in features} | {t["slug"]: t["title"] for t in TOPICS}
    gaps = card_gaps([*features, *TOPICS])
    out = []
    for o in OPEN:
        scope = scope_of(o)
        if scope == "tidy":
            continue
        who = "You" if scope == "you" else ((o.get("ask") or {}).get("name") or "No one named yet")
        feats = [names[s] for s in o.get("features", []) if s in names]
        rel = classify(o, gaps)   # direct = a card lists it; shared / source = linked only through source documents
        det = [(k, v) for k, v in o.get("detail", []) if not k.startswith("Evidence Strength")]
        ctx = _plain(det[0][1], 300) if det else _plain(o.get("status_full", ""), 300)
        pri = o.get("priority", "")
        out.append({"id": o["id"], "k": hashlib.sha1(o["id"].encode("utf-8")).hexdigest()[:10], "q": topic_text(o), "who": who,
                    "feat": _short(feats[0]) if feats else "General", "fa": rel["kind"], "fs": [_short(x) for x in feats], "pri": "High" if pri in ("Critical", "High") else (pri or "None"),
                    "status": o["status"], "ctx": ctx, "src": [d["title"] for d in o.get("docs", [])][:3], "scope": scope,
                    "how": (o.get("ask") or {}).get("how", "")})   # named = confirmed in a note; mentioned = in the question; suggested = a guess from sources
    return out


def recent_json(features, n=6):
    d = M / "02_digests"
    owner = {}
    for f in features:
        for doc in f.get("docs", []):
            owner.setdefault(doc, f["title"])
    rows = []
    for p in sorted(d.glob("MANTIS-DOC-*.md"), reverse=True)[:n]:
        txt = p.read_text(encoding="utf-8", errors="ignore")[:1500]
        t = re.search(r'^original_title:\s*"?(.*?)"?\s*$', txt, re.M)
        title = (t.group(1) if t else p.stem)
        kind = "Jira and Confluence" if title.lower().startswith("jira and confluence") else "Meeting notes" if re.search(r"sync|meeting|connect|refinement|grooming|1-1", title, re.I) else "Document"
        rows.append({"title": _plain(title, 90), "kind": kind, "feat": _short(owner.get(p.stem, "")) or "General", "date": datetime.fromtimestamp(p.stat().st_mtime).strftime("%d %b").lstrip("0")})
    return rows


# System health, organised around what the owner can do (site_app.health_view). Each warning of the health report (maintain.py) goes to one
# section: "act" = something only the owner can decide or do; "later" = worth a look, not urgent; "engine" = upkeep of Mantis itself, kept
# collapsed. The safety net and backups are not listed here: the page shows them live in "Backups and checks" (checks/protect_status.py).
MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
HEALTH_ENGINE = {"Core files", "Commits", "Evaluation", "Skills", "Temp", "Tripwire", "Build", "Reconcile", "Classifier", "Digests", "Archive", "Reviews"}
HEALTH_LATER = {"Jira mapping", "Deferred", "Diagrams", "Duplicates"}
HEALTH_LIVE = {"Safety net", "Backup"}
FRESH = "Needs review: a dependency changed"


def _say(msg, n=150):
    """The first plain sentence of a health message: no commands, repo paths, Mantis IDs or code. The full message stays in Details."""
    t = re.sub(r"`[^`]*`", "", _plain(msg, 2000))
    t = re.sub(r"\((?:see )?(?:file:)?(?:mantis|tools|docs|map)/[^)]*\)", "", t)   # "(see map/cards.md)" goes whole
    t = re.sub(r"\b(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}:\d{2})(?::\d{2})?)?\b", lambda m: f"{int(m.group(3))} {MONTHS[int(m.group(2)) - 1]}" + (f" {m.group(4)}" if m.group(4) else ""), t)
    t = re.sub(r"\bMANTIS-[A-Z]+-\d+\b:? ?", "", t)
    t = re.sub(r"\(?\b(?:file:|files:)?(?:mantis|tools|docs|map)/[\w./<>#?=&%-]*\)?", "", t)
    parts = [x for x in re.split(r"(?<=[.!?])\s+|;\s+", t) if x.strip() and not re.search(r"\bpython\b|\.py\b|\brun it\b", x, re.I)]
    head = re.sub(r"\s+([,.:;])", r"\1", re.sub(r"\s{2,}", " ", (parts[0] if parts else t))).strip(" .:;,")
    return (_plain(head, n).rstrip(".") + ".") if head else ""


def _lead(msg, n=150):
    """The part of a message before its list (": a, b, c"), as a sentence. "25 digests are over the budget: X (21 KB), Y" says only the count."""
    head = msg.split(": ", 1)[0]
    if head.count("(") > head.count(")"):   # the colon sat inside brackets: "(most: 'promotions', 28)"
        head = head.rsplit(" (", 1)[0]
    return _say(head, n)


SAY = {   # areas whose message carries a list of names, slugs or IDs: say what to do and how many; the list stays in Details
    "Counterevidence": lambda m: _num(m, "{n} card claims are qualified or disputed by another source: reread them and decide what the card says."),
    "Claims": lambda m: _num(m, "{n} card claims are not supported by their own cited source: the card keeps them until you decide.") if "not supported" in m else _num(m, "{n} card claims are only partly supported or too thin to judge: worth a reread."),
    "Repeats": lambda m: _num(m, "{n} pages, epics or stories say something twice."),
    "Duplicates": lambda m: "Some digests read almost alike; the same card covers them.",
    "Digests": _lead, "Wording": _lead, "Answers": _lead, "Reviews": _lead, "Citations": _lead, "Registers": _lead,
    "Jira mapping": lambda m: "A Jira Feature is shared by two or more cards, so its tickets stay unmapped until each is listed under its card.",
    "Cards": lambda m: _num(m, "{n} documents are linked to no card.") if "linked to no card" in m else _say(m),
}


def _num(msg, text):
    m = re.match(r"\D*?(\d+)", msg)
    return text.format(n=m.group(1) if m else "Some")


def _readable(label, empty="An item"):
    """A page's or card's label as words: "user-stories/promotions/06-block-overlapping.md" becomes "Block overlapping"; IDs and "file:" go."""
    t = re.sub(r"\bMANTIS-[A-Z]+-\d+\b\s*|^files?:", "", str(label or "")).strip()
    if "/" in t or t.endswith(".md"):
        t = _cap(re.sub(r"^\d+[-_ ]*", "", t.rsplit("/", 1)[-1].rsplit(".", 1)[0]).replace("-", " ").replace("_", " "))
    return t or empty


def _cap(t):
    """Sentence case for a name made from a file name or slug ("block-overlapping" reads "Block overlapping")."""
    return t[:1].upper() + t[1:] if t else t


def _plural(n, one, many=None):
    return f"{n} {one if n == 1 else (many or one + 's')}"


def health_view(p=None):
    """{"act", "later", "engine": [rows], "date", "unverified"} from health.json. A row: {"area", "text" (one plain sentence), "n" (how many findings
    it stands for), "level", "detail" (the full messages, commands and all, for Details), "items" ([{"text", "link"}], optional), "go" (a screen, optional)}.
    One row per kind of action: 32 "X depends on Y" findings are one row that says how many, with each of them listed under Details."""
    p = p or (M / "knowledge" / "map" / "health.json")
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
        items = d.get("items", [])
    except (OSError, ValueError, AttributeError):
        return {"act": [], "later": [], "engine": [], "date": "", "unverified": 0, "error": "The health report could not be read."}
    out = {"act": [], "later": [], "engine": []}
    rank = {"warn": 0, "todo": 1, "info": 2}
    bucket = {}

    def put(group, key, it, text, **extra):
        row = bucket.get(key)
        if row is None:
            row = bucket[key] = {"area": it.get("area", ""), "text": text, "n": 0, "level": it.get("level", "info"), "detail": [], "group": group, **extra}
            out[group].append(row)
        row["n"] += 1
        row["detail"].append(_plain(it.get("msg", ""), 1200))
        if rank.get(it.get("level"), 2) < rank.get(row["level"], 2):
            row["level"] = it.get("level")
        return row

    for it in items:
        area, lvl = it.get("area", ""), it.get("level", "info")
        if area in HEALTH_LIVE:
            continue
        fkind = it.get("kind") or (str(it.get("key", "")).split(":") + ["", ""])[1]   # older reports carry the kind only in the key
        if area == FRESH and fkind == "backlog":
            put("engine", "fresh-backlog", it, "")
        elif area == FRESH and lvl == "todo":
            r = put("act", "fresh", it, "")
            link = it.get("link", "") if re.match(r"[\w./#?=&%-]+$", str(it.get("link", ""))) else ""   # site-relative only
            msg = it.get("msg", "")
            label = it.get("label") or msg.split(" depends on ")[0]
            deps = it.get("deps") or [re.sub(r"\s*\((?:content changed|the source|file:|files:).*$", "", x) for x in re.split(r";\s*", (re.search(r" depends on (.*?), which changed", msg) or re.search("()", "")).group(1)) if x]
            names = list(dict.fromkeys(_readable(x, "a source document") for x in deps))
            r.setdefault("items", []).append({"text": _readable(label) + (f" (depends on {', '.join(names)})" if names else ""), "link": link})
        elif area == FRESH:
            put("engine", "fresh-note:" + str(it.get("key", "")), it, _say(it.get("msg", "")))
        elif area == "Core files":
            r = put("engine", "core", it, "")
            r.setdefault("items", []).append({"text": it.get("msg", "").split(" needs review")[0].strip(), "link": ""})
        elif area == "Inbox":
            put("act", "inbox", it, "", go="#sources")
        elif area == "Cards" and str(it.get("key", "")).startswith("split:"):
            r = put("act", "split", it, "")
            r.setdefault("items", []).append({"text": _cap(it["key"][6:].replace("-", " ")), "link": ""})
        elif re.search(r" lists .+ as a source but never cites it", it.get("msg", "")):
            put("act", "uncited", it, "")
        else:
            group = "engine" if area in HEALTH_ENGINE else ("later" if area in HEALTH_LATER or lvl == "info" else "act")
            put(group, f"{area}:{len(bucket)}", it, (SAY.get(area) or _say)(it.get("msg", "")))

    texts = {   # the grouped rows say what to do and how many, in words
        "fresh": lambda r: f"Recheck {_plural(r['n'], 'card or page', 'cards and pages')}: something {'it depends' if r['n'] == 1 else 'they depend'} on changed since {'it was' if r['n'] == 1 else 'they were'} last reviewed.",
        "fresh-backlog": lambda r: f"{_plural(r['n'], 'engine plan entry', 'engine plan entries')} depend on code that changed since they were reviewed.",
        "core": lambda r: f"{_plural(r['n'], 'core document is', 'core documents are')} flagged for review: something {'it' if r['n'] == 1 else 'they'} rely on changed.",
        "inbox": lambda r: f"{_plural(r['n'], 'file waits', 'files wait')} in the inbox for the next pull.",
        "split": lambda r: f"{_plural(r['n'], 'card is', 'cards are')} too large to read cheaply: consider splitting {'it' if r['n'] == 1 else 'them'}.",
        "uncited": lambda r: f"{_plural(r['n'], 'card lists', 'cards list')} sources {'it never cites' if r['n'] == 1 else 'they never cite'}.",
    }
    for key, row in bucket.items():
        if key in texts:
            row["text"] = texts[key](row)
        row["detail"] = " | ".join(row["detail"])
        row.pop("group", None)
    for g in out.values():
        g.sort(key=lambda r: rank.get(r["level"], 2))
    unv = len(d.get("unverified") or [])
    if unv:
        out["engine"].append({"area": "Unverified", "text": f"{_plural(unv, 'earlier finding was', 'earlier findings were')} not re-checked in the last report, so {'it is' if unv == 1 else 'they are'} not known to be fixed.",
                              "n": unv, "level": "info", "detail": " | ".join(_plain(f"({r.get('area', '')}) {r.get('msg', '')} Last seen {r.get('last_seen', '')}.", 600) for r in d["unverified"])})
    return {**out, "date": d.get("date", ""), "unverified": unv}


def blocked_json():
    """Blocked tickets for the Today widget (tools/blocked.py): by status, and those waiting on a ticket that is itself Blocked, with the mirror's fetch date."""
    try:
        import blocked
        d = blocked.compute()
    except Exception:   # the widget then says it could not read the mirror
        return None
    st, chain, rest = blocked.split(d)
    keep = lambda i: {k: i[k] for k in ("key", "summary", "status", "kind", "card_title", "updated", "assignee", "priority", "blockers", "last_comment", "reason")}
    return {"as_of": d["as_of"], "items": [keep(i) for i in st + chain], "dependencies": len(rest), "elsewhere": d["elsewhere"]}


def thinking_json():
    """The five "How Mantis thinks" answers written by the health report (tools/thinking.py); empty until it has run."""
    p = M / "knowledge" / "map" / "thinking.json"
    try:
        return [{"question": s["question"], "lines": [{"text": _plain(l["text"], 400), "source": l.get("source", "")} for l in s["lines"]]} for s in json.loads(p.read_text(encoding="utf-8"))]
    except (OSError, ValueError, KeyError, TypeError):
        return []


def static_json(features, built):
    docs = len(list((M / "02_digests").glob("MANTIS-DOC-*.md")))
    return json.dumps({"built": built, "docs": docs, "features": features_json(features), "topics": len([t for t in TOPICS if not archived(t["slug"])]), "topicsList": topics_json(),
                       "questions": questions_json(features), "recent": recent_json(features), "health": health_view(), "blocked": blocked_json(), "thinking": thinking_json()}, ensure_ascii=False)


# Load order matters: a later file may extend or wrap an earlier one. Define each function once (tools/stylelint.py checks).
SCRIPTS = ["ui.js", "platform.js", "screens-base.js", "screens-questions-growth.js", "tasks-add-edit-inbox.js", "task-status.js", "controls-kit.js", "agenda-calendar.js", "week-view.js", "today-features-layout.js", "snooze-history.js", "groups-refill.js", "group-ranking.js", "widgets-today.js", "widgets-sources.js", "widgets-history.js", "feature-mapping.js", "widgets-growth.js", "widgets-meetings-questions.js", "widgets-features.js", "feature-meetings.js", "feature-filters.js", "feature-inbox.js", "feature-inbox-items.js", "feature-capture.js", "feature-growth.js", "feature-focusrank.js", "feature-pullpreview.js", "live-data.js", "feature-reader.js", "behaviour-core.js", "behaviour-questions-growth.js", "behaviour-tasks-palette.js", "behaviour-controls.js", "behaviour-agenda.js", "motion-delight.js", "motion-indicators-peek.js", "behaviour-plan-settle.js", "behaviour-group-reorder.js", "board-drag.js", "save-live.js", "start.js", "tooltips.js"]


def _layout():
    """site_config/layout.json as the page receives it (without its notes)."""
    lay = layout.load()
    lay.pop("_readme", None)
    return json.dumps(lay, separators=(",", ":"))


def page_app(built):
    return f"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
{site_chrome.head_links('', fonts=site_chrome.FONTS[:2])}
<title>Mantis</title>
{site_chrome.stylesheets('', 'assets/app/app.css')}<link rel="stylesheet" href="assets/app/work.css"><link rel="stylesheet" href="assets/app/status.css"></head>
<body>
<a class="skip-link" href="#main" data-act="skip-main">Skip to content</a>
{site_chrome.sidebar('', '', app=True)}{site_chrome.topbar('', '', app=True, find_id="b-find", theme_attrs='id="b-theme" aria-label="Switch to dark theme"')}
<main id="main" tabindex="-1" aria-busy="true"><div class="boot" role="status"><span class="skel sk-h"></span><span class="skel sk-sub"></span><div class="sk-cols"><div class="sk-card"><span class="skel sk-t"></span><span class="skel sk-row"></span><span class="skel sk-row"></span><span class="skel sk-row"></span><span class="skel sk-row"></span></div><div class="sk-card"><span class="skel sk-t"></span><span class="skel sk-row"></span><span class="skel sk-row"></span></div></div><span class="sr">Loading Mantis</span></div></main>
<div id="layer"></div>
<div class="lab" hidden><button data-mode="normal" aria-pressed="true">Normal</button></div>
<script>window.APP_LAYOUT={_layout()};window.APP_SCRIPTS={json.dumps(SCRIPTS)};</script>
<script src="assets/app/boot.js"></script>
{site_chrome.scripts("")}
</body></html>
"""
