/* board-drag.js: the board's own area, and dragging a whole card to another lane (pointer events, no handle).
   The board is a fixed-height area that fills the window below the page header. Each lane keeps its header (name and count) in view and scrolls its own cards.
   A press on a card becomes a drag only after it moves about 5 px (mouse and pen) or is held about 250 ms without moving (touch), so a click still opens the
   card, text can still be selected and a finger can still scroll. A move is the same call as the card's ⋯ menu: setTaskStatus or reopenTask, with its saving,
   failure, retry and Undo. The same lane, Escape and a cancelled pointer change nothing. */
const BDRAG = { move: 5, hold: 250, slop: 8, edge: 56, speed: 14 };
let bPend = null;   // a press that may become a drag
let bLive = null;   // the drag in progress: { card, ghost, pid, ox, oy, to, x, y, raf }
const bFitted = new WeakSet();

/* Lane scroll positions survive a redraw: boardHtml saves them from the old board, the first look at the new board puts them back. */
function boardKeepScroll() { ST.bScroll = {}; $$("#board .bcol").forEach((c) => { const sc = c.querySelector(".bscroll"); if (sc) ST.bScroll[c.dataset.s] = sc.scrollTop; }); }
function boardFit(b) {   // the height is what is left of the window below the board's own top edge, measured at the top of the page
  const cols = b.querySelector(".bcols"); if (!cols) return;
  const top = cols.getBoundingClientRect().top + window.scrollY;
  const natural = window.innerHeight - top - 16, small = Math.max(280, window.innerHeight - 72);   // in a short window the board is at most what fits below the top bar once it is scrolled into view
  b.style.setProperty("--bh", Math.max(natural, Math.min(480, small)) + "px");
}
new MutationObserver(() => {
  const b = document.getElementById("board"); if (!b || bFitted.has(b)) return;
  bFitted.add(b); boardFit(b);
  $$(".bcol", b).forEach((c) => { const sc = c.querySelector(".bscroll"), y = (ST.bScroll || {})[c.dataset.s]; if (sc && y) sc.scrollTop = y; });
}).observe(document.body, { childList: true, subtree: true });
window.addEventListener("resize", () => { const b = document.getElementById("board"); if (b) boardFit(b); });

function dragMark(to) {
  const d = ST.bdrag, b = $("#board"); if (!d || !b) return;
  $$("#board .over").forEach((x) => x.classList.remove("over", "same"));
  if (to) $$(`#board [data-s="${to}"].bcol, #board [data-drop="${to}"]`).forEach((x) => x.classList.add("over", ...(to === d.from ? ["same"] : [])));
  const t = $("#bdest"); if (t) t.textContent = !to ? "Drop on a lane" : to === d.from ? `Already ${TLABEL[to]}: nothing changes` : `Move to ${TLABEL[to]}`;
}
const bTarget = (x, y) => {   // the lane (or dock target) under the pointer, even when a toast or another overlay is drawn over it
  for (const el of document.elementsFromPoint(x, y)) { const t = el.closest && el.closest("#board .bcol, #board .bdrop"); if (t) return t; }
  return null;
};
const bLane = (t) => (t ? t.dataset.s || t.dataset.drop : null);

function bCancelPend() { if (bPend) clearTimeout(bPend.t); bPend = null; }
function bBegin(x, y) {
  const p = bPend; if (!p) return; bCancelPend();
  if (ST.moving) { toast("Still saving the last change. Try again in a moment."); return; }   // one change at a time
  const card = p.card, r = card.getBoundingClientRect(), board = $("#board"); if (!board) return;
  ST.bdrag = { k: card.dataset.k !== undefined ? +card.dataset.k : null, id: card.dataset.id || null, from: card.closest(".bcol").dataset.s };
  const ghost = card.cloneNode(true); ghost.className = "bcard bghost"; ghost.removeAttribute("data-k"); ghost.removeAttribute("data-id"); ghost.setAttribute("aria-hidden", "true");
  ghost.querySelectorAll(".mvm").forEach((m) => m.remove()); ghost.querySelectorAll("[tabindex]").forEach((m) => m.removeAttribute("tabindex"));
  ghost.style.setProperty("--w", r.width + "px"); document.body.appendChild(ghost);
  card.classList.add("ph"); board.classList.add("drag-on"); document.body.classList.add("bdragging");
  bLive = { card, ghost, pid: p.id, ox: p.x - r.left, oy: p.y - r.top, to: null, x: p.x, y: p.y, raf: 0 };
  try { card.setPointerCapture(p.id); } catch (e) {}
  bMove(x === undefined ? p.x : x, y === undefined ? p.y : y);
}
function bEdge() {   // the lane under the pointer scrolls when the pointer nears its top or bottom edge; the page scrolls when the pointer nears the window's edge, so a lane below the fold stays reachable
  const d = bLive; if (!d) return; d.raf = 0;
  const t = bTarget(d.x, d.y), sc = t && t.classList.contains("bcol") ? t.querySelector(".bscroll") : null; let moved = false;
  const speed = (near) => BDRAG.speed * (1 - Math.max(0, near) / BDRAG.edge);
  const topbar = 56, wy = d.y - topbar, wd = window.innerHeight - d.y;   // distances to the top bar's edge and the window's bottom
  const cols = document.querySelector("#board .bcols"), br = cols ? cols.getBoundingClientRect() : null;
  const below = br && br.bottom > window.innerHeight + 2, above = br && br.top < topbar - 2;   // the page only scrolls when part of the board is out of view; a board that fits stays still under the pointer
  if (above && wy < BDRAG.edge && window.scrollY > 0) { window.scrollBy(0, -speed(wy)); moved = true; } else if (below && wd < BDRAG.edge && window.scrollY + window.innerHeight < document.documentElement.scrollHeight - 1) { window.scrollBy(0, speed(wd)); moved = true; }
  if (sc && !moved) {
    const r = sc.getBoundingClientRect(), up = d.y - r.top, down = r.bottom - d.y; let v = 0;
    if (up < BDRAG.edge) v = -speed(up); else if (down < BDRAG.edge) v = speed(down);
    if (v) { sc.scrollTop += v; moved = true; }
  }
  if (moved) d.raf = requestAnimationFrame(bEdge);
}
function bMove(x, y) {
  const d = bLive; if (!d) return; d.x = x; d.y = y;
  d.ghost.style.transform = `translate(${Math.round(x - d.ox)}px, ${Math.round(y - d.oy)}px) scale(1.02)`;
  d.to = bLane(bTarget(x, y)); dragMark(d.to);
  if (!d.raf) d.raf = requestAnimationFrame(bEdge);
}
function bFinish(commit) {
  const d = bLive; if (!d) return; bLive = null; cancelAnimationFrame(d.raf);
  const st = ST.bdrag; ST.bdrag = null;
  d.ghost.remove(); d.card.classList.remove("ph"); document.body.classList.remove("bdragging");
  try { d.card.releasePointerCapture(d.pid); } catch (e) {}
  $$("#board .over").forEach((x) => x.classList.remove("over", "same")); const b = $("#board"); if (b) b.classList.remove("drag-on");
  const stop = (ev) => { ev.stopPropagation(); ev.preventDefault(); };   // the release is not a click on the card
  document.addEventListener("click", stop, { capture: true, once: true }); setTimeout(() => document.removeEventListener("click", stop, true), 0);
  if (!commit || !d.to || !st || d.to === st.from) return;
  if (st.k !== null) setTaskStatus(st.k, d.to); else reopenTask(st.id, d.to);
}

