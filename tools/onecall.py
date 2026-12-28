"""The one model call of a code-first route (the card pass, tools/cardpass.py; the code-first briefs, tools/briefcode.py).

    call(prompt, role, model=None, allowed=True) -> {"ok", "text", "usage", "error"}

Code gathers and checks; the model is asked once, with no tools, from an empty folder (support.run_model_text with bare=True).
One call per run is a design property, not a limit: it keeps everything the model saw in one pack that code built and can show,
so every proposed edit or point can be checked against it. Every model call these routes make goes through call(), so a test or an
offline run replaces one function and nothing is sent:
    onecall.CALL = lambda prompt, role, model=None: (reply_text, usage_dict)
A failed call never raises: it comes back with ok False and the reason in one sentence, so the caller can still produce what
code alone can (a brief without its summary) or say plainly that nothing was proposed.

Which model: never fixed here. Each role reads local settings {"job_models": {role: model}}, as every call does. Recommended:
    "cardpass"      opus     it rewrites knowledge on a card, so judgment matters
    "brief-points"  sonnet   picking and wording the top points of a daily or meeting brief from facts code already listed
With no setting the CLI's own default model is used. --model on a command pins one run and leaves the setting alone.

Not allowed (ok False, no call made): MANTIS_NO_MODEL=1 in the environment (offline runs and the measurement harness), or
allowed=False from the caller. CALLS lists the calls made in this process, for the measurement harness (tools/algomeasure.py).
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import os
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

CALL = None    # a stand-in for support.run_model_text; tests and offline runs set it
CALLS = []     # one row per call made in this process: role, prompt characters, usage or error
ROLES = {"cardpass": "opus", "brief-points": "sonnet"}   # recommended settings, documented here and on the report; never applied by code


RATE = """Before you reply, check your result against its purpose, its reader, accuracy against the evidence, completeness and clarity,
and fix what you can. Then rate it in a separate "self_rating" field: {"score": a number out of 10, "reason": "one sentence",
"uncertainty": "the main thing you are unsure of", "blocker": "what stops a higher score, or empty"}. 9.7 is the aim, not a score
to give yourself: rate what you produced. The rating is shown to the owner beside the result and never written into it."""


def rating(obj):
    """The model's self-rating from its reply, cleaned, or None when it gave none. Shown to the owner; never part of the written text."""
    r = obj.get("self_rating") if isinstance(obj, dict) else None
    if not isinstance(r, dict):
        return None
    try:
        score = max(0.0, min(10.0, float(r.get("score"))))
    except (TypeError, ValueError):
        score = None
    return {"score": score, **{k: str(r.get(k) or "")[:300] for k in ("reason", "uncertainty", "blocker")}}


def rating_line(r):
    if not r:
        return "Self-rating: the model gave none."
    return (f"Self-rating {r['score']:g}/10" if r["score"] is not None else "Self-rating: no score") + \
        f": {r['reason']}" + (f" Uncertain: {r['uncertainty']}" if r["uncertainty"] else "") + (f" Blocker: {r['blocker']}" if r["blocker"] else "")


def _real(prompt, role, model=None):
    import support
    return support.run_model_text(prompt, role=role, bare=True, model=model)


def call(prompt, role, model=None, allowed=True):
    if not allowed:
        return {"ok": False, "text": "", "usage": None, "error": "the model call is not allowed here"}
    if os.environ.get("MANTIS_NO_MODEL") and CALL is None:
        return {"ok": False, "text": "", "usage": None, "error": "model calls are switched off (MANTIS_NO_MODEL)"}
    fn = CALL or _real
    try:
        text, usage = fn(prompt, role, model=model)
    except SystemExit as e:   # support.run_model_text stops with SystemExit when no agent is found or the reply is not JSON
        err = str(e.code or "the model gave no reply")[:300]
        CALLS.append({"role": role, "prompt_chars": len(prompt), "error": err})
        return {"ok": False, "text": "", "usage": None, "error": err}
    except Exception as e:   # a stub or the CLI failing in any other way: said, never a crash
        err = f"{type(e).__name__}: {e}"[:300]
        CALLS.append({"role": role, "prompt_chars": len(prompt), "error": err})
        return {"ok": False, "text": "", "usage": None, "error": err}
    CALLS.append({"role": role, "prompt_chars": len(prompt), "usage": usage})
    return {"ok": True, "text": text or "", "usage": usage, "error": ""}
