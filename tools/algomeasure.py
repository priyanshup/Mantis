"""Measure the code-first routes offline, and compare a later paid run with the baselines of the algorithms report. No model call.

    python tools/algomeasure.py card <card> [--reply FILE]      pack size, the one call, and (with a saved reply) what the checks accept
    python tools/algomeasure.py brief daily [--date D]          pack size and facts of the code-first daily brief
    python tools/algomeasure.py brief meeting "Sam"             the same for a meeting brief
    python tools/algomeasure.py compare FILE --kind card|daily-brief|meeting-brief
                                                                a run's usage (a cardpass proposal or a briefcode --out file) against the baseline

Token estimates: characters / 4 (what the report was asked for) and characters / 2 (what recorded one-step prompts measured; the report
says to multiply chars/4 by 1.5 to 2 before pricing). Prices are the report's list-price fit, used only to put a run beside the baseline in
the same units; they are an assumption, not a bill (a subscription is not billed per token). Baselines have thin samples, said beside each.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import json, os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

# per million tokens, fitted to recorded runs (algorithms report, "How the numbers were measured"); input uncached is priced as a cache write
PRICES = {"opus": {"input": 8.0, "cache_write": 8.0, "cache_read": 0.20, "output": 20.0},
          "sonnet": {"input": 4.0, "cache_write": 4.0, "cache_read": 0.10, "output": 10.0}}
BASELINE = {
    "card": {"route": "refresh-card agent", "runs": 18, "model": "opus", "cost_usd": 0.42, "seconds": 100, "turns": 16,
             "range": "cost $0.22 to $1.08, 47 to 239 s", "estimate": {"cost_usd": 0.16, "seconds": 40, "tokens_in": 10000, "tokens_out": 4000}},
    "status-update": {"route": "status-update agent", "runs": 1, "model": "opus", "cost_usd": 0.33, "seconds": 59, "turns": 5, "tokens": 124000,
                      "estimate": {"cost_usd": 0.16, "seconds": 30, "tokens_in": 15000, "tokens_out": 2000}},
}
BASELINE["daily-brief"] = dict(BASELINE["status-update"], note="no daily brief usage was recorded; the one status update run stands in")
BASELINE["meeting-brief"] = dict(BASELINE["status-update"], note="no meeting brief usage was recorded; the one status update run stands in")


def size(text):
    n = len(text)
    return {"chars": n, "tokens_chars4": n // 4, "tokens_chars2": n // 2}


def price(usage, model="opus"):
    p = PRICES["sonnet" if "sonnet" in str(model).lower() else "opus"]
    return round((usage.get("input", 0) * p["input"] + usage.get("cache_write", 0) * p["cache_write"]
                  + usage.get("cache_read", 0) * p["cache_read"] + usage.get("output", 0) * p["output"]) / 1e6, 4)


def card(slug, reply=None):
    import cardpass, onecall
    d = cardpass.draft(slug)
    out = {"card": slug, "new_sources": len(d["sources"]), "drafted_edits": len(d["candidates"]), "left_for_next_pass": len(d["left"])}
    if not d["sources"]:
        return dict(out, model_calls=0, pack=size(""), validation="nothing new: no call")
    out.update(model_calls=1, pack=size(cardpass.pack(d)))
    if reply is None:
        return dict(out, validation="no reply given; run with --reply FILE to check a saved reply")
    text = Path(reply).read_text(encoding="utf-8")
    old, onecall.CALL = onecall.CALL, (lambda prompt, role, model=None: (text, None))
    try:
        tmp = Path(os.environ.get("TEMP", ".")) / f"algomeasure-{slug}.json"
        prop = cardpass.propose(slug, out=tmp)
        tmp.unlink(missing_ok=True)
    finally:
        onecall.CALL = old
    return dict(out, validation={"accepted": len(prop["accepted"]), "refused": [x["reason"] for x in prop["rejected"]],
                                 "proposed_sha": prop["proposed_sha"], "diff_lines": len(prop["diff"].splitlines())})


def brief(kind, who="", today=None):
    import briefcode
    if kind == "daily":
        title, secs = "Daily brief", briefcode.daily_facts(today)
    else:
        title, secs = briefcode.meeting_facts(who)
    facts = sum(len(s["bullets"]) for s in secs)
    return {"brief": kind, "title": title, "facts": facts, "sections": {s["name"]: len(s["bullets"]) for s in secs},
            "model_calls": 1 if facts else 0, "pack": size(briefcode.pack(kind, title, secs))}


def compare(usage, kind, seconds=None):
    """A run's usage record against the report's baseline: tokens, cost, seconds, and the saving."""
    b = BASELINE[kind]
    u = usage or {}
    tin = u.get("input", 0) + u.get("cache_read", 0) + u.get("cache_write", 0)
    cost = u.get("cost_usd") or price(u, u.get("model", "opus"))
    secs = seconds if seconds is not None else (u.get("wall") or u.get("seconds") or 0)
    out = {"kind": kind, "baseline": b, "run": {"tokens_in": tin, "tokens_out": u.get("output", 0), "cost_usd": cost, "seconds": secs,
                                               "model": u.get("model", "")}}
    out["vs_baseline"] = {"cost_ratio": round(cost / b["cost_usd"], 2) if b["cost_usd"] else None,
                          "seconds_ratio": round(secs / b["seconds"], 2) if b["seconds"] and secs else None,
                          "cost_saving_pct": round(100 * (1 - cost / b["cost_usd"])) if b["cost_usd"] else None,
                          "within_estimate": cost <= b["estimate"]["cost_usd"] * 1.25}
    return out


def _opt(a, name, default=None):
    return a[a.index(name) + 1] if name in a and a.index(name) + 1 < len(a) else default


def main(a):
    os.environ.setdefault("MANTIS_NO_MODEL", "1")   # nothing here may call a model
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    if a[:1] == ["card"] and len(a) >= 2:
        r = card(a[1], _opt(a, "--reply"))
    elif a[:2] == ["brief", "daily"]:
        from datetime import date
        r = brief("daily", today=date.fromisoformat(_opt(a, "--date")) if _opt(a, "--date") else None)
    elif a[:2] == ["brief", "meeting"] and len(a) >= 3:
        r = brief("meeting", " ".join(x for x in a[2:] if not x.startswith("--")))
    elif a[:1] == ["compare"] and len(a) >= 2:
        rec = json.loads(Path(a[1]).read_text(encoding="utf-8"))
        r = compare(rec.get("usage") or {}, _opt(a, "--kind", "card"))
    else:
        print(__doc__)
        return 0
    print(json.dumps(r, indent=1, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
