"""The local mirror of Jira and Confluence: one Markdown file per item plus an index (MANTIS-IMP-087). Stdlib only.

    mantis/mirror/confluence/index.json      page id -> title, path, version, kind, hash ...
    mantis/mirror/confluence/pages/<id>.md   the page as Markdown (header, body, comments)
    mantis/mirror/jira/index.json            issue key -> summary, type, status, parent, updated, hash ...
    mantis/mirror/jira/issues/<KEY>.md
    mantis/mirror/diffs/<id>.md              what changed in a page since Mantis took its copy
    mantis/mirror/reports/<date>-*.md        the reports a run writes
    mantis/mirror/journal/<kind>.json        only while a run writes its mirror files and index entries (commit, recover)
    mantis/mirror/<kind>/index.lock          only while one writer reads, changes and saves that index

The mirror is kept by code and costs no AI tokens. It is not a Mantis source: nothing in it is
cited until it is ingested. It stays on this machine (mantis/ is never committed).

A file that exists but cannot be read raises Unreadable instead of reading as empty, so no caller saves an empty index over it.

Every change to an index goes through commit or update_index. Each holds the index lock (tools/buildlock.py), reads the index as it is
on disk at that moment and puts in only its own entries, so two runs at once (a chat pull, the site's Fetch, the weekly reconcile,
atl.py) keep each other's entries. An entry older than the copy already there (Jira's `updated`, a Confluence page's version) is
kept out together with its mirror files: another run saved a later copy meanwhile. Two copies with the same stamp can still differ,
because a Confluence comment or attachment does not change the page's version; then the copy read later wins (read_at).
"""
import contextlib, hashlib, json, os, random, sys, threading, time
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent.parent
MIRROR = ROOT / "mantis" / "mirror"
INDEX_WAIT_S = 300   # a writer holds the index lock for seconds at most (its files and one index save); longer means it is stuck
ITEM_FOLDERS = ("jira/issues", "confluence/pages", "diffs", "diffs/base")   # one file per item, named after its key or page id (diffs/base: the item as it was when it started waiting)


class Unreadable(ValueError):
    """A mirror file exists but cannot be read. Nothing was written; the message says how to recover."""


class Busy(ValueError):
    """Another step held the index lock for longer than INDEX_WAIT_S. Nothing was written; the message says so."""


def path(*parts):
    p = MIRROR.joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


def rel(p):
    """The path as the owner would type it (mantis/mirror/...), or as it is when it lies elsewhere (a test's mirror)."""
    try:
        return Path(p).relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)


REPLACE_WAIT_S = 2.0   # how long atomic_write keeps trying a refused replace before it raises


def read_text(p, tries=8):
    """The file's text. On Windows the file is opened so that it may be replaced while it is read (share-delete, see _win), so this
    reader never makes atomic_write wait; the read sees the old text or the new, whole. Windows may still refuse the open for a moment
    while a replace is under way, so a refusal is retried for about a second before it counts. A missing file raises FileNotFoundError at once."""
    for attempt in range(tries):
        try:
            return _read_once(p)
        except PermissionError:
            if attempt == tries - 1:
                raise
            time.sleep(0.05 * (attempt + 1))


