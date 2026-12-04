/* people-page: the People directory's filter, its empty state and the jump to a person from a link. */
Mantis.define("people-page", ["core"], (m_core) => {
  const { $, $$ } = m_core;
  const pf = $("#pp-filter"), empty = $("#pp-empty");
  if (!pf) return;
  const only = $("#pp-open"), count = $("#pp-count"), all = $$(".person");
  const paint = () => {
    const q = pf.value.trim().toLowerCase(), op = only && only.getAttribute("aria-pressed") === "true"; let n = 0;
    all.forEach((r) => { const ok = (!q || r.textContent.toLowerCase().includes(q)) && (!op || !!r.querySelector(".pp-n:not([hidden])")); r.hidden = !ok; if (ok) n++; });
    empty.hidden = n > 0 || !all.length;
    if (count) count.textContent = q || op ? `${n} of ${all.length} people` : `${all.length} people`;
  };
  pf.addEventListener("input", paint);
  if (only) {
    only.addEventListener("click", () => { const on = only.getAttribute("aria-pressed") !== "true"; only.setAttribute("aria-pressed", String(on)); only.classList.toggle("on", on); paint(); });
    // the open counts arrive after the page loads: repaint then (a row's own hidden change is ours, so it is ignored)
    new MutationObserver((ms) => { if (ms.some((x) => !x.target.classList.contains("person"))) paint(); }).observe($(".people-grid"), { attributes: true, attributeFilter: ["hidden"], subtree: true });
  }
  paint();
  $("#pp-clear").addEventListener("click", () => { pf.value = ""; paint(); pf.focus(); });
  // a name that opens people.html#slug scrolls to that row; the side panel opens from the name itself
  if (location.hash && !location.hash.includes("=")) setTimeout(() => { const t = document.getElementById(location.hash.slice(1)); if (t) { t.scrollIntoView({ block: "center" }); const h = t.querySelector(".pr-head"); if (h) h.click(); } }, 300);   // a link to a person opens their panel
});