document.addEventListener("pointerdown", (e) => {
  if (e.button > 0 || bLive || bPend) return;
  const card = e.target.closest && e.target.closest("#board .bcard"); if (!card || e.target.closest("button, a, input, select, textarea, summary, .mvm")) return;
  bPend = { card, id: e.pointerId, x: e.clientX, y: e.clientY, touch: e.pointerType === "touch", t: 0 };
  if (bPend.touch) bPend.t = setTimeout(() => bBegin(), BDRAG.hold);   // a long press; moving first means the person is scrolling
});
document.addEventListener("pointermove", (e) => {
  if (bLive) { if (e.pointerId === bLive.pid) bMove(e.clientX, e.clientY); return; }
  if (!bPend || e.pointerId !== bPend.id) return;
  const d = Math.hypot(e.clientX - bPend.x, e.clientY - bPend.y);
  if (bPend.touch) { if (d > BDRAG.slop) bCancelPend(); return; }
  if (d >= BDRAG.move) bBegin(e.clientX, e.clientY);
});
document.addEventListener("pointerup", (e) => { if (bLive && e.pointerId === bLive.pid) { bMove(e.clientX, e.clientY); bFinish(true); } else if (bPend && e.pointerId === bPend.id) bCancelPend(); });
document.addEventListener("pointercancel", (e) => { if (bLive && e.pointerId === bLive.pid) bFinish(false); else if (bPend && e.pointerId === bPend.id) bCancelPend(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape" && bLive) { e.stopPropagation(); bFinish(false); } }, true);
document.addEventListener("touchmove", (e) => { if (bLive && e.cancelable) e.preventDefault(); }, { passive: false });
document.addEventListener("selectstart", (e) => { if (bLive || (bPend && bPend.touch)) e.preventDefault(); });   // a mouse press that has not moved far enough yet may still select text (a double-click selects a word)
document.addEventListener("contextmenu", (e) => { if ((bLive || bPend) && e.target.closest && e.target.closest("#board")) e.preventDefault(); });

/* The move menu opens beside its ⋯ button and is not clipped by the lane's scroll. It closes when the page or its lane really scrolls; a scroll event
   with no movement (the browser also sends one when a button is focused) leaves it open. */
let bMenuAt = null;
const bPos = (d) => { const sc = d.closest(".bscroll"); return [window.scrollY, sc ? sc.scrollTop : 0]; };
document.addEventListener("click", (e) => { const s = e.target.closest && e.target.closest("#board .mvs"); if (s) bMenuAt = bPos(s.parentElement); }, true);   // the baseline is taken before the menu opens
document.addEventListener("toggle", (e) => {
  const d = e.target; if (!d.matches || !d.matches("#board .mvm") || !d.open) return;
  const r = d.querySelector("summary").getBoundingClientRect(), l = d.querySelector(".mvl"), w = l.offsetWidth, h = l.offsetHeight;
  l.style.left = Math.round(Math.min(Math.max(8, r.right - w), window.innerWidth - w - 8)) + "px";
  l.style.top = Math.round(r.bottom + 4 + h > window.innerHeight - 8 ? Math.max(8, r.top - h - 4) : r.bottom + 4) + "px";
  bMenuAt = bPos(d);
}, true);
document.addEventListener("scroll", () => $$("#board .mvm[open]").forEach((d) => { const now = bPos(d); if (!bMenuAt || Math.abs(now[0] - bMenuAt[0]) > 1 || Math.abs(now[1] - bMenuAt[1]) > 1) d.open = false; }), true);
