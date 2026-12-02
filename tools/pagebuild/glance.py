"""The top of a feature card's Overview: stage, a question the card itself lists, and how its sources stand. Existing facts only."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
from assoc import card_gaps, direct_for, tiers
from pagebuild.frame import fresh
from pagebuild.text import esc


def counts_line(listed, sole, shared):
    """The three scopes, short, each with its own number: listed by the card, linked only to it through its sources, shared with other features."""
    bits = [f"{listed} listed by the card" if listed else "", f"{sole} more through its own sources" if sole else "", f"{shared} only through shared sources" if shared else ""]
    return " · ".join(b for b in bits if b)


def explain():
    """What the counts mean, behind a disclosure. They are links between a question and a card, not a list of work for the owner."""
    return ('<details class="shared-q qmean"><summary>What these counts mean</summary><p class="muted">'
            "Listed by the card: the card names the question in its own gaps. Through its own sources: the card does not list it, but no other feature uses the source it came from. "
            "Only through shared sources: it came from a document several cards use, so it may belong to another card. "
            "These are questions linked to this card. They are not all open, and none is assigned to you by this link: the Questions tab shows who is recorded to answer each one. Nothing is hidden or removed.</p></details>")


def summary(total, listed, mine, shared):
    """The Questions tab's one-line summary: every question linked to the card, split into the same three scopes."""
    return f'<p class="muted qsum">{total} linked to this card: {counts_line(listed, mine - listed, shared)}.</p>{explain()}'


def glance(f, label, qs):
    """qs: every open question linked to the card. Only those the card lists in its own open gaps are shown as its questions;
    a question that reaches it through a shared source document is counted and pointed to, never picked as the card's own."""
    rows = [("Stage", esc(label))]
    if f.get("status_note"):
        rows.append(("Where it stands", esc(f["status_note"])))
    direct = direct_for(f["slug"], qs, card_gaps([f]))
    # No question is picked as the "next decision": the card's own list is a count with a way in, and the arithmetic of the other scopes lives in Questions and Evidence.
    rows.append(("Unresolved questions", (f'<a href="#questions">{len(direct)} the card itself lists</a>' if direct else "None the card lists")))
    return '<dl class="glance nocopy">' + "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in rows) + "</dl>"


def evidence(f, qs):
    """The top of the Evidence tab: how the card's source list stands, and the three scopes of linked questions with what they mean. A review flag is not proof content is wrong."""
    direct = direct_for(f["slug"], qs, card_gaps([f]))
    listed, sole, shared = tiers(f["slug"], qs, {o["id"] for o in direct})
    scopes = counts_line(len(listed), len(sole), len(shared)) or "None linked"
    return ('<dl class="glance nocopy"><div><dt>Source list</dt><dd>' + fresh(f) + '</dd></div>'
            f'<div><dt>Linked questions</dt><dd>{scopes} {explain()}</dd></div></dl>')
