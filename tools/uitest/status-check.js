// The pull, safety-net, backup and decision lines as pure functions: node status-check.js
// Loads the block between the status markers in live-data.js and runs it on synthetic data. No server needed.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(path.join(__dirname, "..", "site_assets", "app", "live-data.js"), "utf8");
const m = src.match(/\/\* status:start \*\/([\s\S]*?)\/\* status:end \*\//);
if (!m) { console.error("status block not found in live-data.js"); process.exit(1); }
const F = vm.runInNewContext(m[1] + "; ({ statusSource, statusHeadline, statusGuardFailure, statusProtect, statusDecide, healthCount })");
const when = (s) => (s ? String(s).slice(0, 16).replace("T", " ") : "?");

let bad = 0;
const ok = (name, cond, got) => { if (!cond) { bad++; console.log(`FAIL ${name}\n  got: ${JSON.stringify(got)}`); } else console.log(`ok   ${name}`); };

// M23: one number for System health's things to do; a failed or partial fetch adds one, in the badge, the heading and the gear alike
ok("health count: a failed fetch adds one", F.healthCount(7, 3, "fetch_failed") === 11, F.healthCount(7, 3, "fetch_failed"));
ok("health count: a partial fetch adds one", F.healthCount(7, 3, "fetch_partial") === 11, F.healthCount(7, 3, "fetch_partial"));
ok("health count: no failed fetch adds none", F.healthCount(7, 3, "idle") === 10, F.healthCount(7, 3, "idle"));
ok("health count: the gear reads the same number (no phase term of its own)", !/fetch_failed/.test(fs.readFileSync(path.join(__dirname, "..", "site_assets", "app", "behaviour-core.js"), "utf8")));

// per source: complete, incomplete, never; coverage is never called complete
const rec = { state: "ok", last_ok: "2026-12-21T13:25" };
let s = F.statusSource("jira", { last_ok: "2026-12-17T12:28", waiting: 29, unmapped: 147, run: { at: "2026-12-17T12:28", complete: true, reason: "", found: 3 }, verified: "2026-12-21T13:25" }, rec, when);
ok("complete: head", s.head === "Last complete fetch 2026-12-17 12:28", s);
ok("complete: waiting and unmapped are separate", s.parts[0] === "29 changes waiting for your review" && s.parts[1] === "147 tickets no card owns", s.parts);
ok("complete: weekly comparison date", s.parts[2] === "Weekly full comparison last passed 2026-12-21 13:25", s.parts);
ok("never says coverage complete", !/coverage (is )?complete|fully covered/i.test(JSON.stringify(s)), s);
s = F.statusSource("confluence", { last_ok: "2026-12-17T12:28", waiting: 0, unmapped: 0, run: { at: "2026-12-18T09:00", complete: false, reason: "2 item(s) could not be read" }, verified: "" }, { state: "failed", last_end: "2026-12-22T10:00" }, when);
ok("incomplete: says incomplete, why, and the last complete fetch", s.tone === "bad" && /incomplete/.test(s.head) && /could not be read/.test(s.head) && /Last complete fetch 2026-12-17/.test(s.head), s.head);
ok("incomplete: no unmapped count for Confluence", !s.parts.some((p) => /no card owns/.test(p)), s.parts);
ok("reconcile failed is said", /failed/.test(s.parts[s.parts.length - 1]), s.parts);
s = F.statusSource("jira", { last_ok: "", waiting: 0, unmapped: 0, run: null, verified: "" }, null, when);
ok("never fetched", s.head === "Not fetched yet" && s.parts.includes("Weekly full comparison has not run"), s);

// headline: waiting for review is not "applied"
let h = F.statusHeadline("attention", 137, "2026-12-17T14:49", when);
ok("attention with waiting: waiting for your review", h.title === "Waiting for your review" && /137 fetched changes are waiting/.test(h.text) && h.step === 1, h);
ok("old wording gone", !/Applied, with items needing attention/.test(JSON.stringify(h)), h);
h = F.statusHeadline("attention", 0, "2026-12-17T14:49", when);
ok("attention without waiting: applied", h.title === "Applied" && h.step === 4, h);
h = F.statusHeadline("applied", 0, "2026-12-17T14:49", when);
ok("applied: nothing waiting", /nothing fetched is waiting/.test(h.text), h);
ok("fetch_partial is incomplete, not applied", F.statusHeadline("fetch_partial", 3, "", when).title === "Fetch incomplete");

// safety net
ok("guard passed: no Today line", F.statusGuardFailure({ ran_at: "x", failed: [] }, when) === null);
ok("guard never ran: no Today line", F.statusGuardFailure(null, when) === null);
const gf = F.statusGuardFailure({ ran_at: "2026-12-23T10:12", failed: ["rule tests", "page structure snapshots"] }, when);
ok("guard failed: names the checks", gf && /2 checks failed \(rule tests, page structure snapshots\)/.test(gf.text), gf);

// backups and checks: each row has a limitation; what needs you is marked
const now = new Date("2026-12-24T12:00:00");
let rows = F.statusProtect({ guard: { ran_at: "2026-12-24T10:00:00", failed: [], skipped: [], checks: 3, stale_hours: 36 }, backup: { at: "2026-12-24T08:00", copies: 7, stale_hours: 36 },
  vault: { missing: 0, problem: "" }, deep: { status: "passed", finished: "2026-12-20T09:00:00", problem: "" }, drill: null }, now, when);
ok("all fine: nothing needs you", rows.every((r) => !r.need), rows.map((r) => [r.label, r.need]));
ok("every row says what it does not prove", rows.every((r) => r.limit.length > 20), rows.map((r) => r.limit));
ok("vault limitation names path and size", /path and size/.test(rows[2].limit));
ok("drill limitation: restores nothing", /restores nothing/.test(rows[4].limit));
// M16, L31: a hand-written drill record is read as what it says; a copy that left files out is a failed drill, said in words
const P0 = { guard: null, backup: null, vault: { missing: 0 }, deep: { status: "passed", finished: "2026-12-20T09:00:00", problem: "" } };
const drillRow = (d) => F.statusProtect({ ...P0, drill: d }, now, when).find((r) => r.label === "Last restore drill");
let dr = drillRow({ when: "2026-12-23T10:00", passed: true, manual: true, summary: "restored the newest copy into a temporary folder", backup_day: "", digests: null });
ok("manual drill that passed: says passed and manual, no digest count, no need", /^Passed/.test(dr.text) && /manual drill/.test(dr.text) && !/null|undefined|0 digests/.test(dr.text) && !dr.need, dr);
dr = drillRow({ when: "2026-12-23T10:00", passed: false, manual: true, summary: "the copy did not open", backup_day: "", digests: null });
ok("manual drill that failed: says failed with its summary and needs you", /^Failed/.test(dr.text) && /did not open/.test(dr.text) && dr.need && dr.tone === "bad", dr);
dr = drillRow({ when: "2026-12-23T10:00", passed: false, backup_day: "2026-12-22", digests: 5, unresolved: 0, differs: 0, left_out: 2 });
ok("drill on a copy that left files out: says how many, not '0 digests'", /2 files? (were )?left out/.test(dr.text) && dr.need, dr);

rows = F.statusProtect({ guard: null, backup: null, vault: { missing: null, problem: "list unreadable" }, deep: { status: "failed", finished: "2026-12-20T09:00:00", problem: "2 damaged" }, drill: { error: "bad json" } }, now, when);
ok("nothing recorded is not all fine", rows.filter((r) => r.need).length === 5, rows.map((r) => [r.label, r.need, r.text]));
ok("unknown vault count is not called zero", /may have no copy/.test(rows[2].text), rows[2].text);
rows = F.statusProtect({ guard: { ran_at: "2026-12-21T10:00:00", failed: [], checks: 3, stale_hours: 36 }, backup: { at: "2026-12-20T08:00", copies: 1, stale_hours: 36 }, vault: { missing: 0 }, deep: null, drill: null }, now, when);
ok("old run and old backup need you", rows[0].need && rows[1].need, rows.slice(0, 2));
ok("server without the facts: no false count", F.statusProtect(undefined, now, when).every((r) => !r.need));
const base = { guard: { ran_at: "2026-12-24T10:00:00", failed: [], checks: 3, stale_hours: 36 }, backup: { at: "2026-12-24T08:00", copies: 1, stale_hours: 36 }, vault: { missing: 0 }, deep: { status: "passed", finished: "2026-12-20T09:00:00" }, drill: null };
const hist = (h) => F.statusProtect({ ...base, history: h }, now, when).find((r) => r.label === "Knowledge history");
ok("history: a failure with no later write needs you", hist({ failure: { time: "2026-12-24T09:00:00", count: 2 }, last: "2026-12-23T09:00:00", total: 4 }).need);
ok("history: a later write clears the need but still says entries may be missing", (() => { const r = hist({ failure: { time: "2026-12-23T09:00:00", count: 1 }, last: "2026-12-24T09:00:00", total: 5 }); return !r.need && /may be missing/.test(r.text); })());
ok("history: the limitation names direct edits", /direct file edit is not recorded/.test(hist({ failure: null, last: null, total: 0 }).limit));
ok("history: an old server without it adds no row", !F.statusProtect(base, now, when).some((r) => r.label === "Knowledge history"));

// Today: at most three, decisions first, rest counted by where it lives
const d = F.statusDecide([{ question: "Q1", recommend: "A" }], [{ text: "W1", level: "warn" }, { text: "T1", level: "todo" }, { text: "T2", level: "todo" }], ["N1", "N2"], 3);
ok("decide: order and budget", JSON.stringify(d.shown.map((r) => r.text)) === JSON.stringify(["Q1", "W1", "N1"]), d.shown);
ok("decide: rest by place", d.total === 6 && d.restPull === 1 && d.restHealth === 2, d);
ok("decide: empty hides", F.statusDecide([], [], [], 3).shown.length === 0);


// S1: items that failed several runs in a row are named, never skipped silently
s = F.statusSource("jira", { last_ok: "2026-12-17T12:28", waiting: 0, unmapped: 0, run: { at: "2026-12-18T09:00", complete: true, reason: "", found: 3, stuck: ["AB-1", "AB-2", "AB-3"] }, verified: "" }, rec, when);
ok("stuck items: one line says how many, that they no longer hold the fetch, and which", s.parts.some((p) => /^3 items keep failing and no longer hold up the fetch; retried every run: AB-1, AB-2, AB-3$/.test(p)), s.parts);
s = F.statusSource("confluence", { last_ok: "2026-12-17T12:28", waiting: 0, unmapped: 0, run: { at: "2026-12-18T09:00", complete: true, reason: "", found: 3, stuck: [] }, verified: "" }, rec, when);
ok("no stuck items: no stuck line", !s.parts.some((p) => /keep failing|keeps failing/.test(p)), s.parts);

console.log(bad ? `${bad} failed` : "all passed");
process.exit(bad ? 1 : 0);
