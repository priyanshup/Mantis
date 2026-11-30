/* widgets-today.js: the widgets on Today. Each returns what goes inside its card; layout.json decides where it sits. */
UI.widget("today.plan", (P) => planInner(P));
UI.widget("today.changes", () => changesInner());
UI.widget("today.next", () => LV.nextCard);
UI.widget("today.week", () => weekInner());
UI.widget("today.waiting", () => UI.cardHead("Waiting on", { hint: "Longest wait first" })
  + `<ul class="rows">${Object.entries(WANT).slice(0, 3).map(([n, w]) => `<li><span class="t"><button class="nmlink" data-who="${esc(n)}">${n}</button><small>${w.items.length} ${w.items.length === 1 ? "thing" : "things"}, ${w.since}</small></span><button class="link" data-chase="${esc(n)}">Copy chase</button></li>`).join("")}</ul>${LV.moreWaitingHtml}`);

UI.widget("today.focusrank", () => focusRankInner());

/* Blocked tickets (IMP-116): from the Jira mirror by code, no model. A ticket is listed only on explicit evidence: its Jira status is Blocked, or it waits on a ticket that is itself
   Blocked. The mirror's fetch date is in the heading; "last updated" is a date, never a verdict. */
UI.widget("today.blocked", () => {
  const B = (window.__LIVE.stat || {}).blocked;
  if (!B) return UI.cardHead("Blocked tickets", { hint: "Could not read the Jira mirror" });
  const at = B.as_of ? (() => { const d = new Date(B.as_of); return `${d.getDate()} ${MONTHS[d.getMonth()]}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; })() : "unknown";
  const why = (i) => [...i.blockers.map((b) => `blocked by ${esc(b.key)} (${esc(b.status)})`), i.last_comment ? `last comment: ${esc(i.last_comment.who)}, ${esc(i.last_comment.date)}` : ""].filter(Boolean).join(" · ") || "No reason recorded in Jira";
  const row = (i) => `<li><span class="t">${esc(i.key)} ${esc(i.summary)}<small>${esc(i.card_title)} · ${esc(i.assignee || "Unassigned")} · last updated ${esc(i.updated)}${i.kind === "linked" ? " · waits on a Blocked ticket" : ""}</small><small>${why(i)}</small></span></li>`;
  const shown = B.items.slice(0, 5), more = B.items.slice(5);
  return UI.cardHead("Blocked tickets", { hint: `Jira mirror fetched ${at}` })
    + (B.items.length ? `<ul class="rows">${shown.map(row).join("")}</ul>${more.length ? `<details class="hdet"><summary>${more.length} more</summary><ul class="rows">${more.map(row).join("")}</ul></details>` : ""}` : `<p class="muted">None on the cards you follow.</p>`)
    + `<p class="muted u-mt12">Only tickets Jira marks Blocked, or that wait on one. A ticket is not called blocked because it has been quiet. ${B.dependencies ? `${B.dependencies} more carry a link to an open ticket: dependencies, not listed. ` : ""}The next action is yours.</p>`;
});

S.today = () => {
  const P = planData(), over = P.over;
  const sentence = ST.mode === "empty" ? "No tasks for today. Next meeting tomorrow at 09:30." : `${over ? `<button class="lnk" data-showover>${over} ${over === 1 ? "task is" : "tasks are"} overdue.</button> ` : ""}${LV.nextLine}`;
  return `<div class="screen">${UI.head(greeting(), { rise: true, sub: LV.dateLong, mono: true, headline: `<p class="headline">${sentence}</p>${LV.pullStrip || ""}`, action: LV.pullBtn })}
  ${UI.place("today", P)}
  <p class="foot mono">${LV.footer}</p></div>`;
};
