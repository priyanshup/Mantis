/* menus: details.pop menus close on an outside click or Esc. */
Mantis.define("menus", ["core"], (m_core) => {
  const { $$, $ } = m_core;
  // ---- Menus (details.pop: Filter, ⋯, Brief me for someone): a click outside or Esc closes them ----
  // the event's path, not contains(): a click inside may re-render the menu (the bulk buttons) and detach its target
  document.addEventListener("click", (e) => { const path = e.composedPath(); $$("details.pop[open]").forEach((d) => { if (!path.includes(d)) d.open = false; }); });
  const keepInView = (d) => {
    const panel = $(".pop-b", d);
    panel.style.left = "";
    const overflow = panel.getBoundingClientRect().right - document.documentElement.clientWidth + 8;
    if (overflow > 0) panel.style.left = `${-overflow}px`;
  };
  $$(".ph-acts details.pop").forEach((d) => {
    d.addEventListener("toggle", () => { if (d.open) keepInView(d); });
  });
  window.addEventListener("resize", () => { $$(".ph-acts details.pop[open]").forEach(keepInView); });
  // ---- The main menu on narrow screens (the header's navigation is hidden there): every destination, one press away ----
  const burger = $("#b-menu"), menu = $("#menu");
  if (burger && menu) {
    const shut = () => { menu.hidden = true; burger.setAttribute("aria-expanded", "false"); };
    burger.addEventListener("click", () => { menu.hidden = !menu.hidden; burger.setAttribute("aria-expanded", String(!menu.hidden)); if (!menu.hidden) { const a = $("a", menu); if (a) a.focus(); } });
    document.addEventListener("click", (e) => { if (!menu.hidden && !e.target.closest("#menu,#b-menu")) shut(); });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !menu.hidden) { shut(); burger.focus(); } });
  }
  // ---- the utility menu (theme, shortcuts, system health): outside click and Esc close it; "Keyboard shortcuts" presses ? for the sheet ----
  const util = $("#util");
  if (util) {
    document.addEventListener("click", (e) => { if (util.open && !e.target.closest("#util")) util.open = false; const k = e.target.closest("[data-keys]"); if (k) { util.open = false; document.dispatchEvent(new KeyboardEvent("keydown", { key: "?", bubbles: true })); } });
    document.addEventListener("keydown", (e) => { if (e.key === "Escape" && util.open) { util.open = false; $("summary", util).focus(); } });
  }
  document.addEventListener("keydown", (e) => {
    if (e.key !== "Escape") return;
    $$("details.pop[open]").forEach((d) => { d.open = false; $("summary", d).focus(); });
  });
});
