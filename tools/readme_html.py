"""Make docs/mantis-readme.html from README.md: one page, light and dark theme, a contents list, diagrams drawn offline.

    python tools/readme_html.py           rewrite docs/mantis-readme.html
    python tools/readme_html.py --check   exit 1 if the page is missing or was made from an older README.md

The page is generated, never edited by hand. It records a fingerprint of the README it was made from, so --check tells "older than
the README" by content, not by file dates (a git checkout resets dates). Mermaid diagrams are drawn in the browser by the library
bundled at tools/site_assets/vendor/mermaid.min.js; nothing is fetched from the network when the page is opened. If the library
cannot load, each diagram's source is shown instead. Colours come from tools/site_config/theme.json, so the page matches the site.
Uses the Markdown package already in requirements.txt.
"""
import hashlib
import html
import json
import re
import sys
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
README = ROOT / "README.md"
OUT = ROOT / "docs" / "mantis-readme.html"
THEME = ROOT / "tools" / "site_config" / "theme.json"
MERMAID = "../tools/site_assets/vendor/mermaid.min.js"   # relative to docs/
TOKENS = ("--bg", "--surface", "--surface-2", "--ink", "--ink-2", "--muted", "--line", "--accent-soft", "--accent-text", "--leaf")
STAMP = re.compile(r'<meta name="readme-sha256" content="([0-9a-f]{64})">')


def source():
    return README.read_text(encoding="utf-8").replace("\r\n", "\n")


def fingerprint(text=None):
    return hashlib.sha256((text if text is not None else source()).encode("utf-8")).hexdigest()


def _links(text):
    """README links are written from the repository root; the page lives in docs/."""
    def fix(m):
        target = m.group(2)
        if re.match(r"^(https?:|#|mailto:|data:)", target):
            return m.group(0)
        target = target[len("docs/"):] if target.startswith("docs/") else "../" + target
        return f"{m.group(1)}({target})"
    return re.sub(r"(\[[^\]]*\])\(([^)\s]+)\)", fix, text)


def _vars(mode):
    tok = json.loads(THEME.read_text(encoding="utf-8"))[mode]
    return ";".join(f"{k}:{tok[k]}" for k in TOKENS)


CSS = """
*{box-sizing:border-box}
:root{%(light)s;--font:"Segoe UI",system-ui,-apple-system,"Helvetica Neue",Arial,sans-serif;--mono:"IBM Plex Mono",ui-monospace,Consolas,monospace}
:root[data-theme=dark]{%(dark)s}
@media (prefers-color-scheme:dark){:root:not([data-theme=light]){%(dark)s}}
html{scroll-behavior:smooth;scroll-padding-top:4.5rem}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.65 var(--font)}
header{position:sticky;top:0;z-index:5;display:flex;align-items:center;gap:.75rem;padding:.6rem 1rem;background:var(--surface);border-bottom:1px solid var(--line)}
header b{font-size:1rem}header span{color:var(--muted);font-size:.85rem;flex:1}
button{font:inherit;color:var(--ink);background:var(--surface-2);border:1px solid var(--line);border-radius:999px;padding:.3rem .9rem;cursor:pointer}
button:focus-visible,a:focus-visible,summary:focus-visible{outline:2px solid var(--leaf);outline-offset:2px}
.wrap{display:grid;grid-template-columns:15rem minmax(0,1fr);gap:2rem;max-width:72rem;margin:0 auto;padding:1.5rem 1rem 4rem}
nav.toc{position:sticky;top:4.5rem;align-self:start;max-height:calc(100vh - 6rem);overflow:auto;font-size:.9rem}
nav.toc ul{list-style:none;margin:0;padding:0}nav.toc a{display:block;padding:.3rem .6rem;border-left:2px solid var(--line);color:var(--ink-2);text-decoration:none}
nav.toc a:hover,nav.toc a.on{border-color:var(--leaf);color:var(--accent-text);background:var(--accent-soft)}
nav.toc summary{display:none}
main{min-width:0}main>*:first-child{margin-top:0}
h1{font-size:2.2rem;line-height:1.2}h2{font-size:1.45rem;margin-top:2.6rem;padding-top:1.2rem;border-top:1px solid var(--line)}h3{font-size:1.1rem}
a{color:var(--accent-text)}
.hero{text-align:center}.hero h1{margin-bottom:.2rem}.hero h3{font-weight:400;color:var(--muted)}
img{max-width:100%;height:auto;border:1px solid var(--line);border-radius:10px}
sub{color:var(--muted)}
code{font-family:var(--mono);font-size:.88em;background:var(--surface);border:1px solid var(--line);border-radius:5px;padding:.05rem .3rem}
pre{background:var(--surface);border:1px solid var(--line);border-radius:10px;padding:.9rem 1rem;overflow:auto;line-height:1.45}pre code{border:0;padding:0;background:none}
pre.mermaid{background:var(--surface);text-align:center;white-space:pre;overflow-x:auto}
pre.mermaid[data-processed]{white-space:normal}pre.mermaid svg{max-width:100%;height:auto}
.table{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:.93rem}th,td{border:1px solid var(--line);padding:.45rem .65rem;text-align:left;vertical-align:top}th{background:var(--surface-2)}
blockquote{margin:1.2rem 0;padding:.2rem 1rem;border-left:4px solid var(--leaf);background:var(--accent-soft);border-radius:0 8px 8px 0}
hr{border:0;border-top:1px solid var(--line);margin:2rem 0}
.note{color:var(--muted);font-size:.85rem}
@media (max-width:820px){.wrap{display:block;padding-top:1rem}nav.toc{position:static;max-height:none;margin-bottom:1.5rem;border:1px solid var(--line);border-radius:10px;background:var(--surface);padding:.2rem .8rem}
nav.toc summary{display:block;padding:.6rem 0;cursor:pointer;font-weight:600}h1{font-size:1.7rem}header span{display:none}}
@media print{header,nav.toc{display:none}.wrap{display:block}}
"""

