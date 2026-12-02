/* people-follow: follow-up rows with one Actions menu, and the People page's open counts. */
Mantis.define("people-follow", ["core", "jobs", "people-live", "people-brief"], (m_core, m_jobs, m_live) => {
  const { $, $$, esc } = m_core;
  const { jBase } = m_jobs;
  const { xOn, xHere, xPost, loadX, dShort, ago } = m_live;
  const bus = m_core.bus;
  // What each action really does (followups.py): "raised" records today as a day it was brought up and the follow-up stays open;
  // "done" closes it and keeps it on record; "delete" removes it without closing it.
  const ACTS = [["raised", "Mark discussed today", "You brought it up today. It stays open."], ["done", "Mark done", "Closes it and keeps it on record."],
    ["delete", "Remove follow-up", "Deletes it without marking it done."]];
  const menu = () => `<details class="fu-menu"><summary class="mini" aria-label="Actions for this follow-up">Actions</summary><div class="fu-pop" role="group" aria-label="Follow-up actions">` +
    ACTS.map(([a, l, tip]) => `<button type="button" class="mini${a === "delete" ? " danger" : ""}" data-fa="${a}" title="${tip}">${l}</button>`).join("") + `</div></details>`;
  function fuRow(f) {
    const last = f.raised.length ? f.raised[f.raised.length - 1] : "";
    return `<li class="fu" data-fu="${f.id}"><div class="fu-t"><span class="pill ${f.kind === "wait" ? "w-review" : "w-jira"} plain">${f.kind === "wait" ? "Waiting on them" : "To raise"}</span><b>${esc(f.topic)}</b></div>` +
      `<p class="muted small fu-meta">Open ${ago(f.created)}${f.raised.length ? ` · discussed ${f.raised.length}×, last ${dShort(last)}` : ""}${f.chase ? ` · chase ${dShort(f.chase)}` : ""}</p>` +
      (f.detail ? `<p class="muted small fu-d">${esc(f.detail)}</p>` : "") + menu() + `</li>`;
  }
  const stepRow = (s) => `<li class="fu step"><div class="fu-t"><span class="pill s-none plain">Card step</span><span>${esc(s.step)}</span></div>` +
    `<p class="muted small fu-meta"><a href="${jBase}features/${s.card}.html">${esc(s.card_title)}</a> · ${esc(s.status || "open")}${s.due ? ` · due ${dShort(s.due)}` : ""}</p></li>`;
  // People page: the open count on each row (the lists live in the side panel)
  function paintPeople(d) {
    $$(".person").forEach((row) => {
      const g = (d.followups || {})[row.dataset.name] || { items: [], steps: [] }, n = g.items.length + g.steps.length, badge = $(".pp-n", row);
      if (badge) { badge.hidden = !n; badge.textContent = n ? `${n} open` : ""; }
    });
  }
  bus.on("people:data", paintPeople);
  const closeMenus = (except) => $$(".fu-menu[open]").forEach((d) => { if (d !== except) d.open = false; });
  if (xOn) {
    document.addEventListener("click", (e) => {
      const fb = e.target.closest("[data-fa]");
      if (fb) {
        const id = fb.closest("[data-fu]").dataset.fu; closeMenus();
        xPost("api/followups", { action: fb.dataset.fa, id }, { raised: "Marked as discussed today. It stays open until done.", done: "Marked done.", delete: "Follow-up removed." }[fb.dataset.fa]); return;
      }
      closeMenus(e.target.closest(".fu-menu"));   // a click outside an open menu closes it
      const pa = e.target.closest(".pp-add");
      if (pa) { const t = prompt(`Follow-up with ${pa.dataset.person}: what do you want to raise or chase?`); if (t) xPost("api/followups", { action: "add", person: pa.dataset.person, topic: t }, "Follow-up added."); }
    });
    document.addEventListener("keydown", (e) => {   // Esc closes an open menu first, then (elsewhere) the panel
      if (e.key === "Escape" && $(".fu-menu[open]")) { const s = $(".fu-menu[open] summary"); closeMenus(); s.focus(); e.stopImmediatePropagation(); }
    });
    if (xHere()) loadX();
  }
  return { fuRow, stepRow };
});
