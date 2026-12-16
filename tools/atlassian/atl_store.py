"""The local mirror of Jira and Confluence: one Markdown file per item plus an index (MANTIS-IMP-087). Stdlib only.

    mantis/mirror/confluence/index.json      page id -> title, path, version, kind, hash ...
    mantis/mirror/confluence/pages/<id>.md   the page as Markdown (header, body, comments)
    mantis/mirror/jira/index.json            issue key -> summary, type, status, parent, updated, hash ...
    mantis/mirror/jira/issues/<KEY>.md
    mantis/mirror/diffs/<id>.md              what changed in a page since Mantis took its copy
    mantis/mirror/reports/<date>-*.md        the reports a run writes

The mirror is kept by code and costs no AI tokens. It is not a Mantis source: nothing in it is
cited until it is ingested. It stays on this machine (mantis/ is never committed).
"""
import hashlib, json, os, sys, time
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent.parent
MIRROR = ROOT / "mantis" / "mirror"


def path(*parts):
    p = MIRROR.joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def load_index(kind):
    try:
        return json.loads(path(kind, "index.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def atomic_write(p, text):
    """Write the whole file or none of it: a temporary file in the same folder, then a replace. Windows may refuse the replace for a moment (a scanner or the sync client holds the file), so it retries."""
    p = Path(p)
    tmp = p.with_name(p.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    for attempt in range(6):
        try:
            os.replace(tmp, p)
            return p
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.05 * (attempt + 1))


def save_index(kind, index):
    atomic_write(path(kind, "index.json"), json.dumps(index, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def digest(text):
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:16]


def write(rel, text):
    return atomic_write(path(*rel.split("/")), text)


def read(rel):
    p = MIRROR.joinpath(*rel.split("/"))
    return p.read_text(encoding="utf-8") if p.exists() else ""
