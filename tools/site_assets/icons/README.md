# Icons

One local, outline icon set for the navigation and the header: **Lucide** (https://lucide.dev), taken from
https://github.com/lucide-icons/lucide (folder `icons/`, commit 15253adef3e5be3406c94eea90b2d929370bfae8, 2 December 2026).

Licence: ISC (the file `LICENSE` in this folder is Lucide's own, which also carries the MIT notice for the Feather icons Lucide began from).
Permission to use, copy, modify and distribute is given if the copyright and permission notice stay with the files; they do. No attribution is shown in the interface.
The files are used unmodified; the stroke width, size and colour are set in `tools/site_assets/header.css`.

| Used for | File |
|---|---|
| Today | `calendar-check.svg` |
| Tasks | `list-checks.svg` |
| Meetings | `calendar-clock.svg` |
| Questions | `message-circle-question-mark.svg` |
| Features | `layers.svg` |
| Library | `library.svg` |
| People | `users.svg` |
| Growth | `trending-up.svg` |
| Sources | `database.svg` |
| System health | `shield-check.svg` |
| Theme button | `sun.svg`, `moon.svg` |
| Collapse and expand the navigation | `panel-left-close.svg`, `panel-left-open.svg` |

`circle-question-mark.svg` was fetched while choosing the Questions icon; it was unused and was deleted on 2026-12-02 with the owner's approval.
Icons are read at build time by `tools/sitebuild/site_chrome.py` (`lucide(name)`) and written inline, so a page makes no icon request.
