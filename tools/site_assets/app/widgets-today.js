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
  return UI.cardHead("Your work", { hint: all.length ? `Showing ${shown.length} of ${all.length} open` : "" })
    + (LV.saveError ? saveBanner() : "")
    + (shown.length ? `<ul class="rows">${shown.map(workRow).join("")}</ul>` : UI.empty("No open tasks. Add one with Capture."))
    + `<p class="viewall">${over ? `<a class="link" href="#tasks" data-act="tasks-overdue">Review ${over} overdue ${over === 1 ? "task" : "tasks"}</a>` : ""}<a class="link" href="#tasks">View all tasks</a></p>`;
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
  return UI.cardHead("Worth reviewing", { hint: all.length || TOPICS.length ? `${shown.length} of ${all.length} questions · ${ch.length} of ${TOPICS.length} changes` : "" })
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

S.today = () => {
  const P = planData(), PH = LV.pullPhase, failed = PH === "fetch_failed" || PH === "fetch_partial";
  const alert = failed ? `<p class="pstate bad" role="alert"><b>${PH === "fetch_failed" ? "The last fetch failed." : "The last fetch was partial."}</b><span class="muted">Nothing was applied.</span><a class="link" href="#sources">Open Sources</a></p>` : "";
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

/* System health: everything about the engine, apart from the daily work. */
UI.widget("health.checks", () => LV.healthHtml || UI.card(UI.cardHead("Knowledge and engine checks") + UI.empty("Nothing needs a look."), { plain: true }));
UI.widget("health.thinking", () => LV.thinkingHtml);
UI.widget("health.trial", () => focusRankInner());
S.health = () => `<div class="screen">${UI.head("System health", { rise: true, sub: "What happened, what it affects, and what to do. Engine upkeep is kept apart from the quality of your knowledge." })}
  ${UI.place("health", null)}</div>`;
