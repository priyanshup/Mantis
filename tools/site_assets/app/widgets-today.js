/* widgets-today.js: the widgets on Today and the Tasks screen. Each returns what goes inside its card; layout.json decides where it sits.
   Today is a focused projection of the same task records Tasks manages: a bounded preview, never a second task list. */

/* Tasks: the whole plan (list or board), the week and the blocked Jira tickets. */
UI.widget("tasks.plan", (P) => planInner(P));
UI.widget("tasks.week", () => weekInner());

/* Today's work preview: the first tasks in the plan's own order (manual order when set), labelled with how many are shown. It picks nothing for you. */
const WORK_SHOWN = 5;
const workOpen = () => planData().gs.flatMap((g) => g.items).filter((x) => !ST.done.has(x.k));
const workRow = (x) => `<li class="trow" data-k="${x.k}" data-over="${x.due && x.due < REAL.today ? 1 : 0}">${rowBody(x, { chip: true })}</li>`;
function workInner() {
  const P = planData(), all = workOpen(), shown = all.slice(0, WORK_SHOWN), over = P.over;
  const rest = all.length - shown.length;   // the budget is five (DESIGN.md rule 8); the rest are on Tasks, in the same order
  return UI.cardHead("Your work")
    + (LV.saveError ? saveBanner() : "")
    + (shown.length ? `<ul class="rows">${shown.map(workRow).join("")}</ul>` : UI.empty("No open tasks. Add one with Capture."))
    + `<p class="viewall">${over ? `<a class="link" href="#tasks" data-act="tasks-overdue">Review ${over} overdue ${over === 1 ? "task" : "tasks"}</a>` : ""}<a class="link" href="#tasks">${rest ? `${rest} more ${rest === 1 ? "task" : "tasks"}` : "View all tasks"}</a></p>`;
}
function refreshWork() { const el = $("#workprev"); if (el) el.innerHTML = workInner(); }
UI.widget("today.work", () => workInner());
UI.action("tasks-overdue", () => { ST.tFilter = "overdue"; ST.tQuery = ""; go("tasks"); });   // the overdue view of the same records, not the general page

/* Worth reviewing: questions not waiting on anyone else (no assignment exists in the data), then recorded changes from the last pull. Previews only; the full views are Questions and Changes. */
const yoursRows = () => QALL.map((q, i) => [q, i]).filter(([q]) => q.who === "You").sort((a, b) => (b[0].pri === "High") - (a[0].pri === "High"));
UI.widget("today.review", () => {
  const all = yoursRows(), shown = all.slice(0, 3), nm = (LV.nextM || {}).n, ch = TOPICS.slice(0, 2);
  const row = ([q, i]) => `<li><button class="qrow" data-act="yours-open" data-i="${i}"><span class="dot ${q.pri === "High" ? "hi" : ""}" aria-hidden="true"></span><span class="t clamp">${esc(q.q)}<small>${[stateOf(q), q.pri === "High" ? "High priority" : "", fassoc(q), nm && q.meet === nm ? "On the agenda of " + nm : ""].filter(Boolean).map(esc).join(" · ")}</small></span></button></li>`;
  const crow = (x) => `<li><a class="t" href="${UI.cardUrl(x.slug)}">${esc(x.t)}<small>Recorded change · ${esc(x.s)}</small></a></li>`;
  const empty = !shown.length && !ch.length;
  return UI.cardHead("Worth reviewing")
    + (empty ? UI.empty("Nothing assigned to you, and no recorded changes since the last pull.") : `<ul class="rows">${shown.map(row).join("")}${ch.map(crow).join("")}</ul>`)
    + `<p class="viewall"><a class="link" href="#questions" data-act="yours-open">${all.length ? `All ${all.length} questions not waiting on others` : "Questions"}</a>${TOPICS.length ? `<a class="link" href="changes.html">All recorded changes</a>` : ""}</p>`;
});
UI.action("yours-open", (el) => { Object.assign(QF, { who: "Anyone", feat: "All features", pri: "Any priority" }); ST.qOwn = "yours"; if (el.dataset.i !== undefined) ST.qx.add(+el.dataset.i); go("questions"); });