JS = """
(function(){
  var root=document.documentElement, KEY="mantis-theme", btn=document.getElementById("theme");
  var dark=function(){var t=root.dataset.theme;return t?t==="dark":matchMedia("(prefers-color-scheme:dark)").matches};
  try{var s=localStorage.getItem(KEY);if(s==="light"||s==="dark")root.dataset.theme=s}catch(e){}
  var css=function(n){return getComputedStyle(root).getPropertyValue(n).trim()};
  var blocks=[].slice.call(document.querySelectorAll("pre.mermaid")); blocks.forEach(function(b){b.dataset.src=b.textContent});
  function draw(){
    if(!window.mermaid){blocks.forEach(function(b){b.insertAdjacentHTML("beforebegin","<p class=note>The diagram library did not load, so the diagram source is shown instead.</p>")});return}
    mermaid.initialize({startOnLoad:false,securityLevel:"strict",theme:"base",themeVariables:{background:css("--surface"),primaryColor:css("--surface"),primaryTextColor:css("--ink"),primaryBorderColor:css("--leaf"),lineColor:css("--muted"),secondaryColor:css("--surface-2"),tertiaryColor:css("--surface-2"),clusterBkg:css("--surface-2"),edgeLabelBackground:css("--surface"),fontFamily:css("--font")}});
    blocks.forEach(function(b){b.removeAttribute("data-processed");b.textContent=b.dataset.src});
    mermaid.run({nodes:blocks});
  }
  function label(){btn.textContent=dark()?"Light theme":"Dark theme"}
  btn.addEventListener("click",function(){var next=dark()?"light":"dark";root.dataset.theme=next;try{localStorage.setItem(KEY,next)}catch(e){}label();draw()});
  label(); window.addEventListener("load",draw);
  var links=[].slice.call(document.querySelectorAll("nav.toc a")), heads=links.map(function(a){return document.getElementById(a.getAttribute("href").slice(1))});
  if("IntersectionObserver" in window){var io=new IntersectionObserver(function(es){es.forEach(function(e){if(e.isIntersecting){links.forEach(function(a){a.classList.toggle("on",a.getAttribute("href")==="#"+e.target.id)})}})},{rootMargin:"-10% 0px -80% 0px"});heads.forEach(function(h){h&&io.observe(h)})}
})();
"""


def build(text=None):
    import markdown
    text = text if text is not None else source()
    text = _links(text)
    text = re.sub(r"<!-- folder-tree:[^>]*-->\n?", "", text)
    text = text.replace('<div align="center">', '<div class="hero" markdown="1">')
    text = re.sub(r"```mermaid\n(.*?)```", lambda m: '\n\n<pre class="mermaid">' + html.escape(m.group(1)) + "</pre>\n\n", text, flags=re.S)
    md = markdown.Markdown(extensions=["fenced_code", "tables", "md_in_html", "toc", "sane_lists"], extension_configs={"toc": {"toc_depth": "2"}})
    body = md.convert(text)
    body = re.sub(r"<table>(.*?)</table>", r'<div class="table"><table>\1</table></div>', body, flags=re.S)
    items = "".join(f'<li><a href="#{t["id"]}">{html.escape(t["name"])}</a></li>' for t in md.toc_tokens[0]["children"]) if md.toc_tokens and md.toc_tokens[0]["children"] else ""
    toc = f'<nav class="toc" aria-label="Contents"><details open><summary>Contents</summary><ul>{items}</ul></details></nav>'
    css = CSS.replace("%(light)s", _vars("light")).replace("%(dark)s", _vars("dark"))
    return (f'<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">\n'
            f'<title>Mantis: README</title>\n<meta name="readme-sha256" content="{fingerprint(source())}">\n'
            f'<!-- Generated by python tools/readme_html.py from README.md. Do not edit: change README.md and run it again. -->\n'
            f'<style>{css}</style></head><body>\n<header><b>Mantis</b><span>README, as a web page (generated, read-only)</span><button id="theme" type="button">Dark theme</button></header>\n'
            f'<div class="wrap">{toc}<main>{body}</main></div>\n<script src="{MERMAID}"></script>\n<script>{JS}</script>\n</body></html>\n')


def stale():
    if not OUT.exists():
        return "docs/mantis-readme.html does not exist: run python tools/readme_html.py"
    m = STAMP.search(OUT.read_text(encoding="utf-8"))
    if not m or m.group(1) != fingerprint():
        return "docs/mantis-readme.html is older than README.md: run python tools/readme_html.py"
    return ""


def write():
    OUT.write_text(build(), encoding="utf-8", newline="\n")


def main(argv):
    if argv[:1] == ["--check"]:
        bad = stale()
        print("README page:", bad or "ok")
        return 1 if bad else 0
    write()
    print(f"Written {OUT.relative_to(ROOT).as_posix()} ({OUT.stat().st_size // 1024} KB) from README.md")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
