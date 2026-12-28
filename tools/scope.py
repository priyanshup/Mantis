"""Market scope for retrieval: which market a source is recorded for, and which one a question names.

    python tools/scope.py status          the markets file in use and how many digests have a known scope
    python tools/scope.py "question"      the markets the question names
    python tools/scope.py candidates [--markets FILE] [--all]
                                          read-only: digests with no known scope, their region text, a proposed `scope:` and how
                                          sure that is. Writes nothing; the owner decides and edits a digest by hand or by approved change.

Scope is optional and never guessed. The list of markets is the owner's, in mantis/config/markets.json
(template: mantis/TEMPLATES/markets.example.json). Without that file nothing here changes any result.

A digest's scope is, in this order:
  1. its `scope:` front-matter field (a market name or alias, or "global"), written by the owner;
  2. its `region:` text, only when every part of it (split on , ; / and "and") is a known market or exactly
     "Global". Anything else ("Global (shared backend)", "Market A (Top); ...") stays unknown: no free
     text is interpreted.
A scope that is not recognised is unknown. Unknown is never excluded and never demoted; it is only labelled.

How retrieval uses it (search.py, ask.py): when a question names one market, a passage whose source is
recorded only for other markets ranks lower (OTHER_WEIGHT), and is labelled "other market"; a source with no
recorded scope is labelled "market not recorded". Shared and matching sources are unchanged. A question that
names two or more markets, or asks to compare or for all markets, is cross-market: nothing is demoted.
"""
import json, os, re, sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
OTHER_WEIGHT = 0.6   # a passage recorded only for another market keeps 60% of its score: it can still win on strong evidence
CROSS = re.compile(r"\b(compar\w*|across|all markets|each market|every market|between markets|per market|other markets|differ\w*|vs\.?|versus)\b", re.I)
SHARED = {"global", "shared", "all"}


def config_path():
    return Path(os.environ.get("MANTIS_MARKETS_FILE") or ROOT / "mantis" / "config" / "markets.json")


def load():
    """{canonical market: [lowercase names and aliases]} or None when no markets file exists (scope is then off)."""
    p = config_path()
    if not p.exists():
        return None
    try:
        raw = json.loads(p.read_text(encoding="utf-8")).get("markets", {})
    except (OSError, ValueError, AttributeError):
        return None
    return {name: sorted({name.lower(), *[a.lower().strip() for a in (aliases or []) if a.strip()]}) for name, aliases in raw.items()} or None


def _lookup(cfg, text):
    t = text.strip().lower()
    return next((m for m, names in cfg.items() if t in names), None)


def question_markets(question, cfg):
    """The markets a question names (by name or alias, whole words), in the order of the markets file."""
    q = " " + re.sub(r"[^a-z0-9 ]", " ", question.lower()) + " "
    return [m for m, names in cfg.items()
            if any(re.search(r"(?<![a-z0-9])" + re.sub(r"[^a-z0-9 ]", " ", n) + r"(?![a-z0-9])", q) for n in names)]


def is_cross(question, named):
    return len(named) >= 2 or bool(CROSS.search(question))


def doc_scope(region, scope_field, cfg):
    """('markets', {names}, shared?) from the scope field or an exact region, else ('unknown', set(), False)."""
    values = scope_field if isinstance(scope_field, list) else ([scope_field] if scope_field else [])
    if not values:
        values = [p for p in re.split(r",|;|/|\band\b", str(region or "")) if p.strip()]
    markets, shared = set(), False
    for v in values:
        s = str(v).strip().lower()
        m = _lookup(cfg, str(v))
        if m:
            markets.add(m)
        elif s in SHARED:
            shared = True
        else:
            return ("unknown", set(), False)
    return ("known", markets, shared) if (markets or shared) else ("unknown", set(), False)


def classify(named, scope):
    """How one source stands to a question that names markets: match, shared, other or unknown."""
    kind, markets, shared = scope
    if kind == "unknown":
        return "unknown"
    if markets & set(named):
        return "match"
    return "shared" if shared else "other"


def weight(cls):
    return OTHER_WEIGHT if cls == "other" else 1.0


def label(cls, scope):
    if cls == "other":
        return "other market: " + ", ".join(sorted(scope[1]))
    return "market not recorded" if cls == "unknown" else ""


