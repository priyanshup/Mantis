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
  const list = ST.workAll ? all : shown;
  return UI.cardHead("Your work", { hint: "in your plan's order" })
    + (LV.saveError ? saveBanner() : "")
    + (list.length ? `<ul class="rows">${list.map(workRow).join("")}</ul>` : UI.empty("No open tasks. Add one with Capture."))
    + `<p class="viewall">${rest ? `<button type="button" class="link" data-act="work-all" aria-expanded="${!!ST.workAll}">${ST.workAll ? "Show fewer" : `Show all ${all.length} open tasks here`}</button>` : ""}`
    + `${over ? `<a class="link" href="#tasks" data-act="tasks-overdue">Review ${over} overdue ${over === 1 ? "task" : "tasks"}</a>` : ""}<a class="link" href="#tasks">${all.length ? `All ${all.length} open ${all.length === 1 ? "task" : "tasks"} in Tasks` : "Tasks"}</a></p>`;
}
UI.action("work-all", () => { ST.workAll = !ST.workAll; refreshWork(); const b = $('#workprev [data-act="work-all"]'); if (b) b.focus(); });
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

/* Today's brief, when the code-first path made it (tools/briefcode.py): how it was made, said once. Its points are the suggestions on Tasks. The facts are the evidence,
   closed by default because Today's other cards already show the meetings, tasks and people they come from. The rating is the model's own, shown to the owner here and
   never part of a brief's text; a brief whose summary was not generated has no rating and says why. Nothing shows for a brief made the older way. */
const briefRating = (r) => !r ? "The model gave no self-rating." : `Self-rating ${r.score == null ? "not given" : r.score + "/10"}${r.reason ? `: ${r.reason}` : "."}`
  + `${r.uncertainty ? ` Uncertain: ${r.uncertainty}` : ""}${r.blocker ? ` Blocker: ${r.blocker}` : ""}`;
UI.widget("today.brief", () => {
  const b = LV.brief;
  if (!b) return "";
  const nf = b.facts.reduce((n, s) => n + ((s && s.bullets) || []).length, 0);
  const facts = ST.briefFacts ? b.facts.filter((s) => s && (s.bullets || []).length).map((s) => `<p class="cap muted u-mt12">${esc(s.name)}</p><ul class="rows">${s.bullets.map((x) =>
    `<li><span class="t">${esc(x.text)}<small>${esc([x.detail, x.source].filter(Boolean).join(" · "))}</small></span></li>`).join("")}</ul>`).join("") : "";
  return UI.cardHead("Today's brief", { hint: b.generated ? "summary by one model call" : "listed by code" })
    + `<p>${esc(b.note)}</p>`
    + (b.dropped ? `<p class="muted">${b.dropped === 1 ? "1 point was" : `${b.dropped} points were`} left out: ${b.dropped === 1 ? "its" : "their"} references or dates did not match the facts.</p>` : "")
    + (b.generated ? `<p class="muted">${esc(briefRating(b.rating))}</p>` : "")
    + `<p class="viewall">${b.n ? `<a class="link" href="#tasks">${b.n === 1 ? "1 point" : `${b.n} points`} to decide in Tasks</a>` : ""}`
    + (nf ? `<button type="button" class="link" data-act="brief-facts" aria-expanded="${!!ST.briefFacts}">${ST.briefFacts ? "Hide the facts" : `The ${nf} facts it used`}</button>` : "") + `</p>${facts}`;
});
UI.action("brief-facts", () => { ST.briefFacts = !ST.briefFacts; show("today"); const x = $('[data-act="brief-facts"]'); if (x) x.focus(); });

/* Waiting on others: the person and what is open with them, so the row says what to chase, not only how long. */
const WAIT_SHOWN = 3;
UI.widget("today.waiting", () => UI.cardHead("Waiting on others", { hint: "Longest wait first" })
  + (Object.keys(WANT).length ? "" : UI.empty("Nobody is open on your follow-ups."))
  + `<ul class="rows">${Object.entries(WANT).slice(0, ST.waitAll ? undefined : WAIT_SHOWN).map(([n, w]) => `<li><span class="t"><a class="nmlink" href="people.html#${esc((((window.__LIVE.extra || {}).people || []).find((p) => p.name === n) || {}).slug || "")}">${esc(n)}</a><small>${esc(w.items[0] || "")}${w.items.length > 1 ? ` + ${w.items.length - 1} more` : ""} · ${esc(w.since)}</small></span><button class="link" data-chase="${esc(n)}">Copy chase</button></li>`).join("")}</ul>`
  + (Object.keys(WANT).length > WAIT_SHOWN ? `<p class="viewall"><button type="button" class="link" data-act="wait-all" aria-expanded="${!!ST.waitAll}">${ST.waitAll ? "Show fewer" : `Show all ${Object.keys(WANT).length} people`}</button></p>` : ""));
