/* live.js (2026-11-11): runs after the mock's app files and before its first screen. It fills the mock's data from window.__LIVE
   (the live endpoints and static.json), defines the few screens that need live content, and saves changes through the live APIs. */
/* status:start */
/* COUNTS: every number Today, Sources and System health show about the pull and the engine, defined once here. Each is computed in one place
   (named after the colon) and every screen that shows it reads that value, so the same thing never shows two numbers.
   - waiting (per source): changes fetched into the local mirror and not yet digested that a card owns: "waiting for your review".
       Jira = queued tickets minus those no card owns; Confluence = every queued page. Server: pullkit/brief.per_source.
   - unmapped (Jira): queued tickets no card owns: "tickets no card owns". Never added to waiting. Server: pullkit/brief.per_source.
   - things to do (LV.healthNeeds): the rows of "Things to do" on System health (one row per kind of action, however many findings it groups;
       site_app.health_view "act") plus the rows of "Backups and checks" marked as needing you (statusProtect: need), plus one while the last fetch failed or was partial (healthCount). The settings gear,
       Today's footer link and System health's heading all show this number.
   - decisions (LV.decide): what "Needs your decision" on Today draws from, in this order: the last pull's open decisions, then things to do on
       System health (warnings first), then the last pull's other requests. Today shows at most three; the rest are counted by where they live.
   - status row (LV.statusRow, statusRow below): Today's and System health's one quiet line. Problems first (a source fetch failed = red, incomplete or never
       fetched = amber; a backup or check row that failed = red, one that needs a look = amber), then plain counts: waiting, unmapped and upkeep
       (= the "Things to do" rows of System health). The decision count is said once, in Today's summary line, never in the row. While any source is
       not read in full, the waiting count says "so far"; the row never calls incomplete coverage complete.
   - a finding (the n of a Health row): one line of the health report (maintain.py). A row says how many it groups; that is not a "thing to do" count.
   Pure functions: tools/uitest/status-check.js runs them without a server. `when` formats an ISO time; `now` is a Date. */
const statusName = { jira: "Jira", confluence: "Confluence" };

/* One source's line: what was read, whether the last run read everything, what waits, and when the weekly comparison last passed. */
function statusSource(t, x, rec, when) {
  if (!x) return { name: statusName[t], head: "Not available", parts: [], tone: "attn" };
  const run = x.run, parts = [];
  let head, tone = "";
  if (!run && !x.last_ok) { head = "Not fetched yet"; tone = "attn"; }
  else if (run && !run.complete) {
    head = `Last run incomplete, ${when(run.at)}${run.reason ? ": " + run.reason : ""}. ${x.last_ok ? "Last complete fetch " + when(x.last_ok) : "No complete fetch yet"}`;
    tone = "bad";
  } else head = `Last complete fetch ${when(x.last_ok || (run || {}).at)}`;
  parts.push(x.waiting ? `${x.waiting} ${x.waiting === 1 ? "change" : "changes"} waiting for your review` : "Nothing waiting for your review");
  const stuck = (run && run.stuck) || [];   // nothing is skipped silently: items that keep failing no longer hold up the fetch, and are named here
  if (stuck.length) parts.push(`${stuck.length} ${stuck.length === 1 ? "item keeps" : "items keep"} failing and no longer ${stuck.length === 1 ? "holds" : "hold"} up the fetch; retried every run: ${stuck.slice(0, 5).join(", ")}${stuck.length > 5 ? ` and ${stuck.length - 5} more` : ""}`);
  if (t === "jira" && x.unmapped) parts.push(`${x.unmapped} ${x.unmapped === 1 ? "ticket" : "tickets"} no card owns`);
  if (!rec) parts.push("Weekly full comparison has not run");
  else if (rec.state === "failed") parts.push(`Weekly full comparison failed ${when(rec.last_end)}${x.verified ? "; last passed " + when(x.verified) : ""}`);
  else if (rec.state === "unreadable") parts.push("Weekly full comparison could not be read");
  else parts.push(x.verified ? `Weekly full comparison last passed ${when(x.verified)}` : "Weekly full comparison has never passed");
  return { name: statusName[t], head, parts, tone };
}

/* The pull's headline. "Waiting for your review" (fetched, not applied) is never mixed up with "Applied" (written to your knowledge). */
function statusHeadline(phase, waitingN, lastAt, when) {
  const last = lastAt ? ` (${when(lastAt)})` : "";
  const H = {
    never: ["No pull yet", "Nothing has been fetched from Jira or Confluence."],
    fetch_failed: ["Fetch failed", "Nothing new was read. Each source says why below; nothing was applied."],
    fetch_partial: ["Fetch incomplete", "One source was not read in full. What was read waits for your review; nothing was applied."],
    fetched: ["Waiting for your review", `${waitingN} fetched ${waitingN === 1 ? "change is" : "changes are"} not applied yet. Nothing is written to your knowledge until you approve a preview or say apply in chat.`],
    in_progress: ["Pull open in chat", "Nothing is written to cards or registers until you say apply."],
    fetching: ["Fetching and previewing", "Reading Jira and Confluence and drafting the preview. Nothing is written to your knowledge."],
    preview_ready: ["Preview ready", "Approve the cards you want applied. Nothing is written before you press Apply."],
    applied: ["Applied", `The last pull${last} was applied and nothing fetched is waiting.`],
  };
  if (phase === "attention") return waitingN
    ? { title: "Waiting for your review", text: `The last pull${last} was applied. ${waitingN} fetched ${waitingN === 1 ? "change is" : "changes are"} waiting for your review and not applied yet.`, tone: "attn", step: 1 }
    : { title: "Applied", text: `The last pull${last} was applied. Some items need a decision; they are listed below.`, tone: "attn", step: 4 };
  const h = H[phase] || H.never;
  const step = { never: 0, fetching: 0, fetch_failed: 0, fetch_partial: 0, fetched: 1, preview_ready: 2, in_progress: 2, applied: 4 }[phase] || 0;
  return { title: h[0], text: h[1], tone: phase.startsWith("fetch_") ? "bad" : phase === "in_progress" || phase === "fetched" ? "attn" : "", step };
}

