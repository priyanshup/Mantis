/* jobs: buttons that run background jobs. */
Mantis.define("jobs", ["core", "busy"], (m_core, m_busy) => {
  const { $, $$, esc, toast } = m_core;
  const { busy } = m_busy;
  // ---- Jobs: buttons that run work in the background (MANTIS-IMP-034/035), through tools/serve.py ----
  // Any element with data-job="<type>" (and optional data-arg) starts that job. A small panel in
  // the corner shows it running, then the result for a few seconds; a result with details or "needs you" stays until closed.
  // The page reloads by itself when the job's rebuild lands, so the panel re-opens from the server's state.
  const jobsOn = location.protocol.startsWith("http") && window.fetch;
  const jBase = document.documentElement.dataset.base || "";
  const SEEN = "mantis-jobs-seen";
  let jPoll = null, jState = null;
  const getJState = () => jState;   // other modules read the job state through this
  const seen = () => { try { return JSON.parse(sessionStorage.getItem(SEEN) || "[]"); } catch (e) { return []; } };
  const markSeen = (id) => { try { sessionStorage.setItem(SEEN, JSON.stringify([...seen(), id].slice(-30))); } catch (e) {} };
  function hud() {
    let h = $("#jobhud");
    if (!h) { h = document.createElement("div"); h.id = "jobhud"; h.className = "nocopy"; h.setAttribute("role", "status"); h.setAttribute("aria-live", "polite"); document.body.appendChild(h); }
    return h;
  }
  const since = (iso) => { const s = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 1000)); return s < 60 ? `${s}s` : `${Math.floor(s / 60)}m ${s % 60}s`; };
  function showJobs(st) {
    jState = st;
    const h = hud(), active = st.active || [];
    const paused = st.paused || [];
    $$("[data-job]").forEach((b) => {   // a paused job never runs from a button: it says so and copies the chat command, like the app's pull button
      if (!paused.includes(b.dataset.job)) return;
      if (!b.dataset.paused) { b.dataset.paused = "1"; b.dataset.was = b.textContent.trim(); b.title = "Paused for unattended runs. This copies the command to paste into Claude Code chat."; }
      b.textContent = "Copy chat command";
    });
    $$("[data-job]").forEach((b) => {   // a button whose job is waiting or running is busy
      const busy = active.some((j) => j.type === b.dataset.job && (j.arg || "") === (b.dataset.arg || ""));
      b.disabled = busy; b.classList.toggle("busy", busy);
    });
    document.body.classList.toggle("job-running", active.length > 0); busy();
    if (active.length) {
      const j = active[0], more = active.length - 1;
      h.className = "nocopy show run";
      h.innerHTML = `<span class="jh-scan" aria-hidden="true"><i></i></span><div class="jh-t"><b>${esc(j.label)}</b><span>${j.state === "queued" ? "Waiting to start" : "Working… " + since(j.started || j.created)}${more ? ` · ${more} more waiting` : ""}</span></div>`;
      return true;
    }
    const fresh = (st.jobs || []).find((j) => j.ended && !seen().includes(j.id) && Date.now() - new Date(j.ended).getTime() < 5 * 60 * 1000 && mine().includes(j.id));
    if (fresh) {
      const needs = (fresh.needs_you || []).length, ok = fresh.state === "done";
      const lines = (fresh.summary || "").split("\n").filter((l) => l.trim()), first = lines[0] || "";
      // The rest of the result opens here: no page lists past jobs, so the corner panel is the one place it is shown (2026-12-23 review)
      const more = lines.length > 1 || needs ? `<details class="jh-more"><summary>Details</summary><div class="jh-body">${lines.slice(1).map((l) => `<p>${esc(l.replace(/^[-*•]\s*/, ""))}</p>`).join("")}` +
        `${needs ? `<p><b>Needs you:</b></p><ul>${fresh.needs_you.map((x) => `<li>${esc(x)}</li>`).join("")}</ul>` : ""}</div></details>` : "";
      h.className = `nocopy show ${ok ? "ok" : needs ? "needs" : "bad"}`;
      h.innerHTML = `<span class="jh-ico" aria-hidden="true">${ok ? "✓" : needs ? "!" : "×"}</span><div class="jh-t"><b>${esc(fresh.label)} · ${ok ? "done" : needs ? `needs you (${needs})` : "stopped"}</b><span>${esc(first.replace(/^[-*•]\s*/, ""))}</span>` +
        (fresh.type === "pull" ? `<a href="${jBase}index.html#sources">See the pull on Sources</a>` : more) + `</div><button type="button" class="jh-x" aria-label="Close">✕</button>`;
      $(".jh-x", h).addEventListener("click", () => { markSeen(fresh.id); h.className = "nocopy"; });
      if (ok && !more) setTimeout(() => { markSeen(fresh.id); h.classList.remove("show"); }, 6500);   // with details to read, it stays until closed
      return false;
    }
    h.className = "nocopy";
    return false;
  }
  const MINE = "mantis-jobs-mine";   // jobs started from this browser, so another tab's result is not shown twice
  const mine = () => { try { return JSON.parse(localStorage.getItem(MINE) || "[]"); } catch (e) { return []; } };
  const addMine = (id) => { try { localStorage.setItem(MINE, JSON.stringify([...mine(), id].slice(-30))); } catch (e) {} };
  async function pollJobs() {
    try {
      const st = await (await fetch(jBase + "api/jobs", { cache: "no-store" })).json();
      const running = showJobs(st);
      clearTimeout(jPoll);
      if (running) jPoll = setTimeout(pollJobs, 2500);
    } catch (e) { /* server not running: the buttons say so when pressed */ }
  }
  async function startJob(type, arg, label) {
    if (!jobsOn) { toast("Open Mantis from http://localhost:8000 to use this button."); return; }
    try {
      const r = await fetch(jBase + "api/jobs", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ type, arg: arg || "" }) });
      const j = await r.json();
      if (!r.ok) { toast(j.error || "Could not start that."); return; }
      addMine(j.job.id); showJobs(j); pollJobs();
    } catch (e) { toast("The Mantis server isn't running. Start it with Open Mantis.cmd."); }
  }
  document.addEventListener("click", (e) => {
    const b = e.target.closest("[data-job]");
    if (!b || b.disabled) return;
    e.preventDefault();
    if (b.dataset.paused) {   // copy what to say in chat; start nothing
      const say = b.dataset.job === "pull" ? "Pull and brief" : b.dataset.job === "refresh-card" ? "Refresh the " + (b.dataset.arg || "") + " card" : b.dataset.was;
      const done = () => toast(`Copied: "${say}". Paste it into Claude Code chat. Nothing runs from this button, and nothing is written until you say apply.`);
      const old = () => { try { const t = document.createElement("textarea"); t.value = say; document.body.appendChild(t); t.select(); const ok = document.execCommand("copy"); t.remove(); ok ? done() : toast(`Could not copy. Type "${say}" in Claude Code chat.`); } catch (er) { toast(`Could not copy. Type "${say}" in Claude Code chat.`); } };
      try { navigator.clipboard.writeText(say).then(done, old); } catch (er) { old(); }
      return;
    }
    if (b.dataset.confirm && !confirm(b.dataset.confirm)) return;
    const src = b.dataset.argFrom ? $(b.dataset.argFrom) : null;
    if (src && !src.value.trim()) { src.focus(); return; }   // nothing typed yet: do not start an empty job
    startJob(b.dataset.job, b.dataset.arg || (src ? src.value.trim() : ""), b.textContent.trim());
    if (src && src.tagName === "INPUT") src.value = "";
  });
  if (jobsOn) pollJobs();
  return { startJob, jobsOn, jBase, getJState };
});