class _Win:
    """Windows file calls that Python's open() and os.replace do not make (stdlib ctypes only).

    os.replace (MoveFileEx) is refused while ANY handle is open on the target, even one opened with FILE_SHARE_DELETE, and Python's
    open() never passes FILE_SHARE_DELETE. So a reader that holds the file for the few milliseconds it takes to read it makes a writer's
    replace fail (measured 2026-12-27: thousands of refusals in the two-writer test). Here:
    - replace renames with POSIX semantics (FileRenameInfoEx, NTFS on Windows 10 1809 or later): the rename succeeds while readers that
      opened with share-delete hold the old file, and they keep reading the old text. A handle without share-delete (Python's open() in
      another module, a scanner, the sync client) still refuses it, which atomic_write retries and then raises.
    - read_text opens with FILE_SHARE_READ | WRITE | DELETE so it is such a reader.
    Where POSIX rename is not supported (another file system, an older Windows) replace falls back to os.replace for the rest of the run."""

    def __init__(self):
        self.ok = os.name == "nt"
        self.posix_rename = self.ok
        if not self.ok:
            return
        import ctypes, msvcrt
        from ctypes import wintypes
        self.ctypes, self.msvcrt = ctypes, msvcrt
        k = self.k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k.CreateFileW.restype = wintypes.HANDLE
        k.CreateFileW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE]
        k.SetFileInformationByHandle.restype = wintypes.BOOL
        k.SetFileInformationByHandle.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
        k.CloseHandle.argtypes = [wintypes.HANDLE]
        self.invalid = wintypes.HANDLE(-1).value

        class RenameInfo(ctypes.Structure):   # FILE_RENAME_INFO; FileName runs on past the struct
            _fields_ = [("Flags", wintypes.DWORD), ("RootDirectory", wintypes.HANDLE), ("FileNameLength", wintypes.DWORD), ("FileName", wintypes.WCHAR * 1)]
        self.RenameInfo = RenameInfo

    def _open(self, p, access):
        h = self.k32.CreateFileW(str(p), access, 0x7, None, 3, 0x80, None)   # share read|write|delete, OPEN_EXISTING, normal
        if h == self.invalid:
            err = self.ctypes.get_last_error()
            raise self.ctypes.WinError(err, f"{self.ctypes.FormatError(err)}: {p}")
        return h

    def read_text(self, p):
        h = self._open(p, 0x80000000)   # GENERIC_READ
        try:
            fd = self.msvcrt.open_osfhandle(h, os.O_RDONLY)
        except BaseException:
            self.k32.CloseHandle(h)
            raise
        with open(fd, "r", encoding="utf-8") as f:   # closes fd and the handle
            return f.read()

    def replace(self, src, dst):
        if not self.posix_rename:
            return os.replace(src, dst)
        ct = self.ctypes
        name = os.path.abspath(dst)
        h = self._open(src, 0x00010000)   # DELETE: needed to rename
        try:
            size = ct.sizeof(self.RenameInfo) + len(name) * 2
            buf = ct.create_string_buffer(size)
            info = self.RenameInfo.from_buffer(buf)
            info.Flags = 0x1 | 0x2   # FILE_RENAME_FLAG_REPLACE_IF_EXISTS | FILE_RENAME_FLAG_POSIX_SEMANTICS
            info.FileNameLength = len(name) * 2
            ct.memmove(ct.addressof(info) + self.RenameInfo.FileName.offset, name.encode("utf-16-le"), len(name) * 2)
            if self.k32.SetFileInformationByHandle(h, 22, buf, size):   # FileRenameInfoEx
                return
            err = ct.get_last_error()
        finally:
            self.k32.CloseHandle(h)
        if err in (5, 32, 33):   # access denied, sharing violation, lock violation: the target is held now; the caller retries
            raise PermissionError(13, f"{ct.FormatError(err)} (WinError {err})", str(dst))
        self.posix_rename = False   # not supported here (invalid parameter, not supported, invalid function ...): the classic replace
        return os.replace(src, dst)


_win = _Win()


def _read_once(p):
    return _win.read_text(p) if _win.ok else Path(p).read_text(encoding="utf-8")


def load_index(kind):
    """The index, or {} when the mirror has none yet. An index that exists but cannot be read raises Unreadable."""
    p = MIRROR / kind / "index.json"
    try:
        text = read_text(p)
    except FileNotFoundError:
        return {}
    except OSError as e:
        raise Unreadable(f"{rel(p)} cannot be read now ({e}). Nothing was written; try again in a moment.") from None
    try:
        index = json.loads(text)
    except ValueError as e:
        index = e
    if not isinstance(index, dict):
        raise Unreadable(f"{rel(p)} cannot be read ({index if isinstance(index, Exception) else 'it does not hold an object'}). Nothing was written. "
                         f"Restore it with python tools/backup.py restore {rel(MIRROR / 'state.json')} (puts back the waiting list and both indexes together, "
                         "as one set); moving it aside makes the next pull read every item again.")
    return index


def atomic_write(p, text):
    """Write the whole file or none of it: a temporary file in the same folder, then a replace. The temporary file's name is this
    writer's own, so two writers of the same file never mix their bytes: the last replace wins whole.

    On Windows a replace is refused while another handle holds the file without share-delete (a reader using Python's open(), a scanner,
    the sync client) and for an instant while another writer replaces the same file; read_text readers do not block it (see _Win). A
    refusal is retried with growing, jittered waits for up to REPLACE_WAIT_S; after that it raises PermissionError naming the file and how
    long it waited, the temporary file is removed and the file keeps its old text."""
    return _atomic(p, lambda tmp: tmp.write_text(text, encoding="utf-8"))


