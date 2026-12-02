// Today's meeting sentence and the "Later today" split, as a pure function: node today-check.js
// Loads todayPlan from widgets-today.js (between the todayplan markers) and runs it against fixed clocks. No server needed.
const fs = require("fs");
const path = require("path");
const vm = require("vm");

const src = fs.readFileSync(path.join(__dirname, "..", "site_assets", "app", "widgets-today.js"), "utf8");
const m = src.match(/\/\* todayplan:start \*\/([\s\S]*?)\/\* todayplan:end \*\//);
if (!m) { console.error("todayplan block not found in widgets-today.js"); process.exit(1); }
const todayPlan = vm.runInNewContext(m[1] + "; todayPlan");

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;");
const plural = (n, a, b) => `${n} ${n === 1 ? a : (b || a + "s")}`;
const WK = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
// local wall-clock times, the same way live-data.js builds `at`
const mk = (date, t, n) => ({ n, t, date, d: WK[new Date(date + "T12:00:00").getDay()], at: new Date(date + "T" + t + ":00") });
const run = (list, nowIso) => {
  const now = new Date(nowIso), today = iso(now), t = new Date(now); t.setDate(t.getDate() + 1);
  const sorted = list.slice().sort((a, b) => a.at - b.at);
  return todayPlan(sorted, now, today, iso(t), esc, plural);
};

let bad = 0;
const eq = (name, got, want) => { if (JSON.stringify(got) !== JSON.stringify(want)) { bad++; console.log(`FAIL ${name}\n  got:  ${JSON.stringify(got)}\n  want: ${JSON.stringify(want)}`); } else console.log(`ok   ${name}`); };
const names = (a) => a.map((x) => x.n);

// 1. no meetings at all
let r = run([], "2026-12-02T10:00:00");
eq("no meetings: sentence", r.line, "No meetings today."); eq("no meetings: later", r.later, []);

// 2. all of today's meetings are past, the next is tomorrow
r = run([mk("2026-12-02", "08:00", "A"), mk("2026-12-02", "09:00", "B"), mk("2026-12-03", "09:30", "C")], "2026-12-02T10:00:00");
eq("all past: sentence", r.line, "2 meetings today, no more start today. Next: C, tomorrow at 09:30.");
eq("all past: later is empty", names(r.later), []); eq("all past: next", r.next.n, "C");

// 3. a mix of past and upcoming: the next one has its own card, later holds the rest, past ones are not "later"
r = run([mk("2026-12-02", "08:00", "A"), mk("2026-12-02", "11:00", "B"), mk("2026-12-02", "15:00", "C"), mk("2026-12-03", "09:30", "D")], "2026-12-02T10:00:00");
eq("mix: sentence", r.line, "3 meetings today, 2 still to come. Next: B, at 11:00.");
eq("mix: later", names(r.later), ["C"]); eq("mix: next", r.next.n, "B");

// 4. only tomorrow, and a later weekday
r = run([mk("2026-12-03", "09:30", "T")], "2026-12-02T10:00:00");
eq("only tomorrow", r.line, "No meetings today. Next: T, tomorrow at 09:30.");
r = run([mk("2026-12-04", "09:30", "F")], "2026-12-02T10:00:00");
eq("later in the week", r.line, "No meetings today. Next: F, Fri at 09:30.");

// 5. nothing upcoming at all
r = run([mk("2026-12-02", "08:00", "A")], "2026-12-02T10:00:00");
eq("one finished, none after", r.line, "1 meeting today, no more start today.");

// 6. around midnight: a 23:30 meeting is today at 23:00 and past at 00:10 the next day, where the 00:15 one is today's
r = run([mk("2026-12-02", "23:30", "Late"), mk("2026-12-03", "00:15", "Early")], "2026-12-02T23:00:00");
eq("23:00: sentence", r.line, "1 meeting today. Next: Late, at 23:30."); eq("23:00: later", names(r.later), []);
r = run([mk("2026-12-02", "23:30", "Late"), mk("2026-12-03", "00:15", "Early")], "2026-12-03T00:10:00");
eq("00:10 next day: sentence", r.line, "1 meeting today. Next: Early, at 00:15.");
r = run([mk("2026-12-02", "23:30", "Late"), mk("2026-12-03", "00:15", "Early")], "2026-12-02T23:59:00");
eq("23:59: tomorrow's 00:15 is tomorrow", r.line, "1 meeting today. Next: Late, at 23:30.".replace("1 meeting today.", "1 meeting today, no more start today.").replace("Late, at 23:30", "Early, tomorrow at 00:15"));

// 7. a meeting exactly now counts as still to come and is the next one
r = run([mk("2026-12-02", "09:00", "A"), mk("2026-12-02", "10:00", "Now"), mk("2026-12-02", "12:00", "C")], "2026-12-02T10:00:00");
eq("exactly now: sentence", r.line, "3 meetings today, 2 still to come. Next: Now, at 10:00.");
eq("exactly now: later", names(r.later), ["C"]);

// 8. names are escaped
r = run([mk("2026-12-02", "12:00", "<b>x</b>")], "2026-12-02T10:00:00");
eq("escaped name", r.line, "1 meeting today. Next: &lt;b>x&lt;/b>, at 12:00.");

console.log(bad ? `${bad} failed` : "all today checks passed");
process.exit(bad ? 1 : 0);