/* things to do: the rows of Things to do, the backup and check rows that need you, and one for a fetch that failed or came back partial. The nav badge, the heading and the settings gear all read this one number. */
function healthCount(actN, protectN, phase) { return actN + protectN + (phase === "fetch_failed" || phase === "fetch_partial" ? 1 : 0); }

/* The safety net's latest run, in words, or null when it passed or has never run (Health says those). */
function statusGuardFailure(g, when) {
  if (!g || g.error || !(g.failed || []).length) return null;
  const n = g.failed.length, names = g.failed.join(", ");
  return { title: "The safety net's latest check failed", text: `${when(g.ran_at)}: ${n === 1 ? "one check failed" : n + " checks failed"} (${names}). These checks test Mantis's code and pages, not your knowledge.` };
}

/* Backups and checks on System health: one row each, with what it does not prove. need = the row counts as a thing to do. */
function statusProtect(P, now, when) {
  if (!P) return ["Safety net", "Newest backup", "Vault coverage", "Weekly deep check", "Last restore drill"].map((label) => ({ label, text: "Not reported by the site server. Restart it to read this.", limit: "", need: false, tone: "attn" }));
  const hours = (iso) => (now - new Date(iso)) / 36e5, ago = (iso) => { const h = hours(iso); return h < 1 ? "under an hour ago" : h < 48 ? `${Math.round(h)} hours ago` : `${Math.round(h / 24)} days ago`; };
  const unread = (x) => x && x.error ? { text: "Could not be read: " + x.error, need: true, tone: "bad" } : null;
  const rows = [];
  const g = P.guard;
  rows.push({ label: "Safety net", ...(unread(g) || (!g ? { text: "Has not run yet.", need: true, tone: "attn" }
    : (g.failed || []).length ? { text: `Latest run ${when(g.ran_at)}: ${g.failed.length} of ${g.checks} checks failed (${g.failed.join(", ")}).`, need: true, tone: "bad", detail: g.detail }
    : hours(g.ran_at) > (g.stale_hours || 36) ? { text: `No run since ${when(g.ran_at)} (${ago(g.ran_at)}). It runs only while the site is up.`, need: true, tone: "attn" }
    : { text: `Latest run ${when(g.ran_at)} passed all ${g.checks} checks${(g.skipped || []).length ? `; ${g.skipped.length} skipped, so not checked` : ""}.`, need: false, tone: "" })),
    limit: "It tests Mantis's code and pages after edits and once a day, while the site is up. It does not check your knowledge." });
  const b = P.backup;
  rows.push({ label: "Newest backup", ...(unread(b) || (!b ? { text: "There is no backup yet.", need: true, tone: "bad" }
    : { text: `${when(b.at)} (${ago(b.at)})${b.copies > 1 ? `, one of ${b.copies} daily copies` : ""}.`, need: hours(b.at) > (b.stale_hours || 36), tone: hours(b.at) > (b.stale_hours || 36) ? "attn" : "" })),
    limit: "This line shows that the newest copy exists and how old it is, not that it opens. A restore drill tests that." });
  const v = P.vault;
  rows.push({ label: "Vault coverage", ...(unread(v) || (!v ? { text: "Not checked.", need: true, tone: "attn" }
    : v.missing === 0 ? { text: "Every source file has a copy in the vault.", need: false, tone: "" }
    : { text: v.missing ? `${v.missing} source ${v.missing === 1 ? "file has" : "files have"} no copy in the vault.` : "Some source files may have no copy in the vault.", need: true, tone: "attn", detail: v.problem })),
    limit: "A quick check: it compares each file's path and size with the vault's list. An edit that keeps the size is found only by the weekly deep check." });
  const d = P.deep;
  rows.push({ label: "Weekly deep check", ...(unread(d) || (!d ? { text: "Has not run yet, so no vault copy has been rehashed.", need: true, tone: "attn" }
    : d.status === "passed" && !d.problem ? { text: `Passed ${when(d.finished)}.`, need: false, tone: "" }
    : d.status === "running" && !d.problem ? { text: `Running since ${when(d.started)}.`, need: false, tone: "" }
    : { text: d.status === "passed" ? `Last passed ${when(d.finished)}, more than ${d.every_days || 7} days ago.` : `${d.status === "failed" ? "Failed" : d.status === "incomplete" ? "Did not finish" : "Not passed"} ${when(d.finished || d.started)}.`, need: true, tone: d.status === "failed" ? "bad" : "attn", detail: d.problem })),
    limit: "It rehashes every vault copy and source file once a week. It says nothing about changes made since it ran." });
  const r = P.drill;
  rows.push({ label: "Last restore drill", ...(unread(r) || (!r ? { text: "No drill has been run.", need: false, tone: "" }
    : r.manual ? { text: `${r.passed ? "Passed" : "Failed"} ${when(r.when)} (manual drill)${r.summary ? ": " + r.summary : "."}`, need: !r.passed, tone: r.passed ? "" : "bad" }   // a hand-written record: said as written, with no digest counts it does not have
    : r.left_out ? { text: `Failed ${when(r.when)}: ${r.left_out} ${r.left_out === 1 ? "file was" : "files were"} left out of the backup copy${r.unresolved || r.differs ? `, ${r.unresolved || 0} digests pointed at no vault copy and ${r.differs || 0} live files differed from it` : ""}.`, need: true, tone: "bad" }
    : r.passed ? { text: `Passed ${when(r.when)}, on the backup of ${r.backup_day ? when(r.backup_day + "T00:00").replace(/, 00:00$/, "") : "an unknown day"}: ${r.digests} digests pointed at a source the vault holds.`, need: false, tone: "" }
    : { text: `Failed ${when(r.when)}: ${r.unresolved} digests pointed at no vault copy, ${r.differs} live files differed from it.`, need: true, tone: "bad" })),
    limit: "A drill unpacks the newest backup into a temporary folder and checks only that digests point at sources the vault holds and that the main folders are there. It restores nothing and opens no card." });
  const k = P.history;
  if (k) {
    const f = k.failure, open = f && (!k.last || new Date(k.last) < new Date(f.time));
    rows.push({ label: "Knowledge history", ...(unread(k) || (open ? { text: `The last write to the history failed ${when(f.time)}${f.count > 1 ? ` (${f.count} failures in all)` : ""}, and none has worked since. Changes made since then are not recorded.`, need: true, tone: "bad" }
      : f ? { text: `${k.total} entries. A write failed ${when(f.time)}; later writes worked, so changes made around that time may be missing.`, need: false, tone: "attn" }
      : { text: k.total ? `${k.total} entries, the newest ${when(k.last)}.` : "No entries yet.", need: false, tone: "" })),
      limit: "It records changes made through Mantis's own routes (site, commands, unattended jobs). A direct file edit is not recorded, and entries before it started are not filled in." });
  }
  return rows;
}

