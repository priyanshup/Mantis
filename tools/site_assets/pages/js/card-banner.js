/* card-banner: the feature card's status banner. How many fetched changes wait for this card and are not applied, from api/pull-status (by_card,
   a read-only GET). While a source was not read in full the count says "so far". Without the server it says the count could not be read. */
Mantis.define("card-banner", ["core"], (m_core) => {
  const { $, esc } = m_core;
  const el = $("#card-banner"), out = el && el.querySelector("[data-waiting]");
  if (!el || !out) return {};
  const base = document.documentElement.dataset.base || "";
  const say = (html, tone) => { out.innerHTML = html; el.classList.toggle("attn", tone === "attn"); };
  if (!location.protocol.startsWith("http")) { say("Fetched changes are counted only when the site server is running."); return {}; }
  fetch(base + "api/pull-status", { cache: "no-store" }).then((r) => (r.ok ? r.json() : Promise.reject(new Error(String(r.status))))).then((ps) => {
    const row = (ps.by_card || []).find((c) => c.slug === el.dataset.slug), n = row ? row.jira + row.confluence : 0;
    const src = ps.sources || {}, partial = ["jira", "confluence"].some((t) => !src[t] || src[t].error || (src[t].run && !src[t].run.complete));
    const link = `<a href="${base}index.html#sources" data-sources-updates>Sources, Updates</a>`;
    if (n) say(`<b>${n} fetched ${n === 1 ? "change waits" : "changes wait"}${partial ? " so far" : ""}</b>, not applied yet. Review ${n === 1 ? "it" : "them"} in ${link}.`, "attn");
    else say(partial ? `No fetched change waits for this card so far; a source was not read in full (${link}).` : `No fetched change waits for this card.`);
  }).catch(() => say("The fetched changes could not be read just now."));
  /* the link opens the Updates view of Sources, not whichever view was last open */
  el.addEventListener("click", (e) => { if (e.target.closest("[data-sources-updates]")) { try { sessionStorage.setItem("mantis-sview", "Updates"); } catch (er) {} } });
  return {};
});
