"""The source vault: a second copy of every source file, outside OneDrive (improvement plan, IMP-120 step 4). Stdlib only.

    python tools/vault.py add                 copy every file in 01_sources and 03_archive/sources into the vault (only what is new)
    python tools/vault.py verify              rehash every vaulted file; report any that no longer match their name
    python tools/vault.py status              coverage: which sources have two copies, which do not, what is text-only, the residual risk
    python tools/vault.py check               the weekly deep check, now: verify, status, then copy the new versions it finds (below)
    python tools/vault.py drill               whole-system restore drill: unpack the newest daily backup in a temp folder and check every digest's source resolves
    python tools/vault.py restore PATH --to DIR   put one source back (PATH as in `status`, for example mantis/01_sources/<document>/<date>.md)

The vault lives in %LOCALAPPDATA%/Mantis/vault, a different failure domain from the OneDrive folder: if a deletion syncs to OneDrive,
the vault keeps the file; if this disk fails, OneDrive keeps it. Files are stored once, named by their SHA-256, and never removed or
overwritten, so every version a path has ever had stays recoverable. Housekeeping never touches it; the daily backup run
(python tools/backup.py) only adds to it, and Health reports any source without a vault copy (problem(): path and size, no hashing).

The weekly deep check (deep_check) finds what that cheap check cannot: a vault copy that no longer matches its name or is missing, and
a source edited without a change in size. It rehashes every vault copy and every source, then copies the new versions it found, each
hashed before and after copying and never written over an existing file. The site server starts it from its daily backup step, in its
own thread, when the last complete check is a week old; a failed or unfinished one is repeated the next day. Its record,
vault/last-verify.json, says "running" from the start and "passed", "failed" or "incomplete" at the end. Health counts only a recent
"passed" as checked (check_problem). One writer at a time: add and the check hold vault/vault.lock.
Residual risk: both copies depend on this one laptop and one OneDrive account (a third, company-approved location can be added later).
"""
import hashlib, json, os, shutil, sys, tempfile, time
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
VAULT = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "Mantis" / "vault"
SOURCE_TREES = ["mantis/01_sources", "mantis/03_archive/sources"]
LAST_CHECK = "last-verify.json"
CHECK_DAYS = 7             # a passed deep check is repeated after a week
RETRY_HOURS = 24           # a failed or incomplete one the next day
OVERDUE_DAYS = 9           # Health warns when the last passed check is older than this
RUNNING_STALE_HOURS = 1    # a check takes seconds; one still "running" after an hour stopped without finishing


class VaultBusy(RuntimeError):
    """Another add or deep check holds the vault. Nothing was written."""


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def _replace(src, dst):
    """os.replace, retried: Windows refuses it for a moment while another process reads the target (Health reads MANIFEST.json and
    last-verify.json without the vault lock; OneDrive and scanners open files too)."""
    for attempt in range(6):
        try:
            return os.replace(src, dst)
        except PermissionError:
            if attempt == 5:
                raise
            time.sleep(0.2 * (attempt + 1))


def obj_path(digest, vault=None):
    return Path(vault or VAULT) / "objects" / digest[:2] / digest


def manifest_path(vault=None):
    return Path(vault or VAULT) / "MANIFEST.json"


def load_manifest(vault=None):
    p = manifest_path(vault)
    if not p.exists():
        return {"made": datetime.now().isoformat(timespec="seconds"), "items": {}}
    return json.loads(p.read_text(encoding="utf-8"))


def save_manifest(m, vault=None):
    p = manifest_path(vault)
    p.parent.mkdir(parents=True, exist_ok=True)
    m["updated"] = datetime.now().isoformat(timespec="seconds")
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(m, indent=1, ensure_ascii=False, sort_keys=True), encoding="utf-8")
    _replace(tmp, p)


def source_files(root=None):
    root = Path(root or ROOT)
    for tree in SOURCE_TREES:
        base = root / tree
        if base.is_dir():
            for dirpath, _, files in os.walk(base):
                for f in sorted(files):
                    p = Path(dirpath) / f
                    yield p.relative_to(root).as_posix(), p