/* The status row: problems first (red failed, amber incomplete), then plain counts; a zero stays, muted. src = pull status sources (per_source), protect =
   statusProtect rows, when formats an ISO time. "Fetches complete" only when both sources finished their last run in full. */
function statusRow(src, protect, waitingN, unmappedN, upkeepN, when) {
  const day = (iso) => String(when(iso) || "").replace(/, \d\d:\d\d$/, ""), probs = [], names = { jira: "Jira", confluence: "Confluence" };
  let partial = !src, known = 0;
  if (!src) probs.push({ tone: "attn", word: "unknown", text: "Fetch status could not be read", short: "Fetch status unknown", rest: "", go: "sources" });
  Object.keys(names).forEach((t) => {
    const x = (src || {})[t]; if (!x) return; known++;
    const rest = x.last_ok ? `last complete ${day(x.last_ok)}` : "no complete fetch yet";
    if (x.error) { partial = true; probs.push({ tone: "bad", word: "failed", text: `${names[t]} fetch failed`, short: `${names[t]} failed`, rest, go: "sources" }); }
    else if (x.run && !x.run.complete) { partial = true; probs.push({ tone: "attn", word: "incomplete", text: `${names[t]} fetch incomplete`, short: `${names[t]} incomplete`, rest, go: "sources" }); }
    else if (!x.run && !x.last_ok) { partial = true; probs.push({ tone: "attn", word: "not fetched", text: `${names[t]} not fetched yet`, short: `${names[t]} not fetched`, rest: "", go: "sources" }); }
  });
  (protect || []).filter((r) => r.need && (r.tone === "bad" || r.tone === "attn")).forEach((r) => {
    const w = r.tone === "bad" ? "failed" : "needs a look";
    probs.push({ tone: r.tone, word: w, text: `${r.label} ${w}`, short: (() => { const l = r.label.replace(/^(Last|Newest) /, ""); return `${l[0].toUpperCase() + l.slice(1)} ${w}`; })(), rest: "", go: "health", label: r.label, detail: r.text });
  });
  probs.sort((a, b) => (a.tone === "bad" ? 0 : 1) - (b.tone === "bad" ? 0 : 1));
  const so = partial ? " so far" : "", known2 = known === 2 && !!src;
  const counts = [
    { key: "waiting", n: waitingN, text: `${waitingN} waiting ${waitingN === 1 ? "change" : "changes"}${so}`, go: "sources", title: partial ? "At least one source was not read in full, so more may be waiting." : "Fetched into the local mirror and owned by a card; not applied yet." },
    { key: "unmapped", n: unmappedN, text: `${unmappedN} unmapped`, go: "sources", title: "Fetched Jira tickets no card owns." },
    { key: "upkeep", n: upkeepN, text: `${upkeepN} upkeep`, go: "health", title: "Things to do on System health. Engine upkeep is counted apart." }];
  return { problems: probs, counts, partial, complete: known2 && !partial };
}

/* Today's "Needs your decision", decisions first: urgent rows (a failed fetch or check), the last pull's decisions, then System health's warnings,
   the pull's other requests and the rest of System health. Today shows `max` and offers "Show all N" in place. */
