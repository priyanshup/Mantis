"""The words of a question, and what they expand to: shared by ask.py and search.py so neither imports the other (stdlib only).

    expand("Which promotions are live?")   the question's words, plus the real word for a known mishearing and the registered name for an alias

Moved out of ask.py on 2026-12-02 to break the cycle ask <-> search; ask.py re-exports every name here, so `ask.expand` and `ask.words` still work.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
K = ROOT / "mantis" / "knowledge"
STOP = set("a an the and or of for to in on with by from is are was were be been it its this that these those what which who whom "
           "when where why how do does did can could should would will we our you your they them their there here about as at "
           "not no yes any all some into than then so if but also only just more most much many very".split())


def words(text):
    return [w for w in re.findall(r"[a-z0-9][a-z0-9&+-]*", text.lower()) if w not in STOP and len(w) > 1]


GENERIC = re.compile(r"\b(?:go|goes|going)[- ]live\b", re.I)   # in a product knowledge base nearly every card is about a go-live


def section(text, name):
    m = re.search(r"(?ms)^##\s+%s\s*$(.*?)(?=^##\s|\Z)" % re.escape(name), text)
    return m.group(1).strip() if m else ""


def expand(q):
    """The question's words plus the real word for a known mishearing and the registered name for an alias.
    Glossary definitions are not added: their words swamped the question in the first trial.
    The generic phrase "go live" is dropped from the search words: it pulled in every roadmap card and pushed the one the
    question names (telesales) from first to fifth (evaluation case Q5, 2026-11-20)."""
    toks = words(GENERIC.sub(" ", q))
    extra = []
    gl = K / "glossary.md"
    mish = section(gl.read_text(encoding="utf-8"), "Mishearings") if gl.exists() else ""
    for line in mish.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) >= 2 and cells[0] and not cells[0].startswith("-") and words(cells[0]) and set(words(cells[0])) <= set(toks):
            extra += words(cells[1])[:3]   # "MTs" -> "empties"
    try:
        import classify
        for t in list(toks):
            canon = classify.ALIAS.get(classify.NORM(t))
            if canon:
                extra.append(canon)
    except (ImportError, AttributeError, OSError, ValueError):   # no alias table: the question's own words are used
        pass
    return toks + extra
