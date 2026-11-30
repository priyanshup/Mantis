/* people-page: the People page as a plain list. */
Mantis.define("people-page", ["core"], (m_core) => {
  const { $$, $ } = m_core;
  // ---- The People page: a plain list. A row opens the side panel; the actions show on hover (2026-11-11) ----
  $$("article.person").forEach((card) => {
    const h3 = $("h3", card), acts = $(".tile-acts", card); if (!h3 || !acts) return;
    // Role and team are found by their label. The first two fields were taken before, so a person with no team showed their channel or, for "Can answer",
    // a cut-off question after the role. A bare "*Unknown*" is a placeholder in the notes, not something to show.
    const fs = $$(".pp-f", card), field = (l) => fs.find((f) => f.children[0] && f.children[0].textContent.trim().toLowerCase() === l);
    const val = (f) => { const t = f && f.children[1] ? f.children[1].textContent.replace(/\*/g, "").trim().split(/[;(:]/)[0].trim() : ""; return /^unknown$/i.test(t) ? "" : t; };
    const role = val(field("role")), team = val(field("team"));
    const sub = [role, team && !role.toLowerCase().includes(team.toLowerCase()) ? team : ""].filter(Boolean).join(" · ");
    const head = document.createElement("div"); head.className = "pr-head"; head.dataset.person = card.dataset.name; head.tabIndex = 0; head.setAttribute("role", "button");
    const s2 = document.createElement("span"); s2.className = "pr-sub"; s2.textContent = sub;
    const chev = document.createElement("span"); chev.className = "pr-chev"; chev.setAttribute("aria-hidden", "true");
    head.append(h3, s2, acts, chev); card.prepend(head);
    head.addEventListener("keydown", (e) => { if ((e.key === "Enter" || e.key === " ") && e.target === head) { e.preventDefault(); head.click(); } });
  });
});
