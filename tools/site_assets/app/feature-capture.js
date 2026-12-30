/* feature-capture.js: quick capture from anywhere (IMP-114 item 8). Press C when no field has focus: one line, three kinds.
   Task: added to Other tasks, saved by the page's own task sync. Follow-up: "Name: what to raise", POST api/followups. Note: a file in the inbox for the next pull, POST api/inbox.
   Enter saves, Esc closes, the arrow keys move between the kinds. Nothing is lost on a wrong kind: the box stays open until the save works. */
/* feature-capture.js: Capture from anywhere (header button, or press C when no field has focus). Four kinds, and each says where it is saved and when:
   Add task: your task list, now (Other tasks), by the page's own task sync. Add note: a file in the inbox, read on the next pull (POST api/inbox).
   Add file: the same inbox, by Choose a file (feature-inbox.js). Add follow-up "Name: what to raise": your follow-ups, now (POST api/followups).
   Nothing here publishes or processes anything. Enter saves, Esc closes, the arrow keys move between the kinds. The box stays open until the save works. */
(() => {
  const KINDS = [
    ["task", "Add task", "What needs doing", "Saved to your task list now, in Other tasks.", "Save task"],
    ["note", "Add note", "A thought or minutes for the next pull", "Saved to the inbox. It is read on the next pull; nothing is published.", "Save note to inbox"],
    ["file", "Add file", "", "Saved to the inbox. A file is read on the next pull; nothing is published.", "Choose a file"],
    ["followup", "Add follow-up", "Name: what to raise or chase", "Saved to your follow-ups now.", "Save follow-up"]];
  let kind = "task";
  const typing = () => /INPUT|TEXTAREA|SELECT/.test((document.activeElement || {}).tagName || "") || !!(document.activeElement && document.activeElement.isContentEditable);

  const draw = () => {
    if (!layer.innerHTML) ST.ret = document.activeElement;
    const K = KINDS.find((x) => x[0] === kind);
    layer.innerHTML = `<div class="scrim"></div><div class="sheet capture" role="dialog" aria-label="Capture"><div class="hd2"><h2>Capture</h2><button class="ic" aria-label="Close capture" data-act="close-layer"><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg></button></div>
      <div class="seg cap-kinds" role="group" aria-label="What to capture">${KINDS.map(([k, label]) => `<button type="button" aria-pressed="${k === kind}" data-act="capture-kind" data-kind="${k}">${label}</button>`).join("")}</div>
      ${kind === "file" ? '<input id="cfile" type="file" multiple hidden>' : `<input id="capin" class="field" autocomplete="off" aria-label="${K[1]}" placeholder="${K[2]}">`}
      <p class="muted cap-hint" role="status">${K[3]}</p>
      <div class="acts"><button type="button" class="btn" data-act="${kind === "file" ? "inbox-choose" : "capture-save"}">${K[4]}</button><button type="button" class="link" data-act="close-layer">Cancel</button></div></div>`;
    layer.querySelector(".scrim").onclick = close;
    UI.focusLayer(layer.querySelector(".capture"), "#capin");   // the box if there is one, else the first control; Tab stays inside
  };

  const save = async () => {
    const box = $("#capin"), v = (box && box.value || "").trim();
    if (!v) { toast("Type something first"); return; }
    if (kind === "task") {
      const k = 2000 + ST.nid++;
      ST.newTasks.push({ k, t: v, p: "medium", due: "", g: "Other tasks", ask: "", n: "", est: 0, rem: "", src: "Added by you" });
      if (typeof rerenderPlan === "function" && ($("#plan") || $("#workprev"))) rerenderPlan();
      const kept = await LV.saveNow();   // the success message waits for the save; a failed save takes the task back out and says so
      if (!kept) { ST.edits[k] = Object.assign(ST.edits[k] || {}, { del: true }); if (typeof rerenderPlan === "function") rerenderPlan(); toast("The task was not saved. Nothing was added; try again."); return; }
      close();
      toast("Task saved in Other tasks", () => { ST.edits[k] = Object.assign(ST.edits[k] || {}, { del: true }); if (typeof rerenderPlan === "function" && $("#plan")) rerenderPlan(); });
      return;
    }
    if (kind === "followup") {
      const m = v.match(/^([^:]{1,40}):\s*(.+)$/);
      if (!m) { toast("Write it as Name: what to raise"); return; }
      await Api.post("api/followups", { action: "add", person: m[1].trim(), topic: m[2].trim() });
      close(); toast(`Follow-up with ${m[1].trim()} saved`); return;
    }
    const stamp = new Date().toISOString().replace(/[-:T]/g, "").slice(0, 14);
    await Api.post("api/inbox", { name: `note-${stamp}.md`, text: v + "\n" });
    LV.inboxN = (LV.inboxN || 0) + 1; close(); toast("Note saved to the inbox. It is read on the next pull.");
  };

  UI.action("capture-open", () => { kind = "task"; draw(); });
  UI.action("capture-kind", (el) => { kind = el.dataset.kind; const v = ($("#capin") || {}).value || ""; draw(); const ci = $("#capin"); if (ci) ci.value = v; });
  document.addEventListener("change", (e) => { if (e.target.id === "cfile" && layer.querySelector(".capture")) setTimeout(close, 300); });
  UI.action("capture-save", () => save().catch((er) => toast(er.message)));
  S.capture = () => { setTimeout(() => { history.replaceState(null, "", "#today"); show("today"); kind = "task"; draw(); }, 0); return ""; };   // content pages link to #capture

  document.addEventListener("keydown", (e) => {
    if (e.key === "Enter" && e.target.id === "capin") { e.preventDefault(); save().catch((er) => toast(er.message)); return; }
    if ((e.key === "ArrowLeft" || e.key === "ArrowRight") && e.target.dataset && e.target.dataset.act === "capture-kind") {
      e.preventDefault(); const i = KINDS.findIndex((x) => x[0] === kind), n = (i + (e.key === "ArrowRight" ? 1 : KINDS.length - 1)) % KINDS.length; kind = KINDS[n][0]; draw();
      const b = layer.querySelector(`[data-kind="${kind}"]`); if (b) b.focus(); return;
    }
    if (e.key.toLowerCase() !== "c" || e.ctrlKey || e.metaKey || e.altKey || typing() || layer.innerHTML) return;
    e.preventDefault(); kind = "task"; draw();
  });
})();
