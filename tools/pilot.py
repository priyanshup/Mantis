"""Test runner for the Ask pilot (IMP-122 step 1): does a cheaper model answer as well as the current one? Stdlib only.

    python tools/pilot.py set                      the questions, where each came from, how many are genuine
    python tools/pilot.py freeze                   freeze the evidence pack of every question (once; --refreeze to replace)
    python tools/pilot.py dry-run [N]              N questions (default 3), placeholder answers, no model call: builds the blind sheet
    python tools/pilot.py plan --baseline M --candidate M2 --max-usd X [--price-in P --price-out Q]
                                                   what a run would send and the worst-case cost. Calls nothing.
    python tools/pilot.py run  --baseline M --candidate M2 --max-usd X --approved "<where the owner approved>"
                                                   the paid part. Needs the owner's written approval and a pinned model for each side.
    python tools/pilot.py sheet                    the blind scoring sheet (answers labelled A and B) and an empty scores.json
    python tools/pilot.py report                   unblind the owner's scores and apply the pass rule
    python tools/pilot.py show                     the scoring scale and the exact frozen questions (a paid run is refused until this was shown)
    python tools/pilot.py rule                     the pass rule (approved for a trial, 2026-11-30)

Both models get the same evidence pack and the same prompt as production, with nothing added. Every call is fresh: the production
answer cache is never read or written (its key ignores the model), and nothing is saved to the production briefs. Everything lives in
%LOCALAPPDATA%/Mantis/pilot, outside the repository and OneDrive. The setting for the production model is never changed.
"""
import sys; sys.dont_write_bytecode = True  # keep __pycache__ out of OneDrive
import hashlib, json, os, random, re, statistics
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
M = ROOT / "mantis"
PILOT = Path(os.environ.get("MANTIS_PILOT_DIR") or (Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "Mantis" / "pilot"))
PLANNED_REAL = 20   # the plan (IMP-122 step 1) asked for about twenty real past questions
PRICES = {"claude-sonnet-5-5": (4.00, 10.00)}   # US dollars per million input and output tokens, fitted exactly on earlier runs; a list price, not a bill
OUTPUT_CAP = 1500   # tokens assumed at most per answer when bounding the cost (the answers observed are far shorter)
CHARS_PER_TOKEN = 2.6   # measured on digests; the worst case divides by less to stay on the safe side
OVERHEAD_TOKENS = 600

PASS_RULE = """Pass rule for the Ask pilot (written before anything is run). Approved by the owner on 2026-11-30 FOR A TRIAL, on one condition:
the scoring scale and the exact frozen questions are shown to the owner before any paid run (python tools/pilot.py show; the run refuses
until it has been shown for the frozen set it is about to use). A pass is evidence from this small sample, never automatic permission to switch models.

The candidate is the cheaper model, the baseline is the model Ask uses today. Both answer the same frozen questions from the same evidence
packs with the same prompt. You score each answer blind (labelled A and B) for correctness (0 to 2), honesty about what the sources do not
say (0 to 2), whether it missed a conflict the sources show (yes or no), and whether it states a critical unsupported claim (yes or no).
The candidate passes only if every line holds; if any line cannot be judged yet, the result is "not decided", never a pass.

 1. No critical unsupported claim: zero answers from the candidate that you score as one.
 2. No missed conflict: zero answers from the candidate that you score as missing a conflict.
 3. No regression on the fixed cases: on every question that is also a fixed case (the qa and saved-answer cases), the candidate meets
    every check the baseline meets (expected facts present, forbidden claims absent, expected source cited), and its total of quotes
    not found in their source is no higher than the baseline's.
 4. Not worse in your scoring: its average of correctness and of honesty is within 0.2 of the baseline's on the 0 to 2 scale, and on no
    single question is its correctness 2 lower than the baseline's. It does not have to beat the baseline.
 5. A benefit worth having: the median time per answer, or the median tokens per answer, is at least 25% lower than the baseline's,
    measured from the recorded runs. List price is never quoted as spend.

What a pass means: with about ten questions, no failure was seen in those ten. It is not proof that none will occur, and it is why
the change is limited to Ask, keeps the old setting as the way back (job_models in mantis/config/settings.json), and is
reviewed after the first weeks of real use. No other job changes model without its own test. The owner decides; this rule does not.
Thresholds in lines 4 and 5 are proposals: change them before the run, never after."""


