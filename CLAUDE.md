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
- Jira and Confluence are readable in every session, with no connector: `python tools/atl.py`
  (read-only; keys in `mantis/config/.env`; `python tools/atl.py login` checks them). Never say you
  have no access: use `jira <JQL>` to list, or import `atlassian.atl_client` and `atl_jira.search`
  for fields, links and descriptions. `atl.py issue` and `page` write to the mirror (it changes what
  the next pull sees), so for a review or a one-off check read into the scratchpad instead.
- Use only skills that `python tools/skillscan.py` has cleared.
- One task per session; point to site pages instead of pasting them.
