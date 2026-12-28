"""Turn a finished Mantis Markdown page into an editable Word file or slide deck, locally. No network, no AI, no skill.

    python tools/export.py docx <page.md> [-o out.docx] [--force]
    python tools/export.py pptx <page.md> [-o out.pptx] [--template deck.pptx [--layout NAME]] [--force]

The page stays the source of truth: edit the Markdown, export again. A Word file carries the headings, paragraphs,
bullets, numbered steps, tables and bold or italic text. A deck makes the H1 the title slide and each H2 one slide
(the kickoff template's rule), with tables as real tables. It reports slides too dense to read and anything that
should not leave Mantis (Mantis IDs, repo paths, unfilled template placeholders); fix those in the page and export again.
Default output is mantis/outputs/files/<YYYY-MM>/<page name>.docx or .pptx; an existing file is never overwritten without --force.
--template takes a .pptx whose master supplies the background, logo and theme: every slide uses its layout named by --layout
(default Blank) and the content is drawn on top. Without it a plain 16:9 deck in the Mantis house style is made.
Needs: python-docx (Word), python-pptx (decks). Images and diagrams are not carried; they are listed so none is lost silently.
"""
import sys; sys.dont_write_bytecode = True
import noconsole; noconsole.install()
import re
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUTDIR = ROOT / "mantis" / "outputs" / "files"   # one folder per month below it: nothing loose at the top of outputs/
LEAK = re.compile(r"\b(MANTIS-[A-Z]+-\d+|IMP-\d+|AD-\d+)\b|(?:^|[\s(`])(?:mantis|docs|tools)/[\w./-]+")
PLACEHOLDER = re.compile(r"<[A-Za-z][^<>\n]{2,60}>")
INLINE = re.compile(r"(\*\*[^*]+\*\*|\*[^*\s][^*]*\*|`[^`]+`|\[[^\]]+\]\([^)]+\))")


def strip_front_matter(text):
    m = re.match(r"---\r?\n(.*?)\r?\n---\r?\n", text, re.S)
    meta = {}
    if m:
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            meta[k.strip()] = v.split("#")[0].strip().strip('"')
        text = text[m.end():]
    return meta, text


