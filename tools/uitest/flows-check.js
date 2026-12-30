// The owner's flows in the app, end to end against the running site, with every write stubbed and recorded.
// usage: node flows-check.js [base] [--only=meetings,sources]      Each check says what it clicked and which request it expects.
const { JSDOM, VirtualConsole } = require("jsdom");
const base = process.argv[2] && process.argv[2].startsWith("http") ? process.argv[2] : "http://localhost:8000/";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const results = [], errors = [];
const check = (ok, name, info = "") => results.push([ok, name, info]);
// The meetings the checks see are a fixed set (Mon, Tue and Thu, none on Wed), not the owner's real schedule: a check that depends on live data
// fails the day the data changes (found by the safety net on 2026-11-12). Everything else is read live.
const DAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
const pad = (n) => String(n).padStart(2, "0");
const nextDate = (day) => { const d = new Date(); while (DAYS[d.getDay()] !== day) d.setDate(d.getDate() + 1); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };   // the local date: toISOString is UTC and is a day early just after midnight
const FIXTURE_MEETINGS = [["Mon", "Planning sync"], ["Tue", "Design review"], ["Thu", "Weekly sync"]].map(([day, name], i) => ({
  id: "fx" + i, name, day, time: "10:00", attendees: [], purpose: "Fixture meeting", cards: [], every: 1, anchor: "2026-01-05", draws: [], next: nextDate(day),
  key: "fixture-" + i, written: "", set_cards: [], agenda: [] }));
// Tasks are fixtures too when a flow passes them: a check that reads the owner's real tasks fails the day every unfinished task is planned for a later day.
// A task record is {id, title, status, group, day (planned for), due, priority, order, done_at}; only the response is replaced, nothing is written.
const iso = (n = 0) => { const d = new Date(); d.setDate(d.getDate() + n); return `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`; };
const fxTask = (i, o = {}) => ({ id: "fxt" + i, title: "Fixture task " + i, status: "todo", group: "", day: "", due: "", priority: "medium", order: i, comments: [], ...o });
// A site built from data with no saved Jira filter or no growth suggestion still gets one of each, so the steps that need them run on any data. Select all needs two in one group, so both growth items are steps.
// Real ones, when the server has them, are left as they are.
const FIXTURE_FILTERS = [{ id: "fx-filter-1", label: "Fixture filter", type: "jql", value: "project = TEST", active: true, last_counts: {}, last_run: "" }];
const FIXTURE_GROWTH = [["fx-growth-1", "contribution", "Fixture step to take", false], ["fx-growth-2", "contribution", "Another fixture step", false]].map(([id, kind, title, past]) =>
  ({ id, kind, title, state: "proposed", past, areas: [], card: "", meeting: "", why: "", source: "", outcome: "", evidence: "", seen_by: [], said_by: "", shared: "", tasks: [], created: "2026-12-01", done_at: "", by: "", steps: [] }));
