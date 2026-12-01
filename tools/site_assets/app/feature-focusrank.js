/* feature-focusrank.js: the "Focus ranking" card on Today (the shadow trial, tools/focus_rank.py). It shows what the ranking would put first and why, and takes
   three corrections per task: Too high, Too low, Wrong reason. It changes nothing in the Today list: no task, no deadline, no order. The server holds the
   corrections (POST api/focus-rank); this file only asks it to change and redraws. Pressing a correction again takes it back, and each one has an Undo. */
const FR_KIND = { too_high: "Too high", too_low: "Too low", wrong_reason: "Wrong reason" };
let FR_OPEN = false;   // the trial list starts folded; kept here so a correction or a refresh does not fold it shut
let FR_ALL = false;   // whether the whole ranked list is open; kept here so a correction does not fold it shut
const FR_TOP = 5;
const FR_HELP = { too_high: "This should rank lower", too_low: "This should rank higher", wrong_reason: "The rank is fine; the reason shown is not" };
const focusRankData = () => (window.__LIVE.extra || {}).focus_rank || {};

function focusRankInner() {
  const F = focusRankData(), t = F.trial || {};
  const hint = !t.running ? "Not started" : t.over ? "Trial over: your decision" : `Day ${t.day} of 14`;
  const head = UI.cardHead("Shadow ranking", { hint: `${hint} · a trial, not your plan` });
  if (F.error) return head + `<p class="muted">The ranking could not be read: ${esc(F.error)}</p>`;
  const all = F.rows || [];
  if (!all.length) return head + `<p class="muted">No open tasks to rank.</p>`;
  const rows = FR_ALL ? all : all.slice(0, FR_TOP);
  const more = all.length > FR_TOP ? `<button class="lnk" type="button" data-act="focusrank-more">${FR_ALL ? "Show the top " + FR_TOP + " only" : "Show all " + all.length + " ranked tasks"}</button> · ` : "";
  const note = `<p class="muted u-mb10"><span class="shadow-tag">Trial</span>This is what the ranking would put first. Your plan on the left is the real list and is unchanged. Tell me where this is wrong. "Inputs known" counts what was available for a task; it is not a measure of how likely the rank is to be right.</p>`;
  const list = rows.map((r) => `<li><span class="t"><b>${r.rank}.</b> ${esc(r.title)}<small>${esc(r.reason)} · ${esc(r.label)} · on your list: ${r.today_position}</small>
    <span class="pills u-mt8">${(F.kinds || []).map((k) => { const on = r.corrections.some((c) => c.kind === k);
      return `<button class="chip sel ${on ? "on" : ""}" type="button" data-act="focusrank-correct" data-id="${esc(r.id)}" data-kind="${esc(k)}" aria-pressed="${on}" title="${esc(FR_HELP[k] || "")}">${esc(FR_KIND[k] || k)}</button>`; }).join("")}</span></span></li>`).join("");
  return head + `<details class="hdet" data-frd${FR_OPEN ? " open" : ""}><summary>Show what the trial would put first (${all.length} ranked)</summary>` + note + `<ul class="rows">${list}</ul><p class="muted u-mt12">${more}${F.corrections || 0} correction${F.corrections === 1 ? "" : "s"} so far · <a class="lnk" href="pages/focus-shadow.html">As a page</a></p></details>`;
}

document.addEventListener("toggle", (e) => { if (e.target && e.target.matches && e.target.matches("[data-frd]")) FR_OPEN = e.target.open; }, true);
(() => {
  const post = (body) => Api.post("api/focus-rank", body);
  const redraw = () => Live.refresh(["extra"]);
  const row = (id) => (focusRankData().rows || []).find((r) => r.id === id);

  UI.action("focusrank-more", () => { FR_ALL = !FR_ALL; return Live.refresh(["extra"], { extra: window.__LIVE.extra }); });   // redraw from what is already loaded

  UI.action("focusrank-correct", async (el) => {
    const r = row(el.dataset.id), kind = el.dataset.kind, label = (FR_KIND[kind] || kind).toLowerCase();
    if (!r) return;
    try {
      const there = r.corrections.find((c) => c.kind === kind);
      if (there) {   // pressed again: take it back
        await post({ action: "undo", id: there.id });
        await redraw(); toast(`Correction taken back: ${label}.`);
        return;
      }
      const out = await post({ action: "correct", task: r.id, kind });
      const made = (out.entry || {}).id;
      await redraw();
      toast(`Noted: ${label}. Your Today list is unchanged.`, made ? () => post({ action: "undo", id: made }).then(redraw).catch((e) => toast(e.message)) : null);
    } catch (e) { toast(e.message); }
  });
})();
