"""Mantis housekeeping: safe automatic cleanup plus a health report (MANTIS-IMP-015).

    python tools/maintain.py             clean up and write the health report now
    python tools/maintain.py --if-due    do it only if the last run was 7+ days ago (the session-start hook uses this)
    python tools/maintain.py --report    health report only, no cleanup (build_map.py uses this on every rebuild)

Cleanup touches only things that are regenerated or temporary: __pycache__ folders, editor and
OS temp files, old site build folders in %TEMP%, extracted inbox copies whose original has
gone. Backups are never trimmed here (tools/backup.py owns their retention). Source snapshots:
duplicate exports and superseded binaries are only reported while the owner's pause (2026-11-20) is on; with
"auto_prune_sources": true in local settings they go, each superseded one keeping its page-marked text, with a zip backup first. It never deletes knowledge, digests, outputs or archives.
Writes mantis/knowledge/map/health.md and health.json.
"""
import json, os, re, shutil, sys, tempfile, time
import noconsole; noconsole.install()   # no console windows from background work (tools/noconsole.py)
from datetime import date, datetime
from itertools import combinations
from pathlib import Path
import textcache

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
M = ROOT / "mantis"
MAP = M / "knowledge" / "map"
STAMP = MAP / ".maintained"
TODAY = date.today()


def prune_source_snapshots():
    """Duplicate exports and superseded binaries in 01_sources (MANTIS-IMP-089, owner decision 2026-10-11).
    PAUSED by the owner on 2026-11-20 until the preservation rules are proven (improvement plan, M13): by default nothing is
    removed and the plan is only reported. To turn it back on, put {"auto_prune_sources": true} in mantis/config/settings.json."""
    try:
        import prune_sources, local_config
        if not local_config.load().get("auto_prune_sources", False):   # paused: no plan either, it hashed every source for ~47 s (H11)
            print("Source pruning is paused; nothing was deleted. What it would remove: python tools/prune_sources.py")
            return []
        dupes, superseded = prune_sources.plan()
        if not (dupes or superseded):
            return []
        prune_sources.apply(dupes, superseded)
        return ([f"source duplicate {f.relative_to(M).as_posix()}" for f, _ in dupes]
                + [f"superseded source {f.relative_to(M).as_posix()} (text kept)" for f in superseded])
    except Exception as e:
        return [f"source pruning skipped ({e})"]


JUNK = ("*.tmp", "~$*", "*.bak", ".~lock*", "Thumbs.db", ".DS_Store")
TMP_GRACE = 3600   # seconds: a younger *.tmp may be a write in progress, which an atomic write renames into place a moment later
OWNER_GRACE = 86400   # seconds: a younger ~$ file is likely the owner file of a document open in Office, which blocks its deletion


def _in_state_bak(p):
    """Nothing under mantis/state is junk: it holds the tools' own records and, in bak/, the one-step undo copies (datafile.bak_path)."""
    parts = p.parts
    return any(parts[i:i + 2] == ("mantis", "state") for i in range(len(parts) - 1))


def junk_files(root=None, now=None):
    """Editor and system leftovers that cleanup() deletes: never under 01_sources, never a *.tmp younger than TMP_GRACE
    (deleting one mid-write made that write fail; the next cleanup takes it if it is still there), and never a ~$ file younger than OWNER_GRACE."""
    root, now = Path(root or ROOT), now or time.time()
    out = []
    for pat in JUNK:
        for p in root.rglob(pat):
            try:
                if not p.is_file() or "01_sources" in p.parts or _in_state_bak(p) or (pat == "*.tmp" and now - p.stat().st_mtime < TMP_GRACE) \
                        or (pat == "~$*" and now - p.stat().st_mtime < OWNER_GRACE):
                    continue
            except OSError:   # gone or held this instant
                continue
            out.append(p)
    return out