@contextmanager
def _locked(vault=None, wait=60):
    """Hold vault/vault.lock (tools/buildlock.py: released if the holder dies). Raises VaultBusy after `wait` seconds."""
    import buildlock
    lock = buildlock.Lock(Path(vault or VAULT) / "vault.lock")
    try:
        lock.acquire(wait_seconds=wait)
    except buildlock.LockTimeout as e:
        raise VaultBusy(f"the source vault is busy ({e})") from None
    try:
        yield
    finally:
        lock.release()


def add(root=None, vault=None, wait=60, only=None):
    """Copy every source file not yet in the vault (only: just these relative paths). Returns counts and the paths that could not be read
    (a file open elsewhere) or whose copy did not match. Holds vault.lock; raises VaultBusy when another add or check keeps it past wait."""
    with _locked(vault, wait):
        return _add(root, vault, only)


def _add(root=None, vault=None, only=None):
    m = load_manifest(vault)
    known = 0
    copied, versions, unreadable, bad_copy = [], [], [], []
    for rel, p in source_files(root):
        if only is not None and rel not in only:
            continue
        try:
            digest = sha256(p)
        except OSError:
            unreadable.append(rel)
            continue
        dest = obj_path(digest, vault)
        if dest.exists() and dest.stat().st_size == p.stat().st_size:
            known += 1
        else:
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp = dest.with_suffix(".part")
            shutil.copyfile(p, tmp)
            if sha256(tmp) != digest:   # a copy that does not match is never kept
                tmp.unlink(missing_ok=True)
                bad_copy.append(rel)
                continue
            _replace(tmp, dest)
            copied.append(rel)
        history = m["items"].setdefault(rel, [])
        if not history or history[-1]["sha256"] != digest:
            history.append({"sha256": digest, "bytes": p.stat().st_size, "seen": datetime.now().isoformat(timespec="seconds")})
            versions.append(rel)
    save_manifest(m, vault)
    return {"new_objects": len(copied), "already_there": known, "new_versions_recorded": len(versions), "unreadable": unreadable,
            "bad_copy": bad_copy, "paths": len(m["items"]), "copied": copied, "versions": versions}


def verify(vault=None):
    """Rehash every object. Returns the objects whose content no longer matches their name, those that could not be read, and manifest
    entries whose object is missing."""
    base = Path(vault or VAULT) / "objects"
    corrupt, unreadable, checked = [], [], 0
    if base.is_dir():
        for dirpath, _, files in os.walk(base):
            for f in files:
                if f.endswith(".part"):
                    continue
                try:
                    same = sha256(Path(dirpath) / f) == f
                except OSError:
                    unreadable.append(f)
                    continue
                checked += 1
                if not same:
                    corrupt.append(f)
    return {"objects_checked": checked, "corrupt": corrupt, "unreadable": unreadable, "missing_objects": _missing(vault)}


def _missing(vault=None):
    out = []
    for rel, history in load_manifest(vault)["items"].items():
        for v in history:
            if not obj_path(v["sha256"], vault).exists():
                out.append(f"{rel} ({v['sha256'][:12]})")
    return out


def restore(rel, dest_dir, vault=None, version=-1):
    """Put one source back under dest_dir (its relative path is kept). Returns the new path. The copy is written beside the target and checked
    against its hash before it replaces anything, so a damaged vault copy leaves a file already there as it was. A file already there whose
    version the vault does not hold is vaulted first when dest_dir is this repository (so an edit made by mistake is replaced but stays
    recoverable, as the newest version of its path), and is never replaced anywhere else (FileExistsError). Holds vault.lock."""
    with _locked(vault):
        m = load_manifest(vault)
        if rel not in m["items"]:
            raise KeyError(f"{rel} is not in the vault")
        v = m["items"][rel][version]
        src = obj_path(v["sha256"], vault)
        if not src.exists():
            raise FileNotFoundError(f"the vault object for {rel} is missing")
        out = Path(dest_dir) / rel
        if out.exists():
            now = sha256(out)
            if now != v["sha256"] and not obj_path(now, vault).exists():
                if Path(dest_dir).resolve() != Path(ROOT).resolve():
                    raise FileExistsError(f"{out} holds a version the vault does not have: nothing was restored. Restore to an empty folder.")
                kept = _add(dest_dir, vault, only={rel})
                if rel not in kept["versions"] or kept["bad_copy"] or kept["unreadable"]:
                    raise OSError(f"{out} could not be vaulted before the restore: nothing was restored, and it is as it was")
        out.parent.mkdir(parents=True, exist_ok=True)
        tmp = out.with_name(f"{out.name}.{os.getpid()}.restore.part")
        try:
            shutil.copyfile(src, tmp)
            if sha256(tmp) != v["sha256"]:
                raise OSError(f"the vault copy of {rel} does not match its hash: nothing was restored, and {out} is as it was")
            _replace(tmp, out)
        finally:
            tmp.unlink(missing_ok=True)
        return out


