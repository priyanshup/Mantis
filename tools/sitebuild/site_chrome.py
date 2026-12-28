"""Page chrome both page shells share: head links, theme-colour meta tags and the theme switch (stdlib only; MANTIS-IMP-107).

The app page (sitebuild/site_app.py) and the detail pages (site_common.shell) each build their own header, but anything that appears in
both comes from here, so it is written once. Colours come from site_config/theme.json, never from this file.
"""
import functools
import html
import re
from pathlib import Path

import layout
import theme

FONTS = ("IBMPlexMono-400", "IBMPlexMono-500")


def head_links(base="", fonts=FONTS):
    """Meta theme colours, icons, the saved-theme script, font preloads and the shared chrome stylesheet's link target base."""
    t = theme.load()
    light, dark = t["light"]["--bg"], t["dark"]["--bg"]
    pre = "".join(f'<link rel="preload" href="{base}assets/fonts/{f}.woff2" as="font" type="font/woff2" crossorigin>' for f in fonts)
    return (f'<meta name="theme-color" content="{light}" media="(prefers-color-scheme: light)"><meta name="theme-color" content="{dark}" media="(prefers-color-scheme: dark)">'
            f'<link rel="icon" type="image/svg+xml" href="{base}assets/mark.svg?v=4"><link rel="icon" type="image/png" sizes="192x192" href="{base}assets/mark.png?v=4"><link rel="apple-touch-icon" href="{base}assets/mark.png?v=4">'
            '<script>try{var m=localStorage.getItem("mantis-theme");if(m==="light"||m==="dark")document.documentElement.dataset.theme=m;if(localStorage.getItem("mantis-nav")==="collapsed")document.documentElement.dataset.nav="collapsed"}catch(e){}try{var n=performance.getEntriesByType("navigation")[0];if(n&&n.type!=="navigate")document.documentElement.dataset.still="1"}catch(e){}</script>' + pre)


def stylesheets(base, page_css, header=True):
    """tokens, the shared header (unless the page still has the old one), the page's own stylesheet, then the shared chrome."""
    h = f'<link rel="stylesheet" href="{base}assets/header.css">' if header else ""
    return f'<link rel="stylesheet" href="{base}assets/tokens.css">{h}<link rel="stylesheet" href="{base}{page_css}"><link rel="stylesheet" href="{base}assets/chrome.css">'


ICON_DIR = Path(__file__).resolve().parent.parent / "site_assets" / "icons"   # Lucide (ISC licence): see icons/README.md for the source and the licence
NAV_ICONS = {"today": "calendar-check", "tasks": "list-checks", "meetings": "calendar-clock", "questions": "message-circle-question-mark", "features": "layers",
             "library": "library", "people": "users", "growth": "trending-up", "sources": "database", "health": "shield-check"}


@functools.lru_cache(maxsize=None)
def lucide(name):
    """One icon of the local set as an inline outline symbol (drawn with currentColor; the stroke is set in header.css). An unknown name is a build error, not a blank."""
    inner = re.search(r"<svg[^>]*>(.*)</svg>", (ICON_DIR / f"{name}.svg").read_text(encoding="utf-8"), re.S).group(1)
    return f'<svg viewBox="0 0 24 24" aria-hidden="true" focusable="false">{" ".join(inner.split())}</svg>'


def theme_toggle(attrs):
    """The theme button: icon only, the sun in the light theme and the moon in the dark one. Its name and tooltip ("Switch to dark theme") are set by assets/nav.js."""
    return f'<button type="button" class="ic th" {attrs}><span class="th-sun">{lucide("sun")}</span><span class="th-moon">{lucide("moon")}</span></button>'


ICONS = {   # 24px outline symbols for the header, drawn with currentColor
    "find": '<circle cx="11" cy="11" r="7"/><path d="m20 20-3.5-3.5"/>',
    "inbox": '<path d="M4 13l2.2-7.2A2 2 0 0 1 8.1 4.4h7.8a2 2 0 0 1 1.9 1.4L20 13M4 13v5a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-5M4 13h4.5a1 1 0 0 1 1 .8 2.6 2.6 0 0 0 5 0 1 1 0 0 1 1-.8H20"/>',
    "people": '<circle cx="9" cy="8" r="3.5"/><path d="M2.5 20c.6-3.6 3.2-5.5 6.5-5.5s5.9 1.9 6.5 5.5"/><path d="M16 4.8a3.5 3.5 0 0 1 0 6.4M18.5 14.8c1.7.7 2.8 2.4 3 5.2"/>',
    "library": '<path d="M5 4h4v16H5zM11 4h4v16h-4zM17.2 5.2l3.4 1-3.8 14-3.4-1z"/>',
    "menu": '<path d="M4 7h16M4 12h16M4 17h16"/>',
}


def icon(name):
    return f'<svg viewBox="0 0 24 24">{ICONS[name]}</svg>'


ICONS["gear"] = '<circle cx="12" cy="12" r="3"/><path d="M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1z"/>'
ICONS["plus"] = '<path d="M12 5v14M5 12h14"/>'

_esc = lambda s: html.escape(str(s), quote=True)


def nav_groups():
    """The navigation as [(group id, group label, [(id, label, page)])]: the groups, tabs and links named once in site_config/layout.json.
    page is "" for a screen of the app (index.html#id) and a file name for a page of its own."""
    lay = layout.load()
    items = [[t["id"], t["label"], "", t.get("group", "work")] for t in lay["tabs"] if t.get("visible") is not False and t.get("nav") is not False]
    for link in lay.get("links", []):
        at = next((i for i, t in enumerate(items) if t[0] == link.get("after")), len(items) - 1)
        items.insert(at + 1, [link["id"], link["label"], link.get("href", ""), link.get("group", "reference")])
    return [(g["id"], g["label"], [(i, l, p) for i, l, p, grp in items if grp == g["id"]]) for g in lay.get("groups", [])]


