"""The one front-matter reader for Mantis files (MANTIS-IMP-063): digests, cards, outputs.

    parse(text)               -> dict; "[a, b]" values become lists
    parse(text, lists=False)  -> dict with every value as written (the site's tables show them as text)
    split(text, lists=False)  -> (dict, body after the front matter)

Before this, build_map, build_site and classify each had their own copy with different rules and
return types; one of them crashed a new tool on 2026-10-10. Values lose surrounding quotes and a
trailing " # comment" (outside quotes); indented lines (nested YAML such as generated_by) are skipped.
"""
import re

FRONT = re.compile(r"---\n(.*?)\n---\n?", re.S)


def parse(text, lists=True):
    return split(text, lists)[0]


def split(text, lists=True):
    if text.startswith("\ufeff"):   # a byte-order mark (a PowerShell write adds one) must not hide the front matter (IMP-101)
        text = text[1:]
    m = FRONT.match(text)
    fm = {}
    if not m:
        return fm, text
    for line in m.group(1).splitlines():
        k, _, v = line.partition(":")
        if not k or line.startswith(" "):
            continue
        v = v.strip()
        if lists and v.startswith("[") and v.endswith("]"):
            fm[k.strip()] = _items(v[1:-1])
        else:
            fm[k.strip()] = _scalar(v)
    return fm, text[m.end():]


ITEM = re.compile(r"""\s*("[^"]*"|'[^']*'|[^,]*)\s*(?:,|$)""")


def _scalar(v):
    """A quoted value ends at its closing quote, so " #" or a comma inside it is kept (L10, 2026-12-29); an unquoted one loses a trailing " # comment"."""
    if v[:1] in ('"', "'"):
        end = v.find(v[0], 1)
        if end > 0:
            return v[1:end]
    return v.split(" #")[0].strip().strip('"')


def _items(inner):
    """List items split on commas outside quotes: ["Smith, John", OMS] is two items (L11, 2026-12-29). Empty items are dropped."""
    out = []
    for m in ITEM.finditer(inner):
        x = m.group(1).strip()
        if len(x) >= 2 and x[0] == x[-1] and x[0] in ('"', "'"):
            x = x[1:-1]
        else:
            x = x.strip('"')
        if x.strip():
            out.append(x.strip() if not m.group(1).strip()[:1] in ('"', "'") else x)
        if m.end() >= len(inner):
            break
    return out