def status(root=None, vault=None):
    """Coverage report. 'Two copies' means: the working file matches the vault copy, and the vault object is intact (size)."""
    m = load_manifest(vault)
    on_disk = dict(source_files(root))
    two, uncovered, changed, unreadable = [], [], [], []
    for rel, p in on_disk.items():
        history = m["items"].get(rel)
        try:
            digest = sha256(p)
        except OSError:
            unreadable.append(rel)
            continue
        if not history:
            uncovered.append(rel)
        elif history[-1]["sha256"] != digest:
            changed.append(rel)
        else:
            obj = obj_path(digest, vault)
            (two if obj.exists() and obj.stat().st_size == p.stat().st_size else uncovered).append(rel)
    kept_after_removal = sorted(r for r in m["items"] if r not in on_disk)
    def has_original(rel):   # the same document folder holds a file with the text file's date stem and a real extension
        folder, name = rel.rsplit("/", 2)[-2], rel.rsplit("/", 1)[-1][: -len("-text.md")]
        return any(o != rel and not o.endswith("-text.md") and o.rsplit("/", 2)[-2] == folder and o.rsplit("/", 1)[-1].startswith(name + ".")
                   for o in on_disk)
    text_only = sorted(r for r in on_disk if r.endswith("-text.md") and not has_original(r))
    return {"on_disk": len(on_disk), "two_copies": len(two), "uncovered": sorted(uncovered), "changed_since_vaulted": sorted(changed),
            "unreadable_now": sorted(unreadable), "kept_after_removal_from_working_tree": kept_after_removal, "text_only_originals": text_only,
            "paths_in_vault": len(m["items"]),
            "residual_risk": "Both copies depend on this one laptop and one OneDrive account. A company-approved third location would reduce that risk."}


def problem(root=None, vault=None):
    """A sentence for Health when a source file has no copy in the vault, else ''. Cheap enough for every build: it compares each file's
    path and size with the vault's list and checks the stored copy exists, without hashing. An edit that keeps a file's size is found by
    the weekly deep check (deep_check), not here."""
    try:
        items = load_manifest(vault)["items"]
    except (OSError, ValueError, KeyError) as e:
        return f"The source vault's list cannot be read ({e}), so sources may have no second copy: python tools/vault.py status"
    missing = []
    for rel, p in source_files(root):
        last = (items.get(rel) or [None])[-1]
        try:
            if not last or last["bytes"] != p.stat().st_size or not obj_path(last["sha256"], vault).exists():
                missing.append(rel)
        except OSError:   # open elsewhere or gone this instant: the next check sees it
            continue
    if not missing:
        return ""
    return (f"{len(missing)} source file(s) have no second copy in the vault, for example {missing[-1].replace('mantis/', '', 1)}. "
            "python tools/backup.py copies them (it runs at every session start).")


# ------------------------------------------------------------------ the weekly deep check
def _now():
    return datetime.now().isoformat(timespec="seconds")


def _save_check(vault, rec):
    p = Path(vault or VAULT) / LAST_CHECK
    p.parent.mkdir(parents=True, exist_ok=True)
    tmp = p.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(rec, indent=1, ensure_ascii=False), encoding="utf-8")
    _replace(tmp, p)


