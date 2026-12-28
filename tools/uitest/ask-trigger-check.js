// Ctrl K never starts a paid Ask on its own: node ask-trigger-check.js (jsdom, no server, nothing sent).
// palette-check.js covers the content pages' search box when the owner types there. This covers the two other ways in:
//  1. the app's Ctrl K (site_assets/app/behaviour-tasks-palette.js): Enter, Ctrl+Enter and the Ask button only hand the question over
//     (sessionStorage, then Library); no request to api/jobs is ever made from it;
//  2. the hand-off arriving on a content page (site_assets/pages/js/palette.js): the box opens with the question typed and nothing
//     started; Enter there still opens a result or does nothing, and only a click on the Ask row or Ctrl+Enter starts the job.
const fs = require("fs");
const path = require("path");
let JSDOM, VirtualConsole;
try { ({ JSDOM, VirtualConsole } = require("jsdom")); } catch (e) { console.error("jsdom is missing: cd tools/uitest && npm install"); process.exit(1); }

const ASSETS = path.join(__dirname, "..", "site_assets");
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const settle = () => new Promise((r) => setTimeout(r, 30));
let bad = 0;
const check = (ok, name, detail = "") => { if (!ok) bad++; console.log(`${ok ? "ok  " : "FAIL"} ${name}${!ok && detail ? "\n  " + detail : ""}`); };
const quiet = () => { const vc = new VirtualConsole(); vc.on("jsdomError", (e) => { if (!/navigation/i.test(String(e && e.message))) console.error(e); }); return vc; };

// ---- 1. the app's command palette: only its own section of the file, with the globals it reads stubbed
function appPalette() {
  const src = fs.readFileSync(path.join(ASSETS, "app", "behaviour-tasks-palette.js"), "utf8");
  const start = src.indexOf("/* command palette"), end = src.indexOf('$("#b-find").onclick=search;');
  if (start < 0 || end < 0) throw new Error("the command palette section was not found in behaviour-tasks-palette.js");
  const dom = new JSDOM(`<body><button id="b-find"></button><div id="layer"></div></body>`, { runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost:8100/app.html", virtualConsole: quiet() });
  const w = dom.window, d = w.document, posts = [];
  w.Element.prototype.scrollIntoView = () => {};
  w.fetch = (url, opt = {}) => { if ((opt.method || "GET").toUpperCase() !== "GET" || /api\/jobs/.test(String(url))) posts.push([String(url), opt.method || "GET"]);
                                 return Promise.resolve({ ok: true, json: () => Promise.resolve([{ t: "Widget import notes", k: "Knowledge doc", u: "library/w.html", x: "widget import" }]) }); };
  Object.assign(w, { esc, toast: () => {}, go: () => {}, showKeys: () => {}, openTask: () => {}, fassoc: () => "", statusOf: () => "open",
                     ST: {}, QF: {}, UI: { navItems: () => [{ id: "today", label: "Today" }], cardUrl: (s) => s + ".html", invoke: () => {} },
                     FEATS: [{ title: "Widget pricing", slug: "widget-pricing", stage: "build" }], STAGES: { build: "Build" }, QALL: [], PEOPLE: [], MEET: [],
                     TLABEL: { open: "Open" }, FILT: [], RECENT: [], allTasks: () => [] });
  w.eval(`const $=(s,el=document)=>el.querySelector(s), $$=(s,el=document)=>[...el.querySelectorAll(s)], layer=document.getElementById("layer"), close=()=>{ layer.innerHTML=""; };\n`
         + src.slice(start, end) + '\n$("#b-find").onclick=search;');
  return { w, d, posts };
}
const key = (w, el, k, o = {}) => el.dispatchEvent(new w.KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...o }));
const type = async (w, el, text) => { el.value = text; el.dispatchEvent(new w.Event("input", { bubbles: true })); await settle(); };

// ---- 2. the content pages' search box, with a question already handed over
function pagesPalette(draft) {
  const src = fs.readFileSync(path.join(ASSETS, "pages", "js", "palette.js"), "utf8");
  const dom = new JSDOM(`<body><button id="kbar"></button><div id="palette" hidden><input id="gsearch" data-base=""><div id="gresults"></div></div></body>`,
                        { runScripts: "outside-only", pretendToBeVisual: true, url: "http://localhost:8100/library.html", virtualConsole: quiet() });
  const w = dom.window, d = w.document, jobs = [];
  w.Element.prototype.scrollIntoView = () => {};
  w.fetch = () => Promise.resolve({ json: () => Promise.resolve([{ t: "Widget pricing", k: "Feature", u: "features/widget-pricing.html", x: "how widget prices are set" }]) });
  if (draft !== undefined) w.sessionStorage.setItem("mantis-ask-draft", draft);
  const $ = (s, el = d) => el.querySelector(s), $$ = (s, el = d) => [...el.querySelectorAll(s)];
  w.Mantis = { define: (name, deps, fn) => fn({ $, esc, $$, toast: () => {}, bus: { on() {}, emit() {} } }, { X: {}, briefLinks: () => "", xOn: false, loadX: () => Promise.resolve() },
                                              { startJob: (...a) => jobs.push(a) }) };
  w.eval(src);
  d.addEventListener("click", (e) => { if (e.target.closest("a")) e.preventDefault(); });
  return { w, d, jobs };
}

