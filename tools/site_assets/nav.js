/* nav.js: shared by the app and the content pages.
   1. The navigation can collapse to an icon rail. The choice is remembered in this browser (localStorage "mantis-nav"; assets read it before first paint, from the page head).
      Collapsed, every destination keeps its accessible name (its label stays in the page, only hidden from view) and gets a tooltip.
   2. The theme button's accessible name and tooltip follow the theme ("Switch to dark theme" / "Switch to light theme"). The saved preference itself is handled where it always was.
   Also the skip link (focus the main content, address unchanged) and the inbox badge on the content pages. */
(() => {
  const root = document.documentElement;
  const store = { get: (k) => { try { return localStorage.getItem(k); } catch (e) { return null; } }, set: (k, v) => { try { localStorage.setItem(k, v); } catch (e) { /* private mode: the choice lasts for this visit */ } } };

  const btn = document.getElementById("navtoggle");
  const paintNav = () => {
    const collapsed = root.dataset.nav === "collapsed";
    if (btn) { btn.setAttribute("aria-pressed", String(collapsed)); btn.setAttribute("aria-label", collapsed ? "Expand navigation" : "Collapse navigation"); btn.title = collapsed ? "Expand navigation" : ""; if (!collapsed) btn.removeAttribute("title"); }
    document.querySelectorAll("#nav a").forEach((a) => { const t = a.querySelector(".nt"); if (collapsed && t) a.title = t.textContent.trim(); else a.removeAttribute("title"); });
  };
  if (btn) btn.addEventListener("click", () => {
    if (root.dataset.nav === "collapsed") { delete root.dataset.nav; store.set("mantis-nav", "expanded"); } else { root.dataset.nav = "collapsed"; store.set("mantis-nav", "collapsed"); }
    paintNav();
  });
  paintNav();

  /* System health lives in the settings menu, not the navigation: mark it as the current page while it is shown (app screen "#health"). */
  const health = document.getElementById("u-health");
  if (health && !root.dataset.kind) { const markHealth = () => { if (location.hash === "#health") health.setAttribute("aria-current", "page"); else health.removeAttribute("aria-current"); }; addEventListener("hashchange", markHealth); markHealth(); }

  /* The skip link (first on every page) moves focus to the main content without changing the address: the app and a feature page's tabs
     read the hash, so "#main" in the address would switch the screen. The link's href stays for a browser without this script. */
  document.querySelectorAll("a.skip-link").forEach((a) => a.addEventListener("click", (e) => {
    const to = document.getElementById((a.getAttribute("href") || "").slice(1));
    if (!to) return;
    e.preventDefault();
    if (!to.hasAttribute("tabindex")) to.setAttribute("tabindex", "-1");
    to.focus();
  }));

  const sys = matchMedia("(prefers-color-scheme: dark)");
  const isDark = () => (root.dataset.theme || (sys.matches ? "dark" : "light")) === "dark";
  const paintTheme = () => document.querySelectorAll(".th").forEach((b) => { const label = `Switch to ${isDark() ? "light" : "dark"} theme`; b.setAttribute("aria-label", label); b.title = label; });
  new MutationObserver(paintTheme).observe(root, { attributes: true, attributeFilter: ["data-theme"] });
  sys.addEventListener("change", paintTheme);
  paintTheme();

  /* 3. The inbox count on the Sources link (sidebar, menu and phone bar; the header Inbox button was dropped 2026-12-27). The app fills the badges itself
        (updInbox); a content page has no app script, so it reads the same two sources the app starts from (read-only GETs): files waiting for the next pull
        (api/pull-brief, pending.files) plus answers waiting (api/answers/pending). They stay hidden until both are known, and while the count is 0. */
  const badges = [...document.querySelectorAll("[data-ibadge]")];
  /* Each Sources link says how many are waiting, to a screen reader as well: the same on the app and on every content page. */
  badges.forEach((badge) => {
    const link = badge.closest("a"), say = () => { const n = badge.hidden ? "" : badge.textContent.trim(); if (link) link.setAttribute("aria-label", n && n !== "0" ? `Sources, ${n} in the inbox` : "Sources"); };
    new MutationObserver(say).observe(badge, { childList: true, characterData: true, subtree: true, attributes: true, attributeFilter: ["hidden"] }); say();
  });
  if (badges.length && root.dataset.kind) {
    const get = (u) => fetch((root.dataset.base || "") + u, { headers: { Accept: "application/json" } }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status)))));
    Promise.all([get("api/pull-brief"), get("api/answers/pending")]).then(([brief, ans]) => {
      const n = ((brief.pending || {}).files || 0) + ((ans.pending || []).length || 0);
      badges.forEach((badge) => { badge.textContent = String(n); badge.hidden = !n; });
    }).catch(() => { badges.forEach((badge) => { badge.hidden = true; }); });
  }
})();