WIDE = re.compile(r"\b(other|others|all|global|region|regions|markets?|group|groups|opcos?|teams?|shared|applies|elsewhere|as well|too)\b", re.I)
HEDGE = re.compile(r"\b(mainly|implied|historical|also|reviewed|cited|per|not stated|assumed|likely|partly|some|except|plus|and others)\b", re.I)


def candidates(region, cfg):
    """(proposed scope or None, how sure, why) for a region the strict reading leaves unknown. A proposal is only a suggestion."""
    head = re.sub(r"\([^)]*\)", "", str(region or ""))
    notes = " ".join(re.findall(r"\(([^)]*)\)", str(region or "")))
    got = doc_scope(head, None, cfg)
    if got[0] != "known":
        named = [m for m in cfg if re.search(r"(?<![a-z0-9])" + "|".join(re.escape(n) for n in cfg[m]) + r"(?![a-z0-9])", str(region).lower())]
        return None, "none", ("names " + ", ".join(named) + " inside the text; not proposed") if named else "names no known market"
    values = sorted(got[1]) + (["global"] if got[2] else [])
    other = [m for m in cfg if m not in got[1] and re.search(r"(?<![a-z0-9])" + "|".join(re.escape(n) for n in cfg[m]) + r"(?![a-z0-9])", notes.lower())]
    if got[2] and not got[1]:
        return values, "check", "starts with Global; the bracket may narrow it (a shared backend is not every market)"
    if other or HEDGE.search(notes):
        return values, "check", "the bracket names another market or hedges: " + (", ".join(other) or HEDGE.search(notes).group(1))
    if len(got[1]) + got[2] > 1:
        return values, "check", "several markets listed; confirm none is a priority note"
    if WIDE.search(notes) or len(notes.split()) > 5:
        return values, "check", "the bracket is long or mentions a wider group: " + (WIDE.search(notes).group(1) if WIDE.search(notes) else "more than five words")
    return values, "likely", "one market, a short bracket" if notes else "one market"


def run_candidates(argv):
    from knowledge import frontmatter
    path = argv[argv.index("--markets") + 1] if "--markets" in argv else None
    if path:
        os.environ["MANTIS_MARKETS_FILE"] = path
    cfg = load()
    if not cfg:
        print("No markets file. Give one with --markets FILE (it can be outside the repository); nothing is written either way.")
        return 1
    rows, count = [], {"likely": 0, "check": 0, "none": 0}
    for p in sorted((ROOT / "mantis" / "02_digests").glob("MANTIS-DOC-*.md")):
        fm, _ = frontmatter.split(p.read_text(encoding="utf-8"))
        if doc_scope(fm.get("region", ""), fm.get("scope"), cfg)[0] == "known":
            continue
        prop, sure, why = candidates(fm.get("region", ""), cfg)
        count[sure] += 1
        rows.append((p.stem, str(fm.get("region", "")), prop, sure, why))
    print(f"{len(rows)} digest(s) with no known scope. Proposals: {count['likely']} likely, {count['check']} to check, {count['none']} none. Nothing was written.")
    for doc, region, prop, sure, why in rows:
        if sure != "likely" and "--all" not in argv:
            continue
        print(f"{doc} | {sure:6} | proposed {prop} | region: {region[:90]} | {why}")
    if "--all" not in argv:
        print("(only the likely ones are listed; add --all for the rest)")
    return 0


def main(argv):
    cfg = load()
    if argv[:1] == ["candidates"]:
        return run_candidates(argv[1:])
    if argv[:1] == ["status"]:
        if not cfg:
            print(f"No markets file ({config_path()}): scope is off and retrieval is unchanged.")
            return 0
        from knowledge import frontmatter
        n = {"known": 0, "unknown": 0}
        for p in (ROOT / "mantis" / "02_digests").glob("MANTIS-DOC-*.md"):
            fm, _ = frontmatter.split(p.read_text(encoding="utf-8"))
            n[doc_scope(fm.get("region", ""), fm.get("scope"), cfg)[0]] += 1
        print(f"{len(cfg)} market(s) in {config_path().name}; digests with a known scope: {n['known']}, unknown: {n['unknown']}.")
    elif argv and cfg:
        named = question_markets(" ".join(argv), cfg)
        print("Markets named:", ", ".join(named) or "none", "(cross-market)" if is_cross(" ".join(argv), named) else "")
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
