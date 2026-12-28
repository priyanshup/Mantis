"""When to suggest a drafting skill: one line each, shown at most once a day, easy to dismiss, never run (docs/rules/workflow/drafting.md).

    python tools/skill_suggest.py              the suggestions due now (marks them shown today)
    python tools/skill_suggest.py peek         the same, without marking them shown
    python tools/skill_suggest.py dismiss KEY  stop suggesting that one (a new week, meeting or document gets a new key)

Signals, all read from files and clocks, no AI and no writes to knowledge:
  decision-record             a meeting digest from the last 3 days lists decisions and no decision entry cites it
  premortem-release-readiness a feature card in build whose review_on falls within the next 30 days
  weekly-impact-log           Friday from 13:00, once a week
  stakeholder-update          a recurring meeting named like leadership, steerco, director or 1-1 within the next 3 hours
  prd-reviewer                a file named like prd, spec or requirements arrived in the inbox in the last 2 days
  stakeholder-map             a conflict was added to the registers in the last 7 days (a contested initiative)
  quarterly-results-review    the last 10 days of a quarter, or the first 5 of the next
A signal is a heuristic: it only offers. The owner's choice of words in a request ("log this decision") runs the skill without any of this.
Shown and dismissed keys live in this instance's mantis/config/skill_suggestions.json.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json
import os
import re
import time
from datetime import date, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
M = ROOT / "mantis"
STATE = M / "config" / "skill_suggestions.json"
SAY = {
    "decision-record": "A recent meeting note lists decisions that are not recorded yet. Want a decision record drafted? (decision-record)",
    "premortem-release-readiness": "{what} nears its review date. Want a pre-mortem and readiness check? (premortem-release-readiness)",
    "weekly-impact-log": "It is Friday afternoon. Want your weekly impact log drafted? (weekly-impact-log)",
    "stakeholder-update": "{what} is coming up. Want a short update for it? (stakeholder-update or executive-one-pager)",
    "prd-reviewer": "{what} arrived and looks like a PRD or spec. Want it reviewed? (prd-reviewer)",
    "stakeholder-map": "A new conflict was recorded ({what}). Want a stakeholder map of who to align? (stakeholder-map)",
    "quarterly-results-review": "The quarter is ending. Want a quarterly results review drafted? (quarterly-results-review)",
}


def _state():
    try:
        d = json.loads(STATE.read_text(encoding="utf-8"))
        if isinstance(d, dict):
            d.setdefault("shown", {}); d.setdefault("dismissed", {})
            return d
    except (OSError, ValueError):
        pass
    return {"shown": {}, "dismissed": {}}


def _save(d):
    STATE.parent.mkdir(parents=True, exist_ok=True)
    tmp = STATE.with_suffix(f".{os.getpid()}.tmp")
    try:
        tmp.write_text(json.dumps(d, indent=1), encoding="utf-8")
        for attempt in range(6):   # a refused replace on Windows is tried again
            try:
                os.replace(tmp, STATE)
                break
            except PermissionError:
                if attempt == 5:
                    raise
                time.sleep(0.05 * (attempt + 1))
    finally:
        if tmp.exists():
            tmp.unlink()


def _recent(path, now, days):
    try:
        return datetime.fromtimestamp(path.stat().st_mtime) >= now - timedelta(days=days)
    except OSError:
        return False


def _decisions(now):
    out = []
    folder = M / "02_digests"
    cited = ""
    reg = M / "knowledge" / "registers" / "decisions"
    if reg.exists():
        cited = "\n".join(p.read_text(encoding="utf-8", errors="ignore") for p in reg.glob("*.md"))
    for p in sorted(folder.glob("*.md")) if folder.exists() else []:
        if not _recent(p, now, 3):
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        if re.search(r"(?im)^#{1,4}\s*decisions?\b|^\s*[-*]\s*\**decision\**\s*:", text) and p.stem.split("-v")[0] not in cited:
            out.append(("decision-record", f"decision:{p.name}", p.stem))
    return out[:1]


def _releases(now):
    from knowledge import frontmatter
    out = []
    for p in sorted((M / "knowledge" / "features").glob("*.md")) if (M / "knowledge" / "features").exists() else []:
        if p.name == "README.md":
            continue
        fm = frontmatter.parse(p.read_text(encoding="utf-8", errors="ignore"))
        if str(fm.get("status", "")).lower() != "build":
            continue
        try:
            due = date.fromisoformat(str(fm.get("review_on", ""))[:10])
        except ValueError:
            continue
        if 0 <= (due - now.date()).days <= 30:
            out.append(("premortem-release-readiness", f"release:{p.stem}:{due}", str(fm.get("title") or p.stem)))
    return out[:1]


def _friday(now):
    return [("weekly-impact-log", f"weekly:{now.isocalendar()[0]}-W{now.isocalendar()[1]}", "")] if now.weekday() == 4 and now.hour >= 13 else []


def meetings_source():
    """[(id, name, datetime)] of the owner's next recurring meetings. A test replaces this; the default reads the schedule."""
    import schedule
    out = []
    for m in schedule.meetings():
        d = schedule.next_date(m, date.today())
        if d:
            hh, mm = str(m.get("time", "00:00")).split(":")[:2]
            out.append((m.get("id", m.get("name")), str(m.get("name")), datetime.combine(d, datetime.min.time()).replace(hour=int(hh), minute=int(mm))))
    return out


