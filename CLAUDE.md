# Mantis (Claude Code)

Read `docs/rules/MANTIS_CORE.md` first: the rules, the triggers and the reading order apply to
every assistant. Then `CLAUDE.local.md` (this owner and company; git-ignored, which does not
make it private).

Claude Code only:
- Session start: a hook starts the site, runs housekeeping and reports what waits in
  `mantis/00_inbox`. Tell the owner in one line; the next pull processes it, and only the owner
  starts a pull. In the first session of a day only, it asks for the daily brief and today's
  meeting briefs; after that the owner asks.
- The site is at http://localhost:8000 (what it may and may not change is in the core).
- Site buttons run background jobs (`tools/jobs.py`). Pull and card refresh are paused: run them in
  chat and show the proposed changes before writing. An unattended job cannot close an entry.
- Use only skills that `python tools/skillscan.py` has cleared.
- One task per session; point to site pages instead of pasting them.