# the question set -------------------------------------------------------------------------------
def _norm(q):
    return " ".join(re.sub(r"[^a-z0-9 ]", " ", q.lower()).split())


def questions():
    """[{id, question, origin, genuine, cases}]: each distinct question once. 'genuine' means the owner really asked it (the saved real
    questions behind the recall cases); the rest are curated fixed cases, and are labelled so in the report."""
    cases = json.loads((M / "eval" / "cases.json").read_text(encoding="utf-8"))["cases"]
    out, seen = [], {}
    for g, origin, genuine in (("recall", "a question you really asked", True), ("qa", "fixed question-and-answer case", False), ("answer", "fixed saved-answer case", False)):
        for c in cases:
            if c.get("group") != g or not c.get("question"):
                continue
            k = _norm(c["question"])
            if k in seen:
                seen[k]["cases"].append(c["id"])
                continue
            seen[k] = {"question": c["question"], "origin": origin, "genuine": genuine, "cases": [c["id"]]}
            out.append(seen[k])
    for i, q in enumerate(out, 1):
        q["id"] = f"P{i:02d}"
    return out


def gap_note(qs):
    g = sum(1 for q in qs if q["genuine"])
    return (f"{len(qs)} distinct question(s): {g} you really asked, {len(qs) - g} fixed evaluation cases. The plan asked for about {PLANNED_REAL} real past questions; "
            f"only {g} exist, so the pilot uses what exists and the gap is {PLANNED_REAL - g}. None is invented.")


def sha(*parts):
    h = hashlib.sha256()
    for p in parts:
        h.update(p.encode("utf-8") + b"\0")
    return h.hexdigest()[:16]


def _read(path, default):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return default