def cleanup():
    removed = [f"diagram candidate image ({n})" for n in range(prune_asset_files())]
    for p in list(ROOT.rglob("__pycache__")):
        shutil.rmtree(p, ignore_errors=True)
        removed.append(p.relative_to(ROOT).as_posix())
    held = []
    for p in junk_files():
        try:
            p.unlink(missing_ok=True)
        except OSError:   # held by another program: left for the next run, and named; one held file never stops the weekly run
            held.append(p.relative_to(ROOT).as_posix())
            continue
        removed.append(p.relative_to(ROOT).as_posix())
    if held:
        removed.append(f"left {len(held)} held file(s) for next time: {', '.join(held[:3])}")
    for p in Path(tempfile.gettempdir()).glob("mantis-site-*"):
        if time.time() - p.stat().st_mtime > 86400:
            shutil.rmtree(p, ignore_errors=True)
            removed.append(f"%TEMP%/{p.name}")
    try:   # task list: archive yesterday's done items, drop archive entries older than 7 days
        sys.path.insert(0, str(Path(__file__).parent))
        from daily import tasks_store
        tasks_store.load()
    except (ImportError, OSError, ValueError) as e:
        print(f"Task housekeeping skipped: {e}", file=sys.stderr)
    packets = M / "mirror" / "packets"   # pull packets: a digested one was copied to 01_sources; the mirror copy is a working file
    for p in packets.glob("*.md") if packets.exists() else []:
        if time.time() - p.stat().st_mtime > 30 * 86400:
            p.unlink(missing_ok=True)
            removed.append(f"mirror/packets/{p.name}")
    # Backups are never trimmed here (improvement plan, IMP-120 step 5): tools/backup.py owns the daily copies' retention
    # (14 days plus one a week for 8 weeks), and any other zip, such as the one made before a prune, is kept.
    ext = M / "00_inbox" / ".extracted"
    if ext.exists():
        originals = {p.stem for p in (M / "00_inbox").iterdir() if p.is_file()}
        for p in ext.glob("*.md"):
            if p.stem not in originals:
                p.unlink()
                removed.append(p.relative_to(ROOT).as_posix())
    removed += prune_source_snapshots()
    return removed


def load(name):
    p = MAP / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def prune_asset_files():
    """Weekly: image files of unregistered candidates go; they are extracted again when needed (MANTIS-IMP-067)."""
    try:
        sys.path.insert(0, str(Path(__file__).parent))
        import assets
        return assets.prune_files()
    except (ImportError, OSError) as e:
        print(f"Image pruning skipped: {e}", file=sys.stderr)
        return 0


FRESH_AREA = "Needs review: a dependency changed"


def _evidence(text):
    """A change's evidence as the reader sees it. A file dependency has no line counts, and "(None lines before, None now)" is noise."""
    t = str(text or "")
    return "" if not t or "None lines" in t else t


def freshness_health(add, skipped, root=None):
    """Items whose dependency changed (tools/freshness.py). The check is imported late and may be missing or fail: then the
    area is reported as not verified, so an earlier finding stays visible and is never counted as resolved. Nothing here clears
    a finding; freshness.py owns that. One current item per affected item, keyed by the finding's own key."""
    try:
        import freshness
        res = freshness.check(root=root) if root is not None else freshness.check()
        findings, gaps, unassessed = list(res.get("findings") or []), list(res.get("gaps") or []), int(res.get("unassessed") or 0)
    except Exception as e:
        skipped(FRESH_AREA, f"Dependency-change check skipped: {e}")
        return
    findings = [f for f in findings if f.get("kind") != "core"]   # core documents already have their own Health line (corefresh)
    for f in findings:
        ch = f.get("changed") or []
        what = "; ".join(f"{c.get('label') or c.get('dep', '')}" + (f" ({_evidence(c.get('evidence'))})" if _evidence(c.get("evidence")) else "") for c in ch) or "a dependency"
        label = f.get("label") or f.get("item", "")
        reason = f.get("reason", "") if not str(f.get("reason", "")).startswith(label) else ""   # the reason often repeats the sentence before it
        msg = (f"{label} depends on {what}, which changed since it was last reviewed. {reason} "
               f"Open {f.get('link', '')} and check it. When done: `python tools/freshness.py review {f.get('item', '')} no_change|updated`.")
        add("todo", FRESH_AREA, " ".join(msg.split()), key=f["key"], link=f.get("link", ""), state="pending",
            kind=f.get("kind", ""), label=label, deps=[c.get("label") or c.get("dep", "") for c in ch])   # for the site's grouped line (site_app.health_view)
    if unassessed:
        add("info", FRESH_AREA, f"Freshness not assessed for {unassessed} tracked item(s): a baseline was recorded, so their present content is not confirmed current. "
                                "`python tools/freshness.py review <item> no_change|updated` marks one reviewed.", key="freshness:baseline", state="unverified")
    if gaps:
        add("info", FRESH_AREA, f"{len(gaps)} dependency gap(s) in freshness tracking. " + " ".join(gaps) +
                                " Not every relationship is tracked. `python tools/freshness.py check` lists them.", key="freshness:gaps", state="info")