def atomic_write_bytes(p, data):
    """atomic_write for bytes, written exactly as given (the in-app apply's writes and Undo's put-backs: pullkit/apply.py _write)."""
    return _atomic(p, lambda tmp: tmp.write_bytes(data))


def _atomic(p, fill):
    p = Path(p)
    tmp = p.with_name(f"{p.name}.{os.getpid()}-{threading.get_ident()}.tmp")
    try:
        fill(tmp)
        start, wait, refusals = time.monotonic(), 0.005, 0
        while True:
            try:
                _win.replace(tmp, p)
                return p
            except PermissionError as e:
                refusals += 1
                waited = time.monotonic() - start
                if waited >= REPLACE_WAIT_S:
                    raise PermissionError(e.errno, f"{rel(p)} could not be replaced: another program held it for {waited:.1f} s "
                                                   f"({refusals} refusals; {e.strerror}). The file keeps its old text.") from e
                time.sleep(min(wait * (0.5 + random.random()), REPLACE_WAIT_S - waited + 0.001))
                wait = min(wait * 2, 0.2)
    finally:
        try:
            tmp.unlink()
        except OSError:   # replaced already (the usual case), or held: the cleanup removes *.tmp
            pass


@contextlib.contextmanager
def index_lock(kind):
    """Hold <kind>/index.lock: one writer of that index at a time, between processes and between threads. Raises Busy when another
    step keeps it past INDEX_WAIT_S. A writer that dies while holding it leaves the file, and the next writer takes it over at once."""
    import buildlock
    lock = buildlock.Lock(path(kind, "index.lock"))
    try:
        lock.acquire(wait_seconds=INDEX_WAIT_S)
    except buildlock.LockTimeout as e:
        raise Busy(f"{rel(MIRROR / kind / 'index.json')} is being saved by another step ({e}). Nothing was written; run this step again.") from None
    try:
        yield
    finally:
        lock.release()


def save_index(kind, index):
    """Replace the whole index (a new mirror, a test's fixture). A writer that changes some entries uses commit or update_index, which keep
    what other runs saved meanwhile."""
    with index_lock(kind):
        _write_index(kind, index)


def _write_index(kind, index):
    atomic_write(path(kind, "index.json"), json.dumps(index, indent=1, ensure_ascii=False, sort_keys=True) + "\n")


def _stamp(kind, entry):
    """What orders two copies of one item: Jira's `updated` time, a Confluence page's version number. None when the entry has none."""
    v = entry.get("updated" if kind == "jira" else "version") if isinstance(entry, dict) else None
    if kind != "jira":
        return v if isinstance(v, int) and not isinstance(v, bool) else None
    for parse in (lambda s: datetime.strptime(s, "%Y-%m-%dT%H:%M:%S.%f%z"), datetime.fromisoformat):
        try:
            t = parse(v)
        except (TypeError, ValueError):
            continue
        return t if t.tzinfo else None   # only times with an offset compare safely
    return None


def read_time():
    """The moment a copy of an item is read from Atlassian, taken before the request, for the entry's read_at (see _stale)."""
    return datetime.now(timezone.utc).isoformat(timespec="microseconds")


def _read_at(entry):
    v = entry.get("read_at") if isinstance(entry, dict) else None
    try:
        t = datetime.fromisoformat(v)
    except (TypeError, ValueError):
        return None
    return t if t.tzinfo else None


def _stale(kind, mine, theirs, patch=False):
    """True when the index already holds a later copy of this item than the one being written, so the copy there stays.
    A whole entry without a stamp (a placeholder for a page that could not be read) does not replace one that has a stamp; a patch
    without one (a page's place in the tree) is applied to whatever is there.
    The same stamp does not mean the same content: a Confluence comment or attachment leaves the page's version as it was. So between
    two copies with the same stamp the one read later stays (read_at, taken before its request); a copy read earlier, for example by a
    crawl that saves its pages minutes after reading them, does not put back an older comment or attachment list. When either copy has
    no read time (an entry saved before read_at existed), the copy written now wins, as before."""
    t = _stamp(kind, theirs)
    if t is None:
        return False
    m = _stamp(kind, mine)
    if m is None:
        return not patch
    if m != t:
        return m < t
    rm, rt = _read_at(mine), _read_at(theirs)
    return rm is not None and rt is not None and rm < rt


