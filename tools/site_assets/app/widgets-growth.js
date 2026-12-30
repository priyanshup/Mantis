/* widgets-growth.js: the widgets on Growth, and the screen. layout.json decides where each one sits. */
UI.widget("growth.proposals", () => `<div class="gtabs" id="gtabs">${gTabsHtml()}</div><div id="glist">${gListHtml()}</div>`);
/* The evidence chart is a secondary reflection, closed by default. A count per area is how many entries cite it, not a score. */
UI.widget("growth.evidence", () => `<details class="hdet"><summary>Entries by area</summary><p class="hint u-mb10">How many of your entries cite each area. It is a count, not a performance score.</p><div class="areas">${AREAS.map((a, i) => `<div class="area"><span>${a.name}</span><div class="tr"><i style="width:${a.n / Math.max(1, ...AREAS.map((x) => x.n)) * 100}%"></i></div><span class="c">${a.n}</span></div>`).join("")}</div></details>`);

S.growth = () => {
  if ((LV.loadFailed || []).includes("growth")) return `<div class="screen">${UI.head("Growth", { sub: "Your record, with optional suggestions from Mantis." })}${UI.unread("Your growth record")}</div>`;
  const L = gLists();
  if (!ST.gvSet) { ST.gvSet = true; ST.gv = L.done.length || !L.prog.length ? "Done" : "In progress"; }   // open on what you have accepted: done if any, else what is in progress
  return `<div class="screen">${UI.head("Growth", { sub: "Your record, with optional suggestions from Mantis.", headline: `<p class="headline" id="ghead">${gHead()}</p>`, action: '<button class="btn" data-act="growth-open-add">Add entry</button>' })}
  ${UI.place("growth", L)}</div>`;
};
