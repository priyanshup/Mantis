/* task-status.js: the owner's own task statuses (New, In progress, Blocked, Done) and the board that groups the plan by them.
   These are Mantis task statuses. Choosing one changes this task only: no Jira ticket, question or knowledge changes, and nothing
   sets "Blocked" for you (not age, not a quiet task, not a Jira dependency). A change is shown as saved only after the server kept it. */
const TSTATUS = [["todo", "New"], ["doing", "In progress"], ["blocked", "Blocked"], ["done", "Done"]];
const TLABEL = Object.fromEntries(TSTATUS);
Object.assign(ST, { status: {}, reopened: [], bFilter: "all", bAll: {}, moving: false, bdrag: null, bMoreOpen: false, bArch: null, laterStatus: {}, optsOpen: false, planView: (() => { try { return localStorage.getItem("mantis-planview") === "board" ? "board" : "list"; } catch (e) { return "list"; } })() });

const statusOf = (x) => (ST.done.has(x.k) ? "done" : ST.status[x.k] || x.s || "todo");
const statusSelect = (x) => { const v = statusOf(x); return `<select class="stsel" data-stk="${x.k}" data-s="${v}" aria-label="Status of ${esc(x.t)}">${TSTATUS.map(([val, l]) => `<option value="${val}"${v === val ? " selected" : ""}>${l}</option>`).join("")}</select>`; };
/* A list row names its status in words only when it is not New; the full choice lives in the task's details and on the board. */
const statusTag = (x) => { const v = statusOf(x); return v === "todo" ? "" : `<span class="sttag" data-s="${v}">${TLABEL[v]}</span>`; };
const flashMoved = (k) => { const c = $(`#plan .bcard[data-k="${k}"]`); if (c) { c.classList.add("moved"); setTimeout(() => c.classList.remove("moved"), 1200); } };   // the change is shown as kept: a short highlight, not movement
const statusSync = (k) => { const x = taskByK(k); if (!x) return; const v = statusOf(x); $$(`.stsel[data-stk="${k}"]`).forEach((s) => { s.value = v; s.dataset.s = v; }); };
const refocusStatus = (k) => { const s = $(`#plan .bcard[data-k="${k}"] .mvs`) || $(`#plan .trow[data-k="${k}"] .t`); if (s) s.focus({ preventScroll: true }); };

/* Change one task's status. Done goes through the existing tick (with its Undo); any other status saves now and says so only if it was kept. */
function setTaskStatus(k, s) {
  const x = taskByK(k); if (!x) return;
  const prev = statusOf(x), wasDone = ST.done.has(k), before = ST.status[k];
  if (s === prev) return;
  if (ST.moving) { toast("Still saving the last change. Try again in a moment."); statusSync(k); return; }   // one change at a time, so the screen never shows a state that was not saved
  ST.moving = true;
  if (s === "done") {   // the existing tick (animation, Undo); then it is saved now, and put back if it was not kept
    doneTask(k);
    return LV.saveNow().then((ok) => { ST.moving = false; if (ok) { flashMoved(k); return; } ST.done.delete(k); clearTimeout(leaveT[k]); rerenderPlan(); refocusStatus(k); });
  }
  if (wasDone) { ST.done.delete(k); clearTimeout(leaveT[k]); }
  ST.status[k] = s; rerenderPlan(); refocusStatus(k);
  return LV.saveNow().then((ok) => {
    ST.moving = false;
    if (ok) { flashMoved(k); toast(`Status: ${TLABEL[s]}`, () => setTaskStatus(k, prev)); return; }
    if (before === undefined) delete ST.status[k]; else ST.status[k] = before;   // not kept: the screen goes back to what is saved
    if (wasDone) ST.done.add(k);
    rerenderPlan(); refocusStatus(k);
  });
}

