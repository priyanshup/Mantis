# Architecture map

A short, hand-written picture of how Mantis fits together, drawn from the code as it stands on 2026-12-02. It does not replace
`SYSTEM_ARCHITECTURE.md` (the rules and decisions). Two generated companions hold the detail and are never edited by hand:
`generated/CODEMAP.md` (every file, its purpose, what it imports) and `generated/MODULE_GRAPH.md` (the imports drawn by layer).

## 1. System context

Mantis is one folder of files plus a small local web server. Nothing leaves the machine except what the owner runs on purpose.

```mermaid
flowchart LR
  owner([Owner]) -->|browser, localhost:8000| site[Mantis site]
  owner -->|chat in Claude Code| cc[Claude Code session]
  inbox[/mantis/00_inbox<br/>notes, exports/] -->|pull, in chat| cc
  cc -->|reads and writes| kb[(Knowledge base<br/>mantis/*)]
  site -->|reads, small writes| kb
  notes[AI research notes<br/>pasted by owner] --> inbox
  site -->|copy by hand| atl[Confluence and Jira Cloud]
  kb -->|generators| built[(Built site<br/>%LOCALAPPDATA%/Mantis/site)]
  built --> site
```

Writes are limited to the owner's own data (tasks, answers, filters, growth, edits). A pull is run in chat and shows its proposed
changes before anything is written.

## 2. Front end

Two front ends share one shell and one set of design tokens.

```mermaid
flowchart TB
  theme[site_config/theme.json] -->|theme.py| tokens[tokens.css]
  layout[site_config/layout.json<br/>tabs, groups, screens, widgets] --> app
  pages[site_config/pages.json] --> content
  chrome[sitebuild/site_chrome.py<br/>top bar, navigation, icons, theme button] --> app
  chrome --> content
  subgraph app [App: index.html, hash routes]
    boot[boot.js<br/>loads data, then scripts] --> core[behaviour-*.js<br/>UI.widget and UI.place]
    core --> screens[screens-*, widgets-*, feature-*]
    screens --> save[save-live.js, task-status.js<br/>POST to the API]
  end
  subgraph content [Content pages built by pagebuild/*]
    cp[feature, topic, people, library,<br/>document, changes, work] --> pj[pages/js/*.js<br/>drawer, theme, person panel]
  end
  tokens --> app
  tokens --> content
  nav[nav.js<br/>rail collapse, theme label] --> app
  nav --> content
```

- The app is a hash-routed page. `boot.js` downloads the scripts in parallel and runs them in the order of `SCRIPTS` in `sitebuild/site_app.py`;
  they share one global scope, so a repeated top-level name breaks the load (`layout.py` checks this).
- Content pages are plain generated HTML with a little script; they are fast because nothing is fetched to draw them.
- Navigation icons are local Lucide SVGs (`site_assets/icons/`, ISC licence, source recorded in its README).
- Motion lives in tokens (`--dur-1..3`, `--ease-std`, `--ease-exit`); `prefers-reduced-motion` removes movement and keeps instant states.

## 3. Back end and generators

```mermaid
flowchart LR
  kb[(mantis/ knowledge,<br/>tasks, growth, config)] --> bm[build_map.py]
  bm --> reg[registers, entities, graph,<br/>search index, health]
  bm --> bs[build_site.py]
  bs --> pb[pagebuild/*<br/>one builder per page type]
  bs --> sa[sitebuild/site_app.py, sitebuild/site_shell.py]
  pb --> out[(built site)]
  sa --> out
  bm --> cm[codemap.py, archgraph.py] --> docs[(docs/system/*.md)]
  srv[serve.py + webserver/*<br/>ThreadingHTTPServer] --> out
  srv --> api{{/api/*}}
  api --> kb
  srv --> jobs[jobs.py<br/>background jobs]
  jobs --> bm
```

- `build_map.py` skips any stage whose inputs did not change (`sitecache.py`, `textcache.py`).
- `serve.py` serves the built site, answers the API and runs the jobs behind the site's buttons. It refuses requests whose `Origin` is not its own.
- The pull (`pull.py`, `pullkit/*`) fetches and previews in chat or through the limited in-app route; Apply writes exactly the approved cards.

## 4. Data stores

store | where | written by
---|---|---
Knowledge base | `mantis/knowledge`, `01_sources`, `02_digests`, `03_archive` | pull and ingest in chat
Tasks, growth, meetings, filters | `mantis/tasks`, `mantis/growth`, `mantis/config` | the site API, the owner
Inbox | `mantis/00_inbox` | the owner; emptied by a pull
Jira mirror and job records | `mantis/mirror`, `mantis/jobs` | Atlassian tools, `jobs.py`
Built site | `%LOCALAPPDATA%/Mantis/site` | `build_map.py`, `build_site.py` (safe to rebuild)
Caches | `%LOCALAPPDATA%/Mantis/textcache.json`, `buildstate.json` | `textcache.py`, `sitecache.py` (safe to delete)
Safety net results | `%LOCALAPPDATA%/Mantis/guard.json`, backups | `guard.py`, `backup.py`

## 5. API surface

Read: `/api/extra` (the app's main payload), `/api/tasks`, `/api/deadlines`, `/api/focus`, `/api/focus-rank`, `/api/followups`, `/api/growth`,
`/api/inbox`, `/api/jobs`, `/api/schedule`, `/api/pull-status`, `/api/pending` views (`answers/pending`, `edits/pending`).
Write: `/api/tasks`, `/api/tasks/archive`, `/api/answers`, `/api/edits`, `/api/filters`, `/api/mapping`, `/api/reopen`, `/api/published`,
`/api/pull-fetch`, `/api/pull-preview`, `/api/pull-apply`, `/api/pull-undo`, `/api/pull-brief`.

## 6. Tests and scripts

what | where | what it needs
---|---|---
Unit tests (57 files) | `tools/tests` | none; `python tools/selftest.py` runs them with the style, layout, wiring and CSS checks
jsdom flows | `tools/uitest/*.js` | a running site; every POST is stubbed
Real-browser guard | `tools/guard_browser.py` | Playwright; contrast, touch targets, overflow, errors
Structure snapshots | `tools/snapshots.py check` | compares page outlines; `accept` is the owner's call
Safety net | `tools/guard.py quick` and `full` | run by the site server; results on the Health page
Writes under test | a disposable copy with its own port and `LOCALAPPDATA` | never the live instance

## 7. What the graph shows

- The checks layer imports from every other layer, as it should. A few shared helpers (`csskit`, `layout`, `decisions`, `repeats`) are imported by the checks as well as by the build.
- Two modules import each other: `ask` and `search`, and `followups` and `people`. These are the first to untangle before any move.
- The most shared modules are `noconsole`, `textcache`, `frontmatter` and `people`; a move that renames one touches 13 to 20 files.
- `site_assets/app` is the biggest single area (about 40 scripts in one global scope). It is the main reason a front-end change needs the layout check.

For a proposed regrouping of folders, see `docs/project/PROPOSED_LAYOUT.md`. Nothing has been moved.