/* Today's meetings, split by the clock. Pure (tools/uitest/today-check.js runs it): `meetings` are sorted and carry `date` (YYYY-MM-DD), `t` (HH:MM), `d` (weekday)
   and `at` (a Date in the browser's local zone); `now` is a Date and `today`/`tomorrow` are local dates taken from that same clock, so the day boundary and the times agree.
   A meeting that starts exactly now counts as still to come. Returns the sentence for Today, the next upcoming meeting (any day) and the meetings later today. */
/* todayplan:start */
function todayPlan(meetings, now, today, tomorrow, esc, plural) {
  const mine = meetings.filter((m) => m.date === today), upcoming = mine.filter((m) => m.at >= now);
  const next = meetings.find((m) => m.at >= now) || null;
  const count = mine.length ? plural(mine.length, "meeting") + " today" + (upcoming.length === mine.length ? "" : upcoming.length ? `, ${upcoming.length} still to come` : ", no more start today") + "." : "No meetings today.";
  const when = next ? (next.date === today ? "at" : next.date === tomorrow ? "tomorrow at" : next.d + " at") : "";
  return { next, later: upcoming.filter((m) => m !== next), line: count + (next ? ` Next: ${esc(next.n)}, ${when} ${next.t}.` : "") };
}
/* todayplan:end */

/* Later today: meetings dated today that have not started, apart from the one shown as Next meeting above. Ones that have started are not listed (meetings have no end time, so Mantis cannot say whether one has finished); the sentence counts them. */
UI.widget("today.later", () => {
  const rest = LV.todayLater || [];
  if (!rest.length) return "";
  return UI.cardHead("Later today") + `<ul class="rows">${rest.map((m) => `<li><span class="t">${esc(m.n)}<small>${esc(m.t)}${m.ag && m.ag.length ? ` · ${m.ag.length} agenda ${m.ag.length === 1 ? "item" : "items"}` : ""}</small></span></li>`).join("")}</ul><p class="viewall"><a class="link" href="#meetings">All meetings</a></p>`;
});
UI.widget("today.next", () => LV.nextCard);

/* Waiting on others: the person and what is open with them, so the row says what to chase, not only how long. */
UI.widget("today.waiting", () => UI.cardHead("Waiting on others", { hint: "Longest wait first" })
  + (Object.keys(WANT).length ? "" : UI.empty("Nobody is open on your follow-ups."))
  + `<ul class="rows">${Object.entries(WANT).slice(0, 3).map(([n, w]) => `<li><span class="t"><a class="nmlink" href="people.html#${esc((((window.__LIVE.extra || {}).people || []).find((p) => p.name === n) || {}).slug || "")}">${esc(n)}</a><small>${esc(w.items[0] || "")}${w.items.length > 1 ? ` + ${w.items.length - 1} more` : ""} · ${esc(w.since)}</small></span><button class="link" data-chase="${esc(n)}">Copy chase</button></li>`).join("")}</ul>${LV.moreWaitingHtml}`);

/* Blocked Jira tickets (IMP-116): from the Jira mirror by code, no model. A ticket is listed only on explicit evidence: its Jira status is Blocked, or it waits on a ticket that is itself
   Blocked. The mirror's fetch date is in the heading; "last updated" is a date, never a verdict. It lives on Tasks, not on the daily surface. */
