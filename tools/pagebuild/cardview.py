"""The feature card's newer pieces (2026-12-27 redesign): the status banner, claim labels where the card or a register already says which kind a line is,
the "Changes of <date>" sections grouped by month, and the open assumptions and conflicts linked to the card. Existing facts only; nothing is classified by guessing."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import re
from pagebuild.markup import render
from pagebuild.registry import OPEN
from pagebuild.text import esc


MARK = "<!-- GENERATED"


def _inline(md):
    """A short Markdown value as inline HTML (one paragraph, no wrapper)."""
    return re.sub(r"^<p>|</p>$", "", render(md.strip(), sections=False).strip())


CLAIM = {"Observed": ("fact", "Fact", "A source shows it happening"), "Assumed": ("asm", "Assumption", "Taken as true without proof"),
         "Opinion": ("op", "Opinion", "Someone says so; the line names who"), "Unknown": ("unk", "Unknown", "Nobody knows yet"),
         "Inferred": ("op", "Inferred", "Read from sources, not stated by them")}


def claim_labels(html):
    """The card's own evidence words (*Observed:*, *Assumed:*, ...) as labels a reader can scan: Observed reads Fact, Assumed reads Assumption.
    Only words the card already wrote are labelled; nothing is classified by guessing."""
    return re.sub(r"<em>(Observed|Assumed|Opinion|Unknown|Inferred):?</em>:?", lambda m: f'<span class="claim c-{CLAIM[m.group(1)][0]}" title="{CLAIM[m.group(1)][2]}">{CLAIM[m.group(1)][1]}</span>', html)


def facts_html(head, html):
    """An agreed business rule is a Fact: the card wrote it as agreed and cites its source. Each rule in that section carries the label."""
    return html.replace("<li>", '<li><span class="claim c-fact">Fact</span>') if head.lower().startswith("business rules agreed") else html


MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"]


def _day(head):
    """(year, month, day) of a "Changes of 2026-11-13" or "Changes of 13 November 2026" heading (pulldraft and cardpass write the second,
    L9 2026-12-29), else None."""
    m = re.match(r"Changes of (\d{4})-(\d{2})-(\d{2})$", head)
    if m:
        return int(m[1]), int(m[2]), int(m[3])
    m = re.match(r"Changes of (\d{1,2}) ([A-Z][a-z]+) (\d{4})$", head)
    if m and m[2] in MONTHS:
        return int(m[3]), MONTHS.index(m[2]) + 1, int(m[1])
    return None


def month_groups(folds):
    """The "Changes of <date>" folds grouped by month, newest month first and open; every other fold keeps its place. Nothing is dropped:
    each day keeps its own fold inside its month."""
    days = [f for f in folds if _day(f[0])]
    if len(days) < 2:
        return folds, ""
    by = {}
    for f in sorted(days, key=lambda f: _day(f[0]), reverse=True):
        y, mo, _ = _day(f[0])
        by.setdefault(f"{y:04d}-{mo:02d}", []).append(f)
    rows = []
    for i, (ym, fs) in enumerate(by.items()):
        inner = "".join(f'<details class="fold-row"><summary><span class="pm" aria-hidden="true"></span><span class="fr-t">{esc(h)}</span><span class="fr-s">{esc(s)}</span></summary>'
                        f'<div class="doc">{render(t, sections=False)}</div></details>' for h, t, s, _ in fs)
        rows.append(f'<details class="month"{" open" if i == 0 else ""}><summary><span class="pm" aria-hidden="true"></span><span class="fr-t">{MONTHS[int(ym[5:]) - 1]} {ym[:4]}</span>'
                    f'<span class="fr-s">{len(fs)} {"change" if len(fs) == 1 else "changes"}</span></summary><div class="month-in">{inner}</div></details>')
    return [f for f in folds if f not in days], f'<section class="card-hist"><h2 class="hist-h">Card history</h2>{"".join(rows)}</section>'


def holds(slug, md):
    """The open assumptions and conflicts the registers link to this card, each labelled by its register (Assumption, Conflict) with the documents
    it rests on. Agreed business rules are labelled Fact inside their own section, so nothing is said twice. Empty when there are none."""
    rules = []
    for o in OPEN:
        if slug in o.get("features", []) and o.get("kind") in ("assumption", "conflict"):
            src = ", ".join(d.get("title", "") for d in o.get("docs", [])[:2] if d.get("title"))
            rules.append(("asm" if o["kind"] == "assumption" else "cfl", "Assumption" if o["kind"] == "assumption" else "Conflict", o.get("topic", ""), src))
    if not rules:
        return ""
    row = lambda c, l, t, s: f'<li><span class="claim c-{c}">{l}</span><span class="hl-t">{_inline(t)}{f"<small>{esc(s)}</small>" if s else ""}</span></li>'
    return f'<section class="holds"><h2 class="hist-h">Assumptions and conflicts</h2><ul class="hl">{"".join(row(*r) for r in rules)}</ul></section>'


def banner(slug, updated):
    """The card's status banner: how old its knowledge is, and how many fetched changes wait for it and are not applied (filled live from api/pull-status
    by pages/js/card-banner.js; without the server it says the count could not be read)."""
    return (f'<p class="card-banner" id="card-banner" data-slug="{esc(slug)}" role="status"><span>Card knowledge as of <b>{esc(updated)}</b>.</span> '
            f'<span data-waiting>Checking for fetched changes…</span></p>')