def deep_check(root=None, vault=None):
    """The weekly deep check (module docstring). Returns its record, also saved as vault/last-verify.json. When another add or check holds
    the vault it returns {"status": "busy"} and writes nothing."""
    try:
        with _locked(vault, wait=0):
            return _deep_check(root, vault)
    except VaultBusy:
        return {"status": "busy"}


def _deep_check(root, vault):
    rec = {"status": "running", "started": _now()}
    _save_check(vault, rec)   # a check that stops before the end leaves "running", which Health reports after an hour
    try:
        v = verify(vault)
        s = status(root, vault)
        todo = set(s["uncovered"]) | set(s["changed_since_vaulted"])
        a = _add(root, vault, only=todo) if todo else {"copied": [], "versions": [], "unreadable": [], "bad_copy": []}
        missing = _missing(vault)
        rec.update(objects_checked=v["objects_checked"], sources_checked=s["on_disk"] - len(s["unreadable_now"]),
                   damaged=v["corrupt"], missing=missing, recopied=sorted(set(v["missing_objects"]) - set(missing)),
                   changed=s["changed_since_vaulted"], new=sorted(set(s["uncovered"]) - set(a["unreadable"]) - set(a["bad_copy"])),
                   added=sorted(set(a["versions"]) | set(a["copied"])), bad_copy=a["bad_copy"],
                   unreadable=sorted(set(v["unreadable"]) | set(s["unreadable_now"]) | set(a["unreadable"])),
                   kept_only_in_vault=len(s["kept_after_removal_from_working_tree"]))
        rec["status"] = "failed" if rec["damaged"] or rec["missing"] or rec["bad_copy"] else ("incomplete" if rec["unreadable"] else "passed")
    except Exception as e:   # an error midway: the record must not say passed
        rec.update(status="incomplete", error=f"{type(e).__name__}: {e}")
    rec["finished"] = _now()
    _save_check(vault, rec)
    return rec


def last_check(vault=None):
    """The deep check's record: None before the first run, {"status": "unreadable", ...} when it cannot be read."""
    p = Path(vault or VAULT) / LAST_CHECK
    if not p.exists():
        return None
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        return {"status": "unreadable", "error": str(e)}
    return d if isinstance(d, dict) else {"status": "unreadable", "error": "not a JSON object"}


def _hours_since(stamp, now):
    try:
        return (now - datetime.fromisoformat(stamp)).total_seconds() / 3600
    except (TypeError, ValueError):
        return None


def check_due(vault=None, now=None):
    """True when the deep check should run: never ran, the last pass is a week old, the last failed or incomplete run a day old, or a run
    still marked "running" an hour after it started."""
    now = now or datetime.now()
    d = last_check(vault)
    if not d:
        return True
    if d.get("status") == "running":
        h = _hours_since(d.get("started"), now)
        return h is None or h >= RUNNING_STALE_HOURS
    h = _hours_since(d.get("finished"), now)
    return h is None or h >= (CHECK_DAYS * 24 if d.get("status") == "passed" else RETRY_HOURS)