UI.widget("tasks.blocked", () => {
  const B = (window.__LIVE.stat || {}).blocked;
  if (!B) return UI.cardHead("Blocked Jira tickets", { hint: "Could not read the Jira mirror" });
  const at = B.as_of ? (() => { const d = new Date(B.as_of); return `${d.getDate()} ${MONTHS[d.getMonth()]}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; })() : "unknown";
  const why = (i) => [...i.blockers.map((b) => `blocked by ${esc(b.key)} (${esc(b.status)})`), i.last_comment ? `last comment: ${esc(i.last_comment.who)}, ${esc(i.last_comment.date)}` : ""].filter(Boolean).join(" · ") || "No reason recorded in Jira";
  const row = (i) => `<li><span class="t">${esc(i.key)} ${esc(i.summary)}<small>${esc(i.card_title)} · ${esc(i.assignee || "Unassigned")} · last updated ${esc(i.updated)}${i.kind === "linked" ? " · waits on a Blocked ticket" : ""}</small><small>${why(i)}</small></span></li>`;
  return `<details class="hdet"><summary>Blocked Jira tickets: ${B.items.length} · mirror fetched ${at}</summary>`
    + (B.items.length ? `<ul class="rows">${B.items.map(row).join("")}</ul>` : `<p class="muted">None on the cards you follow.</p>`)
    + `<p class="muted u-mt12">Only tickets Jira marks Blocked, or that wait on one. A ticket is not called blocked because it has been quiet. ${B.dependencies ? `${B.dependencies} more carry a link to an open ticket: dependencies, not listed. ` : ""}This is Jira's status; your own task statuses are separate.</p></details>`;
});

/* Needs your decision (review B3): at most three lines, the last pull's decisions first, then what System health asks of you (statusDecide in
   live-data.js). Hidden when there is nothing. The rest is counted by where it lives, one link each. */
UI.widget("today.decide", () => {
  const D = LV.decide;
  if (!D || !D.shown.length) return "";
  const go = (r) => r.go === "#sources" ? 'href="#sources" data-act="sources-updates"' : `href="${r.go}"`;
  const row = (r) => `<li><a class="t" ${go(r)}>${esc(r.text)}${r.sub ? `<small>${esc(r.sub)}</small>` : ""}</a></li>`;
  return UI.cardHead("Needs your decision")
    + `<ul class="rows">${D.shown.map(row).join("")}</ul>`
    + (D.restPull || D.restHealth ? `<p class="viewall">${D.restPull ? `<a class="link" href="#sources" data-act="sources-updates">${D.restPull} more from the pull</a>` : ""}${D.restHealth ? `<a class="link" href="#health">${D.restHealth} more in System health</a>` : ""}</p>` : "");
});

S.today = () => {
  const P = planData(), PH = LV.pullPhase, failed = PH === "fetch_failed" || PH === "fetch_partial", gf = LV.guardFail;
  const alert = (failed ? `<p class="pstate bad" role="alert"><b>${PH === "fetch_failed" ? "The last fetch failed." : "The last fetch was incomplete."}</b><span class="muted">Nothing was applied.</span><a class="link" href="#sources" data-act="sources-updates">Open Sources</a></p>` : "")
    + (gf ? `<p class="pstate bad" role="alert"><b>${esc(gf.title)}</b><span class="muted">${esc(gf.text)}</span><a class="link" href="#health">Open System health</a></p>` : "");
  const sentence = ST.mode === "empty" ? "No tasks for today. Next meeting tomorrow at 09:30." : LV.nextLine;
  return `<div class="screen">${UI.head("Today", { rise: true, sub: LV.dateLong, headline: `<p class="headline">${sentence}</p>` })}${alert}
  ${UI.place("today", P)}
  <p class="foot mono">${LV.pullStrip ? LV.pullStrip.replace('class="pstrip"', 'class="pstrip inline"') : ""}${LV.healthLink || ""}</p></div>`;
};

/* Tasks: one screen for the list, the board, the week and blocked Jira tickets. Search and filters narrow the same plan; nothing here is a second task store. */
S.tasks = () => {
  const P = planData();
  return `<div class="screen">${UI.head("Tasks", { rise: true, sub: `${P.n - ST.done.size} open · the same records Today previews` })}
  ${UI.place("tasks", P)}</div>`;
};

/* System health (review B3, B9): what you can do first, then backups and checks with what each does not prove, then engine upkeep, closed.
   Rows come from site_app.health_view (built) and statusProtect (live); repo paths, IDs and commands stay inside Details. */
const HEALTH_SHOWN = 5;
const hRow = (r) => {
  const items = (r.items || []).length ? `<ul class="rows">${r.items.map((i) => `<li><span class="t">${i.link ? `<a href="${esc(i.link)}">${esc(i.text)}</a>` : esc(i.text)}</span></li>`).join("")}</ul>` : "";
  const tech = r.detail ? (items ? `<details class="hdet"><summary>Technical detail</summary><p class="muted">${esc(r.detail)}</p></details>` : `<p class="muted">${esc(r.detail)}</p>`) : "";
  const go = r.go === "#sources" ? `<a class="link" href="#sources" data-act="sources-inbox">Open the inbox</a>` : "";
  return `<li${r.level === "warn" ? ' class="attn"' : ""}><span class="t">${esc(r.text)}${items || tech ? `<details class="hdet"><summary>Details</summary>${items}${tech}</details>` : ""}</span>${go}</li>`;
};
UI.widget("health.actions", () => {
  const HV = LV.healthView || { act: [], later: [] }, act = HV.act || [], later = HV.later || [];
  const shown = act.slice(0, HEALTH_SHOWN), rest = act.slice(HEALTH_SHOWN);
  return UI.cardHead("Things to do", { hint: HV.date ? (() => { const d = new Date(HV.date + "T12:00:00"); return `health report of ${d.getDate()} ${MONTHS[d.getMonth()]}`; })() : "" })
    + (HV.error ? `<p class="pstate bad" role="alert"><b>${esc(HV.error)}</b><span class="muted">Rebuild the site to write it again.</span></p>` : "")
    + (shown.length ? `<ul class="rows">${shown.map(hRow).join("")}</ul>` : HV.error ? "" : UI.empty("Nothing in the health report needs you."))
    + (rest.length ? `<details class="hdet"><summary>${rest.length} more ${rest.length === 1 ? "thing" : "things"} to do</summary><ul class="rows">${rest.map(hRow).join("")}</ul></details>` : "")
    + (later.length ? `<details class="hdet u-mt12"><summary>Worth a look when you have time: ${later.length}</summary><ul class="rows">${later.map(hRow).join("")}</ul></details>` : "");
});
UI.widget("health.protect", () => UI.cardHead("Backups and checks", { hint: "read live" })
  + `<ul class="rows">${(LV.protect || []).map((r) => `<li class="${r.tone === "bad" ? "h-failed" : r.need ? "attn" : ""}"><span class="t">${esc(r.label)}: ${esc(r.text)}<small>${esc(r.limit)}</small>${r.detail ? `<details class="hdet"><summary>Details</summary><p class="muted">${esc(r.detail)}</p></details>` : ""}</span></li>`).join("")}</ul>`);
UI.widget("health.engine", () => {
  const eng = (LV.healthView || {}).engine || [];
  return `<details class="eng"><summary>Engine maintenance</summary><p class="muted u-mb6">Mantis's own upkeep: core documents, code checks and budgets. Nothing here changes your knowledge.</p>`
    + (eng.length ? `<ul class="rows">${eng.map(hRow).join("")}</ul>` : UI.empty("Nothing to look after.")) + `</details>`;
});
UI.widget("health.thinking", () => LV.thinkingHtml);
UI.widget("health.trial", () => focusRankInner());
S.health = () => {
  const n = LV.healthNeeds || 0, a = ((LV.healthView || {}).act || []).length, b = LV.protectNeeds || 0;
  const sub = n ? `${n} ${n === 1 ? "thing needs" : "things need"} you: ${a} to do and ${b} in backups and checks. Engine upkeep is kept apart, at the end.` : "Nothing needs you. Engine upkeep is kept apart, at the end.";
  return `<div class="screen">${UI.head("System health", { rise: true, sub })}
  ${UI.place("health", null)}</div>`;
};

/* The skip link (site_app.page_app) moves focus to the screen without changing the address, so the router does not read "#main" as a screen. */
UI.action("skip-main", () => { const m = $("#main"); if (m) m.focus(); });