async function fetchStubbed(u, o, opts = {}) {
  const failed = opts.fail && opts.fail(u); if (failed) return { ok: false, status: failed, json: async () => ({ error: "unavailable" }), text: async () => "{}" };   // a read the server refuses (503: tasks.json held by OneDrive)
  const r = await fetch(new URL(u, base).href, o);
  const tasks = opts.tasks && /api\/tasks(\?|$)/.test(u), filt = /api\/filters(\?|$)/.test(u), growth = /api\/growth(\?|$)/.test(u);
  if (!/api\/extra/.test(u) && !tasks && !filt && !growth) return r;
  const body = await r.json();
  if (tasks) { if (opts.tasks) body.tasks = opts.tasks; if (opts.taskPatch) opts.taskPatch(body); }
  else if (filt) { if (!(body.filters || []).length) body.filters = FIXTURE_FILTERS; }
  else if (growth) { if (!(body.items || []).some((x) => x.state === "proposed")) body.items = (body.items || []).concat(FIXTURE_GROWTH); }
  else body.meetings = FIXTURE_MEETINGS;
  return { ok: r.ok, status: r.status, json: async () => body, text: async () => JSON.stringify(body) };
}
// POST api/inbox-outcome returns the real contract of tools/inbox_outcomes.py payload(). Stateful: decide/undo change the row's state like the server does.
const inboxFixture = () => ({ items: ["fx-note-1.md", "fx-note-2.md"].map((name, i) => ({ name, state: "pending", at: "", reason: "", link: null, links: [], until: "", note: "", exists: true, age_days: i, stale: false })), history: [], ignore: ["mantis-design-*"], stale_days: 0 });
const inboxServer = () => {
  const d = inboxFixture();
  const payload = () => ({ items: d.items.map((x) => ({ ...x })), history: d.history.slice(), ignore: d.ignore.slice(), stale_days: d.stale_days, pending: d.items.filter((x) => x.state === "pending").length });
  return (b) => {
    if (b.action === "decide") d.items.forEach((x) => { if ((b.names || []).includes(x.name)) { x.state = b.outcome; d.history.unshift({ name: x.name, state: b.outcome, at: "2026-12-02T09:00:00", reason: "", links: [], exists: true, until: "", note: "" }); } });
    if (b.action === "undo") d.items.forEach((x) => { if (x.name === b.name) x.state = "pending"; });
    return { ok: true, status: 200, body: payload() };
  };
};
async function load(tab, opts = {}) {
  const posts = [], inbox = opts.inbox || inboxServer();
  const vc = new VirtualConsole(); vc.on("jsdomError", (e) => { if (!/Not implemented/.test(e.message)) errors.push(String(e.message).split("\n")[0]); }); vc.on("error", (...a) => errors.push("console.error " + a.join(" ").slice(0, 140)));
  const dom = await JSDOM.fromURL(base + "#" + tab, { runScripts: "dangerously", resources: "usable", pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) { w.fetch = (u, o) => { if (o && o.method === "POST") { let b = {}; try { b = JSON.parse(o.body); } catch (e) {} posts.push({ url: String(u), body: b });
      if (opts.postReply) { const r = opts.postReply(String(u), b); if (r) return Promise.resolve(r); }
      if (String(u).includes("api/inbox-outcome")) { const x = inbox(b); if (x.reject) return Promise.reject(new TypeError("network down")); return Promise.resolve({ ok: x.ok, status: x.status, json: async () => x.body }); }
      return Promise.resolve({ ok: true, status: 200, json: async () => (String(u).includes("filters") ? { filters: [] } : {}) }); } return fetchStubbed(String(u), o, opts); };
      w.matchMedia = (q) => ({ matches: !!opts.reduced && /reduce/.test(String(q)), addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} });
      w.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }; w.CSS = { escape: String }; w.Element.prototype.animate = () => ({ finished: Promise.resolve(), cancel() {}, onfinish: null }); w.scrollTo = () => {}; w.HTMLElement.prototype.scrollIntoView = () => {}; } });
  for (let i = 0; i < 60 && !dom.window.__appReady; i++) await sleep(250);   // wait for the app's first draw, not a fixed time: a slow machine failed a flow by 0.3 s
  await sleep(600); return { w: dom.window, d: dom.window.document, posts };
}
const openMeeting = async (w, d) => { if (!d.querySelector("[data-act=meeting-edit]")) { click(w, d.querySelector("#mlist .mrow")); await sleep(300); } };   // a meeting's Edit button is in its detail, shown once a meeting is picked
const waitFor = async (d, sel, ms = 8000) => { for (let t = 0; t < ms; t += 200) { const el = d.querySelector(sel); if (el) return el; await sleep(200); } return null; };   // a control that draws a moment after the app is ready
const click = (w, el) => { if (!el) throw new Error("control not found"); el.dispatchEvent(new w.MouseEvent("click", { bubbles: true, cancelable: true })); };
const type = (w, el, v) => { el.value = v; el.dispatchEvent(new w.Event("input", { bubbles: true })); el.dispatchEvent(new w.Event("change", { bubbles: true })); };
const posted = (p, url, pred = () => true) => p.some((x) => x.url.includes(url) && pred(x.body));
const flows = {
  async meetings() {
    let { w, d, posts } = await load("meetings");
    click(w, d.querySelector("[data-act=meeting-new]")); await sleep(300);
    check(!!d.querySelector("form.dlg"), "Meetings: New meeting opens a form");
    click(w, d.querySelector("form.dlg [type=submit]")); await sleep(200);
    check(!d.querySelector(".dlg-err").hidden, "Meetings: saving with no name says what is missing", d.querySelector(".dlg-err").textContent);
    type(w, d.querySelector("form.dlg [name=name]"), "Test sync"); d.querySelector("form.dlg").dispatchEvent(new w.Event("submit", { bubbles: true, cancelable: true })); await sleep(600);
    check(posted(posts, "api/schedule", (b) => b.action === "add-meeting" && b.name === "Test sync" && b.day), "Meetings: saving sends add-meeting", JSON.stringify((posts[0] || {}).body || {}).slice(0, 120));
    ({ w, d, posts } = await load("meetings"));
    await openMeeting(w, d); click(w, d.querySelector("[data-act=meeting-edit]")); await sleep(300);
    const nm = d.querySelector("form.dlg [name=name]"); check(!!nm && nm.value.length > 0, "Meetings: Edit opens the form filled in", nm && nm.value);
    type(w, nm, nm.value + " (edited)"); d.querySelector("form.dlg").dispatchEvent(new w.Event("submit", { bubbles: true, cancelable: true })); await sleep(600);
    check(posted(posts, "api/schedule", (b) => b.action === "edit-meeting" && b.id && /edited/.test(b.name)), "Meetings: saving an edit sends edit-meeting with the meeting's id");
    ({ w, d, posts } = await load("meetings"));
    await openMeeting(w, d); click(w, d.querySelector("[data-act=meeting-edit]")); await sleep(300); click(w, d.querySelector("[data-act=meeting-remove]")); await sleep(300);
    d.querySelector("form.dlg").dispatchEvent(new w.Event("submit", { bubbles: true, cancelable: true })); await sleep(600);
    check(posted(posts, "api/schedule", (b) => b.action === "remove-meeting" && b.id), "Meetings: Delete asks, then sends remove-meeting");
  },
  async sources() {
    const goView = async (w, v) => { w.eval(`ST.sview = "${v}"; show("sources")`); await sleep(300); };   // Sources has four views: Inbox, Updates, Connections, History
    let { w, d, posts } = await load("sources");
    await goView(w, "Connections");
    check(!!d.querySelector("[data-act=sources-view][data-v=History]"), "Sources: Inbox, Updates, Connections and History are separate views");
    click(w, d.querySelector("[data-act=filter-new]")); await sleep(300);
    check(!!d.querySelector("form.dlg [name=value]"), "Sources: New filter opens a form");
    type(w, d.querySelector("[name=label]"), "Test filter"); type(w, d.querySelector("[name=value]"), "project = CUD"); d.querySelector("form.dlg").dispatchEvent(new w.Event("submit", { bubbles: true, cancelable: true })); await sleep(600);
    check(posted(posts, "api/filters", (b) => b.action === "add" && b.label === "Test filter" && b.value === "project = CUD"), "Sources: saving sends add with the name and the search");
    ({ w, d, posts } = await load("sources")); await goView(w, "Connections");
    click(w, d.querySelector("[data-act=filter-edit]")); await sleep(300);
    check(!!d.querySelector("form.dlg [name=label]") && d.querySelector("[name=label]").value.length > 0, "Sources: clicking a filter opens it to edit");
    click(w, d.querySelector("[data-act=filter-remove]")); await sleep(300);
    check(/Remove/.test(d.querySelector("form.dlg h2").textContent), "Sources: Remove asks first");
    ({ w, d, posts } = await load("sources")); await goView(w, "Connections");
    const sw = d.querySelector(".sw[data-fid]"), was = sw.getAttribute("aria-checked"); click(w, sw); await sleep(300);
    check(posted(posts, "api/filters", (b) => b.action === "set" && "active" in b) && sw.getAttribute("aria-checked") !== was, "Sources: a toggle flips and sends set");
    await goView(w, "Inbox");
    click(w, d.querySelector("[data-act=inbox-choose]")); check(!!d.querySelector("#cfile"), "Sources: Choose a file has a file input to open");
    type(w, d.querySelector("#ctext"), "notes"); click(w, d.querySelector("[data-add]")); await sleep(400);
    check(posted(posts, "api/inbox", (b) => b.text === "notes"), "Sources: Add to inbox sends the text");
    check(!d.querySelector("[data-pull]") && !!d.querySelector("[data-act=pull-copy-chat]"), "Sources inbox: no button starts a pull; it offers the chat command instead");
    click(w, d.querySelector("[data-act=pull-copy-chat]")); await sleep(300);
    check(/Copied|Could not copy/.test((d.querySelector("#toast") || {}).textContent || "") && !posted(posts, "api/pull-fetch") && !posted(posts, "api/jobs"), "Sources inbox: Copy chat command copies (or says it could not) and starts nothing");
    w.eval('ST.sview = "Updates"; show("sources")'); await sleep(300);
    click(w, d.querySelector("[data-pull]")); await sleep(500);
    check(posted(posts, "api/pull-fetch") && !posted(posts, "api/jobs"), "Sources: Fetch and preview starts the in-app fetch (and no AI job)");

    // Inbox outcomes: the answer to api/inbox-outcome is used only when it has the real shape; otherwise the page keeps what it had and says so.
    const rows = (d) => d.querySelectorAll(".ibr").length, toastText = (d) => (d.querySelector("#toast") || {}).textContent || "", hasUndo = (d) => !!d.querySelector("#toast .tu");
    const view = async (w, v, d, sel) => { await goView(w, v); return sel ? waitFor(d, sel, 4000) : null; };
    // (iii) a good answer: the files list, the rule shows in the rules widget, and Digest queues the file and says so
    ({ w, d, posts } = await load("sources"));
    await view(w, "Inbox", d, ".ibr");
    check(rows(d) === 2, "Sources inbox: a good answer lists the files", rows(d) + " rows");
    click(w, d.querySelector("[data-act=ibx-do][data-o=digest]")); await sleep(500);
    check(posted(posts, "api/inbox-outcome", (b) => b.action === "decide" && b.outcome === "digest") && /Queued for the next pull/.test(toastText(d)) && /queued for the next pull/.test(d.querySelector(".ibr") ? d.body.textContent : ""), "Sources inbox: a good answer to Digest shows the file as queued and the success message", toastText(d));
    check(w.eval("LV.inboxN") === 1 && hasUndo(d), "Sources inbox: a good answer updates the count and offers Undo", "inboxN " + w.eval("LV.inboxN"));
    await view(w, "Connections", d);
    check(/mantis-design-\*/.test(d.body.textContent) && !!d.querySelector("[data-act=ibx-rule-remove]"), "Sources inbox: the rules widget lists the rules from the answer");
    await view(w, "Inbox", d);
    check(/History \(1\)/.test(d.body.textContent) && !!d.querySelector(".ibhist li"), "Sources inbox: the inbox history lists the outcome from the answer");
    // (i) a malformed 200 as the first answer: the failed state with a way to retry, no crash
    let mode = "bad";
    const good = inboxServer(), switching = (b) => (mode === "bad" ? { ok: true, status: 200, body: {} } : good(b));
    ({ w, d, posts } = await load("sources", { inbox: switching }));
    await view(w, "Inbox", d); await sleep(600);
    check(/could not be loaded/.test(d.body.textContent) && !!d.querySelector("[data-act=ibx-retry]") && rows(d) === 0, "Sources inbox: a malformed first answer shows the could-not-be-loaded state with Try again");
    mode = "good"; click(w, d.querySelector("[data-act=ibx-retry]")); await sleep(800);
    check(rows(d) === 2 && !/could not be loaded/.test(d.body.textContent), "Sources inbox: Try again loads the list once the answer is good");
    // (i) a malformed 200, (ii) a 500 and a dropped connection to an action: nothing changes, the error shows, no success message, no Undo
    const failing = { "malformed 200": () => ({ ok: true, status: 200, body: {} }), "partial 200": () => ({ ok: true, status: 200, body: { items: [], pending: 0 } }), "500": () => ({ ok: false, status: 500, body: { error: "The inbox is busy" } }), "network error": () => ({ reject: true }) };
    for (const [label, bad] of Object.entries(failing)) {
      let failNow = false; const srv = inboxServer();
      ({ w, d, posts } = await load("sources", { inbox: (b) => (failNow && b.action === "decide" ? bad() : srv(b)) }));
      await view(w, "Inbox", d, ".ibr");
      const before = w.eval("ST.ibxData"), nBefore = w.eval("LV.inboxN"), selBefore = rows(d);
      failNow = true; click(w, d.querySelector("[data-act=ibx-do][data-o=digest]")); await sleep(500);
      const t = toastText(d);
      check(posted(posts, "api/inbox-outcome", (b) => b.action === "decide") && w.eval("ST.ibxData") === before && w.eval("LV.inboxN") === nBefore && rows(d) === selBefore && !/queued for the next pull/.test(d.querySelector(".ibrows").textContent), `Sources inbox: a ${label} answer leaves the list and the count unchanged`, `inboxN ${nBefore} -> ${w.eval("LV.inboxN")}`);
      check(t.length > 0 && !/Queued|Marked|Snoozed|Back in/.test(t) && !hasUndo(d), `Sources inbox: a ${label} answer shows an error, no success message and no Undo`, t);
    }
  },
  async meetingFilter() {
    let { w, d } = await load("meetings");
    const days = [...d.querySelectorAll("[data-act=meeting-day]")].map((b) => b.dataset.day);
    check(["All", "Mon", "Tue", "Wed", "Thu", "Fri"].every((x) => days.includes(x)), "Meetings: the day filter always offers Mon to Fri, including a day with no meeting", days.join(" "));
    const rows = () => d.querySelectorAll("#mlist .mrow").length, all = rows();
    click(w, d.querySelector("[data-day=Wed]")); await sleep(150);
    check(rows() === 0 && /Show all meetings/.test(d.querySelector("#mlist").textContent), "Meetings: a day with no meeting says so and offers Show all meetings", d.querySelector("#mlist").textContent.slice(0, 60));
    click(w, d.querySelector("[data-act=meeting-clear-filter]")); await sleep(150);
    check(rows() === all, "Meetings: Show all meetings clears the filter", `${rows()} of ${all}`);
    click(w, d.querySelector("[data-day=Thu]")); await sleep(150); const thu = rows();
    check(thu > 0 && thu < all, "Meetings: choosing a day narrows the list", `${thu} of ${all}`);
    click(w, d.querySelector("[data-day=Thu]")); await sleep(150);
    check(rows() === all, "Meetings: pressing the chosen day again removes the filter", `${rows()} of ${all}`);
    type(w, d.querySelector("#mq"), "zzzz"); await sleep(150); check(rows() === 0 && !!d.querySelector("[data-act=meeting-clear-filter]"), "Meetings: a search with no match offers to clear it");
  },
  async preview() {   // the meeting preview must not appear for a pointer that has already left (jsdom has no :hover, so the pointer is simulated)
    const { w, d } = await load("meetings"); let over = null; const real = w.Element.prototype.matches;
    w.Element.prototype.matches = function (q) { return q === ":hover" ? over === this : real.call(this, q); };
    w.matchMedia = () => ({ matches: true, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} });
    const row = d.querySelector(".mrow[data-mi]"), out = d.querySelector("h1"), fire = (el, t) => el.dispatchEvent(new w.MouseEvent(t, { bubbles: true }));
    over = row; fire(row, "mouseover"); await sleep(80); over = out; fire(out, "mouseover"); await sleep(500);
    check(!(d.getElementById("peek") && d.getElementById("peek").classList.contains("show")), "Meetings: moving away before the delay means no preview appears");
    over = row; fire(row, "mouseover"); await sleep(450);
    check(!!d.getElementById("peek") && d.getElementById("peek").classList.contains("show"), "Meetings: resting on a meeting shows the preview");
    over = out; fire(out, "mouseover"); await sleep(100);
    check(!d.getElementById("peek").classList.contains("show"), "Meetings: the preview goes away when the pointer does");
  },
  async boot() {   // a script that cannot load: the failure message waits for its grace period, and never shows on a page that has drawn
    const { JSDOM, ResourceLoader } = require("jsdom");
    class Block extends ResourceLoader { fetch(url, o) { return /start\.js/.test(url) ? Promise.reject(new Error("blocked")) : super.fetch(url, o); } }
    const dom = await JSDOM.fromURL(base, { runScripts: "dangerously", resources: new Block(), pretendToBeVisual: true, virtualConsole: new VirtualConsole(),
      beforeParse(w) { w.fetch = (u, o) => /start\.js/.test(String(u)) ? Promise.reject(new Error("blocked")) : fetch(new URL(u, base).href, o); w.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} }); w.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }; w.CSS = { escape: String }; w.scrollTo = () => {}; w.Element.prototype.animate = () => ({ finished: Promise.resolve(), cancel() {} }); } });
    await sleep(1500); const m = dom.window.document.getElementById("main");
    check(!m.querySelector(".boot-fail"), "Boot: a failure is not shown at once", "1.5 s after the error");
    await sleep(4500);
    check(!!m.querySelector(".boot-fail"), "Boot: if the page never draws, the failure shows after the grace period, with details", (m.textContent || "").slice(0, 50));
    dom.window.close();
  },
  async features() {
    const { w, d } = await load("features"); const rows = () => [...d.querySelectorAll(".frow[data-f]")].length; await waitFor(d, ".frow[data-f]");   // the list draws a moment after the app is ready
    const all = rows(), q = ((d.querySelector(".frow[data-f]") || { dataset: {} }).dataset.f || "pro").slice(0, 3).toLowerCase();   // the first card's own words, so any data matches
    check(!!d.querySelector("#fq"), "Features: there is a search box"); type(w, d.querySelector("#fq"), "zzzzqq"); await sleep(200);
    check(rows() === 0 && /No feature matches/.test(d.querySelector(".fl").textContent), "Features: a search with no match says so", String(rows()));
    d.querySelector("#fq").value = q; type(w, d.querySelector("#fq"), q); await sleep(200);
    check(rows() > 0 && rows() <= all, "Features: a search narrows the list", `"${q}": ${rows()} of ${all}`);
  },
  async growth() {
    let { w, d, posts } = await load("growth");
    const suggest = async (w) => { w.eval('ST.gv = "Proposed"; ST.gvSet = true; show("growth")'); await sleep(300); };   // suggestions are a separate view from My record
    check(!!d.querySelector("[data-act=growth-view][data-v=record]") && !!d.querySelector("[data-act=growth-open-add]"), "Growth: My record and Suggestions are separate views and Add entry is the main action");
    await suggest(w);
    const all = await waitFor(d, "[data-act=growth-select-all]"); if (!all) { check(false, "Growth: there is a Select all"); return; }
    const before = all.textContent; click(w, all); await sleep(200);
    const after = d.querySelector("[data-act=growth-select-all]").textContent; check(/Deselect/.test(after) && before !== after, "Growth: Select all becomes Deselect all", `${before} -> ${after}`);
    click(w, d.querySelector("[data-act=growth-select-all]")); await sleep(200);
    check(!/Deselect/.test(d.querySelector("[data-act=growth-select-all]").textContent), "Growth: Deselect all clears the selection");
    click(w, await waitFor(d, "[data-act=growth-dismiss]")); await sleep(500);
    check(posted(posts, "api/growth", (b) => b.action === "dismiss" && b.id), "Growth: the cross on a row dismisses it");
    ({ w, d, posts } = await load("growth")); await suggest(w);
    click(w, await waitFor(d, "[data-gs]")); await sleep(100); click(w, await waitFor(d, "[data-act=growth-later]")); await sleep(500);
    check(posted(posts, "api/growth", (b) => b.action === "hold" && b.id), "Growth: Later sets the selection aside (hold), it does not dismiss");
    ({ w, d, posts } = await load("growth")); await suggest(w);
    click(w, await waitFor(d, "[data-gv=Hidden]")); await sleep(300);
    check(/set aside|sets? (a suggestion |it )?aside|Nothing is hidden/.test(d.querySelector("#glist").textContent), "Growth: a Hidden tab lists what was set aside or dismissed and says how long it is kept", d.querySelector("#glist").textContent.slice(0, 60));
  },
  async growthAdd() {   // IMP-104: a learning to do is in progress, one already learnt is done
    const added = async (kindButton, title) => {
      const { w, d, posts } = await load("growth");
      await waitFor(d, "[data-act=growth-open-add]"); click(w, d.querySelector("[data-act=growth-open-add]")); await sleep(200);
      await waitFor(d, "[data-gk]"); click(w, d.querySelector(`[data-gk=${kindButton}]`)); await sleep(200);
      type(w, d.querySelector("#gtitle"), title); click(w, d.querySelector("[data-act=growth-add]")); await sleep(500);
      const post = posts.find((x) => x.url.includes("api/growth") && x.body.action === "add");
      return post && post.body.item;
    };
    const planned = await added("Learning", "Take the PSPO II certification");
    check(planned && planned.kind === "learning" && planned.state === "open", "Growth: Something to learn is saved as a learning in progress, not done", JSON.stringify(planned));
    const learnt = await added("Learned", "How the CNAME check works");
    check(learnt && learnt.kind === "learning" && learnt.state === "done", "Growth: Something I learned is saved as a learning that is done", JSON.stringify(learnt));
    const step = await added("Step", "Send the pricing note");
    check(step && step.kind === "contribution" && step.state === "open", "Growth: A step to take is still a contribution in progress", JSON.stringify(step));
    const win = await added("Win", "Got the install done");
    check(win && win.kind === "contribution" && win.state === "done", "Growth: A win is still done", JSON.stringify(win));
  },
  async questions() {
    const { w, d, posts } = await load("questions");
    const why = await waitFor(d, "details.why");
    check(!!why, "Questions: relevance explanation is available");
    if (why) {
      const summary = why.querySelector("summary");
      click(w, summary);
      check(why.open, "Questions: rationale opens");
      click(w, d.querySelector("h1"));
      check(!why.open, "Questions: outside click closes rationale");
      why.open = false;
      click(w, summary);
      check(why.open, "Questions: rationale reopens for Escape test");
      summary.focus();
      summary.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Escape", bubbles: true, cancelable: true }));
      check(!why.open && d.activeElement === summary, "Questions: Escape closes rationale and returns focus");
    }
    click(w, await waitFor(d, "[data-qx]")); await sleep(300); const ta = d.querySelector("textarea[id^=qa]"); type(w, ta, "My answer"); click(w, d.querySelector("[data-qsave]")); await sleep(400);
    check(posted(posts, "api/answers", (b) => (b.answers || []).length === 1), "Questions: saving an answer sends it");
  },
  async capture() {
    const { w, d, posts } = await load("sources");   // from any page: C opens the box when no field has focus
    const press = (key) => d.dispatchEvent(new w.KeyboardEvent("keydown", { key, bubbles: true, cancelable: true }));
    const enter = (el) => el.dispatchEvent(new w.KeyboardEvent("keydown", { key: "Enter", bubbles: true, cancelable: true }));
    press("c"); await sleep(200);
    check(!!d.querySelector("#capin"), "Capture: C opens the quick capture box with its field");
    click(w, d.querySelector("[data-kind=followup]")); await sleep(200);
    type(w, d.querySelector("#capin"), "no colon here"); enter(d.querySelector("#capin")); await sleep(300);
    check(!!d.querySelector("#capin") && !posted(posts, "api/followups"), "Capture: a follow-up without Name: text is refused and the box stays open");
    type(w, d.querySelector("#capin"), "Pat: share the release notes"); enter(d.querySelector("#capin")); await sleep(500);
    check(posted(posts, "api/followups", (b) => b.action === "add" && b.person === "Pat" && b.topic === "share the release notes"), "Capture: a follow-up sends add with the person and the topic");
    check(!d.querySelector("#capin"), "Capture: the box closes after saving");
    press("c"); await sleep(200); click(w, d.querySelector("[data-kind=note]")); await sleep(200);
    type(w, d.querySelector("#capin"), "A thought about pricing"); enter(d.querySelector("#capin")); await sleep(500);
    check(posted(posts, "api/inbox", (b) => /^note-\d+\.md$/.test(b.name) && /pricing/.test(b.text)), "Capture: a note goes to the inbox as a file");
    press("c"); await sleep(200); type(w, d.querySelector("#capin"), "Ring the distributor"); enter(d.querySelector("#capin")); await sleep(300);
    check(w.eval('ST.newTasks.some((x) => x.t === "Ring the distributor" && x.g === "Other tasks")'), "Capture: a task is added to Other tasks");
    check(!d.querySelector("#capin"), "Capture: the box closes after a task");
    d.querySelector("#capin") || (press("c"), await sleep(100)); press("Escape"); await sleep(100);
  },
  async today() {
    // (a) seven open tasks planned for today or with no day: the preview shows five of them and links to all tasks
    const open = [0, 1, 2, 3, 4, 5, 6].map((i) => fxTask(i, { day: i % 2 ? iso(0) : "" }));
    const t = await load("today", { tasks: open });
    const wt = t.d.body.textContent;
    check(t.d.querySelectorAll("#workprev .trow").length === 5 && /Show all 7 open tasks here/.test(wt) && /All 7 open tasks in Tasks/.test(wt) && !!t.d.querySelector('a[href="#tasks"]'), "Today: the work preview shows five, offers Show all 7 in place and links to all on Tasks", (wt.match(/Show all \d+ open tasks? here|No open tasks/) || [""])[0]);
    const all = t.d.querySelector('#workprev [data-act="work-all"]'); if (all) { all.click(); await sleep(50); }
    check(t.d.querySelectorAll("#workprev .trow").length === 7 && /Show fewer/.test(t.d.querySelector("#workprev").textContent), "Today: Show all opens the other two in place, and Show fewer takes them back", String(t.d.querySelectorAll("#workprev .trow").length));
    check(!t.d.querySelector("#ring, .ringwrap"), "Today: no decorative planned-task dial");
    // (b) every unfinished task is planned for a later day and some are done today: Today has nothing open, yet the tasks still exist (unfinished is not planned for today)
    const later = [0, 1, 2].map((i) => fxTask(10 + i, { day: iso(i + 1) })), doneToday = [0, 1].map((i) => fxTask(20 + i, { status: "done", day: iso(0), done_at: iso(0) }));
    const f = await load("today", { tasks: [...later, ...doneToday] });
    const wf = f.d.body.textContent;
    check(/No open tasks/.test(wf) && !/\d+ more tasks?/.test(wf) && !!f.d.querySelector('a[href="#tasks"]'), "Today: when every unfinished task is planned for a later day, Today says there are no open tasks", (wf.match(/\d+ more tasks?|No open tasks/) || [""])[0]);
    check(f.w.eval("LV.base.tasks.filter((x) => x.status !== 'done').length") === 3 && f.w.eval("LV.laterN") === 3 && f.w.eval("LV.base.tasks.length") === 5, "Today: those tasks still exist, counted as planned for a later day", "laterN " + f.w.eval("LV.laterN"));
    const s = await load("sources"); s.w.eval('ST.sview = "Updates"; show("sources")'); await sleep(300);
    click(s.w, s.d.querySelector("[data-pull]")); await sleep(500); check(posted(s.posts, "api/pull-fetch") && !posted(s.posts, "api/jobs"), "Sources: Fetch and preview starts the in-app fetch (and no AI job)");
  },
  async uiFixes() {   // the 2026-12-29 bug hunt, UI area: each block fails on the code before its fix
    const inTasks = (b) => (b.tasks || []);
    const lastTasksPost = (posts) => posts.filter((p) => p.url.includes("api/tasks")).pop();
    const key = (w, el, k, o = {}) => el.dispatchEvent(new w.KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...o }));
    // H6: the task list could not be read at load (503): say so, keep the add, send nothing from an empty list, save it once the list loads
    let failing = true;
    let f = await load("tasks", { fail: (u) => (failing && /api\/tasks/.test(u) ? 503 : 0), tasks: [fxTask(1, { day: iso(0) })] });
    await sleep(300);
    const warn = f.d.getElementById("loadwarn");
    check(!!warn && /could not be read/.test(warn.textContent), "H6: a failed task read leaves a banner that says so", warn && warn.textContent);
    check(!/No tasks yet/.test(f.d.body.textContent), "H6: a failed task read does not say there are no tasks");
    f.w.eval("LV.retryMs = 400");
    type(f.w, f.d.querySelector("#addin"), "Buy milk"); key(f.w, f.d.querySelector("#addin"), "Enter"); await sleep(1800);
    check(!f.posts.some((p) => p.url.includes("api/tasks")), "H6: nothing is sent while the list is unread", f.posts.length + " posts");
    failing = false; await sleep(3500);
    const lp = lastTasksPost(f.posts), titles = lp ? inTasks(lp.body).map((t) => t.title) : [];
    check(!!lp && titles.includes("Buy milk") && titles.includes("Fixture task 1"), "H6: once the list loads the add is saved on top of it", JSON.stringify(titles));
    check(!f.d.getElementById("loadwarn"), "H6: the banner goes when the list loads");
    // M28: Meetings and Growth say the data could not be read
    f = await load("meetings", { fail: (u) => (/api\/extra/.test(u) ? 500 : 0) });
    check(/could not be read/.test(f.d.body.textContent) && !/No regular meetings yet/.test(f.d.body.textContent), "M28: Meetings says its data could not be read, not 'No regular meetings'");
    f = await load("growth", { fail: (u) => (/api\/growth/.test(u) ? 500 : 0) });
    check(/could not be read/.test(f.d.body.textContent) && !/0 done, 0 in progress/.test(f.d.body.textContent), "M28: Growth says its data could not be read, not '0 done'");
    // M15: suggestions already dismissed or already on the list do not come back after a reload
    const sg = (id, title, extra = {}) => ({ id, title, why: "w", say: "", priority: "high", estimate: 0, ...extra });
    f = await load("tasks", { tasks: [fxTask(1, { day: iso(0) })], taskPatch: (b) => { b.dismissed = ["2026-12-29-1"]; b.suggestions = { date: iso(0), stale: false, items: [sg("2026-12-29-1", "Sugg dismissed"), sg("2026-12-29-2", "Sugg on list", { task_id: "fxt9" }), sg("2026-12-29-3", "Sugg open")] }; } });
    const tx = f.d.body.textContent;
    check(/Sugg open/.test(tx) && !/Sugg dismissed/.test(tx) && !/Sugg on list/.test(tx), "M15: dismissed and already-added suggestions stay gone after a reload", ["Sugg open", "Sugg dismissed", "Sugg on list"].filter((x) => tx.includes(x)).join(", ") + " shown");
    // M21: the details box is a field; only new text becomes a note, earlier notes stay and are never copied
    const noteTask = () => [fxTask(1, { day: iso(0), comments: [{ at: "2026-12-01", text: "First note" }] })];
    const editNote = async (opts, text) => {
      const s = await load("tasks", { tasks: noteTask(), ...opts }); const k = s.w.eval("allTasks().find(t=>t.t==='Fixture task 1').k");
      s.w.eval(`openTask(${k})`); await sleep(300); s.d.querySelector("#tf-n").value = text; s.w.eval("saveTask(document.querySelector('.tf'))"); await sleep(1800); return s;
    };
    let s2 = await editNote({}, "First note Second note"); let cm = (inTasks((lastTasksPost(s2.posts) || { body: {} }).body)[0] || {}).comments;
    check(JSON.stringify((cm || []).map((c) => c.text)) === '["First note","Second note"]', "M21: appended text is saved as one new note, the old note is not copied", JSON.stringify(cm));
    s2 = await editNote({}, "First"); cm = (inTasks((lastTasksPost(s2.posts) || { body: { tasks: noteTask() } }).body)[0] || {}).comments;
    check((cm || []).length === 1 && cm[0].text === "First note", "M21: shortening the box removes no note", JSON.stringify(cm));
    let n = 0; const keep = noteTask(); keep[0].comments.push({ at: "2026-12-29", text: "First note Second note" });   // what the server holds after an earlier save by the old code
    s2 = await editNote({ postReply: (u, b) => (u.includes("api/tasks") && ++n === 1 ? { ok: false, status: 409, json: async () => ({ error: "changed", rev: 99, tasks: keep, groups: [], dismissed: [] }) } : null) }, "First note Second note");
    cm = (inTasks((lastTasksPost(s2.posts) || { body: {} }).body)[0] || {}).comments;
    check(s2.posts.filter((p) => p.url.includes("api/tasks")).length >= 2 && (cm || []).length === 2, "M21: a save conflict does not add the note a second time", JSON.stringify(cm));
    // M24: the Edit task drawer and the ? sheet take focus and keep Tab inside
    const focusables = (el) => [...el.querySelectorAll("button,input,textarea,select,a[href],[tabindex]")].filter((x) => !x.disabled && !x.closest("[hidden]") && x.getAttribute("tabindex") !== "-1");
    const wrapCheck = (s, root, label) => {
      const fs = focusables(root); fs[fs.length - 1].focus(); const ev = new s.w.KeyboardEvent("keydown", { key: "Tab", bubbles: true, cancelable: true }); s.d.activeElement.dispatchEvent(ev);
      check(s.d.activeElement === fs[0], `${label}: Tab from the last control returns to the first`, s.d.activeElement.className + "/" + s.d.activeElement.tagName);
      const evs = new s.w.KeyboardEvent("keydown", { key: "Tab", shiftKey: true, bubbles: true, cancelable: true }); s.d.activeElement.dispatchEvent(evs);
      check(s.d.activeElement === fs[fs.length - 1], `${label}: Shift+Tab from the first control goes to the last`);
    };
    const s3 = await load("tasks", { tasks: [fxTask(1, { day: iso(0) })] }); const k1 = s3.w.eval("allTasks()[0].k");
    s3.w.eval(`openTask(${k1})`); await sleep(300);
    const dr = s3.d.querySelector(".drawer");
    check(!!dr && dr.contains(s3.d.activeElement) && dr.getAttribute("aria-modal") === "true", "M24: Edit task moves focus into the drawer and marks it modal", s3.d.activeElement && s3.d.activeElement.tagName);
    if (dr) wrapCheck(s3, dr, "M24 Edit task");
    key(s3.w, s3.d.body, "Escape"); await sleep(400);
    s3.w.eval("showKeys()"); await sleep(300);
    const ks = s3.d.querySelector(".keys");
    check(!!ks && ks.contains(s3.d.activeElement) && ks.getAttribute("aria-modal") === "true", "M24: the ? sheet moves focus into it and marks it modal");
    if (ks) wrapCheck(s3, ks, "M24 ? sheet");
    key(s3.w, s3.d.body, "Escape"); await sleep(400);
    // M25: the capture sheet keeps Tab inside
    s3.w.eval('UI.invoke("capture-open")'); await sleep(300);
    const cp = s3.d.querySelector(".capture");
    check(!!cp && cp.contains(s3.d.activeElement) && cp.getAttribute("aria-modal") === "true", "M25: Capture focuses its box and is marked modal");
    if (cp) wrapCheck(s3, cp, "M25 Capture");
    key(s3.w, s3.d.body, "Escape"); await sleep(400);
    // L32: closing the search box with Esc hands focus back to the button that opened it
    const fb = s3.d.getElementById("b-find"); fb.focus(); click(s3.w, fb); await sleep(300);
    check(!!s3.d.querySelector(".srch") && s3.d.querySelector(".srch").contains(s3.d.activeElement), "L32: the search box takes focus");
    key(s3.w, s3.d.getElementById("cmdq"), "Escape"); await sleep(400);
    check(s3.d.activeElement === fb, "L32: Esc on the search box returns focus to the search button", s3.d.activeElement && (s3.d.activeElement.id || s3.d.activeElement.tagName));
    // L26: with reduced motion on, the n shortcut scrolls without animation
    const r = await load("tasks", { reduced: true, tasks: [fxTask(1, { day: iso(0) })] }); let beh = null;
    r.w.HTMLElement.prototype.scrollIntoView = function (o) { beh = (o || {}).behavior; };
    r.d.body.focus(); key(r.w, r.d.body, "n"); await sleep(900);
    check(beh !== null && beh !== "smooth", "L26: the n shortcut does not scroll smoothly when reduced motion is on", String(beh));
  },
  async health() {
    const { w, d, posts } = await load("health");
    // the shadow focus ranking (improvement plan, Phase 2 step 6): a card beside the list; corrections only, nothing in the list changes
    const chip = await waitFor(d, "[data-act=focusrank-correct][data-kind=too_high]");
    check(!!chip && /Shadow ranking/.test(d.body.textContent) && /not your plan/.test(d.body.textContent), "Health: the Shadow ranking card says it is a trial, not your plan");
    check(["too_high", "too_low", "wrong_reason"].every((k) => d.querySelector(`[data-act=focusrank-correct][data-kind=${k}]`)), "Health: each ranked task offers Too high, Too low and Wrong reason");
    check(/is the real list and is unchanged/.test(d.body.textContent) && /not a measure of how likely the rank is to be right/.test(d.body.textContent), "Health: the card says the list is unchanged and what 'inputs known' means");
    const shown = () => d.querySelectorAll("[data-act=focusrank-correct][data-kind=too_high]").length;
    const top = shown(), more = d.querySelector("[data-act=focusrank-more]");
    check(top === 5 && !!more, "Health: the Focus ranking card shows the top 5 and offers the whole list", `${top} shown`);
    if (more) { click(w, more); await sleep(600); check(shown() > top, "Health: Show all reveals the rest of the ranked tasks, so one that ranks too low can be flagged", `${shown()} shown`); }
    const target = d.querySelector("[data-act=focusrank-correct][data-kind=too_high]");   // the card was redrawn by Show all: take the control that is on the page now
    if (target) {
      const id = target.dataset.id; click(w, target); await sleep(600);
      check(posted(posts, "api/focus-rank", (b) => b.action === "correct" && b.kind === "too_high" && b.task === id), "Health: Too high sends that correction for that task");
      check(!posted(posts, "api/tasks") && !posted(posts, "api/deadlines") && !posted(posts, "api/followups") && !posted(posts, "api/schedule"), "Health: a ranking correction changes no task, deadline, follow-up or meeting");
    }
  },
};
(async () => {
  const only = (process.argv.find((a) => a.startsWith("--only=")) || "").slice(7).split(",").filter(Boolean);   // --only=meetings,sources runs just those
  for (const [name, fn] of Object.entries(flows)) { if (only.length && !only.includes(name)) continue; try { await fn(); } catch (e) { check(false, `${name}: ran without throwing`, e.message); } }
  for (const [ok, n, i] of results) console.log((ok ? "ok   " : "FAIL ") + n + (i ? "  " + i : ""));
  console.log("errors:", JSON.stringify([...new Set(errors)].slice(0, 6)));
  process.exit(results.every((r) => r[0]) && !errors.length ? 0 : 1);
})();