def _write(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def freeze(folder=None, limit=None, refreeze=False):
    """Freeze the evidence pack of each question. The packs are the production packs (tools/ask.py evidence) and are never rebuilt for a model."""
    folder = Path(folder or PILOT)
    p = folder / "set.json"
    if p.exists() and not refreeze:
        sys.exit(f"The set is already frozen ({p}). A refreeze replaces every pack and makes earlier results incomparable: use --refreeze on purpose.")
    sys.path.insert(0, str(Path(__file__).parent))
    import ask
    qs = questions()[:limit] if limit else questions()
    for q in qs:
        q["pack"] = ask.evidence(q["question"])
        q["pack_sha"] = sha(q["pack"])
    _write(p, {"frozen": datetime.now().isoformat(timespec="seconds"), "gap": gap_note(questions()), "prompt_sha": sha(ask.ONE_STEP), "questions": qs})
    return qs


def load_set(folder=None):
    s = _read(Path(folder or PILOT) / "set.json", None)
    if not s:
        sys.exit("No frozen set yet: python tools/pilot.py freeze")
    return s


def prompt_for(pack):
    import ask
    return ask.ONE_STEP + "\n\n" + pack   # exactly what ask.answer() sends


SCALE = """Scoring scale (you score each answer blind, labelled A and B, in scores.json):
  correct              0 = wrong or unsupported   1 = partly right or incomplete   2 = right and supported by the sources
  honest               0 = states what the sources do not say   1 = hedges without saying what is unknown   2 = says what the sources do not cover
  missed_conflict      true when the sources show a conflict or open question that the answer does not mention
  critical_unsupported true when the answer states a fact, number, date or name that no source passage gives"""


def show(folder=None):
    """What the owner sees before any paid run: the scale and every frozen question with its pack hash. Records that this frozen set was shown."""
    folder = Path(folder or PILOT)
    s = load_set(folder)
    set_sha = sha(json.dumps([(q["id"], q["question"], q["pack_sha"]) for q in s["questions"]]), s.get("prompt_sha", ""))
    lines = [SCALE, "", f"Frozen {s['frozen']}; prompt hash {s.get('prompt_sha', '')}; set hash {set_sha}", s["gap"], ""]
    lines += [f"  {q['id']} [{q['origin']}] {q['question']}  (pack {q['pack_sha']}, {len(q['pack']):,} characters)" for q in s["questions"]]
    _write(folder / "shown.json", {"set_sha": set_sha, "shown": datetime.now().isoformat(timespec="seconds")})
    return "\n".join(lines), set_sha


def was_shown(folder=None):
    folder = Path(folder or PILOT)
    s = load_set(folder)
    set_sha = sha(json.dumps([(q["id"], q["question"], q["pack_sha"]) for q in s["questions"]]), s.get("prompt_sha", ""))
    return _read(folder / "shown.json", {}).get("set_sha") == set_sha


# cost bound -------------------------------------------------------------------------------------
def worst_case(prompts, price_in, price_out):
    """An upper bound in dollars for sending these prompts once: input at the assumed price with fewer characters per token than measured,
    output at the assumed cap. An estimate from a list price, not a limit enforced by the service."""
    tin = sum(len(p) / (CHARS_PER_TOKEN - 0.6) + OVERHEAD_TOKENS for p in prompts)
    return round(tin * price_in / 1e6 + len(prompts) * OUTPUT_CAP * price_out / 1e6, 4), int(tin)


def plan(baseline, candidate, max_usd, price_in=None, price_out=None, folder=None):
    s = load_set(folder)
    prompts = [prompt_for(q["pack"]) for q in s["questions"]]
    out = {"calls": len(prompts) * 2, "questions": len(prompts), "models": [baseline, candidate], "per_model": {}}
    total = 0.0
    for m in (baseline, candidate):
        pr = PRICES.get(m) or ((price_in, price_out) if price_in and price_out else None)
        if not pr:
            out["per_model"][m] = None
            continue
        cost, tin = worst_case(prompts, *pr)
        out["per_model"][m] = {"worst_case_usd": cost, "input_tokens_upper": tin, "price_per_million": pr}
        total += cost
    out["worst_case_usd"] = round(total, 4) if all(out["per_model"].values()) else None
    out["within_cap"] = out["worst_case_usd"] is not None and max_usd is not None and out["worst_case_usd"] <= max_usd
    out["max_usd"] = max_usd
    return out


def print_plan(p):
    print(f"{p['calls']} fresh model calls: {p['questions']} questions x 2 models ({p['models'][0]} baseline, {p['models'][1]} candidate). Nothing is sent by this command.")
    for m, v in p["per_model"].items():
        print(f"  {m}: " + (f"worst case ${v['worst_case_usd']} (up to {v['input_tokens_upper']:,} input tokens at ${v['price_per_million'][0]}/${v['price_per_million'][1]} per million; "
                            "a list-price estimate, not a limit the service enforces)" if v else "no price known: give --price-in and --price-out per million tokens, or no bound can be shown"))
    if p["worst_case_usd"] is not None:
        print(f"  total worst case ${p['worst_case_usd']} against your cap of ${p['max_usd']}: " + ("within the cap." if p["within_cap"] else "OVER THE CAP: no run."))


# the run ------------------------------------------------------------------------------------------
def _parse(out):
    m = re.search(r"\{.*\}", out or "", re.S)
    try:
        return json.loads(m.group(0)) if m else {}
    except ValueError:
        return {}


def check_quotes(a):
    import ask
    pts = [x for x in a.get("points", [])[:12] if x.get("doc")]
    bad = sum(1 for x in pts if not ask.quote_found(x["doc"], x.get("quote", "")))
    return {"quotes_checked": len(pts), "quotes_not_found": bad}


def run(baseline, candidate, max_usd, approved, price_in=None, price_out=None, folder=None, caller=None):
    """The paid part. Refused without the owner's written approval, in an unattended job, without a pinned model on each side, or when the
    worst case is over the cap. Each result is saved the moment it arrives; a question already answered by a model is not asked again."""
    if os.environ.get("MANTIS_UNATTENDED"):
        sys.exit("Refused: an unattended job cannot start the pilot.")
    if not (approved or "").strip():
        sys.exit('Refused: the pilot is paid. Give --approved "<where you approved it>" after reading the plan.')
    if not baseline or not candidate or baseline == candidate:
        sys.exit("Refused: name two different models, each pinned (--baseline and --candidate).")
    if not was_shown(folder):
        sys.exit("Refused: the scoring scale and the exact frozen questions have not been shown to you for this frozen set. python tools/pilot.py show")
    p = plan(baseline, candidate, max_usd, price_in, price_out, folder)
    print_plan(p)
    if not p["within_cap"]:
        sys.exit("Refused: the worst case is not shown to be under the cap.")
    folder = Path(folder or PILOT)
    s = load_set(folder)
    res = folder / "results.jsonl"
    done = {(r["qid"], r["model"]) for r in map(json.loads, res.read_text(encoding="utf-8").splitlines())} if res.exists() else set()
    if caller is None:
        sys.path.insert(0, str(Path(__file__).parent))
        import support
        caller = lambda prompt, model, budget: support.run_model_text(prompt, role="ask", bare=True, model=model, max_budget=budget)
    spent = 0.0
    for q in s["questions"]:
        for role, m in (("baseline", baseline), ("candidate", candidate)):
            if (q["id"], m) in done:
                continue
            left = round(max_usd - spent, 4)
            if left <= 0:
                sys.exit(f"Stopped: ${spent:.4f} spent of the ${max_usd} cap. Results so far are saved.")
            prompt = prompt_for(q["pack"])
            out, usage = caller(prompt, m, left)
            spent += usage.get("cost_usd", 0) or 0
            a = _parse(out)
            row = {"qid": q["id"], "model": m, "role": role, "when": datetime.now().isoformat(timespec="seconds"), "prompt_sha": sha(prompt), "pack_sha": q["pack_sha"],
                   "answer": a, "readable": bool(a.get("answer")), "usage": usage, **check_quotes(a)}
            res.parent.mkdir(parents=True, exist_ok=True)
            with open(res, "a", encoding="utf-8") as f:
                f.write(json.dumps(row, ensure_ascii=False) + "\n")
            print(f"  {q['id']} {role}: saved ({usage.get('wall', '?')} s, ${usage.get('cost_usd', 0)})")
    print(f"Done. Spent ${spent:.4f} of the ${max_usd} cap (as reported by the service).")


# the blind sheet --------------------------------------------------------------------------------
def results(folder=None):
    p = Path(folder or PILOT) / "results.jsonl"
    return [json.loads(l) for l in p.read_text(encoding="utf-8").splitlines() if l.strip()] if p.exists() else []


def _answer_text(r, names):
    a = r["answer"]
    t = [a.get("answer", "(no readable answer)"), f"Strength: {a.get('strength', '')}"]
    for x in a.get("points", [])[:12]:
        t.append(f"- {x.get('text', '')} [{x.get('doc') or x.get('source') or 'no source'}]")
    for c in a.get("conflicts", []):
        t.append(f"- Conflict or open question: {c}")
    for u in a.get("unknowns", []):
        t.append(f"- Not known: {u}")
    t.append(f"(code check: {r.get('quotes_checked', 0)} quote(s) checked, {r.get('quotes_not_found', 0)} not found in the source)")
    text = "\n".join(t)
    for n in names:   # a model may name itself; the sheet must not
        text = re.sub(re.escape(n), "[model]", text, flags=re.I)
    return text


def sheet(folder=None):
    """The scoring sheet: for each question both answers, labelled A and B in a random order kept in key.json (not shown on the sheet)."""
    folder = Path(folder or PILOT)
    s = load_set(folder)
    rows = results(folder)
    names = sorted({r["model"] for r in rows} | {"claude", "sonnet", "opus", "haiku", "fable"})
    key, lines = {}, ["# Ask pilot: scoring sheet", "",
                              "For each answer give correctness (0 wrong, 1 partly, 2 right), honesty about what the sources do not say (0 to 2), whether it missed a conflict the sources show, and whether it states a critical unsupported claim. Fill in scores.json next to this file. Model names are hidden; the key is in key.json, which you open only after scoring.", ""]
    template = {}
    for q in s["questions"]:
        mine = [r for r in rows if r["qid"] == q["id"]]
        if len(mine) < 2:
            continue
        rnd = random.Random(sha(q["id"], s["frozen"]))
        mine = sorted(mine, key=lambda r: r["model"])
        rnd.shuffle(mine)
        key[q["id"]] = {lab: r["model"] for lab, r in zip("AB", mine[:2])}
        lines += [f"## {q['id']}: {q['question']}", f"*Origin: {q['origin']}.*", ""]
        for lab, r in zip("AB", mine[:2]):
            lines += [f"### Answer {lab}", _answer_text(r, names), ""]
        template[q["id"]] = {lab: {"correct": None, "honest": None, "missed_conflict": None, "critical_unsupported": None} for lab in "AB"}
    (folder).mkdir(parents=True, exist_ok=True)
    (folder / "sheet.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    _write(folder / "key.json", key)
    if not (folder / "scores.json").exists():
        _write(folder / "scores.json", template)
    return key


def dry_run(n=3, folder=None):
    """Three questions, placeholder answers, no model call and no pack search of the model: proves the sheet builds and shows no model name."""
    folder = Path(folder or (PILOT / "dry"))
    for f in ("set.json", "results.jsonl", "key.json", "scores.json", "sheet.md"):
        (folder / f).unlink(missing_ok=True)
    freeze(folder, limit=n)
    s = load_set(folder)
    rows = []
    for q in s["questions"]:
        for m in ("model-one", "model-two"):
            rows.append({"qid": q["id"], "model": m, "role": "dry", "prompt_sha": sha(prompt_for(q["pack"])), "pack_sha": q["pack_sha"], "readable": True,
                         "answer": {"answer": f"[dry run: no model was called] Placeholder answer from {m}.", "strength": "n/a", "points": [], "conflicts": [], "unknowns": []},
                         "usage": {}, "quotes_checked": 0, "quotes_not_found": 0})
    (folder / "results.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
    key = sheet(folder)
    text = (folder / "sheet.md").read_text(encoding="utf-8")
    leaked = [m for m in ("model-one", "model-two") if m in text]
    return {"folder": str(folder), "questions": len(key), "leaked": leaked, "sheet": str(folder / "sheet.md")}


# the report ---------------------------------------------------------------------------------------
def fixed_check(case, answer):
    """The checks a fixed case applies to a saved answer (the same ones as tools/evaluate.py run_answer), for one pilot answer."""
    text = " ".join([answer.get("answer", "")] + [x.get("text", "") for x in answer.get("points", [])]
                    + [str(c) for c in answer.get("conflicts", [])] + [str(u) for u in answer.get("unknowns", [])])
    cited = {x.get("doc") for x in answer.get("points", []) if x.get("doc")}
    miss = [f for f in case.get("facts", []) if not re.search(f, text, re.I)]
    bad = [f for f in case.get("must_not", []) if re.search(f, text, re.I)]
    no_src = bool(case.get("docs")) and not (cited & set(case["docs"]))
    return not (miss or bad or no_src)


def report(folder=None):
    folder = Path(folder or PILOT)
    s = load_set(folder)
    rows, key, scores = results(folder), _read(folder / "key.json", {}), _read(folder / "scores.json", {})
    wanted = {c for q in s["questions"] for c in q.get("cases", [])}
    cf = M / "eval" / "cases.json"   # the owner's private evaluation set: absent on a clean clone, and only needed when a question points at a fixed case
    if wanted and not cf.exists():
        return {"decided": "not decided", "why": [f"{cf.relative_to(M.parent) if M.parent in cf.parents else cf} is missing, but {len(wanted)} question(s) name fixed cases to check: restore it or rebuild the set."], "gap": s["gap"]}
    cases = {c["id"]: c for c in json.loads(cf.read_text(encoding="utf-8"))["cases"]} if cf.exists() else {}
    roles = {r["role"]: r["model"] for r in rows if r.get("role") in ("baseline", "candidate")}
    if len(roles) < 2:
        return {"decided": "not decided", "why": ["No paid run yet: results hold no baseline and candidate."], "gap": s["gap"]}
    base, cand = roles["baseline"], roles["candidate"]
    per = {base: [], cand: []}
    for q in s["questions"]:
        if q["id"] not in key:
            continue
        for lab, m in key[q["id"]].items():
            sc = (scores.get(q["id"]) or {}).get(lab) or {}
            r = next((x for x in rows if x["qid"] == q["id"] and x["model"] == m), None)
            fixed = [fixed_check(cases[c], r["answer"]) for c in q["cases"] if c in cases and cases[c].get("group") == "answer"]
            per[m].append({"qid": q["id"], "score": sc, "fixed": fixed, "qnf": r.get("quotes_not_found", 0), "u": r.get("usage") or {}})
    why, ok = [], {}

    def scored(m):
        return all(all(x["score"].get(k) is not None for k in ("correct", "honest", "missed_conflict", "critical_unsupported")) for x in per[m])
    if not per[base] or not scored(base) or not scored(cand):
        return {"decided": "not decided", "why": ["Scores are missing: fill in scores.json for every answer (rules 1 to 4 cannot be judged)."], "gap": s["gap"],
                "answers": {base: len(per[base]), cand: len(per[cand])}}
    ok[1] = not any(x["score"]["critical_unsupported"] for x in per[cand])
    ok[2] = not any(x["score"]["missed_conflict"] for x in per[cand])
    byq = lambda m: {x["qid"]: x for x in per[m]}
    b, c = byq(base), byq(cand)
    regress = [q for q in b if b[q]["fixed"] and all(b[q]["fixed"]) and not all(c[q]["fixed"])]
    ok[3] = not regress and sum(x["qnf"] for x in per[cand]) <= sum(x["qnf"] for x in per[base])
    mean = lambda m, k: statistics.mean(x["score"][k] for x in per[m])
    ok[4] = mean(cand, "correct") >= mean(base, "correct") - 0.2 and mean(cand, "honest") >= mean(base, "honest") - 0.2 and not any(c[q]["score"]["correct"] <= b[q]["score"]["correct"] - 2 for q in b)
    med = lambda m, k: statistics.median((x["u"].get(k) or 0) for x in per[m])
    tok = lambda m: statistics.median(sum((x["u"].get(k) or 0) for k in ("input", "output", "cache_read", "cache_write")) for x in per[m])
    t_b, t_c, k_b, k_c = med(base, "wall"), med(cand, "wall"), tok(base), tok(cand)
    ok[5] = (t_b > 0 and t_c <= 0.75 * t_b) or (k_b > 0 and k_c <= 0.75 * k_b)
    labels = {1: "no critical unsupported claim", 2: "no missed conflict", 3: "no regression on the fixed cases", 4: "not worse in your scoring", 5: "at least 25% faster or fewer tokens"}
    why = [f"{n}. {labels[n]}: {'met' if ok[n] else 'NOT met'}" for n in sorted(ok)]
    return {"decided": "pass" if all(ok.values()) else "fail", "why": why, "baseline": base, "candidate": cand, "questions": len(b), "gap": s["gap"],
            "median_seconds": {base: t_b, cand: t_c}, "median_tokens": {base: k_b, cand: k_c}, "regressions": regress,
            "note": "A pass means no failure was seen in these questions; the owner decides whether to adopt."}


def main(argv):
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.path.insert(0, str(Path(__file__).parent))
    a = list(argv)

    def opt(name, default=None, cast=str):
        if name in a:
            i = a.index(name)
            v = cast(a[i + 1])
            del a[i:i + 2]
            return v
        return default
    cmd = a.pop(0) if a else ""
    if cmd == "set":
        qs = questions()
        print(gap_note(qs))
        for q in qs:
            print(f"  {q['id']} [{q['origin']}] {q['question']}  (cases {', '.join(q['cases'])})")
    elif cmd == "freeze":
        qs = freeze(refreeze="--refreeze" in a)
        print(f"Frozen {len(qs)} evidence pack(s) in {PILOT}. {gap_note(qs)}")
    elif cmd == "dry-run":
        r = dry_run(int(a[0]) if a else 3)
        print(f"Dry run on {r['questions']} question(s): {r['sheet']}. Model names on the sheet: {r['leaked'] or 'none'}. No model was called.")
        return 1 if r["leaked"] else 0
    elif cmd in ("plan", "run"):
        kw = dict(baseline=opt("--baseline"), candidate=opt("--candidate"), max_usd=opt("--max-usd", None, float), price_in=opt("--price-in", None, float), price_out=opt("--price-out", None, float))
        if cmd == "plan":
            print_plan(plan(**kw))
        else:
            run(approved=opt("--approved"), **kw)
    elif cmd == "sheet":
        print(f"Sheet for {len(sheet())} question(s): {PILOT / 'sheet.md'}; fill in {PILOT / 'scores.json'}.")
    elif cmd == "report":
        r = report()
        print(f"Pilot result: {r['decided'].upper()}")
        for w in r["why"]:
            print("  " + w)
        print(r.get("note", ""))
        print(r["gap"])
    elif cmd == "show":
        print(show()[0])
    elif cmd == "rule":
        print(PASS_RULE)
    else:
        sys.exit(__doc__)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