function statusDecide(decisions, act, needs, max, urgent) {
  const rows = [
    ...(urgent || []),
    ...(decisions || []).map((d) => ({ text: d.question, sub: d.recommend ? "Recommended: " + d.recommend : "", go: "#sources", where: "pull" })),
    ...(act || []).filter((r) => r.level === "warn").map((r) => ({ text: r.text, sub: "", go: "#health", where: "health" })),
    ...(needs || []).map((n) => ({ text: n, sub: "", go: "#sources", where: "pull" })),
    ...(act || []).filter((r) => r.level !== "warn").map((r) => ({ text: r.text, sub: "", go: "#health", where: "health" })),
  ];
  const shown = rows.slice(0, max || 3), rest = rows.slice(shown.length);
  return { shown, all: rows, total: rows.length, restPull: rest.filter((r) => r.where === "pull").length, restHealth: rest.filter((r) => r.where === "health").length };
}
/* status:end */
var LV = {};
/* The data build is a function so a save can re-read part of the server's data and run it again (Live.refresh in platform.js). */
window.rebuildLive = function () {
  const L = window.__LIVE || {};
  const T = L.tasks || { today: REAL.today, tasks: [], groups: [], suggestions: { items: [] }, dismissed: [], rev: 0 };
  const X = L.extra || { meetings: [], followups: {}, people: [] };
  LV.loadFailed = (L.failed || []).filter((n) => !L[n]);   // reads that came back empty from a running server; save-live.js says so and keeps trying
  LV.tasksOk = !!L.tasks;   // false: the list is unread, so nothing is saved from the empty one the page shows meanwhile
  const S0 = L.stat || { features: [], questions: [], recent: [], health: [], docs: 0, topics: 0, built: "" };
  const today = localToday();   // the week, the countdown and "overdue" follow this computer's date, not a date generated earlier
  try { ST.flat = localStorage.getItem('mantis-flat') === '1'; } catch (e) {}
  const D = (s) => new Date(s + "T12:00:00");
  const isoOf = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const plus = (s, n) => { const d = D(s); d.setDate(d.getDate() + n); return isoOf(d); };
  const day = (s) => `${D(s).getDate()} ${MONTHS[D(s).getMonth()]}`;
  const when = (s) => { if (!s) return ""; const d = new Date(s); return `${d.getDate()} ${MONTHS[d.getMonth()]}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };
  const plural = (n, a, b) => `${n} ${n === 1 ? a : (b || a + "s")}`;
  const mut = (arr, items) => { arr.length = 0; arr.push(...items); };

  // ---- the week ----
  const WK = ["Mon", "Tue", "Wed", "Thu", "Fri"];
  const dow = (D(today).getDay() + 6) % 7, mon = plus(today, -dow + (dow > 4 ? 7 : 0)), weekDates = [0, 1, 2, 3, 4].map((i) => plus(mon, i));
  window.TODAY_D = WK[Math.min(dow, 4)];
  Object.keys(DATES).forEach((k) => delete DATES[k]); WK.forEach((d, i) => (DATES[d] = day(weekDates[i])));

  // ---- tasks: what is on today's list, in the mock's shape; LV.ids says which live task each one is ----
  const groups = {}; (T.groups || []).forEach((g) => (groups[g.id] = g));
  const openT = (t) => t.status === "todo" || t.status === "doing" || t.status === "blocked";   // New, In progress, Blocked (Done tasks are read below)
  const mineOpen = T.tasks.filter((t) => openT(t) && (!t.day || t.day <= today)).sort((a, b) => (a.order || 0) - (b.order || 0));
  /* A task you reopened from Done in this visit joins the end of the list, so no other task changes its place while changes are waiting to be saved. */
  const reopened = (ST.reopened || []).map((id) => T.tasks.find((t) => t.id === id)).filter((t) => t && !mineOpen.includes(t));
  const mine = mineOpen.concat(reopened);
  LV.ids = mine.map((t) => t.id); LV.base = JSON.parse(JSON.stringify(T)); LV.rev = T.rev;
  mut(REAL.tasks, mine.map((t) => ({ t: t.title, p: t.priority || "none", g: (groups[t.group] || {}).name || "Other tasks", due: t.due || "", ask: t.contact || "", n: (t.comments || []).map((c) => c.text).join(" "), est: t.estimate || 0, rem: t.remind_on || "", src: t.source || "", s: t.status })));
  const doneOn = (d) => T.tasks.filter((t) => t.status === "done" && t.done_at === d).length;
  mut(EXTRA.week, weekDates.map((d) => ({ d, due: 0, done: doneOn(d) })));
  EXTRA.carried = mine.filter((t) => t.day && t.day < today).length;
  mut(EXTRA.sugg, ((T.suggestions || {}).items || []).filter((s) => !(T.dismissed || []).includes(s.id) && !s.task_id).map((s) => ({ id: s.id, t: s.title, why: (s.why || "").slice(0, 150), say: (s.say || "").slice(0, 320), p: s.priority || "", min: s.estimate || 0 })));
  const SG = T.suggestions || {};   // a brief made by the code-first path (tools/briefcode.py) carries its facts, a note on how it was made and the model's own rating
  const cardName = {}; (S0.features || []).concat(S0.topicsList || []).forEach((c) => (cardName[c.slug] = c.title || c.slug));
  // Facts are written for the model with record IDs and card slugs; on the owner's page they read in words: no IDs, status brackets dropped, slugs shown as card titles.
  const plain = (s) => String(s || "").replace(/\bMANTIS-[A-Z]+-\d+\b\s*/g, "").replace(/\[[A-Za-z ]+\]\s*/g, "").replace(/\b[a-z0-9]+(?:-[a-z0-9]+)+\b/g, (m) => cardName[m] || m).trim();
  const briefFacts = (Array.isArray(SG.facts) ? SG.facts : []).map((s) => ({ name: (s && s.name) || "", bullets: ((s && s.bullets) || []).map((x) => ({ text: plain(x.text), detail: plain(x.detail), source: plain(x.source) })) }));
  LV.brief = SG.mode === "code first" && !SG.stale ? { generated: !!SG.summary_generated, note: String(SG.summary_note || ""), facts: briefFacts,
    dropped: Array.isArray(SG.dropped) ? SG.dropped.length : 0, rating: SG.self_rating || null, n: (SG.items || []).length } : null;
  const doneAll = T.tasks.filter((t) => t.status === "done").sort((a, b) => (b.done_at || "").localeCompare(a.done_at || ""));
  LV.doneRows = doneAll.filter((t) => !(ST.reopened || []).includes(t.id) && !(ST.laterStatus || {})[t.id]).map((t) => ({ id: t.id, t: t.title, d: t.done_at || "", g: (groups[t.group] || {}).name || "" }));   // done before this page was opened: the Done column of the board
  LV.laterN = T.tasks.filter((t) => (openT(t) || (ST.laterStatus || {})[t.id]) && t.day && t.day > today && !(ST.reopened || []).includes(t.id)).length;   // open and planned for a later day: not on the plan, not lost
  EXTRA.archN = doneAll.length; mut(EXTRA.arch, doneAll.slice(0, 6).map((t) => ({ t: t.title, d: t.done_at || "" })));

  // ---- meetings: this week's occurrences ----
  const now = new Date(), meetings = [];
  (X.meetings || []).forEach((m) => {
    if (!m.next || !m.time) return;
    const nx = D(m.next), idx = (nx.getDay() + 6) % 7; if (idx > 4) return;
    const diff = Math.round((D(weekDates[idx]) - nx) / 864e5); if (diff % (7 * (m.every || 1)) !== 0) return;
    const ag = [];
    (m.agenda || []).forEach((s) => s.items.forEach((it) => ag.push([it.text, (it.note || "").replace(/\s*\([^)]*\)\s*$/, "")])));
    meetings.push({ d: WK[idx], date: weekDates[idx], n: m.name, t: m.time, w: m.attendees || [], why: m.purpose || "", scope: m.scope || "", ag, key: m.key, id: m.id, at: new Date(weekDates[idx] + "T" + m.time + ":00") });
  });
  meetings.sort((a, b) => a.at - b.at);
  const nextM = meetings.find((m) => m.at >= now); if (nextM) nextM.next = true;   // the same meeting todayPlan returns as `next`
  mut(MEET, meetings); LV.nextM = nextM;

  // ---- who we are waiting on ----
  const fu = X.followups || {};
  Object.keys(WANT).forEach((k) => delete WANT[k]);
  Object.entries(fu).forEach(([name, v]) => {
    const w = (v.items || []).filter((i) => i.status === "open" && i.kind === "wait"); if (!w.length) return;
    const since = Math.max(...w.map((i) => Math.round((D(today) - D(i.created || today)) / 864e5)));
    WANT[name] = { since: plural(since, "day"), n: since, items: w.map((i) => i.topic) };
  });
  const wantSorted = Object.entries(WANT).sort((a, b) => b[1].n - a[1].n); Object.keys(WANT).forEach((k) => delete WANT[k]); wantSorted.forEach(([k, v]) => (WANT[k] = v));
  mut(PEOPLE, (X.people || []).slice(0, 40).map((p) => ({ name: p.name, role: p.role || p.team || "", waiting: (WANT[p.name] || {}).items ? WANT[p.name].items.length : 0 })));
  Object.keys(NEXTM).forEach((k) => delete NEXTM[k]);
  meetings.forEach((m) => (m.w || []).forEach((p) => { if (!NEXTM[p] && m.at >= now) NEXTM[p] = `${m.n}, ${m.d} ${m.t}`; }));
  NEXTM["You"] = "Not waiting on others";

  // ---- what changed (the last pull) ----
  const brief = (L.brief || {}).last, filters = (L.filters || {}).filters || [];
  const feat = {}; (S0.features || []).forEach((f) => (feat[f.slug] = f));
  UI.topicSlugs.clear(); (S0.topicsList || []).forEach((t) => UI.topicSlugs.add(t.slug));
  const short = (t) => String(t || "").replace(/\s*\([^)]*\)\s*$/, "").split(":")[0];
  const overdueG = new Set(mine.filter((t) => t.due && t.due < today && t.group && groups[t.group]).map((t) => groups[t.group].card));
  mut(TOPICS, ((brief || {}).cards || []).filter((c) => !c.lines.every((l) => /^(no (real |new )?change|nothing (changed|new))/i.test(l.trim()))).slice(0, 8).map((c) => ({
    t: short(c.title), s: c.lines[0] || "", tag: ["Discovery", "Refinement", "Build"][(feat[c.slug] || {}).stage] || "", hot: overdueG.has(c.slug), more: c.lines.slice(1).join(" "), slug: c.slug })));
  LV.pullAt = brief ? when(brief.at) : ""; LV.pullAtRaw = brief ? brief.at : "";
  const cnt = (type, k) => filters.filter((f) => f.type === type).reduce((a, f) => a + ((f.last_counts || {})[k] || 0), 0);
  LV.counts = { jn: cnt("jira", "new"), jc: cnt("jira", "changed"), cn: cnt("confluence", "new"), cc: cnt("confluence", "changed") };

  // ---- features and the questions about them ----
  mut(FEATS, (S0.features || []).filter((f) => f.following && !f.archived).map((f) => ({ title: short(f.title), stage: f.stage, priority: f.priority, sources: f.sources, slug: f.slug })));
  LV.nFeat = FEATS.length; LV.nTopics = S0.topics || 0; LV.featSub = `${plural(FEATS.length, "feature")} you follow.`;
  const hashMeet = {};
  (X.meetings || []).forEach((m) => (m.agenda || []).forEach((s) => s.items.forEach((it) => { const k = ((it.href || "").match(/#k=([0-9a-f]+)/) || [])[1]; if (k && !hashMeet[k]) hashMeet[k] = m.name; })));
  const pend = new Set(((L.pending || {}).pending) || []);
  mut(QALL, (S0.questions || []).map((q) => ({ q: q.q, who: q.who, feat: q.feat, fa: q.fa || "", fs: q.fs || [], pri: q.pri, how: q.how || "", st: q.status || "", meet: hashMeet[q.k] || "Not on an agenda" })));
  mut(QCTX, (S0.questions || []).map((q) => [q.ctx || "", q.src.length ? q.src : ["Open item"]]));
  LV.qIds = (S0.questions || []).map((q) => q.id);
  (S0.questions || []).forEach((q, i) => { if (pend.has(q.id)) ST.ans[i] = "Sent earlier"; });
  QOPT.who = ["Anyone", ...new Set(QALL.map((q) => q.who))]; QOPT.feat = ["All features", ...new Set(QALL.map((q) => q.feat))];
  const youN = QALL.filter((q) => q.who === "You").length, otherN = QALL.length - youN;
  LV.qHead = `<b>${youN} not waiting on others.</b> ${otherN} waiting on a named person. Nothing here is assigned to you.`;
  TABS.find((t) => t[0] === "questions")[2] = undefined;   // no count on the navigation: a question being unowned is not work assigned to you

  // ---- sources ----
  mut(FILT, filters.map((f) => ({ label: f.label, kind: f.type === "jira" ? "Jira" : "Confluence", found: f.last_counts ? `${f.last_counts.new || 0} new · ${f.last_counts.changed || 0} changed` : "not run yet", on: !!f.active, id: f.id })));
  mut(RECENT, (S0.recent || []).map((r) => ({ title: r.title, kind: r.kind, feat: r.feat, date: r.date })));
  const pb = (L.brief || {}).pending || {};
  LV.inboxN = pb.files || 0;
  LV.pullLine = brief ? `A pull reads the searches switched on below. The last complete fetch found <b class="u-c-ink">${LV.counts.jn + LV.counts.cn} new</b>, ${LV.counts.jc + LV.counts.cc} changed. ${LV.inboxN ? `<button class="link" data-inbox>${plural(LV.inboxN, "file is", "files are")} waiting in the inbox.</button>` : "Nothing waiting in the inbox."}` : "No pull yet.";
  // ---- the pull: one status for Today and Sources (api/pull-status), one button. The counts are defined in COUNTS at the top of this file.
  // Phases: never, fetching, preview_ready, fetch_failed, fetch_partial, fetched, in_progress (a pull open in chat), attention, applied (pullkit/brief.status).
  const PS = L.pullstatus || null, paused = ((L.jobs || {}).paused || []).includes("pull");
  const phase = PS ? PS.phase : (brief ? "applied" : "never");
  const SRC = (PS || {}).sources || null, REC = PS ? PS.reconcile : null;
  const waitingN = SRC ? (SRC.jira || {}).waiting + (SRC.confluence || {}).waiting || 0 : (PS ? (PS.fetched.jira || 0) + (PS.fetched.confluence || 0) : 0);
  const HL = statusHeadline(phase, waitingN, brief ? brief.at : "", when);
  LV.pullPhase = phase; LV.pullPaused = paused; LV.pullBusy = phase === "in_progress" || phase === "fetching";
  LV.pullBtn = `<button class="btn" data-pull${LV.pullBusy ? ' aria-disabled="true"' : ""} title="Reads Jira and Confluence and drafts a preview. It updates the local mirror, the pull state and the preview; knowledge is written only when you apply. The full pull runs in chat.">${phase === "in_progress" ? "Pull open in chat" : phase === "fetching" ? "Fetching…" : "Fetch and preview"}</button>`;
  const steps = ["Fetch", "Preview", "Apply", "Done"].map((n, k) => `<li data-s="${k < HL.step ? "done" : k === HL.step ? (phase.startsWith("fetch_") ? "bad" : "now") : ""}"${k === HL.step ? ' aria-current="step"' : ""}>${n}</li>`).join("");
  const lastTxt = brief ? `${esc(LV.pullAt)}${(brief.since) ? ", covering changes since " + esc(when(brief.since)) : ""}` : "";
  const inbox = PS ? PS.inbox || { to_read: [], deferred: [] } : { to_read: [], deferred: [] };
  LV.pullSources = SRC ? ["jira", "confluence"].map((t) => statusSource(t, SRC[t], REC, when)) : [];
  /* Fetch freshness, one row per source: last complete fetch, last attempt, whether it read everything, and what that does not prove. */
  const freshRow = (t) => {
    const x = SRC[t] || {}, run = x.run, name = statusName[t];
    const res = x.error ? ["bad", "Failed", typeof x.error === "string" ? x.error : (x.error.message || "")] : run && !run.complete ? ["attn", "Incomplete", run.reason || ""] : run || x.last_ok ? ["", "Complete", ""] : ["attn", "Not fetched yet", ""];
    const wait = `${x.waiting || 0} waiting${t === "jira" ? ` · ${x.unmapped || 0} unmapped` : ""}${res[1] === "Complete" ? "" : " so far"}`;
    return `<tr><th scope="row">${esc(name)}</th><td class="mono" data-l="Last complete fetch">${x.last_ok ? esc(when(x.last_ok)) : "None yet"}</td><td class="mono" data-l="Last attempt">${run ? esc(when(run.at)) : "None"}</td>`
      + `<td><span class="stag ${res[0]}">${res[0] ? '<i class="sdot" aria-hidden="true"></i>' : ""}${res[1]}</span>${res[2] ? `<small>${esc(res[2])}</small>` : ""}<small>${esc(wait)}</small></td>`
      + `<td class="muted">${res[1] === "Complete" ? "Read every search from the last checkpoint. It does not prove nothing was missed before it." : res[1] === "Not fetched yet" ? "Nothing from this source is in the mirror." : "Counts from this source are partial: more may be waiting."}</td></tr>`;
  };
  const freshTable = SRC ? `<div class="tbl fresh"><table><caption class="u-sr">Fetch freshness for each source</caption><thead><tr><th scope="col">Source</th><th scope="col">Last complete fetch</th><th scope="col">Last attempt</th><th scope="col">Result</th><th scope="col">What it does not prove</th></tr></thead><tbody>${["jira", "confluence"].map(freshRow).join("")}</tbody></table></div>` : "";
  const recLine = LV.pullSources.length ? LV.pullSources[0].parts.filter((p) => /^Weekly/.test(p))[0] || "" : "";
  /* Tickets no card owns are counted on each Jira line and listed by "Tickets no card owns" below, so the pull's own line about them is not repeated. */
  const loose = (n) => /belong to no card|no card owns/i.test(n);
  const needsP = ((PS ? PS.needs : (brief || {}).needs) || []).filter((n) => !loose(n));
  const decisions = (brief || {}).decisions || [];
  LV.pullDecisions = decisions; LV.pullNeeds = needsP;
  const decRow = (d) => `<li class="attn"><span class="t">${esc(d.question)}<small>${d.recommend ? "Recommended: " + esc(d.recommend) : ""}${d.unsure ? `${d.recommend ? " · " : ""}Not sure: ${esc(d.unsure)}` : ""}</small></span><button class="link" data-act="pull-copy-chat">Decide in chat</button></li>`;
  LV.pullStatusHtml = `<div class="card-h"><h2>Fetch, preview, apply</h2></div>`
    + `<ol class="pstep" aria-label="Pull steps">${steps}</ol>`
    + `<p class="pstate ${HL.tone}" role="status"><b>${esc(HL.title)}</b><span class="muted">${esc(HL.text)}</span></p>`
    + `<h3 class="sub-h">Fetch freshness</h3>` + (freshTable || `<p class="muted">The status of each source could not be read.</p>`)
    + `<p class="muted u-mt12">${recLine ? esc(recLine) + ". " : ""}That weekly run compares the whole mirror with Jira and Confluence; a single fetch reads only what changed since its checkpoint.</p>`
    + (decisions.length ? `<h3 class="muted u-mt12 u-mb6">Decisions from the pull of ${esc(LV.pullAt)}</h3><ul class="rows">${decisions.map(decRow).join("")}</ul>` : "")
    + (needsP.length ? `<h3 class="muted u-mt12 u-mb6">The pull also asks you</h3><ul class="rows">${needsP.map((n) => `<li class="${/so say if you want|behind their cards/i.test(n) ? "note" : "attn"}"><span class="t">${esc(n)}</span></li>`).join("")}</ul>` : "")
    + `<ul class="rows u-mt12">${brief ? `<li><span class="t">Last applied pull<small>${lastTxt}</small></span></li>` : ""}</ul>`
    + '<details class="hdet u-mb10"><summary>How this works</summary><p class="muted"><b>Fetch and preview</b> (the button above) reads Jira and Confluence and drafts only digest sections, card paragraphs and source copies. It updates the local mirror, the pull state and the preview, but writes no knowledge until you apply an approved preview. A backup is taken first and each applied card can be undone. The full pull, with questions, status changes and headlines, runs in Claude Code chat.</p></details>'
    + '<p class="muted u-mb10">The full pull runs in chat: <button class="link" data-act="pull-copy-chat">Copy chat command</button></p>';
  LV.pullInboxHtml = `<ul class="rows"><li><span class="t">${inbox.to_read.length ? `${plural(inbox.to_read.length, "file")} to read on the next pull` : "Nothing to read on the next pull"}<small>${inbox.to_read.map(esc).join(" · ")}</small></span></li>`
    + (inbox.deferred.length ? `<li><span class="t">${plural(inbox.deferred.length, "file")} deferred by you<small>${inbox.deferred.map(esc).join(" · ")}. A pull does not read ${inbox.deferred.length === 1 ? "it" : "them"} until you lift the setting.</small></span></li>` : "") + `</ul>`;
  LV.pullSig = PS ? [PS.phase, (PS.last || {}).at, (PS.fetched || {}).at, PS.run_open].join("|") : "";

  // ---- System health: what the owner can do first, backups and checks live, engine upkeep apart (site_app.health_view; counts in COUNTS above)
  const HV = S0.health && !Array.isArray(S0.health) ? S0.health : { act: [], later: [], engine: [] };
  LV.healthView = HV;
  LV.protect = statusProtect((PS || {}).protection, new Date(), when);
  LV.protectNeeds = LV.protect.filter((r) => r.need).length;
  LV.healthNeeds = healthCount(HV.act.length, LV.protectNeeds, LV.pullPhase);
  LV.guardFail = statusGuardFailure(((PS || {}).protection || {}).guard, when);
  const unmappedN = SRC ? (SRC.jira || {}).unmapped || 0 : (PS ? PS.unmapped || 0 : 0);
  LV.statusRow = statusRow(SRC, LV.protect, waitingN, unmappedN, HV.act.length, when);
  /* A failed fetch or check is a red status link and also a decision: you choose what to do about it. */
  const urgent = LV.statusRow.problems.filter((p) => p.tone === "bad").map((p) => p.go === "health"
    ? { text: /drill/i.test(p.label) ? `${p.label} failed: run it again, or keep the older backup as the verified one` : `${p.label} failed: decide what to do on System health`, sub: p.detail || "", go: "#health", where: "health" }
    : { text: `${p.text}: fetch again, or check the connection`, sub: p.rest, go: "#sources", where: "pull" });
  LV.decide = statusDecide(decisions, HV.act, needsP, 3, urgent);
  TABS.find((t) => t[0] === "health")[2] = LV.healthNeeds || undefined;   // the same "things to do" number System health's heading says


  // ---- growth ----
  const gf = (L.growth || {}).framework || { areas: [] }, aname = {}; (gf.areas || []).forEach((a) => (aname[a.key] = a.name));
  mut(GROWD, ((L.growth || {}).items || []).map((i) => ({ id: i.id, past: !!i.past, kind: i.kind, title: i.title, why: (i.why || i.outcome || "").slice(0, 400), areas: (i.areas || []).map((a) => aname[a] || a), state: i.state, hold: i.hold_until || "" })));
  mut(DECLINED, (L.growth || {}).declined || []);   // dismissed entries kept for a while so they can be restored
  if ((gf.areas || []).length) mut(AREAS, gf.areas.map((a) => ({ name: a.name, n: GROWD.filter((g) => g.areas.includes(a.name) && g.state !== "proposed").length })));

  // ---- sentences on Today ----
  LV.dateLong = D(today).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  const plan = todayPlan(meetings, now, today, plus(today, 1), esc, plural);   // one clock: `now`, `today` and each meeting's `at` are all this computer's local time
  LV.todayLater = plan.later;
  LV.nextLine = plan.line;
  const nw = nextM ? (nextM.date === today ? "Today" : nextM.date === plus(today, 1) ? "Tomorrow" : nextM.d) + " " + nextM.t : "";
  LV.nextAt = nextM ? nextM.at : null; LV.nextWhen = nw; LV.nextWhenText = nextM ? (nextM.date === today ? "today at " : nextM.date === plus(today, 1) ? "tomorrow at " : nextM.d + " at ") + nextM.t : "";
  LV.nextCard = nextM ? `<div class="card-h"><h2>Next meeting</h2><span class="mono muted" id="cd">${esc(nw)}</span></div><h3 class="u-fs-20 u-mb8">${esc(nextM.n)}</h3><p class="u-mb16 muted">${esc((nextM.w || []).slice(0, 3).join(", "))}. ${nextM.ag.length ? `${nextM.ag.length} agenda ${nextM.ag.length === 1 ? "item" : "items"} recorded.` : "No agenda items recorded."}</p>${nextM.ag.length ? `<ul class="rows u-mb12">${nextM.ag.slice(0, 2).map((x) => `<li><span class="t">${esc(x[0])}</span></li>`).join("")}</ul>` : ""}<a class="btn" href="#meetings" data-gomeet="${MEET.indexOf(nextM)}">Prepare${nextM.ag.length > 2 ? ` · all ${nextM.ag.length} agenda items` : ""}</a>`
    : `<div class="card-h"><h2>Next meeting</h2></div><p class="muted">No more meetings this week.</p>`;
  const think = S0.thinking || [];   // "How Mantis thinks": five answers, each line with the file it came from (tools/thinking.py, read-only)
  LV.thinkingHtml = think.length ? `<div class="hist rise"><button class="gh hh" data-hh><span class="nm">How Mantis thinks</span>${CHEV}</button><div class="acc"><div class="in">${think.map((s) => `<h3 class="muted u-mb6">${esc(s.question)}</h3><ul class="rows">${s.lines.map((l) => `<li><span class="t">${esc(l.text)}${l.source ? `<details class="hdet"><summary>Details</summary><p class="muted">Evidence: ${esc(l.source)}</p></details>` : ""}</span></li>`).join("")}</ul>`).join("")}</div></div></div>` : "";
};
window.rebuildLive();