def _put(kind, index, entries, merge=False):
    """Put entries into index (in place); return the keys kept out as older than the copy already there.
    merge=True adds each entry's fields to the entry there instead of replacing it."""
    stale = set()
    for k, e in entries.items():
        there = index.get(k)
        if _stale(kind, e, there, patch=merge):
            stale.add(k)
        elif merge and isinstance(there, dict) and isinstance(e, dict):
            index[k] = dict(there, **e)
        else:
            index[k] = e
    return stale


def update_index(kind, entries, merge=False):
    """Save entries ({key: entry}) into the index as it is on disk now, under the index lock, and return the keys kept out as older
    (_stale). For a writer that changes no mirror file; one that also writes files uses commit, so files and entries stay together."""
    if not entries:
        return set()
    with index_lock(kind):
        index = load_index(kind)
        stale = _put(kind, index, entries, merge)
        if len(stale) < len(entries):
            _write_index(kind, index)
        return stale


def digest(text):
    return hashlib.sha1((text or "").encode("utf-8")).hexdigest()[:16]


def write(rel, text):
    return atomic_write(path(*rel.split("/")), text)


def read(rel):
    try:
        return read_text(MIRROR.joinpath(*rel.split("/")))
    except FileNotFoundError:
        return ""


# ------------------------------------------------------------------ one run's mirror writes: all or none
def commit(kind, files, entries, merge=False):
    """Write a run's mirror files ({relative path: text}) and index entries ({key: entry}) so that an interruption leaves all of them applied
    or, until recover(kind) runs, none. Under the index lock: a journal an interrupted run left is finished first (so this one never replaces
    it), the whole set is written to journal/<kind>.json (one atomic write), put in place, and the journal is removed. An entry older than
    the copy on disk is kept out with its files (_stale); the keys kept out are returned. merge=True: see _put.
    The pull queues its rows before it calls this, so a change is on the waiting list before the mirror says it was seen."""
    if not files and not entries:
        return set()
    with index_lock(kind):
        _recover(kind)
        write(f"journal/{kind}.json", json.dumps({"files": files, "index": entries, "merge": merge}, ensure_ascii=False))
        return _apply(kind, files, entries, merge)


def recover(kind):
    """Finish a commit an interruption cut short; True when there was one. Repeating it is harmless. It waits while another run commits
    (the index lock). A journal that cannot be read raises Unreadable."""
    if not (MIRROR / "journal" / f"{kind}.json").exists():
        return False   # nothing to finish: a commit in progress removes its own journal
    with index_lock(kind):
        return _recover(kind)


def _recover(kind):
    """recover() with the index lock already held."""
    p = MIRROR / "journal" / f"{kind}.json"
    text = read(f"journal/{kind}.json")
    if not text:
        return False
    try:
        j = json.loads(text)
        files, entries, merge = dict(j["files"]), dict(j["index"]), bool(j.get("merge"))
    except (ValueError, KeyError, TypeError, AttributeError) as e:
        raise Unreadable(f"{rel(p)} cannot be read ({e}): an interrupted pull left it. Nothing was written. Move it aside and fetch again; "
                         "the rows it belongs to are already on the waiting list, and the next fetch reads those items again.") from None
    _apply(kind, files, entries, merge)
    return True


def _item_of(name):
    """The item a mirror file belongs to (jira/issues/CUD-1.md and diffs/CUD-1.md: CUD-1), or None for a file that is no single item's."""
    p = PurePosixPath(name)
    return p.stem if p.parent.as_posix() in ITEM_FOLDERS else None


def _apply(kind, files, entries, merge=False):
    """Put a journal's files and entries in place, with the index lock held, then remove the journal. Returns the keys kept out as older;
    their files are not written either, so the mirror file and its index entry always describe the same copy."""
    index = load_index(kind) if entries else {}
    stale = _put(kind, index, entries, merge) if entries else set()
    for name, body in files.items():
        if _item_of(name) not in stale:
            write(name, body)
    if len(stale) < len(entries):
        _write_index(kind, index)
    _drop(MIRROR / "journal" / f"{kind}.json")
    return stale


def _drop(p):
    p.unlink(missing_ok=True)
