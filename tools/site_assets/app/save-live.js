/* post.js (2026-11-11): after all of the mock's scripts. Saves what you change through the live APIs, and sends People, Library and
   the theme to where they live. */
(function () {
  const L = window.__LIVE || {};
  const jsonPost = (u, b) => fetch(u, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(b) })
    .then(async (r) => { const j = await r.json().catch(() => ({})); if (!r.ok) throw Object.assign(new Error(r.status === 409 ? "Your list changed in another tab. Reload to see it." : (j.error || "That did not work.")), { status: r.status, body: j }); return j; });
  const uid = () => Math.random().toString(36).slice(2, 12);

  // ---- header ----
  $("#b-theme").onclick = () => {
    const r = document.documentElement, dark = r.dataset.theme ? r.dataset.theme === "dark" : matchMedia("(prefers-color-scheme: dark)").matches, next = dark ? "light" : "dark";
    r.dataset.theme = next; try { localStorage.setItem("mantis-theme", next); } catch (e) {}
  };
  window.updCd = function () {
    const el = $("#cd"); if (!el || !LV.nextAt) return;
    const m = Math.max(0, Math.round((LV.nextAt - new Date()) / 60000)), h = Math.floor(m / 60), d = Math.floor(h / 24);
    el.textContent = `${LV.nextWhen} · in ${d ? d + " d " : ""}${h % 24 ? (h % 24) + " h " : ""}${m % 60} min`;
  };
  updCd();

  // ---- tasks: every change is written back to the live list, as a whole, a moment after you stop ----
  /* The details box starts with the task's notes joined. Text added after them becomes one new note. A note is never removed or copied again: a box cut shorter
     changes nothing, and text that is not a continuation of the old notes is saved whole as a new note. Comparing with the notes the list already holds makes a retry add nothing twice. */
  function addNote(t, text, today) {
    const old = (t.comments || []).map((c) => c.text).join(" "), now = text.trim();
    if (!now || old.includes(now)) return;
    const rest = now.startsWith(old.trim()) ? now.slice(old.trim().length).trim() : now;
    if (rest) (t.comments = t.comments || []).push({ at: today, text: rest });
  }
  function desired() {
    const T = JSON.parse(JSON.stringify(LV.base)), by = {}; T.tasks.forEach((t) => (by[t.id] = t)); T.dismissed = T.dismissed || []; T.groups = T.groups || [];
    const today = REAL.today, tmr = addDays(1);
    const gid = (name) => { if (!name || name === "Other tasks") return ""; let g = T.groups.find((x) => x.name === name); if (!g) { g = { id: "g-" + uid(), name, card: "", pin: null, collapsed: false }; T.groups.push(g); } return g.id; };
    LV.ids.forEach((id, k) => {
      const t = by[id]; if (!t) return; const e = ST.edits[k] || {};
      if (ST.carryKept && t.day && t.day < today) { t.day = today; t.remind_on = ""; }
      if (e.t !== undefined) t.title = e.t;
      if (e.p !== undefined) t.priority = e.p === "none" ? "" : e.p;
      if (e.due !== undefined && !e.snz) t.due = e.due || "";
      if (e.g !== undefined) { t.group = gid(e.g); t.pin = null; }
      if (e.est !== undefined) t.estimate = +e.est || 0;
      if (e.rem !== undefined) t.remind_on = e.rem || "";
      if (e.ask !== undefined) t.contact = e.ask || "";
      if (e.n !== undefined) addNote(t, e.n, today);
      if (e.snz) { t.day = tmr; t.remind_on = tmr; t.pin = null; }
      if (e.del) { t.was = t.status; t.status = "deleted"; t.deleted_at = today; t.pin = null; }
      const sk = ST.status[k]; if (sk && sk !== "done" && !e.del) { t.status = sk; t.done_at = ""; }   // the owner's own status; picking one after Done reopens it. The planned day is never touched.
      if (ST.done.has(k) && !e.del) { t.status = "done"; t.done_at = today; t.pin = null; }
    });
    Object.entries(ST.laterStatus).forEach(([id, s]) => { const t = by[id]; if (t) { t.status = s; if (s !== "done") t.done_at = ""; } });   // reopened while planned for a later day: status only
    const order0 = Math.min(0, ...T.tasks.map((t) => t.order || 0)) - 1; let n = 0;
    const mk = (title, p, due, gname, ask, src, st) => ({ id: uid(), title, status: st || "todo", priority: p === "none" ? "" : (p || ""), estimate: 0, day: today, due: due || "", remind_on: "", contact: ask || "", created: today, done_at: "", order: order0 - n++, source: src, deleted_at: "", was: "", group: gid(gname), pin: null, comments: [] });
    ST.newTasks.forEach((x) => { const e = ST.edits[x.k] || {}; if (e.del) return; const f = Object.assign({}, x, e), t = mk(f.t, f.p, f.due, f.g, f.ask, "Added by you", ST.status[x.k]); if (ST.done.has(x.k)) { t.status = "done"; t.done_at = today; } T.tasks.push(t); });
    ST.added.forEach((a) => { const e = ST.edits[a.k] || {}; if (e.del) return; const f = Object.assign({}, a, e), t = mk(f.t, f.p || "high", "", f.g, "", "Mantis suggestion", ST.status[a.k]); if (ST.done.has(a.k)) { t.status = "done"; t.done_at = today; } T.tasks.push(t); });
    const dismiss = (s) => { if (s && s.id && !T.dismissed.includes(s.id)) T.dismissed.push(s.id); };
    ST.added.forEach((a) => dismiss(EXTRA.sugg[a.k - 900])); ST.gone.forEach((g) => dismiss(EXTRA.sugg[+String(g).slice(1)]));
    return T;
  }
  const signature = () => JSON.stringify([[...ST.done], ST.edits, ST.newTasks, ST.added, [...ST.gone], ST.carryKept, ST.status, ST.laterStatus]);
  let sig = signature();
  // The list changed under the page (a pull, a task added from the command line, another tab): the server refuses the save
  // and sends its current list. Take that list as the base and apply your changes on top of it, once, so nothing you did is lost.
  async function save(retry = true) {
    const T = desired();
    try { const j = await jsonPost("api/tasks", { rev: LV.rev, tasks: T.tasks, groups: T.groups, dismissed: T.dismissed }); LV.rev = j.rev; LV.saveError = ""; return true; }
    catch (e) {
      const b = e.body || {};
      if (e.status === 409 && retry && Array.isArray(b.tasks) && b.rev !== undefined) {
        LV.base = Object.assign({}, LV.base, { tasks: b.tasks, groups: b.groups || [], dismissed: b.dismissed || [] }); LV.rev = b.rev;
        return save(false);
      }
      LV.saveError = e.message || "That did not work."; toast("Could not save your tasks. " + LV.saveError); return false;
    }
  }
  /* One save at a time, in order. saveNow() is for a change that says "saved" only when it was: it resolves true or false. */
  let chain = Promise.resolve(true);
  const flush = () => (chain = chain.then(() => save(), () => save()));
  const UNREAD = "Your task list could not be read yet, so nothing is saved. Mantis keeps trying.";
  LV.saveNow = () => {
    if (!L.served) { LV.saveError = "Open Mantis at http://localhost:8000 to save."; toast("Not saved. " + LV.saveError); return Promise.resolve(false); }
    if (!LV.tasksOk) { LV.saveError = UNREAD; toast("Not saved. " + LV.saveError); return Promise.resolve(false); }
    sig = signature(); return flush();
  };
  if (L.served) setInterval(() => { const s = signature(); if (s !== sig) { if (!LV.tasksOk) return; sig = s; flush(); } }, 1200);   // changes made while the list is unread wait here and go out, on top of the list, once it loads

  // ---- data that could not be read: a banner that no screen draw wipes, and a retry until it loads ----
  const WHAT = { tasks: "Your tasks", extra: "Your meetings and follow-ups", growth: "Your growth record" };
  const loadWarn = () => {
    let el = document.getElementById("loadwarn"); const bad = LV.loadFailed || [];
    const text = !L.served ? "Open Mantis at http://localhost:8000 to see and save your tasks."
      : bad.length ? `${bad.map((n) => WHAT[n]).join(" and ")} could not be read just now. Mantis keeps trying${bad.includes("tasks") ? "; anything you add waits and is saved once your tasks load" : ""}.` : "";
    if (!text) { if (el) el.remove(); return; }
    if (!el) { el = document.createElement("p"); el.id = "loadwarn"; el.className = "pstate bad u-p-12-0"; el.setAttribute("role", "alert"); $("#main").insertAdjacentElement("beforebegin", el); }
    el.textContent = text;
  };
  LV.retryMs = 5000;
  const retry = async () => {
    for (const n of (LV.loadFailed || []).slice()) { try { await Live.refresh([n]); } catch (e) { /* still down: the next round tries again */ } }
    if (LV.tasksOk && LV.saveError === UNREAD) LV.saveError = "";
    loadWarn(); if ((LV.loadFailed || []).length) setTimeout(retry, LV.retryMs);
  };
  loadWarn(); if (L.served && (LV.loadFailed || []).length) setTimeout(retry, LV.retryMs);

  // ---- the pull, the inbox, takeaways, filters, answers, Growth ----
  const livePull = () => UI.invoke("pull-fetch");   // fetch and preview (feature-pullpreview.js): Jira and Confluence only, never the inbox; the full pull, which reads the inbox, runs in chat
  document.addEventListener("click", (e) => {
    const t = e.target; let b;
    if (b = t.closest("[data-pull]")) { e.stopImmediatePropagation(); e.preventDefault(); livePull(); return; }
    if (b = t.closest("[data-add]")) {
      const text = ($("#ctext") || {}).value || "", name = (($("#ctitle") || {}).value || "").trim();
      if (text.trim()) jsonPost("api/inbox", { name: (name || "notes") + ".md", text }).then(() => { LV.inboxN++; toast("Saved to the inbox. The full pull in chat reads it."); if (window.ibxReload) window.ibxReload(); }).catch((er) => toast(er.message)); return;
    }
    if (b = t.closest("[data-savetake]")) {
      const box = b.closest("#take"), text = (box.querySelector("textarea") || {}).value || "", name = (box.querySelector("input") || {}).value || "notes", meet = (($("#mdet h2") || {}).textContent || "");
      if (text.trim()) jsonPost("api/inbox", { name: name + ".md", text, meeting: meet }).then(() => { LV.inboxN++; close(); toast("Saved to the inbox. The full pull in chat reads it; nothing is digested or published yet."); if (window.ibxReload) window.ibxReload(); }).catch((er) => toast("Not saved: " + er.message + " Your text is still here; try again.")); else toast("Write the takeaways first."); return;
    }
    if (b = t.closest(".sw[data-fid]")) { jsonPost("api/filters", { action: "set", id: b.dataset.fid, active: !b.classList.contains("on") }).catch((er) => toast(er.message)); return; }
  }, true);
  document.addEventListener("click", (e) => {
    const b = e.target.closest && e.target.closest("[data-qsave]"); if (!b) return;
    const i = +b.dataset.qsave, a = ST.ans[i];
    if (a && a !== "Sent earlier" && LV.qIds[i]) jsonPost("api/answers", { answers: [{ id: LV.qIds[i], topic: QALL[i].q.slice(0, 300), verdict: "answers", answer: a, who: "" }] }).catch((er) => toast(er.message));
  });
})();

