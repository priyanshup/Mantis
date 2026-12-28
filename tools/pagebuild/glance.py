"""The top of a feature card's Overview and Evidence tab, and the one rule for counting a card's questions (scopes). Existing facts only."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
from knowledge.assoc import tiers
from pagebuild.frame import fresh
from pagebuild.text import esc


def scopes(slug, qs, gaps):
    """(listed, sole, shared): the one split every count on a card uses. listed: the card names it in its own open gaps; sole: not listed, but only this
    card uses its source; shared: it reaches the card only through a source other features also use. "Linked to this card" is listed + sole (the
    Questions tab's number); shared ones are a different category and are never added to it."""
    return tiers(slug, qs, set(gaps or []))


def counts_line(listed, sole, shared):
    """The scopes in one line, named the same everywhere: "N linked to this card (a listed by the card, b through its own sources)", then the shared ones apart."""
    own, head = listed + sole, ""
    if listed and sole:
        head = f"{own} linked to this card ({listed} listed by the card, {sole} through its own sources)"
    elif own:
        head = f"{own} linked to this card, " + ("all listed by the card" if listed else "none listed by the card itself")
    more = f"{shared}{' more' if own else ''} only through shared sources" if shared else ""
    return " · ".join(x for x in (head, more) if x)


def explain():
    """What the counts mean, behind a disclosure. They are links between a question and a card, not a list of work for the owner."""
    return ('<details class="shared-q qmean"><summary>What these counts mean</summary><p class="muted">'
            "Linked to this card (the number on the Questions tab) is two kinds added up. Listed by the card: the card names the question in its own gaps. "
            "Through its own sources: the card does not list it, but no other feature uses the source it came from. "
            "Only through shared sources is counted apart and never added in: it came from a document several cards use, so it may belong to another card. "
            "These are questions linked to this card. They are not all open, and none is assigned to you by this link: the Questions tab shows who is recorded to answer each one. Nothing is hidden or removed.</p></details>")


def summary(listed, sole, shared):
    """The Questions tab's one-line summary. Its first number is the tab's own number; the shared ones are named apart."""
    return f'<p class="muted qsum">{counts_line(listed, sole, shared) or "None linked to this card"}.</p>{explain()}'


def glance(f, label, qs):
    """qs: every open question linked to the card. The Overview shows the Questions tab's number and how many of those the card lists itself;
    a question that reaches it only through a shared source is counted on the Questions and Evidence tabs, never picked as the card's own."""
    rows = [("Stage", esc(label))]
    if f.get("status_note"):
        rows.append(("Where it stands", esc(f["status_note"])))
    listed, sole, _ = scopes(f["slug"], qs, f.get("open_gaps"))
    own = len(listed) + len(sole)
    # No question is picked as the "next decision": the count is a way in, and the other scope lives in Questions and Evidence.
    if own:
        val = (f'<a href="#questions">{own} linked to this card</a>, '
               + (f"{len(listed)} of them listed by the card itself" if listed and sole else "all listed by the card itself" if listed else "none listed by the card itself"))
    else:
        val = "None linked to this card"
    rows.append(("Questions", val))
    return '<dl class="glance nocopy">' + "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in rows) + "</dl>"


def evidence(f, qs):
    """The top of the Evidence tab: how the card's source list stands, and the scopes of linked questions with what they mean. A review flag is not proof content is wrong."""
    listed, sole, shared = scopes(f["slug"], qs, f.get("open_gaps"))
    line = counts_line(len(listed), len(sole), len(shared)) or "None linked"
    return ('<dl class="glance nocopy"><div><dt>Source list</dt><dd>' + fresh(f) + '</dd></div>'
            f'<div><dt>Linked questions</dt><dd>{line} {explain()}</dd></div></dl>')