/* A task that was already Done when the page opened: choosing another status puts it back on the plan, with everything else on it kept. */
function reopenTask(id, s) {
  const row = LV.doneRows.find((r) => r.id === id), t = LV.base.tasks.find((r) => r.id === id); if (!row || !t || s === "done") return;
  if (ST.moving) { toast("Still saving the last change. Try again in a moment."); rerenderPlan(); return; }
  ST.moving = true;
  if (t.day && t.day > REAL.today) {   // planned for a later day: the status changes, the planned day stays. It is listed under "Not on this board" until its day.
    const wasOpen = ST.bMoreOpen; ST.laterStatus[id] = s; ST.bMoreOpen = true; LV.doneRows = LV.doneRows.filter((r) => r.id !== id); rerenderPlan();
    return LV.saveNow().then((ok) => {
      ST.moving = false;
      if (ok) { toast(`Reopened as ${TLABEL[s]}. Planned for ${fmt(t.day)}, so it is under "Not on this board", not on your plan yet`, () => { delete ST.laterStatus[id]; LV.doneRows.unshift(row); rerenderPlan(); LV.saveNow(); }); return; }
      delete ST.laterStatus[id]; ST.bMoreOpen = wasOpen; LV.doneRows.unshift(row); rerenderPlan();
    });
  }
  const k = REAL.tasks.length, grp = (LV.base.groups || []).find((g) => g.id === t.group);
  REAL.tasks.push({ t: t.title, p: t.priority || "none", g: (grp || {}).name || "Other tasks", due: t.due || "", ask: t.contact || "", n: (t.comments || []).map((c) => c.text).join(" ").slice(0, 420), est: t.estimate || 0, rem: t.remind_on || "", src: t.source || "", s: "done" });
  LV.ids.push(id); ST.reopened.push(id); ST.status[k] = s; LV.doneRows = LV.doneRows.filter((r) => r.id !== id);
  rerenderPlan();
  return LV.saveNow().then((ok) => {
    ST.moving = false;
    if (ok) { toast(`Back on your plan as ${TLABEL[s]}`, () => { setTaskStatus(k, "done"); }); return; }
    if (LV.ids[k] === id && k === REAL.tasks.length - 1) { REAL.tasks.pop(); LV.ids.pop(); }
    ST.reopened = ST.reopened.filter((r) => r !== id); delete ST.status[k]; LV.doneRows.unshift(row); rerenderPlan();
  });
}

document.addEventListener("change", (e) => {
  const s = e.target.closest && e.target.closest(".stsel"); if (!s) return;
  if (s.dataset.sid) reopenTask(s.dataset.sid, s.value); else setTaskStatus(+s.dataset.stk, s.value);
});