def _repo_rel(card):
    """A card's path from the repository: a bare <slug>.md also matches the card's snapshots in 03_archive, and the restore refuses it."""
    try:
        return Path(card["path"]).resolve().relative_to(ROOT.resolve()).as_posix()
    except (KeyError, TypeError, ValueError):
        return f"<path of {card.get('slug', 'the card')}>.md"


def uncited_card_alerts(add, skipped):
    """Health rows for a card that lost a citation since the last build, or lists a source it never cites (IMP-093)."""
    from checks import healthstate
    try:   # a card that lost a citation since the last build, or lists a source it never cites (IMP-093)
        alerts = json.loads(textcache.read(MAP / "cards-cited.json")).get("alerts", [])
        if alerts:   # an alert is kept 7 days; report it only while the card still lists the document and still does not cite it
            from knowledge import cards as cards_mod; from knowledge import frontmatter
            now_cards = {c["slug"]: c for c in cards_mod.load(frontmatter.parse)}
            for al in alerts:
                c = now_cards.get(al["slug"])
                if c is not None and healthstate.alert_still_holds(al["what"], cards_mod.uncited_sources(c)):
                    add("warn", "Cards", f"{al['slug']} {al['what']} (found {al['on']}). Check the card's text; python tools/backup.py restore {_repo_rel(c)} brings back the last copy.",
                        key="uncited:" + healthstate.alert_key(al["slug"], al["what"]))
    except (OSError, ValueError):   # no record yet: the first build after this change only records
        pass
    except Exception as e:   # cards could not be re-read: earlier alerts stay visible as not verified, never resolved
        skipped("Cards", f"Card citation re-check skipped: {e}")


def lint_message(lint):
    """The Health line for `entry.py check` problems. Only a "which is not in any register" line names a missing entry: an id in any other
    line (a file holding two entries, a heading that does not match its file) exists, and was listed as missing before (L12, 2026-12-29)."""
    missing = sorted({m.group(1) for l in lint for m in [re.search(r"cites (MANTIS-(?:GAP|ASM|CFL)-\d+), which is not in any register", l)] if m})
    return f"{len(lint)} register problem(s)" + (f"; digests cite entries that do not exist: {', '.join(missing)}" if missing else "") + ". Run `python tools/entry.py check`."


