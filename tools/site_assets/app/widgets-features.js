/* widgets-features.js: the widgets on Features (the list) and on a feature's page, and both screens. layout.json decides where each one sits. */
UI.widget("features.tabs", (c) => `<div class="fbar"><div class="seg" id="fseg">${["Following", "Topics", "Archived"].map((v) => `<button data-fv="${v}" aria-pressed="${v === c.view}">${v}<span class="m">${c.lists[v].length}</span></button>`).join("")}</div><label class="fsearch">${UI.icon("find")}<input type="search" id="fq" class="field" placeholder="Find a feature" aria-label="Find a feature" value="${esc(c.q)}" autocomplete="off"></label></div>`);
const rowsHtml = (c) => `<div class="fl"><div class="frow fhead"><span>${c.view === "Topics" ? "Topic" : "Feature"}</span><span>Stage</span><span>Relevant to you</span><span class="r">Follow and archive</span></div>${c.body || UI.empty(c.q ? `No feature matches "${esc(c.q)}".` : c.view === "Archived" ? "Nothing archived." : "Nothing here.")}</div>`;
UI.widget("features.rows", rowsHtml);
document.addEventListener("input", (e) => {   // typing narrows the list in place; the box keeps its focus
  if (e.target.id !== "fq") return;
  ST.fq = e.target.value; const fl = $(".fl"); if (fl) fl.outerHTML = rowsHtml(featuresView());
});

S.features = () => {
  const c = featuresView();
  return `<div class="screen">${UI.head("Features", { sub: c.sub })}${UI.place("features", c)}</div>`;
};
