"""Read this instance's local settings (mantis/config/settings.json). Never committed (MANTIS-IMP-036).

A missing file means defaults. A file that exists but cannot be read is reported (stderr now, the Health page via check()), never swallowed silently:
callers do not wrap load() in a try/except.

The controls (paused jobs, the pull approval gate, model pins, the daily cap, the tripwire) read it with load_strict(), which
fails closed: a file that exists but cannot be read raises SettingsUnreadable instead of giving permissive defaults (bug hunt
2026-12-29, H1). Other readers keep load()'s defaults.
"""
import json, sys, time
from pathlib import Path

PATH = Path(__file__).resolve().parent.parent / "mantis" / "config" / "settings.json"
_warned = False
RETRY_SECONDS = 0.3   # a lock (OneDrive syncing) is retried twice this far apart before the file counts as unreadable


class SettingsUnreadable(ValueError):
    """The settings file exists but cannot be read: jobs, model calls and knowledge writes are refused until it is fixed."""


def load():
    global _warned
    if not PATH.exists():
        return {}
    try:
        data = json.loads(PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
        raise ValueError("the top level must be an object")
    except (OSError, ValueError) as e:
        if not _warned:
            _warned = True
            print(f"{PATH} could not be read ({e}); guarded settings fail closed (pauses, approval gate, model pins), the rest use defaults.", file=sys.stderr)
        return {}


def _problem():
    """Why the existing settings file cannot be used, or "" (also when there is no file)."""
    if not PATH.exists():
        return ""
    for attempt in range(3):
        try:
            data = json.loads(PATH.read_text(encoding="utf-8"))
            return "" if isinstance(data, dict) else "the top level must be an object"
        except ValueError as e:
            return str(e)
        except OSError as e:
            if attempt == 2:
                return str(e)
            time.sleep(RETRY_SECONDS)
    return ""


def load_strict():
    """The settings, or SettingsUnreadable when the file exists but cannot be read. A missing file means defaults ({})."""
    why = _problem()
    if why:
        raise SettingsUnreadable(f"mantis/config/settings.json could not be read ({why}). Claude jobs, model calls and pull writes "
                                 "are refused until it is fixed, so the pauses, the approval gate, the model pins and the cap stay in force.")
    return load()


def check():
    """A sentence for the Health page when the settings file exists but is unusable, else an empty string."""
    if not PATH.exists():
        return ""
    try:
        if not isinstance(json.loads(PATH.read_text(encoding="utf-8")), dict):
            return "mantis/config/settings.json must hold one JSON object."
    except (OSError, ValueError) as e:
        return f"mantis/config/settings.json could not be read ({e}); defaults are used."
    return ""
