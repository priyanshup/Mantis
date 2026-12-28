/* widgets-sources.js: the widgets on Sources, and the screen. layout.json decides where each one sits. */
UI.widget("sources.compose", () => composeHtml());
UI.widget("sources.recent", () => UI.cardHead("Recently read", { hint: "and the feature it fed" })
  + `<ul class="rows">${RECENT.map((r) => `<li><span class="t">${r.title}<small>${r.kind}</small></span><span class="chip">${r.feat}</span><span class="when">${r.date}</span></li>`).join("")}</ul>`);
UI.widget("sources.status", () => LV.pullStatusHtml);
/* Waiting changes, grouped by the card that owns them (pull status by_card, pullkit/brief.by_card). Four cards shown, the rest in place; the same total as the status row. */
const WAIT_CARDS = 4;
UI.widget("sources.waiting", () => {
  const PS = window.__LIVE.pullstatus || {}, rows = PS.by_card || [], R = LV.statusRow || { partial: false };
  const total = rows.reduce((n, r) => n + r.jira + r.confluence, 0);
  if (!PS.phase) return "";
  const list = ST.wcAll ? rows : rows.slice(0, WAIT_CARDS);
  const row = (r) => { const n = r.jira + r.confluence; return `<li><a class="t" href="${UI.cardUrl(r.slug)}"><b>${esc(r.title)}</b><small>${n} ${n === 1 ? "change" : "changes"}: ${[r.jira ? `${r.jira} Jira` : "", r.confluence ? `${r.confluence} Confluence` : ""].filter(Boolean).join(", ")} · ${esc(r.keys.join(", "))}${n > r.keys.length ? ", …" : ""}</small></a></li>`; };
  return UI.cardHead("Waiting changes", { hint: total ? `${total} on ${rows.length} ${rows.length === 1 ? "card" : "cards"}${R.partial ? ", so far" : ""}` : "" })
    + (rows.length ? `<p class="muted u-mb10">Fetched into the local mirror and not applied yet. Fetch and preview drafts them; nothing is written to a card before you press Apply.${R.partial ? " A source was not read in full, so more may be waiting." : ""}</p><ul class="rows">${list.map(row).join("")}</ul>`
      + (rows.length > WAIT_CARDS ? `<p class="viewall"><button type="button" class="link" data-act="wc-all" aria-expanded="${!!ST.wcAll}">${ST.wcAll ? "Show fewer" : `Show all ${rows.length} cards`}</button></p>` : "")
      : UI.empty(R.partial ? "Nothing waiting so far. A source was not read in full." : "Nothing fetched is waiting for a card."));
});
UI.action("wc-all", () => { ST.wcAll = !ST.wcAll; show("sources"); const b = $('[data-act="wc-all"]'); if (b) b.focus(); });
UI.widget("sources.pull", () => UI.cardHead("Pull from Jira and Confluence", { action: '<button class="link" data-act="filter-new">New filter</button>' })
  + `<p class="muted u-mb6">${LV.pullLine}</p><ul class="rows">${FILT.map((f) => `<li><button class="t" data-act="filter-edit" data-fid="${esc(f.id)}" aria-label="Edit ${esc(f.label)}">${esc(f.label)}<small>${f.kind} · ${f.found}</small></button><button class="sw${f.on ? " on" : ""}" role="switch" aria-checked="${f.on}" aria-label="${f.label}" data-fid="${f.id}"><i></i></button></li>`).join("")}</ul>`);

/* Inbox: what was captured and what happens to it. One meaning everywhere: the header Inbox, Capture, a saved response and a dropped file all land here. */
UI.widget("sources.inbox", () => UI.cardHead("In the inbox", { hint: "decide what happens to each file" }) + inboxItemsHtml() + inboxHtml() + (ST.ibxData && !ST.ibxData.failed ? "" : LV.pullInboxHtml || ""));
const SVIEWS = [["Inbox", "Inbox"], ["Updates", "Updates"], ["Connections", "Connections"], ["History", "History"]];
try { const v = sessionStorage.getItem("mantis-sview"); if (v) { ST.sview = v; sessionStorage.removeItem("mantis-sview"); } } catch (e) {}   // a card banner's link asks for Updates
const sviewOf = () => (SVIEWS.some(([v]) => v === ST.sview) ? ST.sview : (LV.inboxN ? "Inbox" : "Updates"));
UI.action("sources-view", (el) => { ST.sview = el.dataset.v; show("sources"); });
/* Links from Today and System health open the Sources view they talk about (the pull's status, or the inbox), not whichever view was last open. */
const sourcesAt = (v) => { ST.sview = v; if (location.hash === "#sources") show("sources"); else location.hash = "sources"; };
UI.action("sources-updates", () => sourcesAt("Updates"));
UI.action("sources-inbox", () => sourcesAt("Inbox"));
const sviewHint = { Inbox: "Notes and files you captured, waiting for the next pull. Nothing is published.", Updates: "One operation at a time. Fetching refreshes the local Jira and Confluence mirror, the pull state and the preview. Cards, digests and source copies are written only when you press Apply: a backup comes first and each card can be undone.", Connections: "What a pull reads from Jira and Confluence. Read-only.", History: "Changes made through Mantis, and what was read earlier." };
S.sources = () => {
  const v = sviewOf(), screen = v === "Inbox" ? "sources" : "sources." + v.toLowerCase();
  return `<div class="screen">${UI.head("Sources", { sub: sviewHint[v], action: v === "Updates" ? LV.pullBtn : "" })}
  <div class="seg sview" role="group" aria-label="Sources">${SVIEWS.map(([k, n]) => `<button type="button" data-act="sources-view" data-v="${k}" aria-pressed="${v === k}">${n}${k === "Inbox" && inboxCount() ? `<span class="m">${inboxCount()}</span>` : ""}</button>`).join("")}</div>
  ${UI.place(screen, null)}</div>`;
};
