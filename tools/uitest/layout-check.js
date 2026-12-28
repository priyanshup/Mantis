// node layout-check.js [base-url]   (default http://localhost:8000/, like the other checks here; a disposable server on another port works the same)
// Prints whether Today shows "Waiting on others", which widget leads Sources and which tabs the navigation shows (use after editing layout.json).
// Exit 0 with "errors": [] when all three were found; exit 1 when the app did not draw or one of them is missing; exit 2 when the site cannot be reached.
const { JSDOM } = require("jsdom");
const base = process.argv[2] && process.argv[2].startsWith("http") ? process.argv[2] : "http://localhost:8000/";
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const done = (out, code) => { console.log(JSON.stringify(out)); process.exit(code); };
const why = (e) => (e && (e.message || e.code || (e.errors && e.errors[0] && (e.errors[0].code || e.errors[0].message)))) || String(e);   // a refused connection has an empty message

(async () => {
  const errors = [];
  let dom;
  try {
    dom = await JSDOM.fromURL(base, { runScripts: "dangerously", resources: "usable", pretendToBeVisual: true,
      beforeParse(w) { w.fetch = (u, o) => fetch(new URL(u, base).href, o); w.matchMedia = () => ({ matches: false, addListener() {}, removeListener() {}, addEventListener() {}, removeEventListener() {} }); w.IntersectionObserver = class { observe() {} unobserve() {} disconnect() {} }; w.ResizeObserver = class { observe() {} unobserve() {} disconnect() {} }; w.scrollTo = () => {}; } });
  } catch (e) {
    return done({ base, errors: [`cannot load ${base}: ${why(e)}. Start the site, or pass the address of the one that runs.`] }, 2);
  }
  const w = dom.window, d = w.document;
  for (let i = 0; i < 60 && !w.__appReady; i++) await sleep(250);   // wait for the app to draw, not a fixed time
  if (!w.__appReady) return done({ base, errors: ["the app did not finish drawing within 15 s"] }, 1);
  await sleep(300);
  const heads = () => [...d.querySelectorAll("#main h2")].map((h) => h.textContent.trim());
  const todayHasWaiting = heads().some((t) => t.startsWith("Waiting on others"));
  const title = () => { const h = d.querySelector("#main h1"); return h ? h.textContent.trim() : ""; };
  const todayTitle = title();
  w.location.hash = "#sources"; w.dispatchEvent(new w.HashChangeEvent("hashchange"));
  let lead = null;
  for (let i = 0; i < 20 && !lead; i++) {   // a column screen has .col wrappers; a flat one (layout.json "flat": true) puts its cards straight in the screen
    await sleep(150);
    if (title() === todayTitle) continue;   // Today is still on screen: reading now would report Today's first card as Sources'
    const box = d.querySelector("#main .col") || d.querySelector("#main .screen > .card, #main .screen > section, #main .card");
    lead = box && (box.matches("h2") ? box : box.querySelector("h2"));
  }
  const sourcesFirstWidget = lead ? lead.textContent.trim() : null;
  if (!sourcesFirstWidget) errors.push("Sources drew no widget with a heading");
  const tabs = [...d.querySelectorAll("#nav [data-t]")].map((b) => b.dataset.t);
  if (!tabs.length) errors.push("the navigation shows no tabs");
  done({ base, todayHasWaiting, sourcesFirstWidget, tabs, errors }, errors.length ? 1 : 0);
})().catch((e) => done({ base, errors: [`layout check failed: ${why(e)}`] }, 1));