def check_problem(vault=None, now=None):
    """A sentence for Health about the weekly deep check, or '' after a recent complete pass (and while a check runs)."""
    now = now or datetime.now()
    d = last_check(vault)
    run = "python tools/vault.py check"
    if d is None:
        return f"The weekly deep check of the source vault has not run yet, so no vault copy has been rehashed. The site server starts it; to run it now: {run}"
    st = d.get("status")
    if st == "unreadable":
        return f"The record of the weekly deep check of the source vault cannot be read ({d.get('error', '')}): {run}"
    if st == "running":
        h = _hours_since(d.get("started"), now)
        if h is not None and h < RUNNING_STALE_HOURS:
            return ""
        return (f"The weekly deep check of the source vault started {str(d.get('started', '?'))[:16].replace('T', ' ')} and did not finish, "
                f"so the vault counts as unchecked: {run}")
    when = str(d.get("finished", "?"))[:16].replace("T", " ")
    if st == "failed":
        n = lambda key, one, many: f"{len(d[key])} {one if len(d[key]) == 1 else many}" if d.get(key) else ""
        found = [x for x in (n("damaged", "vault copy no longer matches its hash", "vault copies no longer match their hash"),
                             n("missing", "vault copy is missing", "vault copies are missing"),
                             n("bad_copy", "new copy did not match its source", "new copies did not match their source")) if x]
        return (f"The weekly deep check of the source vault failed on {when}: {'; '.join(found)}. Nothing was overwritten or removed; "
                f"the list is in vault/{LAST_CHECK}.")
    if st == "incomplete":
        why = d.get("error") or (f"{len(d['unreadable'])} file(s) could not be read, for example {d['unreadable'][0]}" if d.get("unreadable") else "it stopped early")
        return f"The weekly deep check of the source vault on {when} did not complete ({why}), so the vault counts as unchecked: {run}"
    if st == "passed":
        h = _hours_since(d.get("finished"), now)
        if h is None or h > OVERDUE_DAYS * 24:
            return f"The source vault was last fully checked on {when}, more than {OVERDUE_DAYS} days ago: {run}"
        return ""
    return f"The weekly deep check of the source vault left an unknown result ({st}): {run}"


def drill(root=None, vault=None):
    """Whole-system restore drill (improvement plan, IMP-120 step 5). Unpacks the newest daily backup into a temp folder, then checks
    that every digest in it points at a source the vault holds: by its exact path, or, for an archived digest whose pointer went stale
    when its snapshot moved into the archive, through 03_archive/sources. Where the live file still exists its hash must match the
    vault copy. Changes nothing but the temp folder, which is removed. Saves the report next to the vault."""
    import re, zipfile
    import backup
    copies = backup.copies()
    if not copies:
        raise ValueError("there is no daily backup to restore from")
    when, zpath = copies[0]
    root = Path(root or ROOT)
    manifest = load_manifest(vault)["items"]
    tmp = Path(tempfile.mkdtemp(prefix="mantis-drill-"))
    try:
        with zipfile.ZipFile(zpath) as z:
            z.extractall(tmp)
            names = z.namelist()
            left_out = z.read(backup.SKIPPED).decode("utf-8").splitlines() if backup.SKIPPED in names else []   # files the copy could not read
        folders = {}
        for n in names:
            parts = n.split("/")
            if len(parts) > 2 and parts[0] == "mantis":
                folders[parts[1]] = folders.get(parts[1], 0) + 1
        exact, relocated, unresolved, mismatch, checked = 0, [], [], [], 0
        digests = sorted((tmp / "mantis" / "02_digests").glob("*.md")) + sorted((tmp / "mantis" / "03_archive").glob("*.md"))
        for d in digests:
            m = re.search(r"^source_file:\s*(\S+)", d.read_text(encoding="utf-8", errors="replace"), re.M)
            if not m:
                continue
            checked += 1
            key = "mantis/" + m.group(1)
            alt = key.replace("mantis/01_sources/", "mantis/03_archive/sources/", 1)
            hit, how = (key, "exact") if key in manifest else ((alt, "relocated") if alt in manifest else (None, ""))
            if not hit:
                unresolved.append(f"{d.name}: {m.group(1)}")
                continue
            digest = manifest[hit][-1]["sha256"]
            if not obj_path(digest, vault).exists():
                unresolved.append(f"{d.name}: {m.group(1)} (vault object missing)")
                continue
            live = root / hit
            if live.exists() and sha256(live) != digest:
                mismatch.append(hit)
            if how == "exact":
                exact += 1
            else:
                relocated.append(f"{d.name}: {m.group(1)} -> {hit.replace('mantis/', '', 1)}")
        report = {"backup": zpath.name, "backup_day": when, "files_in_backup": len(names), "folders_restored": folders,
                  "digests_with_a_source": checked, "resolved_exactly": exact, "resolved_through_the_archive": relocated,
                  "unresolved": unresolved, "live_file_differs_from_vault": mismatch, "left_out": left_out,
                  "passed": not unresolved and not mismatch and not left_out and all(f in folders for f in ("tasks", "growth", "config", "knowledge", "02_digests", "03_archive", "outputs"))}
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    out = Path(vault or VAULT) / "last-drill.json"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"when": datetime.now().isoformat(timespec="seconds"), "drill": report, "coverage": status(root, vault)},
                              indent=1, ensure_ascii=False), encoding="utf-8")
    return report


