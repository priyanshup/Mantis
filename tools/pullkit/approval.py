"""The approval boundary while the pull job is paused: proposed knowledge changes are shown first, and only "apply" from the owner lets them be written.

    python tools/pull.py approve "<the owner's exact words>"     record the approval for this pull; refused unless the words contain "apply" or "approve"
    python tools/pull.py approval                                  show whether this pull has one

A bare "digest", "pull", "go", "yes" or "ok" is a request to prepare the proposal, not approval of it (docs/rules/workflow/pull.md).
Guarded when pull is paused: `pull.py done`, `pull.py finish` and `pulldraft.py apply|cardnote|all` (the commands that write cards and digests or rebuild once).
An approval also records the rows waiting when it was given (waiting()). A row queued or changed after it is not covered: a second fetch in the same pull
keeps the pull's start time, and the weekly reconcile queues rows without touching the run, so either could otherwise add a change the owner never saw
(final review, 2026-12-24).

What this gate does not do (keep this list true when the gate changes; pull.md repeats it):
- It is a procedural check, not a technical lock. Claude Code can run `approve` itself and can edit cards and digests directly; the rule is that it only does
  so after the owner has seen the proposed diffs and written "apply". The recorded words make a wrong use visible afterwards; they do not prevent it.
- The word check looks for "apply" or "approve" and refuses a bare "digest", "pull", "yes" or "ok". It does not read meaning: "don't apply" passes.
- An approval covers every row waiting when it was recorded, not only the cards whose diffs were shown, and it binds those rows, not the bytes shown:
  `pulldraft.py apply` computes the digest and card text again when it runs.
- Not guarded: `pull.py skip` and the mapping route's skip (they write no knowledge; they clear only rows as this pull's packets showed them, run.shown),
  edits made by hand, and the site's Apply, which has its own preview and click (pullkit/apply.py).
- An approval recorded while no pull is open belongs to "no pull": it stops counting when a pull starts, and until then only its rows bound it."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
FILE = ROOT / "mantis" / "state" / "pull-approval.json"
WORDS = re.compile(r"\b(apply|applied|approve|approved)\b", re.I)
NOT_APPROVAL = {"digest", "pull", "go", "go on", "yes", "ok", "okay", "do it", "proceed", "continue", "pull and digest", "pull the changes and digest"}


def paused(settings=None):
    """True while the pull job is in the paused list: the proposal-before-write rule is in force."""
    if settings is None:
        import local_config
        try:
            settings = local_config.load_strict()
        except local_config.SettingsUnreadable:   # fail closed (H1): the gate stays on; an approval recorded in chat still lets the pull finish
            return True
    return "pull" in (settings.get("paused_jobs") or [])


def valid_words(text):
    t = " ".join((text or "").lower().split()).strip(" .!")
    return bool(t) and t not in NOT_APPROVAL and bool(WORDS.search(t))


def waiting(s):
    """{"jira:<key>" or "confluence:<page id>": signature} for each row waiting in the pull state s: what an approval recorded now covers.
    The signature is atl_updates.row_sig, the same fingerprint done, skip and the site's Apply check before they clear a row."""
    from atlassian.atl_updates import row_sig
    out = {}
    for src in ("jira", "confluence"):
        for k, row in ((s.get("pending") or {}).get(src) or {}).items():
            out[f"{src}:{k}"] = row_sig(row)
    return out


def record(words, run_started, now, rows=None):
    """Record the owner's approval for this pull and, with rows (waiting()), the changes it covers."""
    if not valid_words(words):
        raise ValueError('Not recorded: approval needs the owner\'s own words with "apply" in them, after the proposed changes were shown. '
                         '"digest" or "pull" alone only asks for the proposal.')
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps({"at": now, "run_started": run_started, "words": " ".join(words.split())[:300], "rows": rows}, indent=1, ensure_ascii=False), encoding="utf-8")


def _load():
    try:
        a = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return a if isinstance(a, dict) else None


def unseen(a, rows):
    """The waiting rows (keys of waiting()) that approval a did not see: queued after it, or changed since (a later edit merged into the row).
    [] when rows is None (the caller names none). An approval recorded before approvals named their rows saw none of them."""
    if rows is None:
        return []
    seen = a.get("rows")
    if not isinstance(seen, dict):
        return sorted(rows)
    return sorted(k for k, sig in rows.items() if seen.get(k) != sig)


def current(run_started, rows=None):
    """The approval for the pull now open, or None. An approval belongs to one pull, and to the waiting rows it saw: with rows (waiting()), a row
    queued or changed after it (a second fetch in the same pull, the weekly reconcile) means it no longer covers what waits."""
    a = _load()
    if not a or a.get("run_started") != run_started or not valid_words(a.get("words")):
        return None
    return None if unseen(a, rows) else a


def require(action, run_started, settings=None, rows=None):
    """Raise ValueError when pull is paused and this pull has no recorded approval, or (with rows) when a waiting row was queued or changed after it.
    Not paused: nothing to check."""
    if not paused(settings):
        return
    a = current(run_started)
    late = unseen(a, rows) if a else []
    if a and late:
        names = ", ".join(k.split(":", 1)[1] for k in late[:8]) + (f" and {len(late) - 8} more" if len(late) > 8 else "")
        raise ValueError(f"{action} writes knowledge, and the pull job is paused. The owner's approval does not cover {len(late)} waiting change(s) ({names}): "
                         "they were queued or changed after it, or it was recorded before approvals named the changes they cover. Show them first "
                         "(one line each: file, change, source), then, once the owner writes \"apply\" again, run: python tools/pull.py approve \"<their words>\".")
    if not a:
        raise ValueError(f"{action} writes knowledge, and the pull job is paused: show the proposed changes first (one line each: file, change, source), "
                         'then, once the owner writes "apply", run: python tools/pull.py approve "<their words>".')
