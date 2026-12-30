"""Card pass, code first: code drafts, one model call proposes, code checks, the owner applies exactly the bytes shown.

    python tools/cardpass.py draft <card>        the card's new sources, the edits code drafts and the pack one call would get (free, nothing written)
    python tools/cardpass.py propose <card> [--model M] [--out FILE]
                                                 one model call; every edit checked; the proposal saved with its diff and sha256 (no card is written)
    python tools/cardpass.py show <card|FILE>    the saved proposal: accepted and refused edits, the diff and the sha
    python tools/cardpass.py apply <card|FILE> --sha <sha shown>
                                                 write the proposed card, only if it is still exactly what was shown (never unattended)

Code does what code can (algorithms report, candidate 1): the card's linked sources not yet in its summary (cards.link "new"), each
one's Summary, Business Rules, Known Gaps and dated sections, the dates and statuses they state, and a draft of which section each
belongs in. One bare call (onecall.call, role "cardpass") turns that into edits {section, old_text, new_text, cites}. Every edit is
checked by code (tools/knowledge/cardpass_check.py) and a refused one is listed with its reason. The cited sources of accepted edits join the
card's source_documents. Nothing new on the card: no call.

How approval binds to bytes: the proposal stores the card's sha256 when it was made (base_sha), the exact proposed bytes and their
sha256 (proposed_sha). apply needs the proposed sha as shown (16 characters at least), and refuses unless the card on disk still has
base_sha and the bytes it would write hash to proposed_sha. So what is written is what the owner saw, or nothing. A backup comes first;
the write is logged in the knowledge history (tools/knowledge/knowledge_log.py). It is not a job: no button or schedule starts it.

The same call may also propose, for this card only (pull.md 3.3 and 3.5): a Potential Resolution for one of the card's open questions,
a suggestion for the owner, or a follow-up with someone. Each is checked by code (cardpass_check.check_question, check_todo) and a
refused one is listed with its reason. Code writes the status text, always "Potential Resolution (...)", so a card pass never closes,
resolves or confirms anything. When there are such actions, the sha to give is approval_sha: it covers the card's bytes and every
action, so apply does exactly what was shown or nothing; it also refuses when a question's status changed since the proposal.
The headline is not proposed: it belongs to a full pull's brief, and a single-card pass skips it (jobs.py refresh-card).
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import base64, difflib, hashlib, json, os, re
from datetime import date, datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import onecall; from knowledge import cards; from knowledge import cardpass_check as chk; from knowledge import frontmatter
from knowledge.queryterms import section

ROOT = Path(__file__).resolve().parent.parent
M = ROOT / "mantis"
PROPOSALS = M / "tasks" / "cardpass"
MAX_SOURCES, MAX_EDITS = 6, 8
CUT = {"summary": 900, "rules": 1500, "gaps": 600, "dated": 1200}
FOLD = (("rules", "Business rules agreed so far"), ("gaps", "Open points for grooming"))   # where a source's section goes, when the card has it


def _backup(path):
    import cardreview
    cardreview._backup(path)   # the same backup, and the same refusal when the copy left the card out


BACKUP = _backup   # replaced in tests
MAX_QUESTIONS, MAX_TODOS, MAX_OPEN = 6, 5, 15


# What apply does beyond the card; each is replaced in tests.
def _entry_status(rid):
    """(file, current status text) of a register entry, read from its file (never from the map, which may be older)."""
    import entry
    p, text = entry.read(rid)
    m = entry.STATUS_RE.search(text)
    return p, (" ".join(m.group(0).split())[len("- **Status:**"):].strip() if m else "")


def _set_status(rid, status):
    import entry
    entry.cmd_status(rid, status)   # never a final state: owner_gate passes a Potential Resolution through and refuses a close


def _suggest(items):
    import tasks; from daily import tasks_store
    tmp = tasks_store.DIR / ".cardpass-suggest.json"
    tasks_store.DIR.mkdir(parents=True, exist_ok=True)
    tmp.write_text(json.dumps(items, ensure_ascii=False), encoding="utf-8")
    try:   # joins today's suggestions, where the owner adds or dismisses each one; approved, so never dropped by the cap of 10 (L29)
        saved = tasks.cmd_suggest(str(tmp), add=True, force=True) or []
    finally:
        tmp.unlink(missing_ok=True)
    titles = {str(s.get("title", "")).lower() for s in saved}
    return all(str(i.get("title", ""))[:200].lower() in titles for i in items)   # False: not on today's list


def _followup(f):
    import followups
    return not followups.add(f["person"], f["topic"], f["detail"], f["card"], f["kind"], "", f["source"]).get("duplicate")   # False: it was already open


def _followup_open(f):
    import followups
    try:
        return followups.is_open(f["person"], f["topic"], f["card"], f["kind"])
    except OSError:   # an unreadable list: apply still refuses a duplicate under the lock
        return False


ENTRY_STATUS, SET_STATUS, SUGGEST, FOLLOWUP, FOLLOWUP_OPEN = _entry_status, _set_status, _suggest, _followup, _followup_open


def sha(b):
    return hashlib.sha256(b).hexdigest()


def source_text(doc):
    p = cards.DIGESTS / f"{doc}.md"
    return p.read_text(encoding="utf-8") if p.exists() else None


def day_words(iso):
    d = date.fromisoformat(iso)
    return f"{d.day} {d.strftime('%B')} {d.year}"


def load_card(slug):
    import cardreview
    (c,), _, _ = cardreview._linked(slug)
    return c


def draft(slug):
    """What code knows before any call: the new sources, what each says, and the edits it drafts (section, sources, dates, statuses)."""
    c = load_card(slug)
    raw = c["path"].read_bytes()
    text = raw.decode("utf-8").replace("\r\n", "\n")
    secs = chk.sections(text)
    seen = sorted(d for h in secs for d in chk.dates(h) if h.startswith("Changes of "))
    last = seen[-1] if seen else ""
    sources, todo = [], []
    for d in c["new"][:MAX_SOURCES]:
        t = source_text(d) or ""
        fm, body = frontmatter.split(t)
        ev = chk.evidence_text(t)
        dated = [(h, x.strip()[:CUT["dated"]]) for h, x in re.findall(r"(?ms)^## (\d{4}-\d{2}-\d{2})\s*\n(.*?)(?=^## |\Z)", body) if h > last][-3:]
        s = {"id": d, "title": fm.get("original_title", ""), "document_date": fm.get("document_date", ""),
             "summary": section(body, "Summary")[:CUT["summary"]], "rules": section(body, "Business Rules")[:CUT["rules"]],
             "gaps": section(body, "Known Gaps")[:CUT["gaps"]], "dated": dated,
             "dates": sorted(chk.dates(ev)), "statuses": sorted(chk.statuses(ev))}
        sources.append(s)
        for h, _ in dated:
            name = f"Changes of {day_words(h)}"
            todo.append({"section": name, "cites": [d], "dates": [h], "how": "add to it" if name in secs else "new section"})
        for key, name in FOLD:
            if s[key] and name in secs:
                todo.append({"section": name, "cites": [d], "dates": [], "how": "fold in or correct"})
        if not any(x["cites"] == [d] for x in todo):
            when = s["document_date"] if re.fullmatch(r"\d{4}-\d{2}-\d{2}", s["document_date"]) else ""
            name = f"Changes of {day_words(when)}" if when else next(iter(secs), "")
            todo.append({"section": name, "cites": [d], "dates": [when] if when else [], "how": "summarise"})
    try:   # the card's open questions, as the pull packet lists them (pullkit/commands.py)
        items = json.loads((ROOT / "mantis" / "knowledge" / "map" / "open-items.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        items = []
    on_card = [o for o in items if isinstance(o, dict) and c["slug"] in (o.get("features") or []) and o.get("kind") in ("gap", "assumption", "conflict")]
    # A card can hold dozens: the MAX_OPEN that share the most words with the new sources are shown, and how many were not is said in the pack and the report
    words = lambda t: {w for w in re.findall(r"[a-z]{4,}", str(t).lower())}
    said = words(" ".join(str(s[k]) for s in sources for k in ("title", "summary", "rules", "gaps")) + " " + " ".join(x for s in sources for _, x in s["dated"]))
    ranked = sorted(on_card, key=lambda o: -len(words(o.get("topic", "")) & said))   # stable: equal scores keep the map's order
    return {"card": slug, "path": c["path"], "raw": raw, "text": text, "linked": list(c["linked"]), "sections": list(secs),
            "sources": sources, "candidates": todo, "left": c["new"][MAX_SOURCES:], "open": {o["id"]: o for o in ranked[:MAX_OPEN]},
            "open_not_shown": max(0, len(on_card) - MAX_OPEN)}


INSTRUCTIONS = """You fold new sources into a product card for its owner, who relies on it and may pass it to leadership. Use ONLY the
card and the sources below. Write each fact once, specifically (who, what, when as the source states it), in the card's plain style.
Return JSON only: {"edits": [at most 8 edits], "self_rating": {...}}. Each edit:
{"section": "an existing heading of the card, or 'Changes of <day Month year>' for a new dated section",
  "old_text": "text copied exactly from the card that this edit replaces; it must occur once in the card. Empty only to add to the end of the section or to start the new dated section",
  "new_text": "the replacement, in the card's style: plain sentences, the source id in brackets after each fact",
  "cites": ["the source ids this edit rests on"]}