def report():
    sys.path.insert(0, str(Path(__file__).parent))
    import entry; from checks import healthstate
    items = []  # (level, area, message)
    add = lambda lvl, area, msg, key=None, **extra: items.append({"level": lvl, "area": area, "msg": msg, **({"key": key} if key else {}), **extra})
    unverified_areas = set()   # areas whose check did not run: "nothing found" is not the same as "not checked" (tools/checks/healthstate.py)

    def skipped(area, msg):
        add("info", area, msg)
        unverified_areas.add(area)

    lint = entry.check()
    if lint:
        add("warn", "Registers", lint_message(lint))

    # Citations that resolve to nothing, and card claims the verifier found unsupported (MANTIS-IMP-078, 079)
    import citations, support
    cf = citations.scan()
    errs, warns = [f for f in cf if f["level"] == "error"], [f for f in cf if f["level"] == "warning"]
    if errs:
        add("warn", "Citations", f"{len(errs)} citation(s) resolve to nothing: " + "; ".join(f"{f['where']} line {f['line']}: {f['msg']}" for f in errs[:3])
            + ". Run `python tools/citations.py`; fix the citation, never the source.")
    if warns:
        add("info", "Citations", f"{len(warns)} citation warning(s): a source not linked to its card, or a business rule with no source. Run `python tools/citations.py`.")
    sf = support.findings()
    # Two different checks, reported apart: does the cited source support the claim (claim verification), and does
    # another source dispute it (counterevidence: searched only among the card's sources and the closest, MANTIS-IMP-082)
    bad = [v for v in sf if v["verdict"] in ("contradicted", "unsupported")]
    soft = [v for v in sf if v["verdict"] in ("partially supported", "indeterminate")]
    disputed = [v for v in sf if v["counterevidence"]]
    if bad:
        add("warn", "Claims", f"{len(bad)} card claim(s) not supported by their own cited source: "
            + "; ".join(f"{v['card']}: \"{v['claim'][:70]}\" ({v['verdict']})" for v in bad[:3])
            + ". Run `python tools/support.py report`. The card keeps its claim until you decide.")
    if disputed:
        add("warn", "Counterevidence", f"{len(disputed)} card claim(s) another source qualifies or disputes: "
            + "; ".join(f"{v['card']}: \"{v['claim'][:70]}\"" for v in disputed[:3])
            + ". Searched only among the card's sources and the closest ones, so a clean result is not proof. Run `python tools/support.py report`.")
    if soft:
        add("info", "Claims", f"{len(soft)} card claim(s) only partly supported (often a view stated as fact, or a dropped hedge) or too thin to judge. "
            "These verdicts vary between runs; treat them as prompts to reread. Run `python tools/support.py report`.")

    # Never ask twice (MANTIS-IMP-088): answered questions whose answer did not reach the register, and
    # wording the owner corrected that is still written as fact in cards, outputs or the roadmap.
    import answered
    unapplied = load("answers-unapplied.json") or []
    if unapplied:
        add("warn", "Answers", f"{len(unapplied)} answered question(s) would be asked again because the answer is not in the "
            f"entity register: {', '.join(unapplied[:6])}. Find them in mantis/03_archive/answers/ and apply them "
            "(docs/rules/workflow/answers.md, step 4).")
    st = answered.stale()
    if st:
        add("warn", "Wording", f"{len(st)} place(s) still use a word the owner corrected: "
            + "; ".join(f"{f}:{i} \"{h}\" (means {m})" for f, i, h, m in st[:4]) + ". Run `python tools/answered.py stale`.")

    # Owner actions (summaries to refresh, suggested cards, drafts, questions and names waiting) are on Home's
    # "Needs attention" list; this report keeps what is about Mantis itself (MANTIS-IMP-069).
    cards_md = (MAP / "cards.md").read_text(encoding="utf-8") if (MAP / "cards.md").exists() else ""
    split = re.search(r"(?ms)^## Cards to split.*?\n\n(.*?)(?=^## |\Z)", cards_md)
    for line in (split.group(1).strip().splitlines() if split else []):
        if line.startswith("- "):
            add("todo", "Cards", f"Too large to read cheaply, split into narrower cards (`parent:` in their front matter): {line[2:]}",
                key="split:" + re.split(r"[\s(\d]", line[2:].strip().lstrip("[`*"), maxsplit=1)[0].rstrip("]`*:,"))
    m = re.search(r"(\d+) of (\d+) documents are linked", cards_md)
    if m and m.group(1) != m.group(2):
        add("info", "Cards", f"{int(m.group(2)) - int(m.group(1))} document(s) are linked to no card (see map/cards.md).")

    inbox = [p for p in (M / "00_inbox").iterdir() if p.is_file()] if (M / "00_inbox").exists() else []
    import local_config
    _d = local_config.load().get("deferred_inbox", [])
    deferred = {str(x) for x in _d} if isinstance(_d, list) else set()   # set aside on purpose by the owner: not something waiting for them
    import inbox_outcomes
    _st = inbox_outcomes.refresh(write=False)
    for p in inbox:
        _r = _st["items"].get(p.name)
        if inbox_outcomes._is_ignored(p.name, _st["ignore"]) or (_r and _r["state"] in inbox_outcomes.HIDDEN):
            continue   # dismissed, used as reference, snoozed or ignored on purpose: not waiting for anyone
        age = (time.time() - p.stat().st_mtime) / 86400
        if p.name in deferred:
            add("info", "Deferred", f"{p.name} is deferred by you, waiting {age:.0f} day(s). Remove its name from deferred_inbox in mantis/config/settings.json to let the next pull read it.")
            continue
        kind = "answers" if p.name.startswith("answers-") else "edit" if p.name.startswith("edit-") else "file to ingest"
        add("warn" if age > 7 else "todo", "Inbox", f"{p.name} ({kind}) waiting {age:.0f} day(s).")

    assets = load("assets.json")
    tiers = assets.get("tiers", {}) if isinstance(assets, dict) else {}
    if tiers.get("candidate"):
        add("info", "Diagrams", f"{tiers['candidate']} image(s) from the sources wait for a look ({tiers.get('registered', 0)} registered so far). "
                                "`python tools/assets.py review` lists them, largest first.")

    try:
        import digesthealth
        for lvl, msg in digesthealth.problems(digesthealth.scan(M), digesthealth.mirror_sizes(M / "mirror")):
            add(lvl, "Digests", msg)
    except Exception as e:
        skipped("Digests", f"Digest-health check skipped: {e}")

    try:
        import classify
        docs = classify.corpus()
        w = json.loads(classify.CONFIG.read_text(encoding="utf-8"))
        pairs = classify.pair_scores(docs, w["weights"], floor=min(0.5, w["version"] - 0.05))
        import local_config   # pairs checked and known to be different documents (local settings): parts of one study read alike
        distinct = {frozenset(p) for p in local_config.load().get("classify_known_distinct_pairs", [])}
        pairs = [p for p in pairs if frozenset(p[1:]) not in distinct]
        near = [p for p in pairs if p[0] >= 0.5]
        if near:
            add("info", "Duplicates", "Near-duplicate digests (same card covers them): " + ", ".join(f"{x[-4:]}~{y[-4:]} ({s:.2f})" for s, x, y in near[:6]) + ".")
        if pairs and pairs[0][0] >= w["version"] - 0.05:
            add("warn", "Classifier", f"Two distinct digests score {pairs[0][0]:.2f}, close to the version cut-off {w['version']}; re-run `python tools/classify.py --calibrate`.")
    except Exception as e:
        skipped("Classifier", f"Duplicate check skipped ({e}).")
        unverified_areas.add("Duplicates")

    arch = M / "03_archive"
    size = sum(p.stat().st_size for p in arch.rglob("*") if p.is_file()) if arch.exists() else 0
    oldest = [p.name for p in arch.iterdir() if p.name != "README.md" and (time.time() - p.stat().st_mtime) / 86400 > 90] if arch.exists() else []
    try:   # each fact once (MANTIS-IMP-094): pages, epics and stories that say something twice
        import repeats
        rep = [p.stem for p in (M / "outputs").rglob("*.md") if p.name != "README.md" and repeats.check_file(p)]
        if rep:
            add("todo", "Repeats", f"{len(rep)} page(s), epic(s) or stor(ies) say something twice: {', '.join(rep[:6])}. "
                                   "python tools/repeats.py --outputs shows where.")
    except Exception as e:
        skipped("Repeats", f"Repetition check skipped: {e}")
    try:   # folder upkeep: old open reviews, loose outputs, stray .bak files, unlisted folders, size of %LOCALAPPDATA%/Mantis (tools/folderguide.py)
        import folderguide
        for lvl, area, msg in folderguide.upkeep():
            add(lvl, area, msg)
    except Exception as e:
        skipped("Folders", f"Folder upkeep check skipped: {e}")
    add("info", "Archive", f"03_archive holds {size / 1e6:.1f} MB" + (f"; older than 90 days: {', '.join(oldest[:6])}. The owner decides what to delete." if oldest else "."))

    try:   # work that waits too long to be committed cannot be rolled back or bisected (IMP-112 item 2): warn after a day
        import subprocess
        out = subprocess.run(["git", "status", "--porcelain"], cwd=str(ROOT), capture_output=True, text=True, timeout=20).stdout.splitlines()
        files = [ROOT / l[3:].strip().strip('"').split(" -> ")[-1] for l in out if l.strip()]
        ages = [(time.time() - f.stat().st_mtime) / 3600 for f in files if f.exists()]
        if len(files) >= 25 or any(a > 24 for a in ages):
            add("warn", "Commits", f"{len(files)} file(s) are uncommitted" + (f", the oldest changed {max(ages):.0f} h ago" if ages else "")
                + ". Commit per finished task so a change can be rolled back; ask Claude to commit.")
    except Exception as e:
        skipped("Commits", f"Uncommitted-work check skipped: {e}")

    try:   # a Jira Feature two cards list as theirs leaves every unlisted ticket unmapped (IMP-101)
        from atlassian import atl_client, atl_updates
        for feat, cards_ in atl_updates.shared_features(atl_client.load_config()).items():
            add("info", "Jira mapping", f"{feat} is the Jira Feature of {len(cards_)} cards ({', '.join(cards_)}); its tickets with no item of their own stay unmapped until mapped. "
                                        "List each story under its card in mantis/config/atlassian.json, or put `jira:` and `feature:` in the story so it maps itself.")
    except (ImportError, OSError, ValueError) as e:
        skipped("Jira mapping", f"Shared-Feature check skipped: {e}")

    uncited_card_alerts(add, skipped)

    import tempcheck   # old browser profiles and headless browsers left running in %TEMP% (tools/tempcheck.py)
    if tempcheck.problem():
        add("warn", "Temp", tempcheck.problem())

    import backup   # the daily copy of the owner's data, and sources that lack their second copy (tools/backup.py)
    if backup.problem():
        add("warn", "Backup", backup.problem())

    import buildlock   # a rebuild that could not get the build lock did not run (tools/buildlock.py)
    if buildlock.failure():
        add("warn", "Build", buildlock.failure())

    import reconcile_weekly   # the weekly reconcile's last run (tools/reconcile_weekly.py); silent until the task has run once
    if reconcile_weekly.problem():
        add("warn", "Reconcile", reconcile_weekly.problem())
    try:   # the evaluation routine's last result (tools/evaluate.py routine): last run, status counts, trend, regressions
        rp = M / "eval" / "routine.json"
        if rp.exists():
            r = json.loads(rp.read_text(encoding="utf-8"))
            import evaluate
            days = (datetime.now() - datetime.fromisoformat(r["when"])).days
            trend = " -> ".join(str(h["passed"]) for h in r["history"][-6:])
            st = ", ".join(f"{n} {k.replace('_', ' ')}" for k, n in sorted(r["status"].items()))
            if r["regressions"]:
                add("warn", "Evaluation", f"{len(r['regressions'])} case(s) that passed last time fail now: {', '.join(r['regressions'][:8])}. Last run {r['when'][:16]}: {evaluate.result_summary(r)}. python tools/evaluate.py compare")
            else:
                add("warn" if days >= 10 else "info", "Evaluation", f"Last run {r['when'][:16]}{f' ({days} days ago)' if days >= 10 else ''}: {evaluate.result_summary(r)}; no regressions. "
                    f"{len(r['unscored'])} case(s) have no current verifier verdict; they are not counted as passes.")
            import evaluate   # the gap between the real-question cases that exist and the ten planned, said plainly
            gap = evaluate.real_question_note(r)
            if gap:
                add("info", "Evaluation", gap)
        else:
            skipped("Evaluation", "No routine run yet. python tools/evaluate.py routine runs the free checks.")
    except Exception as e:   # advice only
        skipped("Evaluation", f"The evaluation summary could not be read: {e}")
    try:
        import corefresh
        for lvl, msg in corefresh.problems():
            add(lvl, "Core files", msg)
    except Exception as e:   # the check is advice; the health report goes on without it
        skipped("Core files", f"The core-file check could not run: {e}")

    freshness_health(add, skipped)   # items whose dependency changed (tools/freshness.py)

    import local_config   # local settings that exist but cannot be read are reported, not silently replaced by defaults
    if local_config.check():
        add("warn", "Settings", local_config.check())

    try:   # the self-running safety net (tools/guard.py): failing or stale checks
        import guard
        for lvl, msg in guard.problems():
            add("warn" if lvl == "warn" else "info", "Safety net", msg, state=("stale" if msg.startswith(guard.STALE_PREFIX) else "failed" if lvl == "warn" else "info"))
    except Exception as e:
        skipped("Safety net", f"Safety-net status skipped: {e}")

    for i in items:   # presentation state for the site, additive: pending (the owner can act), failed, stale (an earlier result), unverified (not checked), info
        i.setdefault("state", "info" if i["level"] == "info" else "pending")
    order = {"warn": 0, "todo": 1, "info": 2}
    items.sort(key=lambda i: order[i["level"]])
    MAP.mkdir(parents=True, exist_ok=True)
    # History (tools/checks/healthstate.py): items stays the CURRENT findings; what stopped, and what could not be checked, are added beside it
    today = TODAY.isoformat()
    prev, _status = healthstate.load_state(MAP / "health-state.json")
    state, split = healthstate.reconcile(prev, items, unverified_areas, today)
    healthstate.save_state(MAP / "health-state.json", state)
    stale, recent = healthstate.stale(state), healthstate.history(state)
    keep = ("area", "level", "msg", "first_seen", "last_seen", "resolved_on")   # a link lives on the current item only
    pick = lambda rs: [{k: r[k] for k in keep if k in r} for r in rs]
    textcache.write((MAP / "health.json"), json.dumps({"date": today, "items": items, "unverified": pick(stale), "resolved": pick(recent)}, indent=1))
    label = {"warn": "Fix", "todo": "To do", "info": "Note"}
    rows = ["# Mantis health", "", f"Generated {today} by `tools/maintain.py`.", ""]
    rows += [f"- **{label[i['level']]}** ({i['area']}): {i['msg']}" for i in items] or ["All clear."]
    if stale:
        rows += ["", "## Not verified this run", "", "These were reported before; their check did not run this time, so they are not resolved.", ""]
        rows += [f"- ({r['area']}): {r['msg']} Last seen {r['last_seen']}." for r in stale]
    if recent:
        rows += ["", "## Resolved", "", "No longer reported by a check that ran (latest 20).", ""]
        rows += [f"- ({r['area']}): {r['msg']} Resolved {r['resolved_on']}." for r in recent]
    textcache.write((MAP / "health.md"), "\n".join(rows) + "\n")
    report.unverified = len(stale)
    try:   # "How Mantis thinks": five answers from files that exist (tools/thinking.py); read-only, no model call
        import thinking
        textcache.write((MAP / "thinking.json"), json.dumps(thinking.gather(), indent=1, ensure_ascii=False))
    except Exception as e:   # advice only
        print(f"How Mantis thinks skipped: {e}")
    return items


