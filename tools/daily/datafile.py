"""Reading and writing the owner's own data files (tasks, follow-ups, Growth, schedule, focus, the Atlassian settings). IMP-112 item 6.

    import datafile
    data = datafile.read(path, default)        # a missing file gives the default; an unreadable one RAISES
    datafile.write(path, data)                 # atomic; keeps the previous version as mantis/state/bak/<path under mantis/>.bak; stamps "schema" on a dict

Why it exists: every store used to catch a corrupt file and carry on with an empty default, and the next save then replaced the real file
with the empty one. Now a file that exists but cannot be read stops the action with a sentence (DataFileError is an OSError, so the site
already answers it as a 503 with the message), and nothing is overwritten. The sentence says how to get yesterday's copy back
(python tools/backup.py restore <file>). A file written by a newer schema is refused the same way, so an older tool never downgrades it.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, os, threading, time
from pathlib import Path

SCHEMA = 1   # raise it when a file's shape changes, and add the migration in read()


class DataFileError(OSError):
    """A data file exists but cannot be used. Nothing has been changed."""


def _read_text(p, tries=8):
    """The file's text. Windows refuses a read for a moment while another process replaces the file (write), so a refusal is retried for
    about a second before it counts."""
    for attempt in range(tries):
        try:
            return p.read_text(encoding="utf-8")
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


def read(path, default):
    p = Path(path)
    if not p.exists():
        return default
    try:
        data = json.loads(_read_text(p))
    except (OSError, ValueError) as e:
        raise DataFileError(f"{p.name} exists but cannot be read ({e}). Nothing was changed. {_way_back(p)}") from e
    if isinstance(data, dict) and isinstance(data.get("schema"), int) and data["schema"] > SCHEMA:
        raise DataFileError(f"{p.name} was written by a newer Mantis (schema {data['schema']}, this one understands {SCHEMA}). Update the tools before using it.")
    return data


def write(path, data, indent=1, ensure_ascii=False):
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, dict):
        data = {**data, "schema": SCHEMA}
    tmp = p.with_name(f"{p.name}.{os.getpid()}-{threading.get_ident()}.tmp")   # this writer's own: two writers never mix their bytes, the last replace wins whole
    try:
        _write_via(tmp, p, json.dumps(data, indent=indent, ensure_ascii=ensure_ascii) + "\n")
    finally:
        tmp.unlink(missing_ok=True)   # gone after the replace; after a failure, the file keeps its old text


def _repo_rel(p):
    """p as a path from the repository (the folder above mantis/), or its bare name when it is not under a folder named mantis."""
    p = Path(os.path.abspath(p))
    for parent in p.parents:
        if parent.name == "mantis":
            return p.relative_to(parent.parent).as_posix()
    return p.name


def _way_back(p):
    """How to get a readable copy of p back: the daily backup (backup.py restore passes over copies that cannot be read either), and the
    one-step copy in state/bak when it exists and reads, which can be newer than the day's backup."""
    msg = f"To get the last saved copy back: python tools/backup.py restore {_repo_rel(p)}"
    b = bak_path(p)
    try:
        json.loads(_read_text(b))
        return msg + f", or copy the previous version over it: {_repo_rel(b)}"
    except (OSError, ValueError):
        return msg


def bak_path(p):
    """Where the one-step-undo copy of p goes: mantis/state/bak/<p's path under mantis/>.bak (mantis/tasks/tasks.json gives
    mantis/state/bak/tasks/tasks.json.bak), so no copy sits beside the live file. A file not under a folder named mantis, or one that
    is itself in state/bak, keeps its copy beside it as <name>.bak."""
    p = Path(os.path.abspath(p))
    beside = p.with_suffix(p.suffix + ".bak")
    for parent in p.parents:
        if parent.name == "mantis":
            rel = p.relative_to(parent)
            if rel.parts[:2] == ("state", "bak"):
                return beside
            return parent / "state" / "bak" / rel.parent / (rel.name + ".bak")
    return beside


def _write_via(tmp, p, text):
    tmp.write_text(text, encoding="utf-8")
    if p.exists():   # one step of undo: the version before this save
        try:
            b = bak_path(p)
            b.parent.mkdir(parents=True, exist_ok=True)
            b.write_bytes(p.read_bytes())
        except OSError:   # a locked backup copy must not stop the save itself
            pass
    for attempt in range(6):   # Windows refuses a replace for a moment when a scanner or the sync client holds the file; a save that failed once and works on the next try is not an error
        try:
            os.replace(tmp, p)
            return
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.05 * (attempt + 1))
