/* feature-meetings.js: add, edit and delete a regular meeting (the Meetings tab). Saved through POST api/schedule (tools/schedule.py). */
(() => {
  const DAYS = [["Mon", "Monday"], ["Tue", "Tuesday"], ["Wed", "Wednesday"], ["Thu", "Thursday"], ["Fri", "Friday"], ["Sat", "Saturday"], ["Sun", "Sunday"]];
  const EVERY = [[1, "Every week"], [2, "Every 2 weeks"], [3, "Every 3 weeks"], [4, "Every 4 weeks"]];
  const raw = (id) => (((window.__LIVE || {}).extra || {}).meetings || []).find((m) => m.id === id);
  const fields = (m = {}) => [
    { name: "name", label: "Name", required: true, value: m.name || "", placeholder: "Weekly sync", wide: true },
    { name: "day", label: "Day", type: "select", options: DAYS, value: m.day || "Mon" },
    { name: "time", label: "Time", type: "time", value: m.time || "09:00" },
    { name: "every", label: "How often", type: "select", options: EVERY, value: m.every || 1 },
    { name: "attendees", label: "Who is in it", type: "multi", options: PEOPLE.map((p) => [p.name, p.name]), value: m.attendees || [], wide: true, hint: "Pick from your people or type a name, then Enter." },
    { name: "purpose", label: "What it is for", type: "textarea", value: m.purpose || "", wide: true, placeholder: "One line, so the agenda knows what to raise." },
    { name: "cards", label: "Subjects", type: "multi", options: (LV.cards || []).map((c) => [c.slug, c.title]), value: m.cards || [], wide: true, free: false, hint: "Features and topics this meeting is about." },
    { name: "draws", label: "The agenda draws on", type: "checks", options: [["people", "Open questions and follow-ups for the people in it"], ["subjects", "Open items on its subjects"]], value: m.draws || ["people", "subjects"], wide: true },
  ];
  const save = async (v, id) => {
    await Api.post("api/schedule", { action: id ? "edit-meeting" : "add-meeting", id, ...v });
    await Live.refresh(["extra"]);
    toast(id ? "Meeting saved." : "Meeting added.");
  };
  UI.action("meeting-new", () => UI.dialog({ title: "New meeting", intro: "A regular meeting. Mantis builds its agenda from what is open.", fields: fields(), submit: "Add meeting", onSubmit: (v) => save(v) }));
  UI.action("meeting-edit", (el) => {
    const m = raw(el.dataset.id); if (!m) { toast("That meeting is not in the schedule."); return; }
    UI.dialog({ title: "Edit meeting", fields: fields(m), submit: "Save", onSubmit: (v) => save(v, m.id),
      extra: `<button type="button" class="link danger" data-act="meeting-remove" data-id="${esc(m.id)}">Delete meeting</button>` });
  });
  UI.action("meeting-remove", (el) => {
    const m = raw(el.dataset.id); if (!m) return;
    UI.confirm({ title: `Delete ${m.name}?`, text: "Its agenda and takeaways stop showing. Notes already in the inbox are kept.", yes: "Delete meeting",
      onYes: async () => { await Api.post("api/schedule", { action: "remove-meeting", id: m.id }); await Live.refresh(["extra"]); toast("Meeting deleted."); } });
  });

  /* ---- the day chips and the search box (small screens show them) ---- */
  const curIndex = () => { const r = $(".mt .mrow[aria-pressed='true']"); return r ? +r.dataset.mi : MEET.findIndex((m) => m.next); };
  const redrawList = () => {
    const list = $("#mlist"); if (!list) return;
    list.innerHTML = meetListHtml(curIndex());
    const chips = $("#mchips"); if (chips) chips.innerHTML = meetChips();
  };
  UI.action("meeting-day", (el) => { ST.mday = ST.mday === el.dataset.day ? "All" : el.dataset.day; redrawList(); });   // the chosen day toggles off when pressed again
  UI.action("questions-own", (el) => { ST.qOwn = el.dataset.own; document.querySelectorAll("[data-own]").forEach((b) => b.setAttribute("aria-pressed", String(b.dataset.own === ST.qOwn))); const ql = $("#ql"); if (ql) ql.innerHTML = qList(); });   // a view over who the question is for; no classification changes
  document.addEventListener("input", (e) => { if (e.target.id !== "qs") return; ST.qSearch = e.target.value; const ql = $("#ql"); if (ql) ql.innerHTML = qList(); });   // one search over the question, its owner and feature
  UI.action("questions-view", (el) => { ST.qView = el.dataset.view; const ql = $("#ql"); if (ql) ql.innerHTML = qList(); });   // Most relevant or all; the list itself is never cut
  UI.action("meeting-clear-filter", () => { ST.mday = "All"; ST.mq = ""; const q = $("#mq"); if (q) q.value = ""; redrawList(); });
  document.addEventListener("input", (e) => { if (e.target.id === "mq") { ST.mq = e.target.value; redrawList(); } });

  /* ---- list and detail: both show side by side on a wide screen; on a narrow one the list comes first, a meeting opens full width, and Back returns to the list ---- */
  document.addEventListener("click", (e) => { const r = e.target.closest && e.target.closest(".mrow[data-mi]"), mt = $(".mt"); if (r && mt) { mt.dataset.mview = "detail"; scrollTo(0, 0); } });
  UI.onShow("meetings", () => { if (ST.mopen) { ST.mopen = false; const mt = $(".mt"); if (mt) mt.dataset.mview = "detail"; } });   // Prepare / a meeting on Today or the week opens that meeting, also on a narrow screen
  UI.action("meeting-back", () => { const mt = $(".mt"); if (mt) mt.dataset.mview = "list"; const r = $(".mt .mrow[aria-pressed='true']"); if (r) r.focus({ preventScroll: false }); });
})();