(async () => {
  // 1. app palette
  let a = appPalette();
  a.d.querySelector("#b-find").click(); await settle();
  let inp = a.d.querySelector("#cmdq");
  check(!!inp, "the app's Ctrl K opens its search box");
  await type(a.w, inp, "zebra crossing rules");
  check(!!a.d.querySelector("[data-askhand]"), "no match: the Ask button is offered");
  check(/paid model call/.test(a.d.querySelector("#cmdl").textContent), "the Ask button says it is a paid call");
  key(a.w, inp, "Enter");
  check(a.posts.length === 0 && a.w.sessionStorage.getItem("mantis-ask-draft") === null, "no match: Enter neither asks nor hands over", JSON.stringify(a.posts));
  key(a.w, inp, "ArrowDown"); key(a.w, inp, "ArrowDown"); key(a.w, inp, "Enter");
  check(a.posts.length === 0, "the arrows and Enter never reach the Ask button", JSON.stringify(a.posts));
  key(a.w, inp, "Enter", { ctrlKey: true }); await settle();
  check(a.posts.length === 0, "Ctrl+Enter sends no request to the server", JSON.stringify(a.posts));
  check(a.w.sessionStorage.getItem("mantis-ask-draft") === "zebra crossing rules", "Ctrl+Enter only hands the question over to Library", String(a.w.sessionStorage.getItem("mantis-ask-draft")));

  a = appPalette();
  a.d.querySelector("#b-find").click(); await settle();
  inp = a.d.querySelector("#cmdq");
  await type(a.w, inp, "widget");
  const sel = a.d.querySelector("#cmdl .sel");
  check(!!sel && /Widget/.test(sel.textContent) && !sel.closest(".ask"), "a match: the first result is selected, not the Ask button", sel ? sel.textContent : "none");
  key(a.w, inp, "Enter"); await settle();
  check(a.posts.length === 0 && a.w.sessionStorage.getItem("mantis-ask-draft") === null, "a match: Enter opens the result and asks nothing", JSON.stringify(a.posts));
  a.d.querySelector("#b-find").click(); await settle();
  inp = a.d.querySelector("#cmdq");
  await type(a.w, inp, "who owns widget pricing");
  a.d.querySelector("[data-askhand]").click(); await settle();
  check(a.posts.length === 0 && a.w.sessionStorage.getItem("mantis-ask-draft") === "who owns widget pricing", "a click on Ask hands over and sends nothing", JSON.stringify(a.posts));

  // 2. the hand-off arriving on Library
  let p = pagesPalette("who owns widget pricing"); await settle();
  const gs = p.d.querySelector("#gsearch");
  check(!p.d.querySelector("#palette").hidden && gs.value === "who owns widget pricing", "the handed-over question opens the search box, typed");
  check(p.jobs.length === 0, "arriving with a question starts nothing", JSON.stringify(p.jobs));
  check(p.w.sessionStorage.getItem("mantis-ask-draft") === null, "the hand-off is read once (a reload does not bring it back)");
  check(!!p.d.querySelector(".gr-ask") && !p.d.querySelector(".gr-ask.on"), "the Ask row is shown and not selected");
  key(p.w, gs, "Enter"); await settle();
  check(p.jobs.length === 0, "Enter after the hand-off asks nothing", JSON.stringify(p.jobs));
  p = pagesPalette("who owns widget pricing"); await settle();
  key(p.w, p.d.querySelector("#gsearch"), "Enter", { ctrlKey: true }); await settle();
  check(p.jobs.length === 1 && p.jobs[0][0] === "ask" && p.jobs[0][1] === "who owns widget pricing", "Ctrl+Enter there asks once, with the handed-over words", JSON.stringify(p.jobs));
  p = pagesPalette(); await settle();
  check(p.d.querySelector("#palette").hidden && p.jobs.length === 0, "no hand-off: the box stays closed and nothing starts");
  p.d.dispatchEvent(new p.w.KeyboardEvent("keydown", { key: "k", ctrlKey: true, bubbles: true, cancelable: true })); await settle();
  check(!p.d.querySelector("#palette").hidden && p.jobs.length === 0, "Ctrl K opens the box and starts nothing");

  console.log(bad ? `${bad} check(s) failed` : "ask trigger: all checks passed, errors: []");
  process.exit(bad ? 1 : 0);
})().catch((e) => { console.error(e); process.exit(1); });