/* ---- People: an overlay with a short card per person; the page is one click further ---- */
(function () {
  const L = window.__LIVE || {};
  // ---- the menu on small screens ----
  const menu = $("#menu"), burger = $("#b-menu");
  /* the grouped menu is written once by sitebuild/site_chrome.py (the same destinations as the sidebar); here it only opens and closes */
  const closeMenu = () => { menu.hidden = true; burger.setAttribute("aria-expanded", "false"); };
  burger.onclick = () => { if (menu.hidden) { menu.hidden = false; burger.setAttribute("aria-expanded", "true"); const a = menu.querySelector("a[aria-current], a"); if (a) a.focus(); } else closeMenu(); };
  menu.addEventListener("click", (e) => { if (e.target.closest("a")) closeMenu(); });
  document.addEventListener("click", (e) => { const k = e.target.closest("[data-keys]"); if (k) { const u = $("#util"); if (u) u.open = false; showKeys(); } });
  document.addEventListener("click", (e) => { const u = $("#util"); if (u && u.open && !e.target.closest("#util")) u.open = false; });
  document.addEventListener("keydown", (e) => { const u = $("#util"); if (e.key === "Escape" && u && u.open) { u.open = false; $("summary", u).focus(); } });
  document.addEventListener("click", (e) => { if (!menu.hidden && !e.target.closest("#menu,#b-menu")) closeMenu(); });
  addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { closeMenu(); burger.focus(); } }); addEventListener("hashchange", closeMenu);

  // ---- the meetings strip keeps the chosen meeting in view on a small screen ----

  // ---- one quiet hint about the shortcuts: the second visit, once ----
  try {
    const n = (+localStorage.getItem("mantis-visits") || 0) + 1; localStorage.setItem("mantis-visits", n);
    if (n >= 2 && !localStorage.getItem("mantis-tip-keys")) setTimeout(() => { toast("Tip: press ? to see the keyboard shortcuts."); localStorage.setItem("mantis-tip-keys", "1"); }, 20000);
  } catch (e) {}
})();

