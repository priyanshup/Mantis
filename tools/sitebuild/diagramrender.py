"""Draw a validated diagram spec (flow, sequence or context) as Mermaid source and as an inline SVG (stdlib only, pure, deterministic).

    mermaid(spec) -> str   editable Mermaid source, states carried by classes, dashes and label suffixes
    svg(spec)     -> str   one line of SVG for inlining into Markdown; it draws its own paper background, so it reads on a dark page too

The spec is checked by the caller (tools/diagramdraft.py); this module only tolerates missing keys. Knowledge IDs never reach the output.
Limits: the layered flow layout is meant for about 25 elements; the ring layout for the context kind for up to 10 (a grid after that);
labels are cut at 120 characters in the SVG and 200 in the Mermaid. Line widths come from a fixed average character width, not from a font.
"""
import json
import math
import re
import zlib

PAPER, INK, MUTED, ORANGE = "#fbf8f1", "#1d1b17", "#5a5448", "#b8440a"
TINT, GREY, HAIR = "#fdeee0", "#ece7da", "#c9c2b2"
FONT = "Segoe UI, Helvetica, Arial, sans-serif"
CW, CW12, LH, LH12 = 7.0, 6.5, 16, 15      # average character width and line height at 13px and 12px

_KINDS = ("flow", "sequence", "context")
_TYPES = ("actor", "system", "step", "decision", "start", "end", "external")
_STATES = ("current", "proposed", "assumed", "unknown")
_ID = re.compile(r"\bMANTIS-[A-Za-z]+-\d+\b")
_BAD = re.compile("[\x00-\x1f\x7f\ud800-\udfff￾￿]+")


# ---------------------------------------------------------------- shared reading of the spec

