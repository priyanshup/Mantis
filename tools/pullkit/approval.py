"""The approval boundary while the pull job is paused: proposed knowledge changes are shown first, and only "apply" from the owner lets them be written.

    python tools/pull.py approve "<the owner's exact words>"     record the approval for this pull; refused unless the words contain "apply" or "approve"
    python tools/pull.py approval                                  show whether this pull has one

A bare "digest", "pull", "go", "yes" or "ok" is a request to prepare the proposal, not approval of it (docs/rules/workflow/pull.md).
Limit: this is a procedural check, not a technical lock. Claude Code can run `approve` itself and can edit files directly; the rule is that it only does so after the
owner has seen the proposed diffs and written "apply". The recorded words make a wrong use visible afterwards. Guarded when pull is paused: `pull.py done`,
`pull.py finish` and `pulldraft.py apply|cardnote|all` (the commands that write cards and digests or rebuild once)."""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
FILE = ROOT / "mantis" / "tasks" / "pull-approval.json"
WORDS = re.compile(r"\b(apply|applied|approve|approved)\b", re.I)
NOT_APPROVAL = {"digest", "pull", "go", "go on", "yes", "ok", "okay", "do it", "proceed", "continue", "pull and digest", "pull the changes and digest"}


def paused(settings=None):
    """True while the pull job is in the paused list: the proposal-before-write rule is in force."""
    if settings is None:
        import local_config
        settings = local_config.load()
    return "pull" in (settings.get("paused_jobs") or [])


def valid_words(text):
    t = " ".join((text or "").lower().split()).strip(" .!")
    return bool(t) and t not in NOT_APPROVAL and bool(WORDS.search(t))


def record(words, run_started, now):
    if not valid_words(words):
        raise ValueError('Not recorded: approval needs the owner\'s own words with "apply" in them, after the proposed changes were shown. '
                         '"digest" or "pull" alone only asks for the proposal.')
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_text(json.dumps({"at": now, "run_started": run_started, "words": " ".join(words.split())[:300]}, indent=1, ensure_ascii=False), encoding="utf-8")


def current(run_started):
    """The approval for the pull now open, or None. An approval belongs to one pull: a later fetch starts a new run and needs its own."""
    try:
        a = json.loads(FILE.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return a if a.get("run_started") == run_started and valid_words(a.get("words")) else None


def require(action, run_started, settings=None):
    """Raise ValueError when pull is paused and this pull has no recorded approval. Not paused: nothing to check."""
    if paused(settings) and not current(run_started):
        raise ValueError(f"{action} writes knowledge, and the pull job is paused: show the proposed changes first (one line each: file, change, source), "
                         'then, once the owner writes "apply", run: python tools/pull.py approve "<their words>".')
