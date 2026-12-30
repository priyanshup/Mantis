/* widgets-meetings-questions.js: the widgets on Meetings and Questions, and the two screens. layout.json decides where each one sits. */
const DAY_NAME = { Mon: "Monday", Tue: "Tuesday", Wed: "Wednesday", Thu: "Thursday", Fri: "Friday" };
const meetFilter = () => ({ day: ST.mday || "All", q: (ST.mq || "").trim().toLowerCase() });
const meetShown = (m) => { const f = meetFilter(); return (f.day === "All" || (f.day === "Prep" ? m.ag.length > 0 : m.d === f.day)) && (!f.q || `${m.n} ${m.why} ${(m.w || []).join(" ")}`.toLowerCase().includes(f.q)); };
const meetRow = (m, i, cur) => `<button class="mrow" data-mi="${i}" aria-pressed="${i === cur}"><span class="dy">${m.d}</span><span class="tm">${m.t}</span><span class="nm">${esc(m.n)}<small>${m.w.length} ${m.w.length === 1 ? "person" : "people"}${m.ag.length ? " · " + m.ag.length + (m.ag.length === 1 ? " item" : " items") : " · no agenda recorded"}</small></span>${m.next ? '<span class="chip">Next</span>' : ""}${m.ag.length ? '<span class="pip"></span>' : ""}</button>`;
function meetChips() {   // Mon to Fri are always there, so a day with no meeting is a choice that says so instead of a missing button; each option carries its count, which follows the search box
  const f = meetFilter(), hit = (m) => !f.q || `${m.n} ${m.why} ${(m.w || []).join(" ")}`.toLowerCase().includes(f.q), pool = MEET.filter(hit);
  const opt = (d, label, n, extra = "") => `<button type="button" class="${n === 0 ? "none" : ""}" data-act="meeting-day" data-day="${d}" aria-pressed="${f.day === d}"${extra}>${label}<span class="m">${n}</span></button>`;
  return opt("All", "All", pool.length) + opt("Prep", "To raise", pool.filter((m) => m.ag.length > 0).length, ' title="Only meetings with something to raise"')
    + WEEK.map((d) => { const n = pool.filter((m) => m.d === d).length; return opt(d, d, n, n === 0 ? ` aria-label="${DAY_NAME[d]}, ${f.q ? "no matching meetings" : "no meetings"}"` : ""); }).join("");
}
function meetListHtml(cur) {
  if (!MEET.length && (LV.loadFailed || []).includes("extra")) return UI.unread("Your meetings");
  if (!MEET.length) return UI.empty("No regular meetings yet. Add one with New meeting.");
  const f = meetFilter(), rows = MEET.map((m, i) => [m, i]).filter(([m]) => meetShown(m));
  if (!rows.length) {
    const dn = DAY_NAME[f.day], why = f.q ? `No meeting matches "${esc(ST.mq.trim())}"${dn ? ` on ${dn}` : ""}.` : f.day === "Prep" ? "No meeting has anything to raise." : `No meetings on ${dn} this week.`;
    return `<p class="mnone">${why} <button type="button" class="link" data-act="meeting-clear-filter">Show all meetings</button></p>`;
  }
  const wide = f.day === "All" || f.day === "Prep";   // every day is listed; "To raise" keeps only the days that have a match
  return WEEK.filter((d) => wide || d === f.day).map((d) => {
    const ms = rows.filter(([m]) => m.d === d);
    if (!ms.length && (!wide || f.day === "Prep")) return "";
    return `<div class="day-l cap ${d === TODAY_D ? "today" : "muted"}">${d} ${DATES[d].split(" ")[0]}</div>${ms.length ? ms.map(([m, i]) => meetRow(m, i, cur)).join("") : `<p class="muted u-note">No meetings.</p>`}`;
  }).join("");
}
/* A meeting's agenda by section (Decide, Ask, Chase, ...): five items each, the rest behind "N more" in the page (DESIGN.md rule 8).
   The section names and sizes come from the server's agenda (api/extra, tools/daily/extra.py), which keeps every item; the rows are
   MEET[i].ag, flattened from the same sections in the same order, so the row index stays the key "Mark as raised" uses.
   If the two ever disagree, one list without headings is shown rather than wrong headings. */