UI.action("wait-all", () => { ST.waitAll = !ST.waitAll; show("today"); const b = $('[data-act="wait-all"]'); if (b) b.focus(); });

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

/* Needs your decision: decisions first, three shown, "Show all N decisions" opens the rest in place (statusDecide in live-data.js). Hidden when there is nothing.
   A failed fetch or check is listed here too, because you choose what to do about it; the status row shows it as well. */
UI.widget("today.decide", () => {
  const D = LV.decide;
  if (!D || !D.total) return "";
  const rows = ST.decAll ? D.all : D.shown;
  const go = (r) => r.go === "#sources" ? 'href="#sources" data-act="sources-updates"' : `href="${r.go}"`;
  const row = (r) => `<li><a class="t" ${go(r)}><i class="sdot dec" aria-hidden="true"></i>${esc(r.text)}<small>${esc([r.where === "pull" ? "From the pull" : "System health", r.sub].filter(Boolean).join(" · "))}</small></a></li>`;
  return UI.cardHead("Needs your decision", { hint: "from the last pull and System health" })
    + `<ul class="rows">${rows.map(row).join("")}</ul>`
    + (D.total > D.shown.length ? `<p class="viewall"><button type="button" class="link" data-act="decide-all" aria-expanded="${!!ST.decAll}">${ST.decAll ? "Show fewer" : `Show all ${D.total} decisions`}</button></p>` : "");
});
UI.action("decide-all", () => { ST.decAll = !ST.decAll; show("today"); const b = $('[data-act="decide-all"]'); if (b) b.focus(); });
UI.action("decide-jump", () => { const d = $("#decide"); if (d) { d.scrollIntoView({ block: "start" }); const a = d.querySelector("a, button"); if (a) a.focus(); } });

/* The status row (Today and System health): problems first, in colour with a dot and a word, then plain counts, zeros muted; "What these mean" opens the
   five definitions. On a phone it is one tappable line naming the problems and "N more". keys limits which counts show (System health: freshness and upkeep). */
const STATUS_DEFS = [
  ["Decisions needed", "Choices only you can make: the last pull's open decisions, failed checks and what System health asks of you. Counted once, in the summary line. It does not include questions waiting on other people."],
  ["Waiting changes", "Changes fetched from Jira and Confluence into the local mirror that a card owns, not applied yet. \"So far\" means a source was not read in full, so more may be waiting. It does not say whether a change matters."],
  ["Unmapped tickets", "Fetched Jira tickets no card owns. Nothing digests them until you map each one to a card or skip it. They are never added to the waiting changes."],
  ["Fetch freshness", "The last complete fetch of each source and whether the last run read everything. A complete fetch read every search from its checkpoint; it does not prove nothing was missed before it."],
  ["Upkeep", "The things to do on System health. Engine upkeep (Mantis's own code and budgets) is counted apart and is not here. It does not test that a backup opens; the restore drill does."]];
function statusRowHtml(R, keys) {
  if (!R) return "";
  const goAttr = (g) => g === "sources" ? 'href="#sources" data-act="sources-updates"' : 'href="#health"';
  const probs = keys ? R.problems.filter((p) => keys.includes(p.go === "sources" ? "fresh" : "protect")) : R.problems;
  const counts = R.counts.filter((c) => !keys || keys.includes(c.key));
  const prob = (p) => `<a class="sp ${p.tone}" ${goAttr(p.go)}><i class="sdot" aria-hidden="true"></i><span><b>${esc(p.text)}</b>${p.rest ? `, ${esc(p.rest)}` : ""}</span></a>`;
  const cnt = (c) => `<a class="sp${c.n ? "" : " zero"}" ${goAttr(c.go)} title="${esc(c.title || "")}">${esc(c.text)}</a>`;
  const ok = R.complete && (!keys || keys.includes("fresh")) ? `<a class="sp" ${goAttr("sources")}>Fetches complete</a>` : "";
  const items = probs.map(prob).join("") + ok + counts.map(cnt).join("");
  const more = probs.length + counts.length + (ok ? 1 : 0) - Math.min(probs.length, 2);
  const sum = probs.length ? probs.slice(0, 2).map((p) => `<span class="${p.tone}"><i class="sdot" aria-hidden="true"></i>${esc(p.short)}</span>`).join("") : `<span>${R.complete ? "Fetches complete" : "No problems"}</span>`;
  const defs = `<details class="srow-def"><summary>What these mean</summary><dl>${STATUS_DEFS.filter((d, i) => !keys || [0, 3, 4].includes(i) || (i < 3 && keys.includes(["", "waiting", "unmapped"][i]))).map(([t, d]) => `<div><dt>${t}</dt><dd>${esc(d)}</dd></div>`).join("")}</dl></details>`;
  return `<div class="srow${ST.srowOpen ? " open" : ""}"><button type="button" class="srow-sum" data-act="srow-toggle" aria-expanded="${!!ST.srowOpen}" aria-controls="srow-all"><span class="srow-l">Status</span>${sum}${more > 0 ? `<span class="m">${more} more</span>` : ""}</button>`
    + `<div class="srow-all" id="srow-all"><span class="srow-l" aria-hidden="true">Status</span>${items}${defs}</div></div>`;
}
UI.action("srow-toggle", (el) => { ST.srowOpen = !ST.srowOpen; const r = el.closest(".srow"); if (r) r.classList.toggle("open", ST.srowOpen); el.setAttribute("aria-expanded", String(ST.srowOpen)); });

