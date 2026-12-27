/* feature-pullpreview.js: the limited in-app pull route on Sources (tools/pullkit/apply.py, no model). "Fetch and preview" reads Jira and Confluence and drafts, per card,
   a digest section, a "Changes of" paragraph and a copy of the source packet. You tick the cards, and only Apply writes them, exactly as previewed. Everything else a pull
   does (questions, status changes, headlines, new pages, a card with no digest this month) is left for the full pull in chat. The server holds the proposal and refuses a
   stale one; this file only asks and shows what it answered. */
let PV_SEL = new Set(), PV_BUSY = false, PV_LAST = null, PV_POLL = 0;
const PV_ALL = ["tasks", "extra", "growth", "filters", "brief", "jobs", "pullstatus", "stat", "preview"];   // everything a pull can change
const pvData = () => window.__LIVE.preview || {};
const pvWhen = (iso) => { const d = new Date(iso); return `${d.getDate()} ${MONTHS[d.getMonth()]}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };
const PV_STATE = { applied: "Applied", already_applied: "Already applied", refused: "Refused", failed: "Failed, put back", failed_partial: "Failed, partly written", written_not_marked: "Written, not marked", undone: "Undone", undo_partial: "Undo partly done" };

function previewInner() {
  const P = pvData(), f = P.fetch || {}, cards = P.cards || [], pr = P.proposal;
  const head = UI.cardHead("Preview and apply", { hint: pr && !pr.expired ? `made ${pvWhen(pr.created)}` : "limited route, no model" });
  if (f.state === "running") { pvEnsurePoll(); return head + `<p role="status" class="pstate"><b>Fetching and previewing…</b><span class="muted">Reading Jira and Confluence. Nothing is written to your knowledge.</span></p>`; }
  const fail = f.state === "failed" ? `<p class="pstate bad" role="alert"><b>The fetch failed</b><span class="muted">${esc(f.error || "")}</span></p>` : "";
  if (!pr) return head + fail + `<p class="muted">No preview yet. Press Fetch and preview.</p>`;
  /* An expired preview (older than a day) cannot be applied, so its cards are not shown as if they could be. Only cards this preview already
     wrote stay listed, so their Undo is still reachable. */
  if (pr.expired) {
    const kept = cards.filter((c) => c.state === "applied" || c.state === "written_not_marked");
    return head + fail + `<p class="pstate old" role="status"><b>The last preview expired</b><span class="muted">It was made ${esc(pvWhen(pr.created))} and a preview lasts a day. Nothing in it can be applied now. Press Fetch and preview for a current one.</span></p>`
      + (kept.length ? `<h3 class="muted u-mt12 u-mb6">Applied from it earlier</h3><ul class="rows">${kept.map((c) => `<li class="pvrow"><span class="t"><b>${esc(c.title)}</b> <span class="chip">${esc(PV_STATE[c.state] || c.state)}</span></span><button class="link" data-act="pull-undo" data-slug="${esc(c.slug)}"${PV_BUSY ? " disabled" : ""}>Undo</button></li>`).join("")}</ul>` : "");
  }
  const ok = cards.filter((c) => c.can_apply), pick = (c) => PV_SEL.has(c.slug);
  [...PV_SEL].forEach((s) => { if (!ok.some((c) => c.slug === s)) PV_SEL.delete(s); });
  const row = (c) => {
    const st = c.state ? `<span class="chip${/failed|refused|partial|not_marked/.test(c.state) ? " warn" : ""}">${esc(PV_STATE[c.state] || c.state)}</span>` : "";
    const why = c.eligible ? (c.stale ? `<small class="attn">Refused when applied: ${esc(c.stale)} Fetch and preview again.</small>` : "") : `<small>Left for chat: ${esc(c.reason)}</small>`;
    const files = c.files.length ? `<details class="hdet"><summary>${c.files.length} files and the exact changes</summary><p class="muted">${c.files.map(esc).join("<br>")}</p>${c.diff.digest ? `<pre class="pvdiff">${esc(c.diff.digest)}</pre>` : ""}${c.diff.card ? `<pre class="pvdiff">${esc(c.diff.card)}</pre>` : ""}</details>` : "";
    const items = c.items.length ? `${c.items.length} ${c.items.length === 1 ? "change" : "changes"}: ${c.items.slice(0, 3).map((i) => esc(i.key)).join(", ")}${c.items.length > 3 ? ", …" : ""}` : "";
    const left = c.left_for_chat ? ` · ${c.left_for_chat} left for chat` : "";
    const box = c.can_apply ? `<label class="chk"><input type="checkbox" data-act="pull-pick" data-slug="${esc(c.slug)}"${pick(c) ? " checked" : ""}${PV_BUSY ? " disabled" : ""} aria-label="Apply ${esc(c.title)}"><span></span></label>` : "";
    const undo = c.state === "applied" || c.state === "written_not_marked" ? `<button class="link" data-act="pull-undo" data-slug="${esc(c.slug)}"${PV_BUSY ? " disabled" : ""}>Undo</button>` : "";
    return `<li class="pvrow">${box}<span class="t"><b>${esc(c.title)}</b> ${st}<small>${items}${left}</small>${why}${c.detail ? `<small>${esc(c.detail)}</small>` : ""}${files}</span>${undo}</li>`;
  };
  const last = PV_LAST ? `<h3 class="muted u-mt12 u-mb6">Last apply</h3><ul class="rows">${Object.entries(PV_LAST).map(([s, r]) => `<li class="${/refused|failed|not_marked|partial/.test(r.state) ? "attn" : ""}"><span class="t">${esc((cards.find((c) => c.slug === s) || {}).title || s)}: ${esc(PV_STATE[r.state] || r.state)}<small>${esc(r.detail)}</small></span></li>`).join("")}</ul>` : "";
  const bar = ok.length ? `<div class="acts u-mt12"><button class="link" data-act="pull-select-all"${PV_BUSY ? " disabled" : ""}>${ok.every(pick) ? "Deselect all" : "Select all eligible"}</button><button class="btn2" data-act="pull-apply"${PV_BUSY || !PV_SEL.size ? " disabled" : ""}>${PV_BUSY ? "Applying…" : `Apply selected (${PV_SEL.size})`}</button></div>` : "";
  return head + fail
    + `<p class="muted u-mb10">Only digest sections, card paragraphs, source copies and the digested mark are written, and only what you see here. A backup is taken first.</p>`
    + (cards.length ? `<ul class="rows">${cards.map(row).join("")}</ul>` : `<p class="pstate" role="status"><b>The preview is empty</b><span class="muted">The fetch left nothing to apply to a card. Nothing is waiting.</span></p>`) + bar + last;
}
UI.widget("sources.preview", () => previewInner());

const pvRedraw = () => Live.refresh(["preview"]);
function pvEnsurePoll() {   // while a fetch runs, look every 3 s; when it ends, read everything a pull can change
  if (PV_POLL) return;
  PV_POLL = setInterval(async () => {
    const j = await Api.get("api/pull-preview").catch(() => null);
    if (!j || (j.fetch || {}).state === "running") return;
    clearInterval(PV_POLL); PV_POLL = 0;
    await Live.refresh(PV_ALL, { preview: j }).catch(() => {});
    const f = j.fetch || {};
    toast(f.state === "failed" ? `The fetch failed: ${f.error}` : f.cards ? `Preview ready: ${f.cards} ${f.cards === 1 ? "card" : "cards"} can be applied. Nothing is written yet.` : "Fetched. No card can be applied by this route; the rest is left for chat.");
  }, 3000);
}

(() => {
  UI.action("pull-fetch", async () => {
    if (LV.pullBusy) return toast(LV.pullPhase === "fetching" ? "A fetch is already running." : "A pull is already open in chat. Finish it (say apply, or stop) before fetching here.");
    try { await Api.post("api/pull-fetch", {}); toast("Fetching and previewing. Nothing is written to your knowledge."); await Live.refresh(["preview", "pullstatus"]); pvEnsurePoll(); }
    catch (e) { toast(e.message); }
  });
  UI.action("pull-pick", (el) => { el.checked ? PV_SEL.add(el.dataset.slug) : PV_SEL.delete(el.dataset.slug); return pvRedraw(); });
  UI.action("pull-select-all", () => {
    const ok = (pvData().cards || []).filter((c) => c.can_apply);
    if (ok.every((c) => PV_SEL.has(c.slug))) PV_SEL.clear(); else ok.forEach((c) => PV_SEL.add(c.slug));
    return pvRedraw();
  });
  const run = async (path, body, say) => {   // one request, one explicit result for every card, then the page catches up
    PV_BUSY = true; await pvRedraw();
    try {
      const r = await Api.post(path, body); PV_LAST = r.results; PV_SEL.clear();
      const n = (re) => Object.values(r.results).filter((x) => re.test(x.state)).length, bad = Object.values(r.results).filter((x) => /refused|failed|partial|not_marked/.test(x.state)).length;
      PV_BUSY = false; await Live.refresh(PV_ALL);
      toast(`${say(n)}${bad ? ` ${bad} need${bad === 1 ? "s" : ""} attention: see Last apply.` : ""}`);
    } catch (e) { PV_BUSY = false; await pvRedraw(); throw e; }
  };
  UI.action("pull-apply", () => {
    const P = pvData(), picked = (P.cards || []).filter((c) => PV_SEL.has(c.slug)); if (!picked.length) return toast("Tick the cards to apply first.");
    const files = picked.reduce((n, c) => n + c.files.length, 0);
    UI.confirm({ title: `Apply ${picked.length} ${picked.length === 1 ? "card" : "cards"}?`, yes: "Apply",
      text: `This writes ${files} files exactly as previewed: ${picked.map((c) => c.title).join(", ")}. A backup is taken first. Nothing else changes, and Undo puts back what is still as written.`,
      onYes: () => run("api/pull-apply", { proposal: P.proposal.id, cards: picked.map((c) => c.slug) }, (n) => `Applied ${n(/^applied$/)} ${n(/^applied$/) === 1 ? "card" : "cards"}.`) });
  });
  UI.action("pull-undo", (el) => {
    const P = pvData(), c = (P.cards || []).find((x) => x.slug === el.dataset.slug); if (!c) return;
    UI.confirm({ title: `Undo ${c.title}?`, yes: "Undo", text: "Puts back the files this apply wrote, but only those still exactly as written. A file edited since is left alone and named.",
      onYes: () => run("api/pull-undo", { proposal: P.proposal.id, cards: [c.slug] }, (n) => `Undone: ${n(/^undone$/)}.`) });
  });
  UI.action("pull-copy-chat", () => {
    const say = "Pull and brief", done = () => toast(`Copied: "${say}". Paste it into Claude Code chat. The proposed changes are shown first, and only your "apply" writes them.`), fail = () => toast(`Could not copy. Type "${say}" in Claude Code chat.`);
    const old = () => { try { const t = document.createElement("textarea"); t.value = say; t.setAttribute("readonly", ""); document.body.appendChild(t); t.select(); const ok = document.execCommand("copy"); t.remove(); ok ? done() : fail(); } catch (e) { fail(); } };
    try { return navigator.clipboard.writeText(say).then(done, old); } catch (e) { return old(); }
  });
})();
