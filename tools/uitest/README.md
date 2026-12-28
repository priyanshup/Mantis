# UI checks without a browser

Headless Edge does not start on this machine, so these load the running site (http://localhost:8000) in jsdom.
Setup once: `cd tools/uitest && npm install` (installs jsdom here, kept out of git by node_modules).

| script | what it does |
|---|---|
| `node smoke.js` | opens each tab; reports script errors and a size fingerprint per tab (elements, text, inline styles) |
| `node interact.js` | ticks a task, opens the palette, toggles the theme, visits every tab and clicks its first control; reports errors |
| `node pages.js http://localhost:8000/ features/x.html ...` | loads detail pages and reports errors and size |
| `node pagefn-check.js [type ...]` | what each content page type does once its scripts ran (feed fills, editor opens, tabs switch, a name opens a person). It opens the named sample page, or else the first of that kind in search.json, so it runs on test data too; a kind with no page at all prints SKIP, never ok |
| `node detail-check.js http://localhost:8000/ <pages...>` | the people panel, and for each page given: header links, search box and theme switch |
| `node flows-check.js` | the owner's flows end to end with every write stubbed: new, edit and delete a meeting, filters, files, a pull, the search box, Growth (select all, Not now, Dismiss, Hidden), answers |
| `node today-check.js` | Today's meeting sentence and the "Later today" split as a pure function, no server: none, all past, a mix, only tomorrow, midnight, a meeting exactly now. Times are the browser's local clock throughout (the project has no timezone setting) |
| `node layout-check.js [base-url]` | prints whether Today shows Waiting on, which widget leads Sources, and which tabs show (use after editing layout.json) |
| `node palette-check.js` | the search box on content pages, no server: Enter never starts the paid Ask (no match, a match, the arrow keys); only a click on the Ask row or Ctrl+Enter does. Part of `guard.py full` |

A disposable server for these checks must queue as many connections as `tools/serve.py` (`request_queue_size = 128`): with Python's default of 5, a page's parallel script loads are refused (ECONNREFUSED) and flows fail at random.

Save a fingerprint before a change (`node smoke.js > before.json`) and compare after; identical tabs mean the change did not move anything else.


## Real-browser checks (Playwright)

`tools/guard_browser.py` opens every page at desktop and phone width, in light and dark, and checks errors, contrast, sideways scroll and
touch targets. It needs Chromium through Playwright, installed once into its own tool environment (Python 3.13):

    uv tool install --python 3.13 playwright
    "%APPDATA%\uv\tools\playwright\Scripts\python.exe" -m playwright install chromium

The site must be running (`python tools/serve.py --background`). Run everything with `python tools/guard.py full`, or only the browser part with
`"%APPDATA%\uv\tools\playwright\Scripts\python.exe" tools/guard_browser.py [--shots DIR] [--accept]`. `--accept` saves the current contrast and
touch-target counts as the baseline (`browser-baseline.json`); a count above it fails, so existing problems are fixed over time and a new one fails at once.
Page structure snapshots (`python tools/snapshots.py check|accept`) are in `snapshots/`: one outline per page type, text and values removed.
On this machine a new `.exe` in some folders is blocked; the tool environments under `%APPDATA%\uv\tools` run.