def _print_status(s):
    print(f"{s['on_disk']} source files on disk; {s['two_copies']} have two verified copies (OneDrive folder and vault); {s['paths_in_vault']} paths in the vault.")
    for key, label in (("uncovered", "not in the vault"), ("changed_since_vaulted", "changed since they were vaulted (run add)"),
                       ("unreadable_now", "open in another program right now"),
                       ("kept_after_removal_from_working_tree", "no longer in the working folder but kept in the vault")):
        if s[key]:
            print(f"  {len(s[key])} {label}: {', '.join(s[key][:3])}{' ...' if len(s[key]) > 3 else ''}")
    if s["text_only_originals"]:
        print(f"  {len(s['text_only_originals'])} are text-only: the original binary was removed on 2026-10-11; only the page-marked text exists.")
    print("Residual risk:", s["residual_risk"])


def _print_check(r):
    if r["status"] == "busy":
        print("vault check: another copy or check is using the vault; nothing was checked. Run it again in a minute.")
        return
    print(f"vault check {r['status']}: {r.get('objects_checked', 0)} vault copies and {r.get('sources_checked', 0)} sources rehashed; "
          f"{len(r.get('added', []))} source(s) copied as a new version or a new file.")
    for key, label in (("damaged", "vault copy no longer matches its hash"), ("missing", "vault copy missing"), ("bad_copy", "new copy did not match"),
                       ("unreadable", "could not be read"), ("recopied", "missing copy put back from the working file"), ("changed", "edited since vaulted")):
        if r.get(key):
            print(f"  {label}: {', '.join(r[key][:5])}{' ...' if len(r[key]) > 5 else ''}")
    if r.get("error"):
        print("  error:", r["error"])


if __name__ == "__main__":
    a = sys.argv[1:]
    if a[:1] == ["add"]:
        r = add()
        print(f"vault add: {r['new_objects']} new file(s) copied, {r['already_there']} already there, {r['new_versions_recorded']} new version(s) recorded, "
              f"{r['paths']} paths in all.")
        for key in ("unreadable", "bad_copy"):
            if r[key]:
                print(f"  {key}: {r[key]}")
    elif a[:1] == ["verify"]:
        r = verify()
        print(f"vault verify: {r['objects_checked']} files rehashed; {len(r['corrupt'])} corrupt, {len(r['missing_objects'])} missing, "
              f"{len(r['unreadable'])} could not be read.")
        for x in r["corrupt"][:5] + r["missing_objects"][:5] + r["unreadable"][:5]:
            print("  ", x)
        sys.exit(1 if r["corrupt"] or r["missing_objects"] or r["unreadable"] else 0)
    elif a[:1] == ["status"]:
        _print_status(status())
    elif a[:1] == ["check"]:
        r = deep_check()
        _print_check(r)
        sys.exit(0 if r["status"] == "passed" else 1)
    elif a[:1] == ["drill"]:
        r = drill()
        print(f"restore drill from the {r['backup_day']} backup ({r['files_in_backup']} files; folders: {', '.join(sorted(r['folders_restored']))}).")
        print(f"  {r['digests_with_a_source']} digests name a source: {r['resolved_exactly']} resolve exactly, "
              f"{len(r['resolved_through_the_archive'])} only through the archive (stale pointer), {len(r['unresolved'])} unresolved.")
        for x in r["unresolved"][:5] + r["live_file_differs_from_vault"][:5]:
            print("   ", x)
        print("  PASSED" if r["passed"] else "  FAILED")
        sys.exit(0 if r["passed"] else 1)
    elif a[:1] == ["restore"] and len(a) >= 4 and a[2] == "--to":
        print("restored to", restore(a[1], a[3]))
    else:
        print(__doc__)
