/* people-page: the People directory's filter, its empty state and the jump to a person from a link. */
Mantis.define("people-page", ["core"], (m_core) => {
  const { $, $$ } = m_core;
  const pf = $("#pp-filter"), empty = $("#pp-empty");
  if (!pf) return;
  const paint = () => {
    const q = pf.value.trim().toLowerCase(); let n = 0;
    $$(".person").forEach((r) => { const ok = !q || r.textContent.toLowerCase().includes(q); r.hidden = !ok; if (ok) n++; });
    empty.hidden = n > 0 || !$$(".person").length;
  };
  pf.addEventListener("input", paint);
  $("#pp-clear").addEventListener("click", () => { pf.value = ""; paint(); pf.focus(); });
  // a name that opens people.html#slug scrolls to that row; the side panel opens from the name itself
  if (location.hash && !location.hash.includes("=")) setTimeout(() => { const t = document.getElementById(location.hash.slice(1)); if (t) { t.scrollIntoView({ block: "center" }); const h = t.querySelector(".pr-head"); if (h) h.click(); } }, 300);   // a link to a person opens their panel
});
