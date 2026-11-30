"""The source vault: a second copy of every source file, outside OneDrive (improvement plan, IMP-120 step 4). Stdlib only.

    python tools/vault.py add                 copy every file in 01_sources and 03_archive/sources into the vault (only what is new)
    python tools/vault.py verify              rehash every vaulted file; report any that no longer match their name
    python tools/vault.py status              coverage: which sources have two copies, which do not, what is text-only, the residual risk
    python tools/vault.py drill               whole-system restore drill: unpack the newest daily backup in a temp folder and check every digest's source resolves
    python tools/vault.py restore PATH --to DIR   put one source back (PATH as in `status`, for example mantis/01_sources/<document>/<date>.md)

The vault lives in %LOCALAPPDATA%/Mantis/vault, a different failure domain from the OneDrive folder: if a deletion syncs to OneDrive,
the vault keeps the file; if this disk fails, OneDrive keeps it. Files are stored once, named by their SHA-256, and never removed or
overwritten, so every version a path has ever had stays recoverable. Housekeeping and the daily backup never touch it.
Residual risk: both copies depend on this one laptop and one OneDrive account (a third, company-approved location can be added later).
"""
import hashlib, json, os, shutil, sys, tempfile
from datetime import datetime
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
VAULT = Path(os.environ.get("LOCALAPPDATA", tempfile.gettempdir())) / "Mantis" / "vault"
SOURCE_TREES = ["mantis/01_sources", "mantis/03_archive/sources"]


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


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
    os.replace(tmp, p)


def source_files(root=None):
    root = Path(root or ROOT)
    for tree in SOURCE_TREES:
        base = root / tree
        if base.is_dir():
            for dirpath, _, files in os.walk(base):
                for f in sorted(files):
                    p = Path(dirpath) / f
                    yield p.relative_to(root).as_posix(), p


def add(root=None, vault=None):
    """Copy every source file not yet in the vault. Returns counts and the paths that could not be read (a file open elsewhere)."""
    m = load_manifest(vault)
    new_objects = known = versions = 0
    unreadable, bad_copy = [], []
    for rel, p in source_files(root):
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
            os.replace(tmp, dest)
            new_objects += 1
        history = m["items"].setdefault(rel, [])
        if not history or history[-1]["sha256"] != digest:
            history.append({"sha256": digest, "bytes": p.stat().st_size, "seen": datetime.now().isoformat(timespec="seconds")})
            versions += 1
    save_manifest(m, vault)
    return {"new_objects": new_objects, "already_there": known, "new_versions_recorded": versions, "unreadable": unreadable, "bad_copy": bad_copy,
            "paths": len(m["items"])}


def verify(vault=None):
    """Rehash every object. Returns the objects whose content no longer matches their name, and manifest entries whose object is missing."""
    base = Path(vault or VAULT) / "objects"
    corrupt, checked = [], 0
    if base.is_dir():
        for dirpath, _, files in os.walk(base):
            for f in files:
                if f.endswith(".part"):
                    continue
                checked += 1
                if sha256(Path(dirpath) / f) != f:
                    corrupt.append(f)
    missing = []
    for rel, history in load_manifest(vault)["items"].items():
        for v in history:
            if not obj_path(v["sha256"], vault).exists():
                missing.append(f"{rel} ({v['sha256'][:12]})")
    return {"objects_checked": checked, "corrupt": corrupt, "missing_objects": missing}


def restore(rel, dest_dir, vault=None, version=-1):
    """Put one source back under dest_dir (its relative path is kept). Verifies the hash after copying. Returns the new path."""
    m = load_manifest(vault)
    if rel not in m["items"]:
        raise KeyError(f"{rel} is not in the vault")
    v = m["items"][rel][version]
    src = obj_path(v["sha256"], vault)
    if not src.exists():
        raise FileNotFoundError(f"the vault object for {rel} is missing")
    out = Path(dest_dir) / rel
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, out)
    if sha256(out) != v["sha256"]:
        out.unlink(missing_ok=True)
        raise OSError(f"the restored copy of {rel} does not match its hash and was removed")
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
            "residual_risk": "Both copies depend on this one laptop and one OneDrive account. A company-approved third location would remove that."}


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
                  "unresolved": unresolved, "live_file_differs_from_vault": mismatch,
                  "passed": not unresolved and not mismatch and all(f in folders for f in ("tasks", "growth", "config", "knowledge", "02_digests", "03_archive", "outputs"))}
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
        print(f"vault verify: {r['objects_checked']} files rehashed; {len(r['corrupt'])} corrupt, {len(r['missing_objects'])} missing.")
        for x in r["corrupt"][:5] + r["missing_objects"][:5]:
            print("  ", x)
        sys.exit(1 if r["corrupt"] or r["missing_objects"] else 0)
    elif a[:1] == ["status"]:
        _print_status(status())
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
