"""The source vault: a second copy of every source file, outside OneDrive (improvement plan, IMP-120 step 4). Stdlib only.

    python tools/vault.py add                 copy every file in 01_sources and 03_archive/sources into the vault (only what is new)
    python tools/vault.py verify              rehash every vaulted file; report any that no longer match their name
    python tools/vault.py status              coverage: which sources have two copies, which do not, what is text-only, the residual risk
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
    text_only = sorted(r for r in on_disk if r.endswith("-text.md"))
    return {"on_disk": len(on_disk), "two_copies": len(two), "uncovered": sorted(uncovered), "changed_since_vaulted": sorted(changed),
            "unreadable_now": sorted(unreadable), "kept_after_removal_from_working_tree": kept_after_removal, "text_only_originals": text_only,
            "paths_in_vault": len(m["items"]),
            "residual_risk": "Both copies depend on this one laptop and one OneDrive account. A company-approved third location would remove that."}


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
    elif a[:1] == ["restore"] and len(a) >= 4 and a[2] == "--to":
        print("restored to", restore(a[1], a[3]))
    else:
        print(__doc__)
