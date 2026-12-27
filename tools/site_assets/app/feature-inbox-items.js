/* feature-inbox-items.js: every inbox file gets an outcome you choose (tools/inbox_outcomes.py).
   Viewing only reads ("list" saves nothing); a decision or an undo is the only write, and the server says when the knowledge history could not record it.
   Digest (read by the next full pull in chat, which proposes the changes before writing) · Used as reference (knowledge unchanged, linked to where it was used) · Not relevant (with a reason;
   it stays away unless its content changes) · Snooze (back on a date). Several files can be handled at once. History shows every outcome and can undo one.
   Nothing here deletes a file or digests anything. The rules that keep files out of the inbox are managed on Sources > Connections. */
Object.assign(ST, { ibxData: null, ibxSel: [], ibxForm: null, ibxLoading: false, ibxHistOpen: false, ibxWarn: "" });
/* digested: a copy of the file is kept with the sources and a digest names it. unknown: it left the inbox without that evidence, so it is not known whether a pull read it. */
const IBX_LABEL = { digest: "Queued for the next pull", reference: "Used as reference", dismissed: "Not relevant", snoozed: "Snoozed", digested: "Digested", unknown: "Left the inbox: outcome unknown", gone: "Left the inbox: outcome unknown", pending: "Needs a decision" };
/* After a decision or undo the server says whether the knowledge history has it; the line stays until a later one is recorded. */
const ibxNoteHistory = (j) => { if (!j || typeof j !== "object") return; if (j.warning) ST.ibxWarn = String(j.warning); else if (j.recorded === true) ST.ibxWarn = ""; };
const IBX_KINDS = [["meeting", "Meeting"], ["task", "Task"], ["decision", "Decision"], ["chat", "Chat"], ["other", "Other"]];

