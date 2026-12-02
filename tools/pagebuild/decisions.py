"""The decisions view of the Library page."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import re
from pagebuild.paths import M
from pagebuild.text import esc


def first_sentence(s, cap=220):
    """The decision as recorded, up to its first sentence; the full text opens below it. Nothing is rephrased."""
    m = re.match(r"(.+?[.!?])(?:\s|$)", s)
    out = m.group(1) if m else s
    return out if len(out) <= cap else ""


def page_decisions(built):
    """Every logged decision (MANTIS-IMP-027): the recorded statement, its date, state and evidence. The log has no approval field, so none is shown."""
    rows = []
    for f in sorted((M / "knowledge" / "registers" / "decisions").glob("MANTIS-DEC-*.md"), reverse=True):
        t = f.read_text(encoding="utf-8")
        field = lambda k: re.sub(r"\s+", " ", (re.search(rf"\*\*{k}:\*\*\s*(.+?)(?=\n- \*\*|\Z)", t, re.S) or [None, ""])[1]).strip()
        clean = lambda v: re.sub(r"\s*\(?MANTIS-[A-Z]+-\d+\)?[;,]?", "", v).replace("()", "").strip()
        when, what, state = field("Date"), clean(field("Decision")), field("Status")
        if not what:
            continue
        lead = first_sentence(what)
        det = "".join(f'<div class="pp-f"><span class="muted small">{lab}</span><span>{esc(clean(field(k)))}</span></div>'
                      for k, lab in (("Sources/knowledge it was based on", "Evidence"), ("Reasoning", "Why"), ("Alternatives considered", "Not chosen"), ("Consequences", "What it means")) if field(k))
        full = f'<p class="lib-full">{esc(what[len(lead):].strip())}</p>' if lead and lead != what else ""
        head = esc(lead or what)
        rows.append(f'<details class="lib-row" data-view="decisions" data-q="{esc((what + " " + when).lower())}"><summary><span class="lib-t">{head}</span>'
                    f'<span class="lib-ctx muted">{esc(when)}</span><span class="lib-st"><span class="tag">{esc(state or "Recorded")}</span></span></summary>'
                    f'<div class="lib-open">{full}{det}<p class="muted small">Recorded in the decision log. The log does not say who approved it.</p></div></details>')
    return f'<div class="lib-rows">{"".join(rows)}</div>' if rows else '<p class="empty">No decisions logged yet.</p>'