/* ---- the board ---- */
const BOARD_SHOWN = 8;   // the Done lane shows its most recent cards before "Show all"; the other lanes scroll and show everything
function boardData() {
  const by = { todo: [], doing: [], blocked: [], done: [] };
  planData().gs.forEach((g) => g.items.filter(tpass).forEach((x) => (by[statusOf(x)] || by.todo).push(x)));   // the plan's own order, so manual ranking is kept
  return by;
}
const bPrio = (x) => (x.p === "high" ? '<span class="bprio hi" title="High priority">High</span>' : x.p === "medium" ? '<span class="bprio" title="Medium priority">Medium</span>' : "");
/* The "⋯" button on a card opens the Move to menu: shown on hover and focus, always on touch. The lane already says the status, so there is no dropdown to read. It works by keyboard and touch, and offers only the other statuses. */
const moveMenu = (idAttr, from, title) => `<details class="mvm"><summary class="mvs" aria-label="Move ${esc(title)} to another status"><span aria-hidden="true">⋯</span></summary><div class="mvl" role="group" aria-label="Move to">${TSTATUS.filter(([s]) => s !== from).map(([s, l]) => `<button type="button" data-act="board-move" ${idAttr} data-s="${s}">${l}</button>`).join("")}</div></details>`;
const bCard = (x) => `<li class="bcard" data-k="${x.k}"><div class="bhead"><span class="t" data-edit="${x.k}" tabindex="0" role="button" title="Edit this task">${esc(x.t)}</span>${moveMenu(`data-k="${x.k}"`, statusOf(x), x.t)}</div><span class="bmeta">${statusOf(x) === "done" ? "<span>Done today</span>" : bPrio(x) + (x.due ? `<span class="${x.due < REAL.today ? "late" : ""}">${x.due < REAL.today ? "" : "Due "}${rel(x.due) === "Today" ? "today" : esc(rel(x.due))}</span>` : "")}${x.g && x.g !== "Other tasks" ? `<span>${esc(x.g)}</span>` : ""}</span>${statusOf(x) === "blocked" && x.n ? `<small class="bnote">Note on this task: ${esc(x.n.slice(0, 140))}${x.n.length > 140 ? "…" : ""}</small>` : ""}</li>`;
const bOld = (r) => `<li class="bcard old" data-id="${esc(r.id)}"><div class="bhead"><span class="t">${esc(r.t)}</span>${moveMenu(`data-id="${esc(r.id)}"`, "done", r.t)}</div><span class="bmeta"><span>Done ${r.d ? esc(fmt(r.d)) : ""}</span>${r.g ? `<span>${esc(r.g)}</span>` : ""}</span></li>`;
/* What is not on the board, and the way to it: later-planned tasks are in the page's own data; earlier completed ones are the 7-day archive (read only). */
function boardMore() {
  const later = (LV.base.tasks || []).filter((t) => (["todo", "doing", "blocked"].includes(t.status) || ST.laterStatus[t.id]) && t.day && t.day > REAL.today && !(ST.reopened || []).includes(t.id)).map((t) => ({ ...t, status: ST.laterStatus[t.id] || t.status })).sort((a, b) => a.day.localeCompare(b.day));
  const lrow = (t) => `<li><span class="t">${esc(t.title)}<small>Planned for ${esc(fmt(t.day))} · ${TLABEL[t.status]}</small></span></li>`;
  const arch = ST.bArch;
  const arow = (t) => `<li><span class="t">${esc(t.title)}<small>Done ${esc(fmt(t.done_at || ""))}${t.archived ? ` · archived ${esc(fmt(t.archived))}` : ""}</small></span></li>`;
  return `<details class="hdet bmore"${ST.bMoreOpen ? " open" : ""}><summary>Upcoming and completed: ${later.length} planned for later · earlier done tasks in the archive</summary>
    <h4 class="cap muted">Planned for later days (${later.length})</h4>${later.length ? `<ul class="rows">${later.map(lrow).join("")}</ul><p class="hint">Read-only. Each joins your plan on its day.</p>` : '<p class="hint">None.</p>'}
    <h4 class="cap muted">Done on earlier days</h4><p class="hint">Done lane = done today. Earlier ones are archived for 7 days.</p>
    ${arch === null ? '<button type="button" class="link" data-act="board-archive">Show the archive</button>' : arch.length ? `<ul class="rows">${arch.map(arow).join("")}</ul>` : '<p class="hint">The archive is empty.</p>'}</details>`;
}
function boardHtml(P) {
  boardKeepScroll();
  const by = boardData(), old = LV.doneRows || [], doneN = by.done.length + old.length;
  const n = { todo: by.todo.length, doing: by.doing.length, blocked: by.blocked.length, done: doneN };
  const rowsOf = { todo: by.todo.map(bCard), doing: by.doing.map(bCard), blocked: by.blocked.map(bCard), done: [...by.done.map(bCard), ...old.map(bOld)] };
  const col = (s) => { const all = rowsOf[s], cap = s === "done" && all.length > BOARD_SHOWN, rows = cap && !ST.bAll[s] ? all.slice(0, BOARD_SHOWN) : all;
    return `<section class="bcol${all.length ? "" : " empty"}" data-s="${s}" aria-label="${TLABEL[s]}, ${all.length}"><h3>${TLABEL[s]}<span class="m">${all.length}</span></h3><div class="bscroll">${rows.length ? `<ul class="brows">${rows.join("")}</ul>` : '<p class="bnone">No tasks. Drag a card here or use its ⋯ menu.</p>'}${cap ? `<button class="link" data-act="board-more" data-s="${s}" aria-expanded="${!!ST.bAll[s]}">${ST.bAll[s] ? "Show fewer" : `Show all ${all.length}`}</button>` : ""}</div></section>`; };
  const filters = [["all", "All", P.n + old.length], ...TSTATUS.map(([s, l]) => [s, l, n[s]])];
  return `<div class="board" data-f="${ST.bFilter}" id="board"><p class="hint bhint">${P.n + old.length} ${P.n + old.length === 1 ? "task" : "tasks"}. Drag a card to another lane, or use its ⋯ menu.</p>
    <div class="bfilter" role="group" aria-label="Show tasks with status">${filters.map(([f, l, c]) => `<button type="button" class="chip sel${ST.bFilter === f ? " on" : ""}" data-act="board-filter" data-f="${f}" aria-pressed="${ST.bFilter === f}">${l}<span class="m">${c}</span></button>`).join("")}</div>
    <div class="bcols">${col("todo")}${col("doing")}${col("blocked")}${col("done")}</div>
    <div class="bdock" id="bdock" aria-hidden="true"><span class="bdest" id="bdest">Drop on a lane</span>${TSTATUS.map(([s, l]) => `<span class="bdrop" data-drop="${s}">${l}</span>`).join("")}</div>${boardMore()}</div>`;
}
const viewSwitch = () => `<span class="vsw" role="group" aria-label="Plan view"><button type="button" class="pick nochev" data-act="plan-view" data-view="list" aria-pressed="${ST.planView !== "board"}">List</button><button type="button" class="pick nochev" data-act="plan-view" data-view="board" aria-pressed="${ST.planView === "board"}">Board</button></span>`;
const saveBanner = () => (LV.saveError ? `<p class="pstate bad" role="alert"><b>Not saved.</b><span class="muted">${esc(LV.saveError)} What you see matches what is saved.</span><button class="link" data-act="tasks-retry">Try again</button></p>` : "");