def main(args):
    """Returns the exit code. --help and anything unknown only print the usage: cleanup deletes files, so nothing runs on a guess."""
    if any(a in ("-h", "--help", "help") for a in args):
        print(__doc__)
        return 0
    unknown = [a for a in args if a not in ("--if-due", "--report")]
    if unknown:
        print(f"Unknown argument(s): {' '.join(unknown)}. Nothing was cleaned up or written.\n{__doc__}", file=sys.stderr)
        return 2
    if "--if-due" in args and STAMP.exists() and (time.time() - STAMP.stat().st_mtime) < 7 * 86400:
        return 0
    failed = ""
    try:
        removed = [] if "--report" in args else cleanup()
    except Exception as e:   # L15: said in the line the next session start shows; the report still runs, and no stamp, so the next session retries
        removed, failed = [], f"{type(e).__name__}: {e}"
    items = report()
    if "--report" not in args:
        if not failed:
            STAMP.write_text(TODAY.isoformat() + "\n", encoding="utf-8")
        n = {k: sum(1 for i in items if i["level"] == k) for k in ("warn", "todo")}
        k = getattr(report, "unverified", 0)
        print("Maintenance: " + (f"the clean-up stopped ({failed}), to fix; it runs again at the next session start. " if failed else "")
              + f"removed {len(removed)} temporary item(s); health: {n['warn']} to fix, {n['todo']} to do{f', {k} unverified' if k else ''}. See mantis/knowledge/map/health.md.")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
