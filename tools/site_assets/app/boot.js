/* boot.js: the app loader. It fetches the live data, runs the scripts in order, and decides when to say something went wrong.
   Rule: a failure is shown only when the app is not up, and only after a short grace period, so a recoverable error in one script
   never flashes a message over a page that is about to draw. The page shows a quiet skeleton while it loads. */
(async function () {
  const main = () => document.getElementById("main");
  const GRACE = 2500, DEADLINE = 10000;   // ms: wait this long after an error, and give up on a page that has not drawn by then
  const errors = [];
  let failTimer = 0;
  const ready = () => !!window.__appReady;
  const note = (what) => { const m = String((what && what.message) || what || "error").slice(0, 200); errors.push(m); console.error("Mantis:", what); };
  const showFailure = () => {
    failTimer = 0; if (ready() || !main()) return;
    const esc = (s) => s.replace(/[<&>]/g, "");
    main().removeAttribute("aria-busy");
    main().innerHTML = `<div class="boot-fail" role="alert"><h2>Mantis could not open this page</h2><p class="muted">Open it at http://localhost:8000. If it is running, reload the page.</p><p><a class="btn2" href="index.html">Reload</a></p>${errors.length ? `<details class="muted"><summary>Details</summary><pre>${esc([...new Set(errors)].slice(0, 4).join("\n"))}</pre></details>` : ""}</div>`;
  };
  const failSoon = (ms) => { if (!failTimer && !ready()) failTimer = setTimeout(showFailure, ms); };
  addEventListener("error", (e) => { note(e.error || e.message); failSoon(GRACE); });
  addEventListener("unhandledrejection", (e) => { note(e.reason); failSoon(GRACE); });
  setTimeout(() => failSoon(0), DEADLINE);

  const once = (u) => fetch(u, { cache: "no-store" }).then((r) => (r.ok ? r.json() : null)).catch(() => null);
  const get = async (u) => (await once(u)) || (/^https?:$/.test(location.protocol) ? (await new Promise((go) => setTimeout(go, 400)), once(u)) : null);   // a read the server refused for a moment (a file held by OneDrive) is tried once more
  // The scripts download now, in parallel with the data (they were fetched one after another, after it), at most six at a time like a browser's own limit, so a small server queue is never swamped.
  // They still run one at a time, in order, once the data is in.
  const names = ["data-stub.js", ...window.APP_SCRIPTS];
  let active = 0; const waiting = [];
  const slot = () => new Promise((go) => { const take = () => { if (active < 6) { active++; go(); } else waiting.push(take); }; take(); });
  const release = () => { active--; const next = waiting.shift(); if (next) next(); };
  const grab = async (f) => {   // a refused or dropped connection is tried again twice before it counts as a failure
    await slot();
    try {
      let last;
      for (let n = 0; n < 3; n++) {
        try { const r = await fetch("assets/app/" + f); if (r.ok) return await r.text(); last = new Error("Could not load " + f + ": " + r.status); }
        catch (e) { last = new Error("Could not load " + f + ": " + e.message); }
        await new Promise((go) => setTimeout(go, 150 * (n + 1)));
      }
      return last;
    } finally { release(); }
  };
  const sources = names.map(grab);
  const [tasks, extra, growth, filters, brief, jobs, pullstatus, preview, pending, stat] = await Promise.all([
    get("api/tasks"), get("api/extra"), get("api/growth"), get("api/filters"), get("api/pull-brief"), get("api/jobs"), get("api/pull-status"), get("api/pull-preview"), get("api/answers/pending"), get("assets/app/static.json"),
  ]);
  // served: the page was opened from the site server. failed: reads that came back empty although it was; the page says so and keeps trying (save-live.js).
  const served = /^https?:$/.test(location.protocol), failed = served ? [["tasks", tasks], ["extra", extra], ["growth", growth]].filter((x) => !x[1]).map((x) => x[0]) : [];
  window.__LIVE = { tasks, extra, growth, filters, brief, jobs, pullstatus, preview, pending, stat, served, failed };
  try {
    for (let i = 0; i < names.length; i++) {
      const code = await sources[i];
      if (code instanceof Error) throw code;
      const s = document.createElement("script"); s.textContent = code + "\n//# sourceURL=assets/app/" + names[i]; document.body.appendChild(s); s.remove();   // runs now, as a classic script
    }
  } catch (e) { note(e); failSoon(GRACE); }
})();