UI.action("plan-view", (el) => { ST.planView = el.dataset.view === "board" ? "board" : "list"; try { localStorage.setItem("mantis-planview", ST.planView); } catch (e) {} rerenderPlan(); const b = $(`#plan [data-act="plan-view"][data-view="${ST.planView}"]`); if (b) b.focus({ preventScroll: true }); });
UI.action("board-filter", (el) => { ST.bFilter = el.dataset.f; rerenderPlan(); const b = $(`#plan [data-act="board-filter"][data-f="${ST.bFilter}"]`); if (b) b.focus({ preventScroll: true }); });
UI.action("board-more", (el) => { const s = el.dataset.s; ST.bAll[s] = !ST.bAll[s]; rerenderPlan(); const b = $(`#plan [data-act="board-more"][data-s="${s}"]`); if (b) b.focus({ preventScroll: true }); });
UI.action("tasks-retry", () => LV.saveNow().then((ok) => { if (ok) { rerenderPlan(); toast("Saved"); } }));
UI.action("board-archive", async () => { const j = await Api.get("api/tasks/archive"); ST.bArch = j.archived || []; ST.bMoreOpen = true; rerenderPlan(); });
document.addEventListener("toggle", (e) => { if (e.target.matches && e.target.matches(".bmore")) ST.bMoreOpen = e.target.open; }, true);

/* Dragging a card to another lane is in board-drag.js (pointer events on the whole card). A move is the same call as the menu: setTaskStatus or reopenTask. */
document.addEventListener("toggle", (e) => { if (e.target.matches && e.target.matches(".popt")) ST.optsOpen = e.target.open; }, true);

UI.action("board-move", (el) => { const d = el.closest("details"); if (d) d.open = false; if (el.dataset.k !== undefined) setTaskStatus(+el.dataset.k, el.dataset.s); else reopenTask(el.dataset.id, el.dataset.s); });
document.addEventListener("click", (e) => { $$(".mvm[open]").forEach((d) => { if (!d.contains(e.target)) d.open = false; }); });
document.addEventListener("keydown", (e) => { if (e.key !== "Escape") return; $$(".mvm[open]").forEach((d) => { d.open = false; const sm = d.querySelector("summary"); if (sm) sm.focus(); }); });

/* Tasks screen: search and one filter narrow the same plan. The search box keeps its focus and caret while the list redraws. */
UI.action("task-filter", (el) => { ST.tFilter = el.dataset.f; rerenderPlan(); const b = $(`#plan [data-act="task-filter"][data-f="${ST.tFilter}"]`); if (b) b.focus({ preventScroll: true }); });
UI.action("task-filter-clear", () => { ST.tQuery = ""; ST.tFilter = "all"; rerenderPlan(); const i = $("#tq"); if (i) i.focus({ preventScroll: true }); });
document.addEventListener("input", (e) => {
  if (!e.target.matches || !e.target.matches("#tq")) return;
  const pos = e.target.selectionStart; ST.tQuery = e.target.value; rerenderPlan();
  const i = $("#tq"); if (i) { i.focus({ preventScroll: true }); try { i.setSelectionRange(pos, pos); } catch (er) {} }
});