S.today = () => {
  const P = planData(), D = LV.decide || { total: 0 }, n = D.total;
  const dec = n ? `<a class="sumlink" href="#decide" data-act="decide-jump">${n} ${n === 1 ? "decision needs" : "decisions need"} you</a>.` : "Nothing needs your decision.";
  const meet = ST.mode === "empty" ? " Next meeting tomorrow at 09:30." : LV.nextM ? ` Next meeting: <b>${esc(LV.nextM.n)}</b>, ${esc(LV.nextWhenText)}.` : " No more meetings this week.";
  return `<div class="screen">${UI.head("Today", { rise: true, sub: LV.dateLong, headline: `<p class="headline">${dec}${meet}</p>` })}${statusRowHtml(LV.statusRow)}
  ${UI.place("today", P)}
  <p class="foot muted">Counts are read live from your records when this page opens. <a href="#health">System health</a></p></div>`;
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
  return UI.cardHead("Upkeep that needs you", { hint: HV.date ? (() => { const d = new Date(HV.date + "T12:00:00"); return `health report of ${d.getDate()} ${MONTHS[d.getMonth()]}`; })() : "" })
    + (HV.error ? `<p class="pstate bad" role="alert"><b>${esc(HV.error)}</b><span class="muted">Rebuild the site to write it again.</span></p>` : "")
    + (shown.length ? `<ul class="rows">${shown.map(hRow).join("")}</ul>` : HV.error ? "" : UI.empty("Nothing in the health report needs you."))
    + (rest.length ? `<details class="hdet"><summary>Show all ${act.length} things to do</summary><ul class="rows">${rest.map(hRow).join("")}</ul></details>` : "")
    + (later.length ? `<details class="hdet u-mt12"><summary>Worth a look when you have time: ${later.length}</summary><ul class="rows">${later.map(hRow).join("")}</ul></details>` : "");
});
UI.widget("health.protect", () => UI.cardHead("Backups and checks", { hint: "read live; each says what it does not prove" })
  + `<ul class="rows">${(LV.protect || []).map((r) => `<li class="${r.tone === "bad" ? "h-failed" : r.need ? "attn" : ""}"><span class="t">${r.tone ? `<span class="stag ${r.tone}"><i class="sdot" aria-hidden="true"></i>${r.tone === "bad" ? "Failed" : "Needs a look"}</span> ` : ""}${esc(r.label)}: ${esc(r.text)}<small>${esc(r.limit)}</small>${r.detail ? `<details class="hdet"><summary>Details</summary><p class="muted">${esc(r.detail)}</p></details>` : ""}</span></li>`).join("")}</ul>`);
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
  return `<div class="screen">${UI.head("System health", { rise: true, sub })}${statusRowHtml(LV.statusRow, ["fresh", "upkeep"])}
  <p class="muted u-mb10">Pull decisions are on <a href="#today">Today</a> and in <a href="#sources" data-act="sources-updates">Sources, Updates</a>; this page is about backups, checks and upkeep.</p>
  ${UI.place("health", null)}</div>`;
};

/* The skip link (site_app.page_app) moves focus to the screen without changing the address, so the router does not read "#main" as a screen. */
UI.action("skip-main", () => { const m = $("#main"); if (m) m.focus(); });
