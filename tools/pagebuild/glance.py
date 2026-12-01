"""The top of a feature card's Overview: stage, the open question, and how current the summary is. Existing facts only."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
from pagebuild.day import qkey, topic_text
from pagebuild.frame import fresh
from pagebuild.text import esc, n_


def glance(f, label, qs):
    """The top of a card's Overview: only facts the card already records. A field with nothing recorded is left out."""
    rows = [("Stage", esc(label))]
    if f.get("status_note"):
        rows.append(("Where it stands", esc(f["status_note"])))
    if qs:
        o = qs[0]
        rows.append(("First open question", f'<a href="../questions.html#k={qkey(o)}">{esc(topic_text(o))}</a>' + (f' <span class="t-meta">and {len(qs) - 1} more</span>' if len(qs) > 1 else "")))
    else:
        rows.append(("Open questions", "None recorded"))
    rows.append(("Evidence", f'{n_(len(f.get("docs", [])), "source")} · {fresh(f)}'))
    return '<dl class="glance nocopy">' + "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in rows) + "</dl>"
