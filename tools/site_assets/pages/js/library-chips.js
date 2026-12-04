/* library-chips: the Library page's view switch (Documents, Diagrams, Decisions), search and independent filters. */
Mantis.define("library-chips", ["core"], (m_core) => {
  const { $, $$ } = m_core;
  const bar = $("#f-lib");
  if (!bar) return;
  const VIEWS = ["documents", "diagrams", "decisions"], FILTERS = ["type", "feat", "pub", "rev"];
  const NAMES = { type: "Type", feat: "Feature", pub: "Publication", rev: "Review" };
  const st = { view: "documents", q: "", type: "", feat: "", pub: "", rev: "" };
  const q = $("#lib-q"), panel = $("#lib-filter"), count = $(".lib-fn", panel), clear = $("#lib-clear"), empty = $("#lib-empty");
  const active = () => FILTERS.filter((k) => st[k] && $(`.lib-fg[data-for="${st.view}"] [data-f="${k}"]`));   // a filter counts only where this view shows it
  const label = (k) => { const c = $(`[data-f="${k}"][data-v="${CSS.escape(st[k])}"]`) || $(`select[data-f="${k}"]`); return c ? (c.tagName === "SELECT" ? st[k] : c.textContent.trim()) : st[k]; };
  function paint() {
    $$(".lib-view").forEach((s) => (s.hidden = s.dataset.view !== st.view));
    $$("button", bar).forEach((b) => { const on = b.dataset.v === st.view; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); });
    $$(".lib-fg").forEach((g) => (g.hidden = g.dataset.for !== st.view));
    $$("[data-f]", panel).forEach((b) => { if (b.tagName === "SELECT") b.value = st[b.dataset.f]; else { const on = st[b.dataset.f] === b.dataset.v; b.classList.toggle("on", on); b.setAttribute("aria-pressed", String(on)); } });
    const act = active();
    const hit = (el) => el.dataset.q.includes(st.q) && act.every((k) => (k === "rev" ? el.dataset.rev === st.rev : el.dataset[k] === st[k]));
    let shown = 0;
    $$(`[data-view="${st.view}"][data-q]`).forEach((el) => { const ok = hit(el); el.hidden = !ok; if (ok) shown++; });
    $$(".lib-grp").forEach((g) => {
      const on = $$(".lib-row:not([hidden])", g).length, total = $$(".lib-row", g).length, c = $(".lib-n", g);
      g.hidden = st.view !== "documents" || !on;
      if (c) c.textContent = on === total ? String(total) : `${on} of ${total}`;   // the count follows the search and filters; a narrowed list says out of how many
    });
    const n = act.length; count.hidden = !n; count.textContent = n ? ` (${n})` : "";
    const any = !!(st.q || n);
    empty.hidden = shown > 0 || !$$(`[data-view="${st.view}"][data-q]`).length; clear.hidden = !any || !empty.hidden;   // the empty state carries its own clear button
    if (!empty.hidden) $("#lib-why").textContent = `No ${st.view} match ` + ([st.q ? `“${q.value.trim()}”` : ""].concat(act.map((k) => `${NAMES[k]}: ${label(k)}`)).filter(Boolean).join(", ") || "this view") + ".";
    $("#lib-clear2").hidden = !any;
  }
  const reset = () => { st.q = ""; q.value = ""; FILTERS.forEach((k) => (st[k] = "")); paint(); };
  bar.addEventListener("click", (e) => {
    const b = e.target.closest("button[data-v]"); if (!b) return;
    st.view = b.dataset.v; FILTERS.forEach((k) => (st[k] = "")); paint();   // a filter means different things in each view, so a switch clears them; the search stays
    try { history.replaceState(null, "", st.view === "documents" ? location.pathname + location.search : "#" + st.view); } catch (er) {}
  });
  q.addEventListener("input", () => { st.q = q.value.trim().toLowerCase(); paint(); });
  panel.addEventListener("click", (e) => { const b = e.target.closest("button[data-f]"); if (b) { st[b.dataset.f] = st[b.dataset.f] === b.dataset.v ? "" : b.dataset.v; paint(); } });   // pressed again, a filter goes off
  panel.addEventListener("change", (e) => { if (e.target.matches("select[data-f]")) { st[e.target.dataset.f] = e.target.value; paint(); } });
  clear.addEventListener("click", reset); $("#lib-clear2").addEventListener("click", reset);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && panel.open && panel.contains(document.activeElement)) { panel.open = false; $("summary", panel).focus(); } });
  document.addEventListener("click", (e) => { if (panel.open && !panel.contains(e.target)) panel.open = false; });
  const fromHash = () => { const h = location.hash.slice(1); if (VIEWS.includes(h) && h !== st.view) { st.view = h; FILTERS.forEach((k) => (st[k] = "")); paint(); } };   // library.html#diagrams and #decisions, also when pressed on this page
  window.addEventListener("hashchange", fromHash);
  const h0 = location.hash.slice(1); if (VIEWS.includes(h0)) st.view = h0;
  paint();
});