Rules: every fact comes from a cited source; quote only words that are in it; no date, status, number or name that a cited source does not
state; keep every qualifier the card or the source has ("may", "planned", "proposed", "not yet"): a planned item stays planned; never mark a
question answered or a decision made; do not repeat what the card already says. When a source changes what the card says, never drop or
overwrite the card's claim: keep the earlier claim's source id, write what changed ("earlier: X (id); now: Y (id)") and cite both.
Code drafted the edits listed last: use, fix or drop them.
When the sources change nothing on the card, return no edits and say why in the self-rating's reason.
You may also return, in the same JSON object:
"questions": [at most 6 of {"id": "an open question listed below", "strength": "Strong or Moderate", "evidence": "one plain sentence: what the
  source says that may answer it, keeping its qualifiers", "quote": "at least three words copied exactly from the cited source", "cites": ["one source id"]}]
  Only when a source bears on that question with Strong or Moderate evidence. This records a Potential Resolution for the owner to judge; it
  never closes the question, so never say it is answered, closed or resolved.
"todos": [at most 5 of {"kind": "suggestion" (a deadline, or something the owner must do or ask) or "followup" (owed by or to someone else),
  "title": "one plain line, no IDs", "why": "one sentence from the source", "who": "the person, as the source names them, or empty",
  "direction": "raise (the owner must ask them) or wait (the owner waits on them), for a followup", "cites": ["source ids"]}]
"""


def pack(d):
    start, end = chk.curated_span(d["text"])
    parts = [INSTRUCTIONS + "\n" + onecall.RATE, "", f"=== CARD {d['card']} (the part you may edit) ===", d["text"][start:end].strip(), "", "=== NEW SOURCES ==="]
    for s in d["sources"]:
        parts.append(f"--- {s['id']} \"{s['title'][:100]}\"" + (f", document date {s['document_date']}" if s["document_date"] else "") + " ---")
        parts += [f"{label}:\n{s[k]}" for k, label in (("summary", "Summary"), ("rules", "Business Rules"), ("gaps", "Known Gaps")) if s[k]]
        parts += [f"Dated section {h}:\n{x}" for h, x in s["dated"]]
        parts.append(f"Dates it states: {', '.join(s['dates']) or 'none'}. Statuses it states: {', '.join(s['statuses']) or 'none'}.")
    if d.get("open"):
        parts += ["", "=== OPEN QUESTIONS ON THIS CARD (id [status]: topic) ==="]
        parts += [f"- {o['id']} [{o.get('status', '')}]: {str(o.get('topic', ''))[:200]}" for o in d["open"].values()]
        if d.get("open_not_shown"):
            parts.append(f"({d['open_not_shown']} more open questions on this card are not listed: these are the {MAX_OPEN} that share the most words with the new sources.)")
    parts += ["", "=== DRAFTED BY CODE (section, sources, dates) ==="]
    parts += [f"- {x['section']} ({x['how']}): {', '.join(x['cites'])}" + (f"; dates {', '.join(x['dates'])}" if x["dates"] else "") for x in d["candidates"]]
    return "\n".join(parts)


def parse(reply):
    """(edits, self-rating) from the reply; edits is None when the reply holds no JSON edits. A bare list is read as the edits."""
    m = re.search(r"\{.*\}|\[.*\]", reply or "", re.S)
    try:
        v = json.loads(m.group(0)) if m else None
    except ValueError:
        return None, None
    if isinstance(v, dict) and isinstance(v.get("edits"), list):
        return v["edits"], onecall.rating(v)
    return (v, None) if isinstance(v, list) else (None, onecall.rating(v))


def parse_extra(reply):
    """(questions, todos) the reply proposes beside its edits; [] for each when it proposes none or is not an object."""
    m = re.search(r"\{.*\}", reply or "", re.S)
    try:
        v = json.loads(m.group(0)) if m else {}
    except ValueError:
        return [], []
    v = v if isinstance(v, dict) else {}
    return [x for x in (v.get("questions") or []) if x] if isinstance(v.get("questions"), list) else [], \
        [x for x in (v.get("todos") or []) if x] if isinstance(v.get("todos"), list) else []


def approval_sha(proposed_sha, actions):
    """What the owner's sha binds: the card's proposed bytes alone, or with actions, those bytes and every action exactly as shown."""
    return proposed_sha if not actions else sha((proposed_sha + "\n" + json.dumps(actions, sort_keys=True, ensure_ascii=False)).encode("utf-8"))


def _insert(text, at, block):
    head, block = text[:at].rstrip("\n"), block.strip("\n")
    joint = "\n" if block.startswith("- ") and head.rsplit("\n", 1)[-1].startswith("- ") else "\n\n"   # a bullet joins the list above it
    return head + joint + block + "\n\n" + text[at:].lstrip("\n")


def fold(text, e):
    """text with one checked edit made, or (None, why) when an earlier edit took its place."""
    if e["old_text"]:
        if text.count(e["old_text"]) != 1:
            return None, "overlaps an earlier edit"
        return text.replace(e["old_text"], e["new_text"], 1), ""
    secs = chk.sections(text)
    if e["section"] in secs:
        return _insert(text, secs[e["section"]][1], e["new_text"]), ""
    return _insert(text, chk.curated_span(text)[1], f"## {e['section']}\n\n{e['new_text']}"), ""


def front(text, cites):
    """The cited sources join source_documents (newest first); `updated` becomes today when the card has it."""
    m = frontmatter.FRONT.match(text.lstrip("\ufeff"))
    if not m or not cites:
        return text
    off = len(text) - len(text.lstrip("\ufeff"))
    block = m.group(1)
    line = re.search(r"(?m)^source_documents:\s*\[(.*)\]\s*$", block)
    have = [x.strip() for x in line.group(1).split(",") if x.strip()] if line else []
    add = sorted((c for c in set(cites) if c not in have), reverse=True)
    if not add:
        return text
    new_line = f"source_documents: [{', '.join(add + have)}]"
    block = block[:line.start()] + new_line + block[line.end():] if line else block + "\n" + new_line
    block = re.sub(r"(?m)^updated:.*$", f"updated: {date.today().isoformat()}", block, count=1)
    return text[:off + m.start(1)] + block + text[off + m.end(1):]


def diff(a, b):
    return "\n".join(difflib.unified_diff(a.splitlines(), b.splitlines(), "card now", "card after apply", n=2, lineterm=""))


def propose(slug, model=None, out=None, settings=None):
    if settings is None:
        import local_config
        settings = local_config.load()
    d = draft(slug)
    if not d["sources"]:
        return {"card": slug, "status": "nothing new", "calls": 0}
    prompt = pack(d)
    r = onecall.call(prompt, "cardpass", model=model)   # model: job_models "cardpass" in local settings (opus recommended), or --model
    edits, rated = parse(r["text"]) if r["ok"] else ([], None)
    accepted, rejected, text = [], [], d["text"]
    if edits is None:
        r["error"] = "the reply held no JSON edits"
        edits = []
    for e in edits[:MAX_EDITS]:
        ok, why, e2 = chk.check(e, d["text"], d["linked"], source_text, settings)
        if ok:
            after, why = fold(text, e2)
            if after is not None:
                text = after
                accepted.append(e2)
                continue
        rejected.append({"edit": e, "reason": why})
    rejected += [{"edit": e, "reason": f"more than {MAX_EDITS} edits; only the first {MAX_EDITS} are read"} for e in edits[MAX_EDITS:]]
    questions, todos = parse_extra(r["text"]) if r["ok"] else ([], [])
    actions, refused, today, seen = [], [], date.today().isoformat(), set()
    for q in questions[:MAX_QUESTIONS]:
        ok, why, a = chk.check_question(q, d.get("open", {}), d["linked"], source_text, today)
        if ok and a["id"] in seen:
            ok, why = False, f"a second status for {a['id']}; only the first is kept"
        if ok:
            try:
                a["was"] = ENTRY_STATUS(a["id"])[1]   # from the entry's own file: apply refuses if it is no longer this
            except SystemExit as e:
                ok, why = False, f"its entry could not be read: {e.code}"
        if ok:
            seen.add(a["id"])
            actions.append(a)
        else:
            refused.append({"item": q, "reason": why})
    for t in todos[:MAX_TODOS]:
        ok, why, a = chk.check_todo(t, d["card"], d["linked"], source_text)
        if ok and a["type"] == "followup" and FOLLOWUP_OPEN(a):   # M10: never the same follow-up twice
            ok, why = False, "already an open follow-up with this person on this card"
        (actions.append(a) if ok else refused.append({"item": t, "reason": why}))
    refused += [{"item": x, "reason": f"more than {MAX_QUESTIONS} question statuses; only the first {MAX_QUESTIONS} are read"} for x in questions[MAX_QUESTIONS:]]
    refused += [{"item": x, "reason": f"more than {MAX_TODOS} to-dos; only the first {MAX_TODOS} are read"} for x in todos[MAX_TODOS:]]
    text = front(text, [c for e in accepted for c in e["cites"]])
    marked = []
    if r["ok"] and not r["error"]:   # M9: every source read and not cited becomes "reviewed" in the same approved bytes, so no pass reads it again
        import cardreview
        cited = {c for e in accepted for c in e["cites"]}
        marked = [s["id"] for s in d["sources"] if s["id"] not in cited]
        if marked:
            entries = cards.reviewed_map(frontmatter.split(text)[0])
            entries.update({doc: cards.doc_fingerprint(doc) for doc in marked})
            text = cardreview.with_ids(text, entries, slug)
    nl = "\r\n" if b"\r\n" in d["raw"] else "\n"
    data = (text.replace("\n", nl) if nl != "\n" else text).encode("utf-8")
    prop = {"version": 1, "card": slug, "path": d["path"].resolve().relative_to(ROOT.resolve()).as_posix(),
            "created": datetime.now().isoformat(timespec="seconds"), "base_sha": sha(d["raw"]), "proposed_sha": sha(data),
            "proposed_b64": base64.b64encode(data).decode("ascii"), "diff": diff(d["text"], text), "accepted": accepted, "rejected": rejected,
            "sources": [s["id"] for s in d["sources"]], "left_for_next_pass": d["left"], "open_not_shown": d.get("open_not_shown", 0), "calls": 1, "pack_chars": len(prompt),
            "model_error": r["error"], "usage": r["usage"], "self_rating": rated, "actions": actions, "refused_actions": refused,
            "approval_sha": approval_sha(sha(data), actions), "marked_read": marked,
            "status": "edits proposed" if accepted or actions else "sources read, nothing to add" if marked else "no edit passed the checks"}
    p = Path(out) if out else PROPOSALS / f"{slug}.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(prop, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    prop["file"] = str(p)
    return prop


def _rel(path):
    try:
        return Path(path).resolve().relative_to(ROOT.resolve()).as_posix()
    except ValueError:
        return str(path)


def proposal_path(target):
    p = Path(target)
    return p if p.suffix == ".json" else PROPOSALS / f"{target}.json"


def report(prop):
    if prop.get("status") == "nothing new":
        return f"{prop['card']}: nothing new to fold in; no model call was made."
    lines = [f"{prop['card']}: {len(prop['accepted'])} edit(s) passed the checks, {len(prop['rejected'])} refused. Sources read: {', '.join(prop['sources'])}."]
    if prop.get("model_error"):
        lines.append(f"The model call gave no usable reply: {prop['model_error']}. Nothing was proposed from it.")
    else:
        lines.append(onecall.rating_line(prop.get("self_rating")) + " (the model's own rating, not part of the card)")
    lines += [f"  REFUSED ({x['reason']}): {str((x['edit'] or {}).get('section', '') if isinstance(x['edit'], dict) else '')[:60]}" for x in prop["rejected"]]
    lines += [f"  renamed: {', '.join(e['normalised'])}" for e in prop["accepted"] if e.get("normalised")]
    if prop.get("open_not_shown"):
        lines.append(f"Open questions not shown to the model: {prop['open_not_shown']} (it saw the {MAX_OPEN} that share the most words with the new sources); judge the rest in chat if a source bears on them.")
    if prop.get("marked_read"):
        lines.append(f"Recorded as read, nothing more to take from them (reviewed_documents; undo with cardreview.py unmark): {', '.join(prop['marked_read'])}.")
    if prop.get("left_for_next_pass"):
        lines.append(f"Left for the next pass (more than {MAX_SOURCES} new sources): {', '.join(prop['left_for_next_pass'])}.")
    acts = prop.get("actions") or []
    for x in prop.get("refused_actions") or []:
        item = x["item"] if isinstance(x.get("item"), dict) else {}
        lines.append(f"  REFUSED ({x['reason']}): {str(item.get('id') or item.get('title') or '')[:60]}")
    if acts:
        lines += ["", "Also on apply (each checked by code; nothing is closed or resolved):"]
        for a in acts:
            if a["type"] == "question":
                lines.append(f"  {a['id']} status: \"{a['was']}\" becomes \"{a['status']}\"  (quote: \"{a['quote'][:100]}\")")
            elif a["type"] == "suggestion":
                lines.append(f"  suggestion for today: {a['title']}" + (f" ({a['who']})" if a["who"] else "") + f"  [{a['source']}]")
            else:
                lines.append(f"  follow-up, {a['kind']} {a['person']}: {a['topic']}  [{a['source']}]")
    if prop["accepted"] or acts or prop.get("marked_read"):
        code = prop.get("approval_sha") or prop["proposed_sha"]
        lines += (["", prop["diff"]] if prop["accepted"] or prop.get("marked_read") else ["", "The card itself does not change."])
        lines += ["", f"sha256 of the proposed card: {prop['proposed_sha']}"] + ([f"sha256 of the card and the actions above: {code}"] if acts else [])
        lines.append(f"To do exactly this: python tools/cardpass.py apply {prop['card']} --sha {code[:16]}")
    return "\n".join(lines)


def apply(target, given):
    if os.environ.get("MANTIS_UNATTENDED"):
        sys.exit("Refused: an unattended job cannot apply a card pass. Only the owner does, after reading the diff. Nothing was written.")
    p = proposal_path(target)
    try:
        prop = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        sys.exit(f"No readable proposal at {p}. Nothing was written.")
    if prop.get("applied"):
        sys.exit(f"Refused: this proposal was applied on {prop['applied']}. Nothing was written.")
    if prop.get("applied_partly"):
        sys.exit(f"Refused: this proposal was applied in part on {prop['applied_partly']['at']}; repeating it would do some of it twice. Propose again. Nothing was written.")
    given = (given or "").strip().lower()
    acts = prop.get("actions") or []
    code = approval_sha(prop["proposed_sha"], acts)   # recomputed from the file: an action edited after the proposal changes it
    if len(given) < 16 or not code.startswith(given):
        sys.exit("Refused: the sha given is not the sha of this proposal (give at least the 16 characters shown; with actions, the sha of the card and the actions). Nothing was written.")
    data = base64.b64decode(prop["proposed_b64"])
    if sha(data) != prop["proposed_sha"]:
        sys.exit("Refused: the bytes in the proposal file no longer match the sha that was shown. Propose again. Nothing was written.")
    path = ROOT / prop["path"]
    now = path.read_bytes() if path.exists() else b""
    if sha(now) != prop["base_sha"]:
        sys.exit("Refused: the card changed since the proposal was made, so the diff shown is no longer what would change. Propose again. Nothing was written.")
    if data == now and not acts:
        sys.exit("Nothing to apply: no edit passed the checks. Nothing was written.")
    entries = {}
    for a in (x for x in acts if x["type"] == "question"):   # every precondition before any write
        try:
            ep, cur = ENTRY_STATUS(a["id"])
        except SystemExit as e:
            sys.exit(f"Refused: {a['id']} could not be read ({e.code}). Nothing was written.")
        if cur != a["was"]:
            sys.exit(f"Refused: {a['id']} changed since the proposal (now \"{cur[:80]}\"). Propose again. Nothing was written.")
        entries[a["id"]] = ep
    from knowledge import knowledge_log
    done, files = [], []
    if data != now:
        BACKUP(path)   # before the lock: a backup can take seconds, the lock is held for milliseconds
        import buildlock
        try:
            with cards.card_lock():   # a rebuild cannot write the card between this check and the replace (M8, 2026-12-29)
                if (path.read_bytes() if path.exists() else b"") != now:
                    sys.exit("Refused: the card changed since the proposal was made, so the diff shown is no longer what would change. Propose again. Nothing was written.")
                tmp = path.with_name(path.name + ".part")
                tmp.write_bytes(data)
                os.replace(tmp, path)
                if sha(path.read_bytes()) != prop["proposed_sha"]:
                    path.write_bytes(now)
                    sys.exit("The written card did not read back as proposed, so the previous card was put back. Nothing else was done.")
        except buildlock.LockTimeout as e:
            sys.exit(f"Refused: the card is busy ({e}). Nothing was written; try again in a moment.")
        done.append(f"{len(prop['accepted'])} card edit(s)" + (f", {len(prop['marked_read'])} source(s) recorded as read" if prop.get("marked_read") else ""))
        files.append(prop["path"])
    for a in acts:   # after the card; each one said as it happens, so a failure part-way leaves a clear record of what was done
        try:
            if a["type"] == "question":
                BACKUP(entries[a["id"]])
                SET_STATUS(a["id"], a["status"])
                files.append(_rel(entries[a["id"]]))
                done.append(f"{a['id']}: Potential Resolution")
            elif a["type"] == "suggestion":
                added = SUGGEST([{k: a[k] for k in ("title", "why", "who", "priority", "source")}])
                done.append(f"suggestion: {a['title'][:60]}" if added is not False else f"suggestion NOT added (not on today's list): {a['title'][:60]}")
            else:
                added = FOLLOWUP(a)
                done.append(f"follow-up with {a['person']}" if added is not False else f"follow-up with {a['person']} was already open (not added again)")
        except (Exception, SystemExit) as e:
            prop["applied_partly"] = {"at": datetime.now().isoformat(timespec="seconds"), "done": done, "stopped_at": a, "error": str(getattr(e, "code", e))[:300]}
            p.write_text(json.dumps(prop, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            knowledge_log.record("cardpass.apply", "applied part of a card pass proposal", files, approval=f"sha256:{code[:16]}",
                                 detail=f"card {prop['card']}: done {'; '.join(done) or 'nothing'}; stopped at {a['type']}", outcome="partial")
            sys.exit(f"Stopped part-way: done {'; '.join(done) or 'nothing'}. Not done: {a['type']} ({str(getattr(e, 'code', e))[:200]}) and anything after it. "
                     "The proposal file records this; propose again for the rest.")
    prop["applied"] = datetime.now().isoformat(timespec="seconds")
    p.write_text(json.dumps(prop, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    ok = knowledge_log.record("cardpass.apply", "applied a card pass proposal", files, approval=f"sha256:{code[:16]}",
                              detail=f"card {prop['card']}: {'; '.join(done)}; from {len({c for e in prop['accepted'] for c in e['cites']} | {c for a in acts for c in a.get('cites', [])})} source(s)")
    print(f"Applied to {prop['card']}: {'; '.join(done)}. Run python tools/build_map.py to refresh the site." + knowledge_log.suffix(ok))
    return path


def _opt(a, name):
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else None


def main(a):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a[:1] == ["draft"] and len(a) == 2:
        d = draft(a[1])
        pk = pack(d) if d["sources"] else ""
        print(pk or f"{a[1]}: nothing new to fold in; propose would make no model call.")
        print(f"\n({len(d['sources'])} new source(s), {len(d['candidates'])} drafted edit(s), pack {len(pk)} characters, about {len(pk) // 4} tokens)")
    elif a[:1] == ["propose"] and len(a) >= 2:
        print(report(propose(a[1], model=_opt(a, "--model"), out=_opt(a, "--out"))))
    elif a[:1] == ["show"] and len(a) == 2:
        print(report(json.loads(proposal_path(a[1]).read_text(encoding="utf-8"))))
    elif a[:1] == ["apply"] and len(a) >= 2:
        apply(a[1], _opt(a, "--sha"))
    else:
        print(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