const AGENDA_SHOWN = 5;
function meetSections(m) {
  const raw = ((((window.__LIVE || {}).extra || {}).meetings) || []).find((x) => x.id === m.id), secs = (raw && raw.agenda) || [];
  const n = secs.reduce((a, s) => a + ((s.items || []).length), 0);
  return n && n === m.ag.length ? secs.filter((s) => (s.items || []).length).map((s) => ({ name: s.name || "", n: s.items.length })) : [{ name: "", n: m.ag.length }];
}
function meetAgendaHtml(i) {
  const m = MEET[i]; if (!m) return "";
  if (!m.ag.length) return `<p class="zero">No discussion items are recorded. That does not mean there is nothing to raise.</p>`;
  let j = 0;
  return meetSections(m).map((s) => {
    const rows = m.ag.slice(j, j + s.n).map((a, k) => raiseRow(i, j + k, a)), rest = rows.length - AGENDA_SHOWN; j += s.n;
    const head = s.name ? `<div class="qgh"><h3 class="t">${esc(s.name)}<small>${s.n} ${s.n === 1 ? "item" : "items"}</small></h3></div>` : "";
    return `<div class="qg agsec">${head}<ul class="rows">${rows.slice(0, AGENDA_SHOWN).join("")}</ul>${rest > 0 ? `<div class="acc more-acc"><div class="in"><ul class="rows">${rows.slice(AGENDA_SHOWN).join("")}</ul></div></div><button type="button" class="more" data-more data-t="Show all ${rows.length}">Show all ${rows.length}</button>` : ""}</div>`;
  }).join("");
}
UI.widget("meetings.filter", () => `<div class="mfilter" id="mfilter"><div class="mchips seg" id="mchips" role="group" aria-label="Meetings to show">${meetChips()}</div><input type="search" id="mq" class="mq" placeholder="Search meetings" aria-label="Search meetings" value="${esc(ST.mq || "")}"></div>`);
UI.widget("meetings.list", ({ cur }) => meetListHtml(cur));
UI.widget("meetings.detail", ({ cur }) => (MEET[cur] ? meetDetail(cur) : UI.empty("No meeting is open. Pick one, or add the first with New meeting.")));

S.meetings = () => {
  const cur = MEET.findIndex((m) => m.next);
  return `<div class="screen">${UI.head("Meetings", { sub: "This week's meetings. Open one to prepare or add takeaways.", action: '<button class="btn" data-act="meeting-new">New meeting</button>' })}${UI.place("meetings", { cur })}</div>`;
};

/* One toolbar: three views, one search, one Filter and view panel (person, feature, priority, grouping). "Not waiting on others" is the questions with no one named, plus unconfirmed ones and likely answers; it is not an assignment. */
UI.widget("questions.list", () => {
  const yn = QALL.filter((q) => q.who === "You").length, set = Object.keys(QF).filter((k) => QOPT[k][0] !== QF[k]).length;
  const views = [["yours", "Not waiting on others", yn], ["others", "Waiting on others", QALL.length - yn], ["all", "All", QALL.length]];
  return `<div class="stickybar qbar"><div class="seg own" role="group" aria-label="Questions to show">${views.map(([k, n, c]) => `<button type="button" data-act="questions-own" data-own="${k}" aria-pressed="${ST.qOwn === k}">${n}<span class="m">${c}</span></button>`).join("")}</div>
    <div class="qtools"><label class="tsearch"><span class="sr">Search questions</span><input id="qs" type="search" class="field" placeholder="Search questions" value="${esc(ST.qSearch || "")}" autocomplete="off"></label>
    <details class="popt qfilter"><summary>Filter and view${set ? ` · ${set} set` : ""}</summary><div class="optb"><span class="cap muted">Person, feature, priority</span><div class="picker">${Object.keys(QF).map((k) => `<button class="pick ${QOPT[k][0] === QF[k] ? "" : "set"}" data-pk="${k}">${esc(QF[k])}</button>`).join("")}</div><span class="cap muted">Group by</span><div class="seg">${["Who", "Feature", "Meeting"].map((g) => `<button data-qg="${g}" aria-pressed="${ST.qGroup === g}">${g === "Who" ? "Person" : g}</button>`).join("")}</div></div></details></div></div><div id="ql">${qList()}</div>`;
});
UI.widget("questions.answerbar", () => sbarHtml());

S.questions = () => `<div class="screen">${UI.head("Questions", { sub: "A response is saved to the inbox; it does not close the question.", headline: `<p class="headline">${LV.qHead}</p>` })}${UI.place("questions", null)}</div>`;
