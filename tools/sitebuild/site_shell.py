"""The shell of the content pages (feature, topic, people, library, documents, changes, work): the app's header, a main area, and
the style and script bundles of the page type (stdlib only; MANTIS-IMP-107).

A page type is declared in site_config/pages.json; its builder returns a body and calls shell(kind, ...). The shell knows nothing about
any one page: it adds the header, the footer, the search box, the side panel and the toast, then links assets/pages/<kind>.css and .js.
"""
import html

from sitebuild import site_chrome

esc = lambda s: html.escape(str(s), quote=True)


def header(base, active):
    """The sidebar (wide screens), the top bar and the menu (narrow screens): one shell, named once in site_config/layout.json (site_chrome)."""
    return site_chrome.sidebar(base, active) + site_chrome.topbar(base, active)


def shell(kind, title, body, base="", active="", built=""):
    return f"""<!doctype html>
<html lang="en" data-base="{base}" data-kind="{kind}"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
{site_chrome.head_links(base)}
<title>{esc(title)} · Mantis</title>
{site_chrome.stylesheets(base, f'assets/pages/{kind}.css')}</head>
<body>
<a class="skip-link" href="#main">Skip to content</a>
{header(base, active)}
<main class="wrap" id="main" tabindex="-1">{body}</main>
<footer class="wrap foot"><span>Mantis</span><span>Built {esc(built)}</span></footer>
<div id="palette" class="palette" role="dialog" aria-modal="true" aria-label="Search or ask" hidden><div class="pal">
<div class="pal-in"><input id="gsearch" type="search" placeholder="Find a person, feature or document, or ask a question" aria-label="Search or ask" autocomplete="off" data-base="{base}"><kbd>Esc</kbd></div>
<div id="gresults" class="gresults"></div>
<div class="pal-ft"><span>↑↓ move</span><span>Enter open</span><button type="button" class="linkish" data-dopen="people">People</button><button type="button" class="linkish" data-dopen="library">Library</button></div></div></div>
<aside id="drawer" class="drawer" role="dialog" aria-modal="false" aria-label="People and library" data-base="{base}" hidden></aside>
<div id="toast" role="status"></div>
<script src="{base}assets/pages/{kind}.js"></script>
<script src="{base}assets/app/tooltips.js" defer></script>
{site_chrome.scripts(base)}
</body></html>
"""