def nav_html(base, active, app=False):
    """The labelled sidebar navigation and the menu a narrow screen opens, from the same groups and icons. In the app, a screen is a hash link ("#tasks")."""
    def href(i, page):
        return f"{base}{page}" if page else (f"#{i}" if app else f"{base}index.html#{i}")
    cur = lambda i: ' aria-current="page"' if i == active else ""
    badge = lambda i: '<span class="badge" data-ibadge hidden></span>' if i == "sources" else ""   # Sources carries the inbox count (the header Inbox button was dropped, 2026-12-27)
    link = lambda i, l, p, extra="": f'<a href="{href(i, p)}" data-t="{i}"{cur(i)}{extra}><span class="ni">{lucide(NAV_ICONS[i])}</span><span class="nt">{_esc(l)}</span>{badge(i)}</a>'
    nav, menu = [], []
    for gid, label, items in nav_groups():
        nav.append(f'<div class="ng" role="group" aria-labelledby="ng-{gid}"><p class="nl" id="ng-{gid}">{_esc(label)}</p>' + "".join(link(i, l, p) for i, l, p in items) + "</div>")
        menu.append(f'<section role="group" aria-labelledby="mg-{gid}"><p class="nl" id="mg-{gid}">{_esc(label)}</p>' + "".join(link(i, l, p, " class=on" if i == active else "") for i, l, p in items) + "</section>")
    return "".join(nav), "".join(menu)


def phone_bar(base, active, app=False):
    """The bar at the bottom of a phone screen: the five destinations layout.json names in "phone_bar". Every destination, these included, stays in the menu."""
    items = {i: (l, p) for _, _, row in nav_groups() for i, l, p in row}
    def href(i, page):
        return f"{base}{page}" if page else (f"#{i}" if app else f"{base}index.html#{i}")
    links = "".join(f'<a href="{href(i, items[i][1])}" data-t="{i}"{" aria-current=\"page\"" if i == active else ""}><span class="ni">{lucide(NAV_ICONS[i])}</span>'
                    f'<span class="nt">{_esc(items[i][0].replace("System health", "Health"))}</span>{"<span class=\"badge\" data-ibadge hidden></span>" if i == "sources" else ""}</a>'
                    for i in layout.load().get("phone_bar", []) if i in items)
    return f'<nav class="phonebar" aria-label="Main destinations">{links}</nav>' if links else ""


def sidebar(base, active, app=False):
    """The left rail (wide screens): brand and the grouped navigation. Narrow screens use the menu instead."""
    nav, _ = nav_html(base, active, app)
    return (f'<aside class="appnav" id="appnav"><a class="brand" href="{base}index.html#today" aria-label="Mantis, go to Today"><img src="{base}assets/mark.svg?v=4" alt=""><span>Mantis</span></a>'
            f'<nav id="nav" aria-label="Sections">{nav}</nav>'
            f'<button type="button" class="navtoggle" id="navtoggle" aria-pressed="false" aria-label="Collapse navigation" aria-controls="nav">{lucide("panel-left-close")}{lucide("panel-left-open")}<span class="nt">Collapse</span></button></aside>')


def scripts(base=""):
    """The one script the app and the content pages share (assets/nav.js): the collapsible navigation and the theme button's name."""
    return f'<script src="{base}assets/nav.js" defer></script>'


def topbar(base, active, app=False, find_id="kbar", theme_attrs='id="theme" aria-label="Switch to dark theme"'):
    """The header: menu button (narrow), search, capture and the theme button and one small settings menu (shortcuts, system health). The grouped menu follows it."""
    _, menu = nav_html(base, active, app)
    capture = ('<button type="button" class="btn2 cap" id="b-capture" data-act="capture-open">' + icon("plus") + '<span>Capture</span></button>') if app else         f'<a class="btn2 cap" id="b-capture" href="{base}index.html#capture">' + icon("plus") + '<span>Capture</span></a>'
    util = ('<details class="util" id="util"><summary class="ic" aria-label="Settings: shortcuts and system health" title="Settings">' + icon("gear") + '</summary>'
            '<div class="utilmenu">'
            '<button type="button" class="uitem" data-keys>Keyboard shortcuts</button>'
            f'<a class="uitem" id="u-health" href="{base if not app else ""}{"index.html" if not app else ""}#health">System health<span class="uflag" hidden></span></a></div></details>')
    return (f'<header class="top"><div class="top-in">'
            f'<button type="button" class="ic burger" id="b-menu" aria-label="Menu" aria-expanded="false" aria-controls="menu" title="Menu">{icon("menu")}</button>'
            f'<a class="brand brand-top" href="{base}index.html#today" aria-label="Mantis, go to Today"><img src="{base}assets/mark.svg?v=4" alt=""><span>Mantis</span></a>'
            f'<button type="button" class="find" id="{find_id}" aria-label="Search and commands, Control K" title="Search"><span class="find-i">{icon("find")}</span><span class="find-t">Search Mantis</span><kbd>Ctrl K</kbd></button>'
            f'<div class="tools">{capture}{theme_toggle(theme_attrs)}{util}</div></div><div id="busy" aria-hidden="true"></div></header>'
            f'<div class="menu" id="menu" aria-label="Sections" hidden>{menu}</div>' + phone_bar(base, active, app))