def _meetings(now):
    for mid, name, at in meetings_source():
        if re.search(r"leadership|steer|director|1[- :]?1|one[- ]on[- ]one", name, re.I) and timedelta(0) <= at - now <= timedelta(hours=3):
            return [("stakeholder-update", f"update:{mid}:{at.date()}", name)]
    return []


def _prds(now):
    inbox = M / "00_inbox"
    for p in sorted(inbox.iterdir()) if inbox.exists() else []:
        if p.is_file() and not p.name.startswith((".", "answers-", "edit-")) and re.search(r"prd|spec|requirement", p.name, re.I) and _recent(p, now, 2):
            return [("prd-reviewer", f"prd:{p.name}", p.name)]
    return []


def _conflicts(now):
    reg = M / "knowledge" / "registers" / "conflicts"
    for p in sorted(reg.glob("MANTIS-CFL-*.md")) if reg.exists() else []:
        if _recent(p, now, 7):
            return [("stakeholder-map", f"map:{p.stem}", p.stem)]
    return []


def _quarter(now):
    q = (now.month - 1) // 3 + 1; end_month = q * 3
    last = (date(now.year + (end_month == 12), end_month % 12 + 1, 1) - timedelta(days=1))
    if (last - now.date()).days <= 9:
        return [("quarterly-results-review", f"quarter:{now.year}-Q{q}:end", "")]
    if now.month in (1, 4, 7, 10) and now.day <= 5:
        py, pq = (now.year - 1, 4) if q == 1 else (now.year, q - 1)
        return [("quarterly-results-review", f"quarter:{py}-Q{pq}:start", "")]
    return []


def signals(now=None):
    now = now or datetime.now()
    out = []
    for fn in (_decisions, _releases, _friday, _meetings, _prds, _conflicts, _quarter):
        try:
            out += fn(now)
        except Exception:   # one unreadable file never stops the rest
            continue
    return [{"skill": s, "key": k, "say": SAY[s].format(what=w)} for s, k, w in out]


def due(now=None, mark=True):
    """Suggestions not dismissed and not already shown today. mark=True records them as shown today."""
    now = now or datetime.now(); today = now.date().isoformat(); st = _state(); out = []
    for s in signals(now):
        if s["key"] in st["dismissed"] or st["shown"].get(s["key"]) == today:
            continue
        out.append(s); st["shown"][s["key"]] = today
    if out and mark:
        st["shown"] = dict(list(st["shown"].items())[-200:]); _save(st)
    return out


def dismiss(key, now=None):
    st = _state(); st["dismissed"][str(key)] = (now or datetime.now()).date().isoformat(); _save(st)


def main(argv):
    if argv[:1] == ["dismiss"] and len(argv) > 1:
        dismiss(argv[1]); print("Dismissed:", argv[1]); return 0
    for s in due(mark=argv[:1] != ["peek"]):
        print(f"- {s['say']}  [dismiss: python tools/skill_suggest.py dismiss \"{s['key']}\"]")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
