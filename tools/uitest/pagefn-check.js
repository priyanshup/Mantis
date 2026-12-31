// What each content page type does once its scripts have run. usage: node pagefn-check.js [base] [type ...]   (no type = all)
const { JSDOM, VirtualConsole } = require("jsdom");
const base = process.argv[2] && process.argv[2].startsWith("http") ? process.argv[2] : "http://localhost:8000/";
const only = process.argv.slice(2).filter((a) => !a.startsWith("http"));
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const errors = [];
async function open(path) {
  const vc = new VirtualConsole(); vc.on("jsdomError", (e) => { if (!/Not implemented: navigation/.test(e.message)) errors.push(path + ": " + String(e.message).split("\n")[0]); });   // jsdom cannot navigate: a page reloading itself after a rebuild is not a fault vc.on("error", (...a) => errors.push(path + ": console.error " + a.join(" ").slice(0, 160)));
  const dom = await JSDOM.fromURL(new URL(path, base).href, { runScripts: "dangerously", resources: "usable", pretendToBeVisual: true, virtualConsole: vc,
    beforeParse(w) { w.fetch = (u, o) => fetch(new URL(u, w.location.href).href, o); w.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} });
      w.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }; w.scrollTo = () => {}; w.CSS = { escape: String }; w.HTMLElement.prototype.scrollIntoView = () => {}; } });
  await sleep(1500); return dom.window;
}
// The page a type check opens: the named one when this site has it, otherwise the first page of that folder listed in search.json, so the
// check runs on any data (a test copy has other page names). No page of that kind at all is reported as SKIP, never as a pass.
async function pick(folder, preferred) {
  const ok = async (p) => { try { const r = await fetch(new URL(p, base).href); await r.arrayBuffer(); return r.ok; } catch (e) { return false; } };
  if (await ok(`${folder}/${preferred}`)) return `${folder}/${preferred}`;
  let list = []; try { list = await (await fetch(new URL("search.json", base).href)).json(); } catch (e) {}
  for (const x of Array.isArray(list) ? list : []) if (String(x.u || "").startsWith(folder + "/") && (await ok(x.u))) return x.u;
  throw Object.assign(new Error(`no ${folder} page in this site`), { skip: true });
}
const click = (w, el) => el && el.dispatchEvent(new w.MouseEvent("click", { bubbles: true, cancelable: true }));
const results = [], skipped = [];
const check = (name, ok, info = "") => results.push([ok, name, info]);
const types = {
  async changes() { const w = await open("changes.html"), d = w.document; check("changes: the What's new feed fills", d.querySelectorAll("#ev-feed > *").length > 0, d.querySelectorAll("#ev-feed > *").length + " items"); },
  async library() { const w = await open("library.html"), d = w.document; const chips = d.querySelectorAll("#f-lib button"); check("library: filter chips exist and respond", chips.length > 0, chips.length + " chips"); click(w, chips[chips.length - 1]); await sleep(150); },
  async work() { const w = await open("work.html"), d = w.document; const n = d.querySelectorAll("#board *, #list *").length; check("work: the board draws its cards", n > 20, n + " elements"); click(w, d.querySelector("#view [data-v=list]")); await sleep(200); check("work: the list view draws rows", d.querySelectorAll("#list tr").length > 0, d.querySelectorAll("#list tr").length + " rows"); },
  async document() { const w = await open(await pick("pages", "promotions-user-journey.html")), d = w.document; const b = d.querySelector(".edit-btn"); check("document: Edit button present", !!b); click(w, b); await sleep(300); check("document: Edit opens the editor", !!d.querySelector(".ed-toolbar, .ed-body, [contenteditable]"), ""); },
  async topic() { const w = await open(await pick("topics", "devops-and-ci.html")), d = w.document; const tabs = d.querySelectorAll(".tabs a, .tabs button"); check("topic: tabs present", tabs.length > 1, tabs.length + " tabs"); click(w, tabs[1]); await sleep(200); check("topic: a tab switches", !!d.querySelector(".tabs .on, .tabs [aria-selected=true]")); },
  async documentEditor() {   // L24, L25: a refusal from the server is said as it was; one click saves once
    const chk = (ok, name, info) => check(name, ok, info);
    const run = async (reply) => {
      const w = await open(await pick("pages", "promotions-user-journey.html")), d = w.document, posts = []; d.execCommand = () => true;
      w.fetch = (u, o) => { if (o && o.method === "POST" && String(u).includes("api/edits")) { posts.push(JSON.parse(o.body)); return reply(); } return Promise.resolve({ ok: true, status: 200, json: async () => ({}) }); };
      click(w, d.querySelector(".edit-btn")); await sleep(500);
      const ed = d.querySelector(".editor"); if (!ed) return { w, d, posts, none: true };
      ed.insertAdjacentHTML("beforeend", "<p>A test line added by the check.</p>"); ed.dispatchEvent(new w.Event("input", { bubbles: true }));
      click(w, d.querySelector(".ed-review")); await sleep(300); return { w, d, posts };
    };
    let r = await run(() => Promise.resolve({ ok: false, status: 400, json: async () => ({ error: "invalid edit: test refusal" }) }));
    if (r.none) { chk("documentEditor: the editor opens", false); return; }
    click(r.w, r.d.querySelector(".m-save")); await sleep(500);
    const t = r.d.body.textContent;
    chk(/test refusal/.test(t) && !/isn't running/.test(t), "L24: a refusal from the server is shown as the server said it, not as 'server isn't running'");
    chk(!!r.d.querySelector(".m-save") && !r.d.querySelector(".m-save").disabled, "L24: after a refusal the review stays open and Save can be tried again");
    r = await run(() => new Promise((go) => setTimeout(() => go({ ok: true, status: 200, json: async () => ({ saved: true }) }), 400)));
    const b = r.d.querySelector(".m-save"); click(r.w, b); await sleep(60); click(r.w, b); await sleep(900);
    chk(r.posts.length === 1, "L25: two clicks on Save to inbox send one edit", r.posts.length + " posts");
  },
  async feature() { const w = await open(await pick("features", "promotions.html")), d = w.document; const tabs = d.querySelectorAll(".tabs a, .tabs button"); check("feature: tabs present", tabs.length > 1, tabs.length + " tabs"); click(w, tabs[1]); await sleep(200);
    check("feature: card tasks block loads", d.querySelector("#card-tasks") !== null, ""); check("feature: Edit button present", !!d.querySelector(".edit-btn"));
    const menu = d.querySelector(".ph-acts details.pop"), panel = menu && menu.querySelector(".pop-b");
    if (!panel) { check("feature: more menu exists", false); return; }
    panel.getBoundingClientRect = () => ({ right: 1100 });
    Object.defineProperty(d.documentElement, "clientWidth", { configurable: true, value: 1000 });
    menu.open = true; await sleep(50);
    check("feature: more menu shifts inside the right edge", panel.style.left === "-108px", panel.style.left);
    Object.defineProperty(d.documentElement, "clientWidth", { configurable: true, value: 1200 });
    w.dispatchEvent(new w.Event("resize"));
    check("feature: more menu realigns when space returns", panel.style.left === "", panel.style.left);
  },
  async people() { const w = await open("people.html"), d = w.document; click(w, d.querySelector(".person .pr-head")); await sleep(600); check("people: clicking a name opens that person", !!d.querySelector(".dr-name"), (d.querySelector(".dr-name") || {}).textContent || "no panel");
    check("people: the panel shows follow-ups, meetings and profile", ["Open follow-ups", "Meetings", "Profile"].every((t) => d.body.textContent.includes(t)), "sections"); },
};
(async () => {
  for (const [name, fn] of Object.entries(types)) if (!only.length || only.includes(name)) { try { await fn(); } catch (e) { if (e.skip) skipped.push(name + ": " + e.message); else check(name + ": ran without throwing", false, e.message); } }
  for (const [ok, n, i] of results) console.log((ok ? "ok   " : "FAIL ") + n + (i ? "  " + i : ""));
  for (const s of skipped) console.log("SKIP " + s + " (not checked)");
  console.log("errors:", JSON.stringify([...new Set(errors)].slice(0, 6)));
  process.exit(results.every((r) => r[0]) && !errors.length ? 0 : 1);
})();