/* The answer is used only when it has the shape tools/inbox_outcomes.py payload() returns; anything else keeps the previous state and is reported. */
const isInboxPayload = (j) => !!j && typeof j === "object" && Array.isArray(j.items) && Array.isArray(j.history) && Array.isArray(j.ignore) && Number.isFinite(j.pending) && Number.isFinite(j.stale_days);
const IBX_BAD = "The inbox answer was not understood, so nothing was changed.";
function ibxFail(er) { if (!er || !er.ibxShown) toast((er && er.message) || IBX_BAD); }   // shown once: ibxCall has already toasted its own failures
async function ibxCall(body, then) {
  let j;
  try {
    j = await Api.post("api/inbox-outcome", body);
    if (!isInboxPayload(j)) throw new Error(IBX_BAD);
  } catch (er) {
    const e = er instanceof Error ? er : new Error(IBX_BAD);
    toast(e.message || IBX_BAD); e.ibxShown = true; throw e;   // previous ST.ibxData and the inbox count stay as they were
  }
  ST.ibxData = j; LV.inboxN = j.pending; ibxNoteHistory(j); if (typeof updInbox === "function") updInbox();
  if (then) then(j);
  if ($("#main") && /^#?sources/.test(location.hash.slice(1) || "")) show("sources");
  return j;
}
function ibxLoad() {
  if (ST.ibxLoading || ST.ibxData) return;
  ST.ibxLoading = true;
  Api.post("api/inbox-outcome", { action: "list" }).then((j) => {
    if (!isInboxPayload(j)) throw new Error(IBX_BAD);
    ST.ibxData = j; LV.inboxN = j.pending; if (typeof updInbox === "function") updInbox();
  }).catch(() => { ST.ibxData = { items: [], history: [], ignore: [], stale_days: 0, pending: 0, failed: true }; })   // the failed state leaves LV.inboxN alone
    .finally(() => { ST.ibxLoading = false; if (/^#?sources/.test(location.hash.slice(1) || "")) show("sources"); });
}
const IBX_RETRY = '<button type="button" class="link" data-act="ibx-retry">Try again</button>';
const ibxAge = (n) => (n <= 0 ? "added today" : n === 1 ? "added yesterday" : `added ${n} days ago`);
const ibxRow = (x) => `<li class="ibr${ST.ibxSel.includes(x.name) ? " sel" : ""}" data-n="${esc(x.name)}">
  <label class="ibl"><input type="checkbox" data-ibx-sel="${esc(x.name)}"${ST.ibxSel.includes(x.name) ? " checked" : ""} aria-label="Select ${esc(x.name)}"><span class="t">${esc(x.name)}<small>${esc(ibxAge(x.age_days))}${x.note ? " · " + esc(x.note) : ""}${x.state === "digest" ? " · queued for the next pull" : ""}</small></span></label>
  <span class="acts">${x.state === "digest" ? `<button type="button" class="link" data-act="ibx-undo" data-n="${esc(x.name)}">Undo</button>`
    : `<button type="button" class="link" data-act="ibx-do" data-o="digest" data-n="${esc(x.name)}">Digest</button><button type="button" class="link" data-act="ibx-do" data-o="reference" data-n="${esc(x.name)}">Used as reference</button><button type="button" class="link" data-act="ibx-do" data-o="dismissed" data-n="${esc(x.name)}">Not relevant</button><button type="button" class="link" data-act="ibx-do" data-o="snoozed" data-n="${esc(x.name)}">Snooze</button>`}</span></li>`;
function ibxForm(f) {
  const names = f.names, many = names.length > 1, label = many ? `${names.length} files` : names[0];
  const soon = new Date(Date.now() + 7 * 864e5), iso = `${soon.getFullYear()}-${String(soon.getMonth() + 1).padStart(2, "0")}-${String(soon.getDate()).padStart(2, "0")}`;
  const body = f.outcome === "reference" ? `<label class="ibf">Where was it used?<select id="ibx-kind" aria-label="Kind of place">${IBX_KINDS.map(([k, l]) => `<option value="${k}">${l}</option>`).join("")}</select></label><label class="ibf">Which one<input id="ibx-label" type="text" maxlength="200" placeholder="for example: Pri-CK 1-1, 2 Dec" aria-label="Where it was used"></label><p class="hint">Knowledge is not changed. Mantis keeps this link so the file can be found again.</p>`
    : f.outcome === "dismissed" ? `<label class="ibf">Reason (optional)<input id="ibx-reason" type="text" maxlength="300" placeholder="for example: a design draft, not a source" aria-label="Reason"></label><p class="hint">It stays out of the inbox unless its content changes. The file itself is never deleted.</p>`
    : `<label class="ibf">Show it again on<input id="ibx-until" type="date" value="${iso}" aria-label="Show it again on"></label>`;
  const title = { reference: "Mark as used as reference", dismissed: "Mark as not relevant", snoozed: "Snooze" }[f.outcome];
  return `<form class="ibform" data-ibx-form><h3>${title}: ${esc(label)}</h3>${body}<div class="acts"><button type="submit" class="btn2">${f.outcome === "snoozed" ? "Snooze" : "Save"}</button><button type="button" class="link" data-act="ibx-cancel">Cancel</button></div></form>`;
}
const ibxHist = (h) => `<li><span class="chip">${esc(IBX_LABEL[h.state] || h.state)}</span><span class="t">${esc(h.name)}<small>${esc(String(h.at).slice(0, 10))}${(h.links || []).map((l) => ` · used in ${esc(l.kind)}: ${esc(l.label)}`).join("")}${h.reason ? ` · ${esc(h.reason)}` : ""}${h.until && h.state === "snoozed" ? ` · until ${esc(h.until)}` : ""}${h.note ? ` · ${esc(h.note)}` : ""}</small></span>${h.exists && h.state === "reference" ? `<button type="button" class="link" data-act="ibx-do" data-o="reference" data-n="${esc(h.name)}">Used again</button>` : ""}${h.exists && ["reference", "dismissed", "snoozed"].includes(h.state) ? `<button type="button" class="link" data-act="ibx-undo" data-n="${esc(h.name)}">Undo</button>` : ""}</li>`;

function inboxItemsHtml() {
  const d = ST.ibxData;
  if (!d) { ibxLoad(); return '<p class="muted" role="status">Loading the inbox files…</p>'; }
  if (d.failed) return `<p class="muted" role="status">The file list could not be loaded. Files in the inbox are still read on the next pull. ${IBX_RETRY}</p>`;
  const need = d.items.filter((x) => x.state === "pending" && !x.stale), stale = d.items.filter((x) => x.stale), queued = d.items.filter((x) => x.state === "digest");
  const sel = ST.ibxSel.filter((n) => d.items.some((x) => x.name === n && x.state === "pending"));
  const bulk = sel.length ? `<div class="ibulk" role="group" aria-label="${sel.length} selected"><b>${sel.length} selected</b><button type="button" class="link" data-act="ibx-bulk" data-o="reference">Used as reference</button><button type="button" class="link" data-act="ibx-bulk" data-o="dismissed">Not relevant</button><button type="button" class="link" data-act="ibx-bulk" data-o="snoozed">Snooze</button><button type="button" class="link" data-act="ibx-bulk" data-o="digest">Digest</button><button type="button" class="link" data-act="ibx-bulk-clear">Clear</button></div>` : "";
  const pend = need.length || stale.length;
  const warn = ST.ibxWarn ? `<p class="pstate bad" role="alert"><b>${esc(ST.ibxWarn)}</b><span class="muted">Your decision is kept; only its entry in the knowledge history is missing.</span></p>` : "";
  return `<p class="muted u-mb6">Choose what happens to each file. Looking at this list changes nothing. Nothing is deleted, and nothing is digested until the full pull in chat proposes it and you say apply.</p>
  ${warn}${ST.ibxForm ? ibxForm(ST.ibxForm) : ""}${bulk}
  ${pend ? `<ul class="rows ibrows">${need.map(ibxRow).join("")}</ul>` : '<p class="hint" role="status">Nothing needs a decision.</p>'}
  ${stale.length ? `<details class="hdet ibstale" open><summary>Still relevant? ${stale.length} ${stale.length === 1 ? "file has" : "files have"} waited ${d.stale_days} days or more</summary><ul class="rows ibrows">${stale.map(ibxRow).join("")}</ul></details>` : ""}
  ${queued.length ? `<h3 class="muted u-mt12 u-mb6">Queued for the next pull (${queued.length})</h3><ul class="rows ibrows">${queued.map(ibxRow).join("")}</ul>` : ""}
  <details class="hdet ibhist u-mt12"${ST.ibxHistOpen ? " open" : ""}><summary>History (${d.history.length})</summary>${d.history.length ? `<ul class="rows">${d.history.map(ibxHist).join("")}</ul>` : '<p class="hint">Nothing yet. Every outcome you choose is listed here, and each can be undone.</p>'}</details>`;
}

UI.widget("sources.rules", () => {
  const d = ST.ibxData; if (!d) { ibxLoad(); return UI.cardHead("Files kept out of the inbox") + '<p class="muted" role="status">Loading…</p>'; }
  if (d.failed) return UI.cardHead("Files kept out of the inbox") + `<p class="muted" role="status">The rules could not be loaded. ${IBX_RETRY}</p>`;
  return UI.cardHead("Files kept out of the inbox", { hint: "ignore rules" })
    + `<p class="muted u-mb6">A file whose name matches a rule never enters the inbox, so it is never counted or read. Use a file-name pattern such as <b>mantis-design-*</b>. Folder rules are not supported, because the inbox never reads subfolders. The files themselves are not touched.</p>
    <ul class="rows">${d.ignore.length ? d.ignore.map((p) => `<li><span class="t">${esc(p)}</span><button type="button" class="link" data-act="ibx-rule-remove" data-p="${esc(p)}" aria-label="Remove the rule ${esc(p)}">Remove</button></li>`).join("") : '<li><span class="t">No rules yet.</span></li>'}</ul>
    <form class="ibform" data-ibx-rule><label class="ibf">New rule<input id="ibx-pat" type="text" maxlength="120" placeholder="mantis-design-*" aria-label="New ignore rule"></label><button type="submit" class="btn2">Add rule</button></form>
    <div class="ibform"><label class="ibf">Group old files under "Still relevant?"<select id="ibx-days" aria-label="Days before a file counts as old">${[[0, "Off"], [7, "After 7 days"], [14, "After 14 days"], [30, "After 30 days"], [60, "After 60 days"]].map(([n, l]) => `<option value="${n}"${d.stale_days === n ? " selected" : ""}>${l}</option>`).join("")}</select></label><p class="hint">They stay in the list and keep counting; they are only set apart for a quick decision.</p></div>`;
});

const ibxSay = { digest: "Queued for the next pull", reference: "Marked as used as reference", dismissed: "Marked as not relevant", snoozed: "Snoozed" };
function ibxApply(names, outcome, extra) {
  return ibxCall({ action: "decide", names, outcome, ...(extra || {}) }, () => { ST.ibxSel = ST.ibxSel.filter((n) => !names.includes(n)); ST.ibxForm = null; })
    .then((j) => toast(`${ibxSay[outcome]}${names.length > 1 ? `: ${names.length} files` : ""}${j && j.warning ? `. ${j.warning}` : ""}`, () => Promise.all(names.map((n) => Api.post("api/inbox-outcome", { action: "undo", name: n })))
      .then((rs) => { const w = rs.find((r) => r && r.warning); ST.ibxWarn = w ? String(w.warning) : rs.every((r) => r && r.recorded === true) ? "" : ST.ibxWarn; return ibxCall({ action: "list" }); }).catch(ibxFail)));
}
UI.action("ibx-retry", () => { ST.ibxData = null; ST.ibxLoading = false; show("sources"); });
UI.action("ibx-do", (el) => { const o = el.dataset.o, n = el.dataset.n; if (o === "digest") return ibxApply([n], o).catch(ibxFail); ST.ibxForm = { names: [n], outcome: o }; show("sources"); setTimeout(() => { const f = $("[data-ibx-form] input, [data-ibx-form] select"); if (f) f.focus(); }, 0); });
UI.action("ibx-bulk", (el) => { const o = el.dataset.o; if (o === "digest") return ibxApply(ST.ibxSel.slice(), o).catch(ibxFail); ST.ibxForm = { names: ST.ibxSel.slice(), outcome: o }; show("sources"); setTimeout(() => { const f = $("[data-ibx-form] input, [data-ibx-form] select"); if (f) f.focus(); }, 0); });
UI.action("ibx-bulk-clear", () => { ST.ibxSel = []; show("sources"); });
UI.action("ibx-cancel", () => { ST.ibxForm = null; show("sources"); });
UI.action("ibx-undo", (el) => ibxCall({ action: "undo", name: el.dataset.n }).then((j) => toast(`Back in the inbox${j.warning ? `. ${j.warning}` : ""}`)).catch(ibxFail));
UI.action("ibx-rule-remove", (el) => ibxCall({ action: "rule-remove", pattern: el.dataset.p }).then(() => toast("Rule removed")).catch(ibxFail));
document.addEventListener("change", (e) => {
  const c = e.target.closest && e.target.closest("[data-ibx-sel]");
  if (c) { const n = c.dataset.ibxSel; ST.ibxSel = c.checked ? [...new Set([...ST.ibxSel, n])] : ST.ibxSel.filter((x) => x !== n); show("sources"); return; }
  if (e.target.id === "ibx-days") ibxCall({ action: "stale-days", days: +e.target.value }).then(() => toast(+e.target.value ? `Old files are grouped after ${e.target.value} days` : "Grouping old files is off")).catch(ibxFail);
});
document.addEventListener("submit", (e) => {
  const f = e.target.closest && e.target.closest("[data-ibx-form], [data-ibx-rule]"); if (!f) return;
  e.preventDefault();
  if (f.hasAttribute("data-ibx-rule")) { const v = ($("#ibx-pat") || {}).value || ""; if (v.trim()) ibxCall({ action: "rule-add", pattern: v }).then(() => toast("Rule added")).catch(ibxFail); return; }
  const fm = ST.ibxForm; if (!fm) return;
  const extra = fm.outcome === "reference" ? { link: { kind: $("#ibx-kind").value, label: $("#ibx-label").value } } : fm.outcome === "dismissed" ? { reason: $("#ibx-reason").value } : { until: $("#ibx-until").value };
  ibxApply(fm.names, fm.outcome, extra).catch(ibxFail);
});
