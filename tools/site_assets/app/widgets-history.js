/* widgets-history.js: the knowledge history on Sources > History (review B19). It shows what tools/knowledge/knowledge_log.py recorded, read from
   GET api/knowledge-history: the newest 10, the rest one click away. It says what the history does not hold (changes before it started, files
   edited directly) and that a row names the route, not a verified person. A failed or unreadable record is shown as a warning, never hidden. */
const KH = { data: null, at: 0, loading: false, err: "", all: false };
const KH_BUDGET = 10, KH_FRESH_MS = 15000;
const KH_ROUTES = {
  "site.apply": "Apply on Sources", "site.undo": "Undo on Sources", "inbox.decide": "Inbox decision", "inbox.undo": "Inbox decision undone",
  "mapping.map": "Ticket mapped on Sources", "mapping.skip": "Ticket skipped on Sources", "mapping.undo": "Map or skip undone on Sources", "pulldraft.apply": "Pull in chat, digest tool", "pulldraft.cardnote": "Pull in chat, card tool",
  "cardreview.mark": "Card review command", "cardreview.unmark": "Card review command", "meetingnotes.add": "Meeting notes command",
  "docdate.apply": "Document dates command", "entities.apply": "Entity register command",
};
const khRoute = (r) => KH_ROUTES[r] || (r.startsWith("entry.") ? "Register command" : r);
const khWhen = (iso) => { const d = new Date(iso); return isNaN(d) ? String(iso || "") : `${d.getDate()} ${MONTHS[d.getMonth()]}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };
const khDay = (iso) => { const d = new Date(iso); return isNaN(d) ? "" : `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`; };
const khSentence = (s) => (s ? s[0].toUpperCase() + s.slice(1) : "");

function khLoad() {
  if (KH.loading) return;
  KH.loading = true;
  Api.get(`api/knowledge-history?limit=200`).then((j) => { KH.data = j; KH.err = ""; }).catch((e) => { KH.err = e.message; })
    .finally(() => { KH.loading = false; KH.at = Date.now(); if ((location.hash || "").startsWith("#sources")) show("sources"); });   // redraw only the screen that shows it
}

function khRow(e) {
  const out = e.outcome === "failed" ? `<span class="chip warn">Failed</span>` : e.outcome === "partial" ? `<span class="chip warn">Partly written</span>` : "";
  const who = e.actor === "via unattended job" ? " · unattended job" : "";
  const appr = e.approval ? ` · approval: ${esc(e.approval)}` : "";
  const files = (e.files || []).map(esc).join("<br>") + (e.more_files ? `<br>and ${e.more_files} more` : "");
  const det = e.detail || files ? `<details class="hdet"><summary>Details</summary><p class="muted">${e.detail ? esc(e.detail) + "<br>" : ""}${files}</p></details>` : "";
  return `<li${e.outcome !== "ok" ? ' class="attn"' : ""}><span class="t">${esc(khSentence(e.action))} ${out}<small>${esc(khRoute(e.route || ""))}${who}${appr}</small>${det}</span><span class="when">${esc(khWhen(e.time))}</span></li>`;
}

function khistoryInner() {
  if (!KH.loading && Date.now() - KH.at > KH_FRESH_MS) khLoad();
  const D = KH.data, head = UI.cardHead("Knowledge history", { hint: "changes made through Mantis" });
  const scope = `<p class="muted u-mb10">Starts when this history was added${D && D.started ? ` (${esc(khDay(D.started))})` : ""}. Earlier changes, and files edited directly by hand or by an assistant, are not in it. Each row names the route that made the change, not a verified person.</p>`
    + (D && (D.covered || []).length ? `<details class="hdet u-mb10"><summary>What it records and what it does not</summary><p class="muted">Recorded:</p><ul class="khcov">${D.covered.map((x) => `<li>${esc(x)}</li>`).join("")}</ul><p class="muted">Not recorded:</p><ul class="khcov">${(D.not_covered || []).map((x) => `<li>${esc(x)}</li>`).join("")}</ul></details>` : "");
  if (!D) return head + scope + (KH.err ? `<p class="pstate bad" role="alert"><b>The history could not be loaded</b><span class="muted">${esc(KH.err)}</span></p>` : `<p class="muted" role="status">Loading the history…</p>`);
  const list = D.entries || [], f = D.failure, newest = list[0] ? list[0].time : "";
  let warn = "";
  if (D.error) warn += `<p class="pstate bad" role="alert"><b>The history could not be read</b><span class="muted">${esc(D.error)}</span></p>`;
  if (f && (!newest || new Date(f.time) >= new Date(newest))) warn += `<p class="pstate bad" role="alert"><b>The last change could not be recorded</b><span class="muted">On ${esc(khWhen(f.time))} a change (${esc(khRoute(f.route || ""))}) was made but is missing from this history.${f.count > 1 ? ` ${f.count} changes have been missed so far.` : ""}</span></p>`;
  else if (f) warn += `<p class="pstate attn" role="status"><b>${f.count > 1 ? `${f.count} changes are` : "One change is"} missing from this history</b><span class="muted">The last could not be recorded on ${esc(khWhen(f.time))}. Later changes were recorded.</span></p>`;
  if (D.unreadable) warn += `<p class="pstate bad" role="alert"><b>${D.unreadable} ${D.unreadable === 1 ? "line" : "lines"} of the history could not be read</b><span class="muted">${D.unreadable === 1 ? "It is" : "They are"} skipped here, so the list may miss ${D.unreadable === 1 ? "a change" : "changes"}.</span></p>`;
  if (!list.length) return head + scope + warn + UI.empty("Nothing recorded yet. Changes made through Mantis appear here from now on.");
  const shown = KH.all ? list : list.slice(0, KH_BUDGET), rest = list.length - shown.length;
  const more = rest > 0 ? `<button class="link" data-act="khistory-more">Show all ${list.length}</button>` : list.length > KH_BUDGET ? `<button class="link" data-act="khistory-more">Show fewer</button>` : "";
  const older = KH.all && D.total > list.length ? `<details class="hdet"><summary>${D.total - list.length} older ${D.total - list.length === 1 ? "change" : "changes"} not shown</summary><p class="muted">The newest ${list.length} are shown. The rest are in ${esc(D.log || "the history file")}.</p></details>` : "";
  return head + scope + warn + `<ul class="rows">${shown.map(khRow).join("")}</ul>` + (more ? `<div class="acts u-mt12">${more}</div>` : "") + older;
}
UI.widget("sources.khistory", () => khistoryInner());
UI.action("khistory-more", () => { KH.all = !KH.all; show("sources"); });
