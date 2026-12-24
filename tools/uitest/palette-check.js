// The search box on content pages (site_assets/pages/js/palette.js) never starts a paid Ask by accident: node palette-check.js
// Loads palette.js in jsdom with its three dependencies stubbed and a fixed search index. No server needed; startJob is a spy, nothing is sent.
// The fault it guards (2026-12-23 review): with no match the Ask row was selected, so Enter on a typo ran a model.
const fs = require("fs");
const path = require("path");
let JSDOM;
try { ({ JSDOM } = require("jsdom")); } catch (e) { console.error("jsdom is missing: cd tools/uitest && npm install"); process.exit(1); }

const src = fs.readFileSync(path.join(__dirname, "..", "site_assets", "pages", "js", "palette.js"), "utf8");
const INDEX = [{ t: "Pricing engine", k: "Feature", u: "features/pricing.html", x: "how prices are set" },
               { t: "Price list import", k: "Document", u: "library/doc-1.html", x: "a pricing spreadsheet" }];

async function page() {
  const dom = new JSDOM(`<body><button id="kbar"></button><div id="palette" hidden><input id="gsearch" data-base=""><div id="gresults"></div></div></body>`,
                        { runScripts: "outside-only", pretendToBeVisual: true });
  const w = dom.window, d = w.document, jobs = [];
  w.Element.prototype.scrollIntoView = () => {};
  w.fetch = () => Promise.resolve({ json: () => Promise.resolve(INDEX) });
  const $ = (s, el = d) => el.querySelector(s), $$ = (s, el = d) => [...el.querySelectorAll(s)];
  const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  const bus = { on() {}, emit() {} };
  w.Mantis = { define: (name, deps, fn) => fn({ $, esc, $$, toast: () => {}, bus }, { X: {}, briefLinks: () => "", xOn: false, loadX: () => Promise.resolve() },
                                              { startJob: (...a) => jobs.push(a) }) };
  w.eval(src);
  d.addEventListener("click", (e) => { if (e.target.closest("a")) e.preventDefault(); });   // jsdom does not navigate; a result click is enough
  return { w, d, jobs };
}

const settle = () => new Promise((r) => setTimeout(r, 30));
async function typeIn(p, text) {
  const gs = p.d.querySelector("#gsearch");
  p.d.querySelector("#kbar").click(); await settle();
  gs.value = text; gs.dispatchEvent(new p.w.Event("input", { bubbles: true })); await settle();
  return gs;
}
const key = (p, el, k, o = {}) => el.dispatchEvent(new p.w.KeyboardEvent("keydown", { key: k, bubbles: true, cancelable: true, ...o }));

let bad = 0;
const check = (ok, name, detail = "") => { if (!ok) bad++; console.log(`${ok ? "ok  " : "FAIL"} ${name}${!ok && detail ? "\n  " + detail : ""}`); };

(async () => {
  let p = await page();
  let gs = await typeIn(p, "zebra crossing rules");
  check(!!p.d.querySelector(".gr-ask") && /Nothing found/.test(p.d.querySelector("#gresults").textContent), "no match: the Ask row is offered");
  check(!p.d.querySelector(".gr-ask.on"), "no match: the Ask row is not selected");
  key(p, gs, "Enter");
  check(p.jobs.length === 0, "no match: Enter starts nothing", JSON.stringify(p.jobs));
  check(/paid call/.test(p.d.querySelector(".gr-ask").textContent), "the Ask row says it is a paid call");
  check(!/does not ask a model/.test(p.d.querySelector("#gresults").textContent), "the footer no longer says the box never asks a model");
  key(p, gs, "Enter", { ctrlKey: true });
  check(p.jobs.length === 1 && p.jobs[0][0] === "ask" && p.jobs[0][1] === "zebra crossing rules", "Ctrl+Enter asks, once, with the typed words", JSON.stringify(p.jobs));

  p = await page();
  gs = await typeIn(p, "pricing");
  const first = p.d.querySelector(".gr.on");
  check(!!first && !first.classList.contains("gr-ask") && /Pricing engine/.test(first.textContent), "a match: the first result is selected, not the Ask row", first ? first.textContent : "none");
  key(p, gs, "ArrowUp"); key(p, gs, "ArrowUp");
  check(!p.d.querySelector(".gr-ask.on"), "the arrow keys never land on the Ask row");
  key(p, gs, "Enter");
  check(p.jobs.length === 0, "a match: Enter opens the result and asks nothing", JSON.stringify(p.jobs));

  p = await page();
  await typeIn(p, "who owns pricing");
  p.d.querySelector(".gr-ask").click(); await settle();
  check(p.jobs.length === 1 && p.jobs[0][0] === "ask", "a click on the Ask row asks", JSON.stringify(p.jobs));

  console.log(bad ? `${bad} check(s) failed` : "palette: all checks passed, errors: []");   // tools/guard.py reads "errors: []" as a pass
  process.exit(bad ? 1 : 0);
})();