def clean(s, limit=None):
    """One line of plain text: no IDs, no control characters, no runs of spaces, optionally cut."""
    s = "" if s is None else str(s)
    s = _ID.sub("", s)
    s = _BAD.sub(" ", s)
    s = re.sub(r"\(\s*\)|\[\s*\]", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    if limit and len(s) > limit:
        s = s[:limit - 1].rstrip() + "…"
    return s


def _kind(spec):
    k = spec.get("kind") if isinstance(spec, dict) else None
    return k if k in _KINDS else "flow"


def _read(spec):
    """Normalised elements and links; a link that names an unknown element is dropped."""
    spec = spec if isinstance(spec, dict) else {}
    els, index = [], {}
    for i, e in enumerate(spec.get("elements") or []):
        if not isinstance(e, dict):
            continue
        raw = str(e.get("id", i))
        if raw in index:
            continue
        t = e.get("type") if e.get("type") in _TYPES else "step"
        st = e.get("state") if e.get("state") in _STATES else "current"
        index[raw] = len(els)
        els.append({"raw": raw, "label": clean(e.get("label"), 300) or clean(raw, 60) or "?", "type": t, "state": st,
                    "disputed": bool(e.get("conflict"))})
    links = []
    for l in spec.get("links") or []:
        if not isinstance(l, dict):
            continue
        a, b = index.get(str(l.get("from"))), index.get(str(l.get("to")))
        if a is None or b is None:
            continue
        st = l.get("state") if l.get("state") in _STATES else "current"
        links.append({"a": a, "b": b, "label": clean(l.get("label"), 300), "state": st,
                      "disputed": bool(l.get("conflict")), "async": bool(l.get("async"))})
    return els, links


def _title(spec):
    return clean(spec.get("title") if isinstance(spec, dict) else "", 120) or "Diagram"


def _words(state, disputed, unknown_mark):
    out = []
    if state == "assumed":
        out.append("(assumed)")
    if state == "unknown" and unknown_mark:
        out.append("?")
    if disputed:
        out.append("(disputed)")
    return " ".join(out)


def _join(label, extra):
    return (label + " " + extra).strip() if extra else label


# ---------------------------------------------------------------- Mermaid

_MM = {'"': "#quot;", "#": "#35;", "<": "#60;", ">": "#62;", ";": "#59;", "|": "#124;", "&": "#38;", "`": "#96;", "\\": "#92;", "%": "#37;"}
_MM_RX = re.compile("[" + re.escape("".join(_MM)) + "]")


def _mm(s):
    return _MM_RX.sub(lambda m: _MM[m.group(0)], s)


def _mm_ids(els):
    ids, used = [], set()
    for i, e in enumerate(els):
        s = re.sub(r"[^A-Za-z0-9_]", "_", e["raw"])
        s = "n_" + s if s and not re.fullmatch(r"MANTIS_[A-Za-z]+_\d+", s, re.I) else f"n{i}"
        base, k = s, 2
        while s in used:
            s, k = f"{base}_{k}", k + 1
        used.add(s)
        ids.append(s)
    return ids


_CLASSDEFS = [
    ("current", f"stroke:{INK},stroke-width:1.5px"),
    ("proposed", f"fill:{TINT},stroke:{ORANGE},stroke-width:2px,stroke-dasharray:6 4"),
    ("assumed", f"stroke:{INK},stroke-width:1.5px,stroke-dasharray:2 3"),
    ("unknown", f"stroke:{MUTED},stroke-width:1.5px"),
    ("disputed", f"stroke:{ORANGE},stroke-width:3px"),
    ("external", f"fill:{GREY},stroke:{MUTED},stroke-width:1.5px"),
]


def _flowchart(spec, els, links, direction):
    ids = _mm_ids(els)
    out = ["%% " + _title(spec).replace("%", "pct"), f"flowchart {direction}"]
    for e, i in zip(els, ids):
        lab = _mm(_join(clean(e["label"], 200), _words(e["state"], e["disputed"], True)))
        t = e["type"]
        shape = {"decision": '{"%s"}', "actor": '(["%s"])', "start": '(["%s"])', "end": '(["%s"])', "step": '("%s")'}.get(t, '["%s"]') % lab
        out.append(f"  {i}{shape}")
    styles = {}
    for k, l in enumerate(links):
        lab = _join(l["label"], _words(l["state"], l["disputed"], True))
        if l["async"]:
            lab = _join(lab, "(async)")
        arrow = "-.->" if l["state"] in ("proposed", "assumed") else "-->"
        mid = f'|"{_mm(clean(lab, 200))}"|' if lab else ""
        out.append(f"  {ids[l['a']]} {arrow}{mid} {ids[l['b']]}")
        if l["state"] == "proposed":
            s = f"stroke:{ORANGE},stroke-width:2px,stroke-dasharray:6 4"
        elif l["state"] == "assumed":
            s = f"stroke:{INK},stroke-dasharray:2 3"
        elif l["state"] == "unknown":
            s = f"stroke:{MUTED}"
        else:
            s = f"stroke:{INK}"
        if l["disputed"]:
            s = s.replace(INK, ORANGE).replace(MUTED, ORANGE) + ",stroke-width:3px"
        styles.setdefault(s, []).append(str(k))
    for name, d in _CLASSDEFS:
        out.append(f"  classDef {name} {d}")
    groups = [("external", [i for e, i in zip(els, ids) if e["type"] == "external"])]
    for st in _STATES:
        groups.append((st, [i for e, i in zip(els, ids) if e["state"] == st]))
    groups.append(("disputed", [i for e, i in zip(els, ids) if e["disputed"]]))
    for name, members in groups:
        if members:
            out.append(f"  class {','.join(members)} {name}")
    for s, ks in styles.items():
        out.append(f"  linkStyle {','.join(ks)} {s}")
    return "\n".join(out) + "\n"


def _sequence_mm(spec, els, links):
    ids = _mm_ids(els)
    out = ["%% " + _title(spec).replace("%", "pct"), "sequenceDiagram"]
    for e, i in zip(els, ids):
        word = "actor" if e["type"] == "actor" else "participant"
        out.append(f"  {word} {i} as {_mm(_join(clean(e['label'], 200), _words(e['state'], e['disputed'], True)))}")
    for l in links:
        a, b = ids[l["a"]], ids[l["b"]]
        dashed = l["state"] != "current"
        arrow = ("--)" if dashed else "-)") if l["async"] else ("-->>" if dashed else "->>")
        out.append(f"  {a}{arrow}{b}: {_mm(clean(l['label'], 200)) or '...'}")
        notes = []
        if l["state"] == "assumed":
            notes.append("Assumed, not confirmed")
        elif l["state"] == "unknown":
            notes.append("Unknown, to confirm")
        if l["disputed"]:
            notes.append("Disputed")
        if notes:
            who = a if a == b else f"{a},{b}"
            out.append(f"  Note over {who}: {_mm(' and '.join(notes))}")
    return "\n".join(out) + "\n"


def mermaid(spec):
    """Mermaid source for the spec: `flowchart TD|LR` (context is always LR) or `sequenceDiagram`."""
    spec = spec if isinstance(spec, dict) else {}
    els, links = _read(spec)
    kind = _kind(spec)
    if kind == "sequence":
        return _sequence_mm(spec, els, links)
    direction = "LR" if kind == "context" or spec.get("direction") == "LR" else "TD"
    return _flowchart(spec, els, links, direction)


# ---------------------------------------------------------------- SVG building blocks

_MD = {"*": "&#42;", "_": "&#95;", "`": "&#96;", "\\": "&#92;", "[": "&#91;", "]": "&#93;", "!": "&#33;"}


def _x(s):
    """XML text or attribute value; characters Markdown would act on become numeric references."""
    s = str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;").replace('"', "&quot;").replace("'", "&#39;")
    return "".join(_MD.get(c, c) for c in s)


def _n(v):
    s = f"{v:.1f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _wrap(text, maxc, maxlines=6):
    words, lines, cur = [], [], ""
    for w in clean(text, 120).split(" "):
        while len(w) > maxc:
            words.append(w[:maxc])
            w = w[maxc:]
        if w:
            words.append(w)
    for w in words:
        if cur and len(cur) + 1 + len(w) > maxc:
            lines.append(cur)
            cur = w
        else:
            cur = (cur + " " + w).strip()
    if cur:
        lines.append(cur)
    if len(lines) > maxlines:
        lines = lines[:maxlines]
        lines[-1] = lines[-1][:max(1, maxc - 1)].rstrip() + "…"
    return lines or [""]


class _Canvas:
    def __init__(self):
        self.edges, self.nodes, self.labels = [], [], []
        self.x0 = self.y0 = 1e9
        self.x1 = self.y1 = -1e9

    def ext(self, x0, y0, x1, y1):
        self.x0, self.y0 = min(self.x0, x0), min(self.y0, y0)
        self.x1, self.y1 = max(self.x1, x1), max(self.y1, y1)

    def finish(self, title, desc, uid):
        if self.x1 < self.x0:
            self.ext(0, 0, 200, 40)
        pad = 18
        x0, y0 = math.floor(self.x0 - pad), math.floor(self.y0 - pad)
        w, h = math.ceil(self.x1 + pad) - x0, math.ceil(self.y1 + pad) - y0
        defs = []
        for key, color in (("i", INK), ("o", ORANGE), ("m", MUTED)):
            defs.append(f'<marker id="{uid}a{key}" viewBox="0 0 10 8" markerWidth="10" markerHeight="8" refX="9" refY="4" orient="auto" '
                        f'markerUnits="userSpaceOnUse"><path d="M0,0 L10,4 L0,8 z" fill="{color}"/></marker>')
            defs.append(f'<marker id="{uid}b{key}" viewBox="0 0 10 8" markerWidth="10" markerHeight="8" refX="9" refY="4" orient="auto" '
                        f'markerUnits="userSpaceOnUse"><path d="M0,0 L9,4 L0,8" fill="none" stroke="{color}" stroke-width="1.5"/></marker>')
        head = (f'<svg xmlns="http://www.w3.org/2000/svg" role="img" aria-label="{_x(title)}" viewBox="{x0} {y0} {w} {h}" '
                f'width="{w}" height="{h}" style="max-width:100%;height:auto" font-family="{FONT}" font-size="13">')
        body = (f"<title>{_x(title)}</title><desc>{_x(desc)}</desc><defs>{''.join(defs)}</defs>"
                f'<rect x="{x0}" y="{y0}" width="{w}" height="{h}" rx="12" fill="{PAPER}" stroke="{HAIR}"/>')
        return head + body + "".join(self.edges) + "".join(self.nodes) + "".join(self.labels) + "</svg>"


def _text(x, y, lines, lh, size, fill=INK, anchor="middle", weight=None):
    """Lines of text, the block centred vertically on y."""
    top = y - (len(lines) - 1) * lh / 2 + size * 0.35
    w = f' font-weight="{weight}"' if weight else ""
    return "".join(f'<text x="{_n(x)}" y="{_n(top + k * lh)}" text-anchor="{anchor}" font-size="{size}" fill="{fill}"{w}>{_x(s)}</text>'
                   for k, s in enumerate(lines))


def _node_size(e):
    maxc = 14 if e["type"] == "decision" else 22
    text = _join(e["label"], _words(e["state"], e["disputed"], False))
    lines = _wrap(text, maxc)
    tw, th = max(len(s) for s in lines) * CW, len(lines) * LH
    if e["type"] == "decision":
        w, h = max(120, tw * 1.8 + 28), max(64, th * 2.2 + 16)
    elif e["type"] in ("start", "end", "actor"):
        w, h = max(84, tw + 40), max(38, th + 20)
    else:
        w, h = max(90, tw + 28), max(38, th + 20)
    return {"el": e, "lines": lines, "w": w, "h": h, "x": 0.0, "y": 0.0}


def _inside(n, rx, ry):
    if n["el"]["type"] == "decision":
        return abs(rx) / (n["w"] / 2) + abs(ry) / (n["h"] / 2) <= 1
    return abs(rx) <= n["w"] / 2 and abs(ry) <= n["h"] / 2


def _draw_node(cv, n):
    e = n["el"]
    x, y, w, h = n["x"], n["y"], n["w"], n["h"]
    t, st, dis = e["type"], e["state"], e["disputed"]
    stroke = ORANGE if (st == "proposed" or dis) else MUTED if st == "unknown" else INK
    fill = TINT if st == "proposed" else GREY if t == "external" else PAPER
    dash = {"proposed": "6 4", "assumed": "2 3"}.get(st)
    attrs = f'fill="{fill}" stroke="{stroke}" stroke-width="{3 if dis else 1.6}"' + (f' stroke-dasharray="{dash}"' if dash else "")
    if t == "decision":
        shape = f'<polygon points="{_n(x)},{_n(y - h / 2)} {_n(x + w / 2)},{_n(y)} {_n(x)},{_n(y + h / 2)} {_n(x - w / 2)},{_n(y)}" {attrs}/>'
    else:
        rx = h / 2 if t in ("start", "end", "actor") else 0 if t == "external" else 8 if t == "step" else 3
        shape = f'<rect x="{_n(x - w / 2)}" y="{_n(y - h / 2)}" width="{_n(w)}" height="{_n(h)}" rx="{_n(rx)}" {attrs}/>'
    tip = _x(f"{e['label']} ({t}, {st}{', disputed' if dis else ''})")
    parts = [f"<g><title>{tip}</title>{shape}{_text(x, y, n['lines'], LH, 13)}"]
    ext = [x - w / 2, y - h / 2, x + w / 2, y + h / 2]
    top = y - h / 2 + (h / 4 if t == "decision" else 0)
    if st == "unknown":
        bx = x + (w / 4 if t == "decision" else w / 2 - 6)
        parts.append(f'<circle cx="{_n(bx)}" cy="{_n(top)}" r="9" fill="{MUTED}"/>'
                     f'<text x="{_n(bx)}" y="{_n(top + 4.5)}" text-anchor="middle" font-size="12" font-weight="bold" fill="{PAPER}">?</text>')
        ext[2], ext[1] = max(ext[2], bx + 10), min(ext[1], top - 10)
    if dis:
        bx = x - (w / 4 if t == "decision" else w / 2 - 6)
        parts.append(f'<polygon points="{_n(bx)},{_n(top - 11)} {_n(bx + 11)},{_n(top + 8)} {_n(bx - 11)},{_n(top + 8)}" fill="{ORANGE}"/>'
                     f'<text x="{_n(bx)}" y="{_n(top + 6.5)}" text-anchor="middle" font-size="12" font-weight="bold" fill="{PAPER}">!</text>')
        ext[0], ext[1] = min(ext[0], bx - 12), min(ext[1], top - 12)
    parts.append("</g>")
    cv.nodes.append("".join(parts))
    cv.ext(*ext)


def _edge_style(l):
    st, dis = l["state"], l["disputed"]
    color = ORANGE if (st == "proposed" or dis) else MUTED if st == "unknown" else INK
    key = "o" if color == ORANGE else "m" if color == MUTED else "i"
    dash = {"proposed": "6 4", "assumed": "2 3"}.get(st)
    return color, key, dash, 2.4 if dis else 1.6


def _edge_label(l):
    return _join(l["label"], _words(l["state"], l["disputed"], True))


def _draw_path(cv, pts, l, uid):
    color, key, dash, sw = _edge_style(l)
    d = "M" + " L".join(f"{_n(x)},{_n(y)}" for x, y in pts)
    mk = f"{uid}{'b' if l['async'] else 'a'}{key}"
    cv.edges.append(f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"' + (f' stroke-dasharray="{dash}"' if dash else "")
                    + f' marker-end="url(#{mk})"/>')
    for x, y in pts:
        cv.ext(x, y, x, y)


def _draw_label(cv, text, x, y, anchor="middle", maxc=18):
    """A link label on a paper-coloured plate, so a line behind it never makes it hard to read."""
    lines = _wrap(text, maxc, 4)
    tw = max(len(s) for s in lines) * CW12
    th = len(lines) * LH12
    px = x - tw / 2 if anchor == "middle" else x
    cv.labels.append(f'<rect x="{_n(px - 4)}" y="{_n(y - th / 2 - 2)}" width="{_n(tw + 8)}" height="{_n(th + 4)}" rx="3" fill="{PAPER}" fill-opacity="0.94"/>'
                     + _text(x, y, lines, LH12, 12, anchor=anchor))
    cv.ext(px - 4, y - th / 2 - 2, px + tw + 4, y + th / 2 + 2)


def _straight(cv, A, B, l, uid, shift=0.0):
    """A line between two nodes, clipped to both outlines; shift moves it sideways so a reverse pair stays apart."""
    dx, dy = B["x"] - A["x"], B["y"] - A["y"]
    ln = math.hypot(dx, dy) or 1.0
    sx, sy = -dy / ln * shift, dx / ln * shift

    lo, hi = 0.0, 1.0                                  # last t still inside the source
    for _ in range(30):
        mid = (lo + hi) / 2
        if _inside(A, sx + dx * mid, sy + dy * mid):
            lo = mid
        else:
            hi = mid
    ta = lo
    # then walk back from the target centre
    lo, hi = 0.0, 1.0
    for _ in range(30):
        mid = (lo + hi) / 2
        if _inside(B, sx - dx * mid, sy - dy * mid):
            lo = mid
        else:
            hi = mid
    tb = 1 - lo
    if tb <= ta:
        ta, tb = 0.0, 1.0
    p0 = (A["x"] + sx + dx * ta, A["y"] + sy + dy * ta)
    p1 = (A["x"] + sx + dx * tb, A["y"] + sy + dy * tb)
    _draw_path(cv, [p0, p1], l, uid)
    text = _edge_label(l)
    if text:
        f = 0.5 if not shift else 0.3     # a reverse pair keeps its two labels apart
        _draw_label(cv, text, p0[0] + (p1[0] - p0[0]) * f, p0[1] + (p1[1] - p0[1]) * f)


# ---------------------------------------------------------------- flow layout

def _layering(n, edges):
    """Layer per node by longest path from the nodes nobody points at; edges closing a cycle are set aside."""
    adj = [[] for _ in range(n)]
    for k, (a, b) in enumerate(edges):
        adj[a].append((b, k))
    indeg = [0] * n
    for a, b in edges:
        indeg[b] += 1
    roots = [i for i in range(n) if indeg[i] == 0]
    state, back = [0] * n, set()
    for r in roots + list(range(n)):
        if state[r]:
            continue
        state[r] = 1
        stack = [(r, 0)]
        while stack:
            v, i = stack[-1]
            if i < len(adj[v]):
                stack[-1] = (v, i + 1)
                w, k = adj[v][i]
                if state[w] == 1:
                    back.add(k)
                elif state[w] == 0:
                    state[w] = 1
                    stack.append((w, 0))
            else:
                state[v] = 2
                stack.pop()
    dag = [(a, b, k) for k, (a, b) in enumerate(edges) if k not in back]
    din = [0] * n
    for a, b, _ in dag:
        din[b] += 1
    layer, queue = [0] * n, [i for i in range(n) if din[i] == 0]
    out = {i: [] for i in range(n)}
    for a, b, _ in dag:
        out[a].append(b)
    while queue:
        v = queue.pop(0)
        for w in out[v]:
            layer[w] = max(layer[w], layer[v] + 1)
            din[w] -= 1
            if din[w] == 0:
                queue.append(w)
    return layer, back


def _flow(cv, els, links, direction, uid):
    n = len(els)
    lr = direction == "LR"
    nodes = [_node_size(e) for e in els]
    edges = [(l["a"], l["b"]) for l in links]
    layer, back = _layering(n, edges)
    nl = max(layer) + 1
    rows = [[i for i in range(n) if layer[i] == L] for L in range(nl)]
    pos = {i: k for L in rows for k, i in enumerate(L)}
    for L in range(1, nl):
        preds = {i: [pos[a] for k, (a, b) in enumerate(edges) if b == i and k not in back and layer[a] < L] for i in rows[L]}
        rows[L].sort(key=lambda i: (sum(preds[i]) / len(preds[i]) if preds[i] else pos[i], i))
        for k, i in enumerate(rows[L]):
            pos[i] = k
    ms = [nd["w"] if lr else nd["h"] for nd in nodes]      # size along the layers
    cs = [nd["h"] if lr else nd["w"] for nd in nodes]      # size across them
    cgap = 26 if lr else 36
    lmain = [max(ms[i] for i in rows[L]) for L in range(nl)]
    lcross = [sum(cs[i] for i in r) + cgap * (len(r) - 1) for r in rows]
    gap = [40.0] + [64.0 if not lr else 90.0] * (nl - 1) + [40.0]
    for k, l in enumerate(links):
        a, b = l["a"], l["b"]
        text = _edge_label(l)
        if k in back or a == b or layer[b] - layer[a] != 1 or not text:
            continue
        lines = _wrap(text, 18, 4)
        need = max(len(s) for s in lines) * CW12 + 44 if lr else len(lines) * LH12 + 44
        gap[layer[b]] = max(gap[layer[b]], need)
    top, mc = [], []
    m = 0.0
    for L in range(nl):
        top.append(m)
        mc.append(m + lmain[L] / 2)
        m += lmain[L] + gap[L + 1]
    maxc = max(lcross)
    for L in range(nl):
        c = (maxc - lcross[L]) / 2
        for i in rows[L]:
            cc = c + cs[i] / 2
            nodes[i]["x"], nodes[i]["y"] = (mc[L], cc) if lr else (cc, mc[L])
            c += cs[i] + cgap
    for nd in nodes:
        _draw_node(cv, nd)

    def xy(mv, cv_):
        return (mv, cv_) if lr else (cv_, mv)

    def edge_m(i, dc, side):
        """Position along the layers of node i's outline, at cross offset dc from its centre; side -1 is the near edge."""
        half = ms[i] / 2
        nd = nodes[i]
        if nd["el"]["type"] == "decision":
            half *= max(0.0, 1 - abs(dc) / (cs[i] / 2))
        return (mc[layer[i]]) + side * half

    lane, rev = maxc + 30, {(b, a) for a, b in edges}
    for k, l in enumerate(links):
        a, b = l["a"], l["b"]
        A, B = nodes[a], nodes[b]
        text = _edge_label(l)
        if a == b:
            x1 = A["x"] + A["w"] / 2
            pts = [(x1, A["y"] - 8), (x1 + 28, A["y"] - 8), (x1 + 28, A["y"] + 8), (x1, A["y"] + 8)]
            _draw_path(cv, pts, l, uid)
            if text:
                _draw_label(cv, text, x1 + 34, A["y"], "start")
        elif k in back or layer[b] - layer[a] > 1:
            ca = (A["y"] if lr else A["x"]) + 0.3 * cs[a]
            cb = (B["y"] if lr else B["x"]) + 0.3 * cs[b]
            y0 = top[layer[a]] + lmain[layer[a]] + gap[layer[a] + 1] / 2
            y1 = top[layer[b]] - gap[layer[b]] / 2
            pts_abs = [(edge_m(a, 0.3 * cs[a], 1), ca), (y0, ca), (y0, lane), (y1, lane), (y1, cb), (edge_m(b, 0.3 * cs[b], -1), cb)]
            _draw_path(cv, [xy(*p) for p in pts_abs], l, uid)
            adv = 24
            if text:
                lines = _wrap(text, 18, 4)
                mid = (y0 + y1) / 2
                if lr:
                    _draw_label(cv, text, mid, lane)
                    adv += len(lines) * LH12
                else:
                    _draw_label(cv, text, lane + 8, mid, "start")
                    adv += max(len(s) for s in lines) * CW12 + 12
            lane += adv
        else:
            _straight(cv, A, B, l, uid, 9.0 if (b, a) in {(x, y) for x, y in edges} else 0.0)
    return nodes


# ---------------------------------------------------------------- context layout

def _context(cv, els, links, uid):
    nodes = [_node_size(e) for e in els]
    n = len(nodes)
    mw, mh = max(nd["w"] for nd in nodes), max(nd["h"] for nd in nodes)
    if n <= 10:
        deg = [0] * n
        for l in links:
            deg[l["a"]] += 1
            deg[l["b"]] += 1
        hub = max(range(n), key=lambda i: (deg[i], -i)) if n >= 4 and max(deg) * 2 >= n else None
        ring = [i for i in range(n) if i != hub]
        m = len(ring)
        if hub is not None:
            nodes[hub]["x"] = nodes[hub]["y"] = 0.0
        if m == 1 and hub is None:
            nodes[0]["x"] = nodes[0]["y"] = 0.0
        elif m:
            s = math.sin(math.pi / m) if m > 1 else 1.0
            rx, ry = (mw + 70) / (2 * s), (mh + 60) / (2 * s)
            if hub is not None:
                rx, ry = max(rx, mw + 70), max(ry, mh + 120)
            rx, ry = max(rx, ry * 1.1), max(ry, 90.0)
            start = math.pi if m == 2 and hub is None else -math.pi / 2
            for k, i in enumerate(ring):
                a = start + 2 * math.pi * k / m
                nodes[i]["x"], nodes[i]["y"] = rx * math.cos(a), ry * math.sin(a)
    else:
        cols = math.ceil(math.sqrt(n * 1.5))
        for k, nd in enumerate(nodes):
            nd["x"], nd["y"] = (k % cols) * (mw + 90), (k // cols) * (mh + 80)
    for nd in nodes:
        _draw_node(cv, nd)
    pairs = {(l["a"], l["b"]) for l in links}
    for l in links:
        a, b = l["a"], l["b"]
        if a == b:
            A = nodes[a]
            x1 = A["x"] + A["w"] / 2
            _draw_path(cv, [(x1, A["y"] - 8), (x1 + 28, A["y"] - 8), (x1 + 28, A["y"] + 8), (x1, A["y"] + 8)], l, uid)
            if _edge_label(l):
                _draw_label(cv, _edge_label(l), x1 + 34, A["y"], "start")
        else:
            _straight(cv, nodes[a], nodes[b], l, uid, 12.0 if (b, a) in pairs else 0.0)


# ---------------------------------------------------------------- sequence layout

def _sequence(cv, els, links, uid):
    nodes = [_node_size(e) for e in els]
    for nd in nodes:
        nd["lines"] = _wrap(_join(nd["el"]["label"], _words(nd["el"]["state"], nd["el"]["disputed"], False)), 18)
        nd["w"] = max(96, max(len(s) for s in nd["lines"]) * CW + 28)
        nd["h"] = len(nd["lines"]) * LH + 20
    H = max([nd["h"] for nd in nodes] + [38])
    x = 0.0
    for k, nd in enumerate(nodes):
        if k:
            x += max(170.0, (nodes[k - 1]["w"] + nd["w"]) / 2 + 40)
        nd["x"], nd["y"], nd["h"] = x, H / 2, H
    y = H + 22
    rows = []
    for l in links:
        A, B = nodes[l["a"]], nodes[l["b"]]
        text = _edge_label(l) or "…"
        if A is B:
            lines = _wrap(text, 20, 4)
            rows.append((l, A, B, lines, y))
            y += max(len(lines) * LH12, 28) + 22
        else:
            span = abs(B["x"] - A["x"])
            lines = _wrap(text, max(12, int((span - 16) / CW12)), 4)
            rows.append((l, A, B, lines, y))
            y += len(lines) * LH12 + 30
    bottom = y + 6
    life = []
    for nd in nodes:
        life.append(f'<line x1="{_n(nd["x"])}" y1="{_n(H)}" x2="{_n(nd["x"])}" y2="{_n(bottom)}" stroke="{MUTED}" stroke-width="1" stroke-dasharray="3 5"/>')
    cv.edges.append("".join(life))
    cv.ext(nodes[0]["x"], bottom, nodes[-1]["x"], bottom)
    for nd in nodes:
        _draw_node(cv, nd)
    for l, A, B, lines, top in rows:
        lh = len(lines) * LH12
        if A is B:
            ay = top + 6
            pts = [(A["x"], ay), (A["x"] + 36, ay), (A["x"] + 36, ay + 20), (A["x"], ay + 20)]
            _draw_path(cv, pts, l, uid)
            tw = max(len(s) for s in lines) * CW12
            ty = ay + 10
            cv.labels.append(f'<rect x="{_n(A["x"] + 40)}" y="{_n(ty - lh / 2 - 2)}" width="{_n(tw + 8)}" height="{_n(lh + 4)}" rx="3" fill="{PAPER}" fill-opacity="0.94"/>'
                             + _text(A["x"] + 44, ty, lines, LH12, 12, anchor="start"))
            cv.ext(A["x"], ay, A["x"] + 48 + tw, ay + 20)
        else:
            ay = top + lh + 8
            _draw_path(cv, [(A["x"], ay), (B["x"], ay)], l, uid)
            tw = max(len(s) for s in lines) * CW12
            cx = (A["x"] + B["x"]) / 2
            cv.labels.append(f'<rect x="{_n(cx - tw / 2 - 4)}" y="{_n(top - 2)}" width="{_n(tw + 8)}" height="{_n(lh + 4)}" rx="3" fill="{PAPER}" fill-opacity="0.94"/>'
                             + _text(cx, top + lh / 2, lines, LH12, 12))
            cv.ext(cx - tw / 2 - 4, top - 2, cx + tw / 2 + 4, ay)


# ---------------------------------------------------------------- SVG entry point

def _desc(kind, els, links):
    names = [e["label"] for e in els[:25]]
    parts = [f"{kind.capitalize()} diagram with {len(els)} elements and {len(links)} links."]
    if names:
        parts.append("Elements: " + "; ".join(names) + ".")
    steps = []
    for l in links[:25]:
        s = f"{els[l['a']]['label']} to {els[l['b']]['label']}"
        if l["label"]:
            s += f" ({l['label']})"
        if l["state"] != "current":
            s += f", {l['state']}"
        if l["disputed"]:
            s += ", disputed"
        steps.append(s)
    if steps:
        parts.append("Links: " + "; ".join(steps) + ".")
    return " ".join(parts)


def svg(spec):
    """The diagram as one line of SVG (no blank lines, no script, no external resources)."""
    spec = spec if isinstance(spec, dict) else {}
    els, links = _read(spec)
    kind = _kind(spec)
    title = _title(spec)
    uid = "d" + format(zlib.crc32(json.dumps(spec, sort_keys=True, default=str).encode("utf-8")), "x")
    cv = _Canvas()
    if els:
        if kind == "sequence":
            _sequence(cv, els, links, uid)
        elif kind == "context":
            _context(cv, els, links, uid)
        else:
            _flow(cv, els, links, "LR" if spec.get("direction") == "LR" else "TD", uid)
    else:
        cv.labels.append(_text(110, 20, ["No elements yet"], LH, 13, fill=MUTED))
        cv.ext(0, 0, 220, 40)
    return cv.finish(title, _desc(kind, els, links), uid)