def parse(text):
    """Markdown to blocks: ('h', level, text) ('p', text) ('li', depth, ordered, text) ('table', rows) ('img', alt)."""
    text = re.sub(r"<!--\s*slide:(.*?)-->", lambda m: "\n@@slide:" + " ".join(m.group(1).split()) + "@@\n", text, flags=re.S)
    text = re.sub(r"<!--.*?-->", "", text, flags=re.S)
    blocks, para, rows = [], [], []

    def flush():
        nonlocal para, rows
        if para:
            blocks.append(("p", " ".join(para))); para = []
        if rows:
            blocks.append(("table", rows)); rows = []
    for raw in text.splitlines():
        line = raw.rstrip()
        s = line.strip()
        if not s:
            flush(); continue
        if s.startswith("|"):
            if para:
                flush()
            cells = [c.strip() for c in s.strip("|").split("|")]
            if not all(re.fullmatch(r":?-{2,}:?", c) for c in cells if c) or not any(cells):
                rows.append(cells)
            continue
        flush()
        m = re.fullmatch(r"@@slide:(.*)@@", s)
        if m:
            blocks.append(("slide", {k.strip().lower(): v.strip() for k, _, v in (kv.partition("=") for kv in m.group(1).split(" | ")) if v})); continue
        m = re.match(r"(#{1,3})\s+(.*)", s)
        if m:
            blocks.append(("h", len(m.group(1)), m.group(2))); continue
        if re.fullmatch(r"-{3,}|\*{3,}", s):
            continue
        im = re.fullmatch(r"!\[([^\]]*)\]\([^)]*\)", s)
        if im:
            blocks.append(("img", im.group(1) or "image")); continue
        m = re.match(r"(\s*)([-*]|\d+\.)\s+(.*)", line)
        if m:
            blocks.append(("li", len(m.group(1).replace("\t", "  ")) // 2, m.group(2)[0].isdigit(), m.group(3))); continue
        para.append(s.lstrip("> ").strip() if s.startswith(">") else s)
    flush()
    return blocks


def runs(text):
    """Inline Markdown to [(text, bold, italic)]. Links keep their address in brackets after the words."""
    out = []
    for part in INLINE.split(text):
        if not part:
            continue
        if part.startswith("**") and part.endswith("**") and len(part) > 4:
            out.append((part[2:-2], True, False))
        elif part.startswith("`") and part.endswith("`") and len(part) > 2:
            out.append((part[1:-1], False, False))
        elif part.startswith("*") and part.endswith("*") and len(part) > 2:
            out.append((part[1:-1], False, True))
        elif part.startswith("[") and "](" in part:
            label, _, url = part[1:-1].partition("](")
            out.append((f"{label} ({url})" if url.startswith("http") else label, False, False))
        else:
            out.append((part, False, False))
    return out


def plain(text):
    return "".join(t for t, _, _ in runs(text))


def warnings_for(blocks, text):
    warn = []
    for m in sorted({m.group(0).strip(" (`") for m in LEAK.finditer(text)})[:8]:
        warn.append(f"leaves Mantis: '{m}' (outputs are pasted where IDs and repo paths mean nothing)")
    for m in sorted(set(PLACEHOLDER.findall(text)))[:8]:
        warn.append(f"unfilled placeholder {m}")
    for b in blocks:
        if b[0] == "img":
            warn.append(f"image not carried: {b[1]} (add it by hand)")
    return warn


# ---------- Word ----------
def to_docx(blocks, meta, path, stamp=""):
    from docx import Document
    doc = Document()
    if stamp:
        doc.core_properties.comments = stamp
        doc.sections[0].footer.paragraphs[0].text = stamp
    if meta.get("title"):
        doc.core_properties.title = meta["title"]

    def fill(par, text, bold_all=False):
        for t, b, i in runs(text):
            r = par.add_run(t)
            r.bold = b or bold_all or None
            r.italic = i or None
    for b in blocks:
        if b[0] == "h":
            if b[1] == 1:
                doc.add_heading(plain(b[2]), 0)
            else:
                doc.add_heading(plain(b[2]), b[1] - 1)
        elif b[0] == "p":
            fill(doc.add_paragraph(), b[1])
        elif b[0] == "li":
            style = "List Number" if b[2] else "List Bullet"
            if b[1] and not b[2]:
                style = "List Bullet 2"
            fill(doc.add_paragraph(style=style), b[3])
        elif b[0] == "table":
            rows = b[1]
            width = max(len(r) for r in rows)
            t = doc.add_table(rows=len(rows), cols=width)
            t.style = "Table Grid"
            for ri, row in enumerate(rows):
                for ci in range(width):
                    cell = t.cell(ri, ci)
                    cell.text = ""
                    fill(cell.paragraphs[0], row[ci] if ci < len(row) else "", bold_all=(ri == 0))
            doc.add_paragraph()
        elif b[0] == "img":
            doc.add_paragraph(f"[image: {b[1]}]").italic = True
    doc.save(path)


# ---------- PowerPoint ----------
# House style, taken from the approved company-style kickoff deck: Cambria headings in deep green, Calibri text, pale green cards, green accent.
GREEN, ACCENT, CARD, INK, GREY = "0A3D1A", "008200", "EDF4EA", "1F2A24", "6B7770"
LAYOUTS = ("bullets", "statement", "cards", "flow", "table")


def directive(blocks):
    """The slide plan the writer put under a heading: <!-- slide: layout=cards | subtitle=... | notes=... -->."""
    d = {}
    for b in blocks:
        if b[0] == "slide":
            d.update(b[1])
    return d


def split_slides(blocks):
    """(title, intro_blocks, [(title, blocks)]): H1 is the cover, each H2 one slide."""
    title, intro, slides, cur = "", [], [], None
    for b in blocks:
        if b[0] == "h" and b[1] == 1 and not title:
            title = plain(b[2])
        elif b[0] == "h" and b[1] == 2:
            cur = (re.sub(r"^\d+\.\s+", "", plain(b[2])), []); slides.append(cur)
        elif cur is None:
            intro.append(b)
        else:
            cur[1].append(b)
    return title, intro, slides


def lead_split(text):
    """'**Lead:** body' or 'Lead: body' -> (lead, body); otherwise ('', text)."""
    t = text.strip()
    m = re.match(r"\*\*(.+?)\*\*[:.]?\s*(.*)", t)
    if m:
        return m.group(1).rstrip(":"), m.group(2)
    m = re.match(r"([^:]{2,40}):\s+(.*)", t)
    if m and len(m.group(1).split()) <= 6:
        return m.group(1), m.group(2)
    return "", t


def infer_layout(items, paras, tables):
    if tables and not items:
        return "table"
    if len(items) + len(paras) == 1 and "→" in (items + paras)[0]:
        return "flow"
    if len(items) >= 3 and sum(1 for t in items if lead_split(t)[0]) >= len(items) - 1:
        return "cards"
    if not items and len(paras) == 1 and len(plain(paras[0])) <= 220:
        return "statement"
    return "bullets"


def set_notes(slide, text, warn):
    tf = slide.notes_slide.notes_text_frame   # None when a template has no notes page
    if tf is None:
        if "notes" not in " ".join(warn):
            warn.append("the template has no speaker-notes page; speaker notes and the export reminder were not added")
        return
    tf.text = text


def est_lines(text, size, width_in):
    return max(1, -(-len(plain(text)) // max(1, int(width_in * 72 / (size * 0.5)))))


def to_pptx(blocks, meta, path, template=None, stamp="", layout_name="blank"):
    """Build the deck from the page; returns (plan lines, warnings)."""
    from pptx import Presentation
    from pptx.dml.color import RGBColor
    from pptx.enum.shapes import MSO_SHAPE
    from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
    from pptx.oxml.xmlchemy import OxmlElement
    from pptx.util import Emu, Inches, Pt
    prs = Presentation(str(template)) if template else Presentation()
    warn, plan = [], []
    if template:
        for sid in list(prs.slides._sldIdLst):   # the template's own slides are samples, not content
            prs.part.drop_rel(sid.rId); prs.slides._sldIdLst.remove(sid)
        blank = next((l for l in prs.slide_layouts if l.name.strip().lower() == layout_name.lower()), None)
        if blank is None:
            names = ", ".join(l.name for l in prs.slide_layouts if len(l.placeholders) <= 1)
            raise SystemExit(f"The template has no layout named '{layout_name}'. Layouts with no text boxes to fill: {names}")
        if abs(Emu(prs.slide_width).inches - 13.333) > 0.05:
            warn.append("the template is not 16:9 widescreen; shapes are placed for 13.33 x 7.5 inches, check every slide")
    else:
        prs.slide_width, prs.slide_height = Inches(13.333), Inches(7.5)
        blank = prs.slide_layouts[6]
    rgb = lambda h: RGBColor.from_string(h)

    def box(s, x, y, w, h, fill=None, shape=MSO_SHAPE.RECTANGLE):
        sh = s.shapes.add_shape(shape, Inches(x), Inches(y), Inches(w), Inches(h))
        sh.line.fill.background(); sh.shadow.inherit = False
        if fill:
            sh.fill.solid(); sh.fill.fore_color.rgb = rgb(fill)
        else:
            sh.fill.background()
        if shape == MSO_SHAPE.ROUNDED_RECTANGLE:
            sh.adjustments[0] = 0.06
        return sh

    def text(s, x, y, w, h, items, size=18, color=INK, font="Calibri", bold=False, italic=False, align=None, anchor=MSO_ANCHOR.TOP, bullet=False, gap=6, shape=None):
        """items: str or list of str (Markdown inline). Writes into `shape` if given, else a new text box."""
        tb = shape or s.shapes.add_textbox(Inches(x), Inches(y), Inches(w), Inches(h))
        tf = tb.text_frame; tf.word_wrap = True; tf.vertical_anchor = anchor
        tf.margin_left = tf.margin_right = Inches(0.05); tf.margin_top = tf.margin_bottom = Inches(0.03)
        for k, it in enumerate([items] if isinstance(items, str) else items):
            p = tf.paragraphs[0] if k == 0 else tf.add_paragraph()
            if align:
                p.alignment = align
            if k:
                p.space_before = Pt(gap)
            for t, b, i in runs(it):
                r = p.add_run(); r.text = t
                r.font.size = Pt(size); r.font.name = font; r.font.color.rgb = rgb(color)
                r.font.bold = bold or b or None; r.font.italic = italic or i or None
            if bullet:
                pPr = p._p.get_or_add_pPr()
                pPr.set("marL", str(Inches(0.3))); pPr.set("indent", str(-Inches(0.3)))
                bu = OxmlElement("a:buChar"); bu.set("char", "•"); pPr.append(bu)
        return tb

    def head(s, title, sub):
        size = 32 if len(title) <= 55 else 28 if len(title) <= 80 else 24
        if len(title) > 110:
            warn.append(f"slide '{title[:40]}...': the title is over 110 characters; a message should fit one or two lines")
        text(s, 0.5, 0.35, 12.33, 1.0, title, size=size, color=GREEN, font="Cambria", bold=True, anchor=MSO_ANCHOR.MIDDLE)
        if sub:
            text(s, 0.5, 1.4, 12.33, 0.4, sub, size=16, color=GREY)
        return 2.0 if sub else 1.65

    # cover
    title, intro, slides = split_slides(blocks)
    s = prs.slides.add_slide(blank)
    box(s, 0.5, 2.6, 0.12, 1.5, ACCENT)
    text(s, 0.85, 2.5, 11.5, 1.2, title or meta.get("title", ""), size=40, color=GREEN, font="Cambria", bold=True, anchor=MSO_ANCHOR.MIDDLE)
    sub = [b[1] if b[0] == "p" else b[3] for b in intro if b[0] in ("p", "li")]
    if sub:
        text(s, 0.85, 3.75, 11.5, 0.8, sub, size=18, color=GREY)
    plan.append(f" 1  cover      {title}")
    set_notes(s, stamp, warn)

    for n, (name, content) in enumerate(slides, start=2):
        d = directive(content)
        items = [b[3] for b in content if b[0] == "li"]
        paras = [b[1] for b in content if b[0] == "p"]
        tables = [b[1] for b in content if b[0] == "table"]
        heads = [plain(b[2]) for b in content if b[0] == "h"]
        notes_ = d.get("notes", "")
        foot = [p for p in paras if re.fullmatch(r"\*[^*].*[^*]\*", p.strip())]
        paras = [p for p in paras if p not in foot]
        lay = d.get("layout", "").lower()
        how = "planned"
        if lay not in LAYOUTS:
            if lay:
                warn.append(f"slide '{name}': unknown layout '{lay}' (use {', '.join(LAYOUTS)}); inferred instead")
            lay, how = infer_layout(items, paras, tables), "inferred"
        if how == "inferred":
            warn.append(f"slide '{name}': no slide plan, layout inferred as {lay}; add <!-- slide: layout=... --> under the heading to choose")
        if len(name.split()) <= 3 and "subtitle" not in d and how == "inferred":
            warn.append(f"slide '{name}': the title looks like a label; a slide title should state the message")
        plan.append(f"{n:>2}  {lay:<10}  {name}")
        s = prs.slides.add_slide(blank)
        y = head(s, name, d.get("subtitle", ""))
        bottom = 6.4 if foot else 7.0
        if heads:
            items = [f"**{h}**" for h in heads] + items
        if lay == "statement":
            say = (paras or items or [""])[0]
            rest = (paras[1:] + items) if paras else items[1:]
            box(s, 0.5, y + 0.3, 0.12, 2.2, ACCENT)
            text(s, 0.85, y + 0.2, 11.5, 2.4, say, size=30 if len(plain(say)) <= 120 else 26, color=GREEN, font="Cambria", bold=True, anchor=MSO_ANCHOR.MIDDLE)
            y += 2.9
            if rest:
                text(s, 0.85, y, 11.5, bottom - y, rest, size=18, bullet=len(rest) > 1 or bool(items))
        elif lay == "cards":
            src = items or paras
            k = len(src)
            cols = 3 if k in (3, 5, 6, 9) or k > 6 else 2 if k in (2, 4) else 1
            rows_n = -(-k // cols)
            if paras and items:
                text(s, 0.5, y, 12.33, 0.6, paras[0], size=18); y += 0.7
            gap = 0.25
            w, h = (12.33 - gap * (cols - 1)) / cols, min(2.6, (bottom - y - gap * (rows_n - 1)) / rows_n)
            for i, it in enumerate(src):
                cx, cy = 0.5 + (i % cols) * (w + gap), y + (i // cols) * (h + gap)
                box(s, cx, cy, w, h, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
                c = box(s, cx + 0.2, cy + 0.2, 0.46, 0.46, ACCENT, MSO_SHAPE.OVAL)
                text(s, 0, 0, 0, 0, str(i + 1), size=14, color="FFFFFF", bold=True, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, shape=c)
                lead, body = lead_split(it)
                body = body[:1].upper() + body[1:]
                tw = w - 1.0
                bsize = 16 if est_lines(body, 16, tw) * 0.27 + (0.35 if lead else 0) < h - 0.3 else 14
                if est_lines(body, bsize, tw) * 0.25 + (0.35 if lead else 0) > h - 0.25:
                    warn.append(f"slide '{name}': card {i + 1} text is too long for its card; shorten it")
                text(s, cx + 0.8, cy + 0.15, tw, h - 0.25, ([f"**{lead}**"] if lead else []) + ([body] if body else []), size=bsize, gap=2)
        elif lay == "flow":
            steps = [t.strip() for t in re.split(r"→|->", (items + paras)[0])] if len(items + paras) == 1 else (items or paras)
            steps = [t for t in steps if t]
            per = min(5, len(steps))
            rows_n = -(-len(steps) // per)
            ag = 0.45
            w = (12.33 - ag * (per - 1)) / per
            h = 1.5
            for i, st in enumerate(steps):
                cx, cy = 0.5 + (i % per) * (w + ag), y + 0.3 + (i // per) * (h + 0.5)
                b = box(s, cx, cy, w, h, CARD, MSO_SHAPE.ROUNDED_RECTANGLE)
                text(s, 0, 0, 0, 0, st, size=16 if len(st) < 60 else 14, bold=True, color=GREEN, align=PP_ALIGN.CENTER, anchor=MSO_ANCHOR.MIDDLE, shape=b)
                if i % per < per - 1 and i < len(steps) - 1:
                    box(s, cx + w + 0.07, cy + h / 2 - 0.15, ag - 0.14, 0.3, ACCENT, MSO_SHAPE.RIGHT_ARROW)
            y += 0.3 + rows_n * (h + 0.5)
            extra = (paras if items else paras[1:]) if len(items + paras) > 1 else []
            if extra:
                text(s, 0.5, y, 12.33, bottom - y, extra, size=18)
        else:   # bullets (and the text above a table)
            body = paras + items
            if body:
                size = 24 if len(body) <= 4 else 20 if len(body) <= 7 else 17
                lines = sum(est_lines(t, size, 12.0) for t in body)
                need = lines * size * 1.45 / 72 + 0.1 * len(body)
                h = min(need, bottom - y - (2.0 if tables else 0))
                text(s, 0.5, y, 12.33, max(h, 0.5), body, size=size, bullet=bool(items) and not paras)
                y += h + 0.2
        for rows in tables:
            width = max(len(r) for r in rows)
            fs = 15 if len(rows) <= 6 else 13
            heights = [max(est_lines(c, fs, 12.33 / width - 0.2) for c in r + [""] * (width - len(r))) * fs * 1.3 / 72 + 0.18 for r in rows]
            if y + sum(heights) > bottom + 0.05:
                warn.append(f"slide '{name}': the table runs off the slide ({len(rows)} rows); split it or cut rows")
            gt = s.shapes.add_table(len(rows), width, Inches(0.5), Inches(y), Inches(12.33), Inches(sum(heights)))
            tbl = gt.table
            tblPr = tbl._tbl.tblPr
            for a in ("bandRow", "firstRow"):
                tblPr.set(a, "0")
            for ri, row in enumerate(rows):
                tbl.rows[ri].height = Inches(heights[ri])
                for ci in range(width):
                    cell = tbl.cell(ri, ci)
                    cell.fill.solid(); cell.fill.fore_color.rgb = rgb(GREEN if ri == 0 else CARD if ri % 2 else "FFFFFF")
                    cell.vertical_anchor = MSO_ANCHOR.MIDDLE
                    tf = cell.text_frame; tf.word_wrap = True
                    for t, b, i in runs(row[ci] if ci < len(row) else ""):
                        r = tf.paragraphs[0].add_run(); r.text = t
                        r.font.size = Pt(fs); r.font.name = "Calibri"; r.font.bold = b or ri == 0 or None; r.font.italic = i or None
                        r.font.color.rgb = rgb("FFFFFF" if ri == 0 else INK)
            y += sum(heights) + 0.2
        if foot:
            text(s, 0.5, 6.6, 12.33, 0.7, [f.strip("*") for f in foot], size=13, color=GREY, italic=True)
        lines_total = len(items) + len(paras) + sum(len(t) for t in tables)
        chars = sum(len(plain(t)) for t in items + paras) + sum(len(c) for tb in tables for r in tb for c in r)
        if lay in ("bullets", "table") and (lines_total > 12 or chars > 750):
            warn.append(f"slide '{name}' is dense ({lines_total} lines or rows, {chars} characters): split it or cut")
        if notes_:
            set_notes(s, notes_, warn)
    prs.save(path)
    return plan, warn


def main(argv):
    if not argv or "--help" in argv or "-h" in argv or argv[0] not in ("docx", "pptx") or len(argv) < 2:
        print(__doc__)
        return 0 if (not argv or "--help" in argv or "-h" in argv) else 2
    kind, src = argv[0], Path(argv[1])
    opts = argv[2:]
    force = "--force" in opts

    def opt(name):
        return Path(opts[opts.index(name) + 1]) if name in opts and opts.index(name) + 1 < len(opts) else None
    out = opt("-o") or OUTDIR / date.today().strftime("%Y-%m") / (src.stem + "." + kind)
    template = opt("--template")
    if not src.is_file():
        print(f"No such page: {src}"); return 2
    if out.exists() and not force:
        print(f"{out} exists; nothing written. Use --force to replace it, or -o for another name."); return 2
    if template and not template.is_file():
        print(f"No such template: {template}"); return 2
    try:
        __import__("docx" if kind == "docx" else "pptx")
    except ImportError:
        print(f"python-{kind} is not installed (python -m pip install -r requirements.txt)."); return 2
    text = src.read_text(encoding="utf-8")
    meta, body = strip_front_matter(text)
    blocks = parse(body)
    out.parent.mkdir(parents=True, exist_ok=True)
    notes = warnings_for(blocks, body)
    stamp = f"Exported from {src.name} on {date.today().isoformat()}. Edits made in this file do not update the Mantis page; change the page and export again."
    plan = []
    if kind == "docx":
        to_docx(blocks, meta, out, stamp)
    else:
        plan, more = to_pptx(blocks, meta, out, template, stamp, str(opt("--layout") or "blank"))
        notes += more
    print(f"Wrote {out}" + (f" (status: {meta['status']})" if meta.get("status") else ""))
    if plan:
        print("Slides as built:")
        for line in plan:
            print("  " + line)
    for n in notes:
        print(f"  check: {n}")
    print(f"  WARNING: {stamp}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