/* ---- Your plan: grouping on or off ---- */
document.addEventListener("click", (e) => {
  if (!e.target.closest("[data-flat]")) return;
  ST.flat = !ST.flat; try { localStorage.setItem("mantis-flat", ST.flat ? "1" : "0"); } catch (er) {}
  ST.manual = null; ST.sort = "mantis"; ST.openName = undefined; ST.rankDirty = true; ST.expanded.clear();
  rerenderPlan(); toast(ST.flat ? "Grouping off. Each task shows its group as a label." : "Grouping on.");
});


/* ---- the add form's options stay open while one of its menus is open ---- */
const keepAddOpts = () => setTimeout(() => { const o = $("#addopts"); if (!o) return; const f = ST.addf || { man: {} }; const want = !!((($("#addin") || {}).value) || Object.keys(f.man).length || $(".pop")); if (want !== o.classList.contains("has")) o.classList.toggle("has", want); }, 0);
document.addEventListener("click", keepAddOpts); document.addEventListener("keydown", keepAddOpts);

/* ---- Old addresses: questions.html#k=<key> redirects here with the key kept; the question opens in the Questions tab ---- */
(function () {
  let h = ""; try { h = sessionStorage.getItem("mantis-deep") || ""; sessionStorage.removeItem("mantis-deep"); } catch (e) {}
  const k = (h.match(/k=([0-9a-f]+)/) || [])[1]; if (!k) return;
  const i = ((window.__LIVE || {}).stat || { questions: [] }).questions.findIndex((q) => q.k === k);
  if (i < 0) return;
  QF.who = "Anyone"; QF.feat = "All features"; QF.pri = "Any priority"; ST.qx.add(i); go("questions");
})();
