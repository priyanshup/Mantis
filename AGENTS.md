# Mantis: any assistant (Codex, Copilot, Cursor, Gemini)

Read `docs/rules/MANTIS_CORE.md` first, then `CLAUDE.local.md` if it exists. The repository is the
source of truth; nothing you remember from another session counts. At session start run
`python tools/session_start.py`. After any change run `python tools/build_map.py`.

| Claude Code | Elsewhere |
|---|---|
| Session-start hook | Run `python tools/session_start.py` yourself |
| `.claude/skills/<name>/SKILL.md` | Read the Markdown file a step names |
| Claude's memory | Not needed: facts and rules are in the repo; only owner-approved preferences (`docs/rules/workflow/learn.md`) are kept outside it |
| Site buttons (`tools/jobs.py`) | Set `MANTIS_AGENT_CMD` to your tool's headless command, or work in chat |

Finished outputs never mention Mantis, its IDs or repo paths (docs/rules/OUTPUTS_GUIDE.md,
'Sources and honesty'). Product names follow CLAUDE.local.md.

Setup and switching provider: `docs/system/SETUP.md`.
