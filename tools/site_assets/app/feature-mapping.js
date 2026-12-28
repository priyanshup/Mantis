/* feature-mapping.js: "Tickets no card owns" on Sources > Updates. Each Jira item that waits with no card can be mapped to a card or skipped, only
   by the owner: nothing is chosen or pre-selected, and each action asks for a confirmation that says what follows. The server checks and writes
   (POST api/mapping, tools/pullkit/grouping.py); this file only asks, shows the answer and offers the way back (Undo). The word-overlap hint is a prompt. */
let MP = null, MP_LOADING = false, MP_ERR = "", MP_ALL = false, MP_BUSY = false, MP_LAST = null;
const MP_TOP = 5;
const mpN = (n, w) => `${n} ${w}${n === 1 ? "" : "s"}`;

function mpLoad() {
  if (MP_LOADING) return;
  MP_LOADING = true;
  Api.get("api/unmapped").then((j) => { MP = j; MP_ERR = ""; }).catch((e) => { MP_ERR = e.message; })
    .finally(() => { MP_LOADING = false; if ((location.hash || "").startsWith("#sources")) Live.refresh([]).catch(() => {}); });
}

const mpEntry = (root) => ((MP || {}).items || []).find((e) => e.root === root);
const mpTickets = (n) => mpN(n, "waiting ticket");
const mpHint = (e) => (e.hint || []).length ? `Closest by words: ${e.hint.map((h) => `${h.title} (shares ${h.shared.join(", ")})`).join("; ")}. A prompt, not a decision.` : "";

function mpResult() {
  if (!MP_LAST) return "";
  const L = MP_LAST;
  return `<div class="pstate${L.warn ? " attn" : ""} u-mt12" role="status" tabindex="-1" data-mp-result><b>${esc(L.head)}</b>${L.lines.map((t) => `<span class="muted">${esc(t)}</span>`).join("")}`
    + `<span class="acts">${L.undo ? `<button class="link" type="button" data-act="map-undo" data-root="${esc(L.root)}" data-card="${esc(L.card)}"${MP_BUSY ? " disabled" : ""}>Undo</button>` : ""}<button class="link" type="button" data-act="map-dismiss">Done</button></span></div>`;
}

function mappingInner() {
  if (!MP && !MP_ERR) mpLoad();
  const items = (MP || {}).items || [];
  if (MP_ERR && !MP) return UI.cardHead("Unmapped tickets") + `<p class="pstate bad" role="alert"><b>The list could not be read</b><span class="muted">${esc(MP_ERR)}</span></p>`;
  if (!MP) return "";   // still loading: the card appears when there is something to show
  if (!items.length && !MP_LAST) return "";   // nothing waits for a card: no empty block
  const total = items.reduce((n, e) => n + e.keys.length, 0);
  const head = UI.cardHead("Unmapped tickets", { hint: items.length ? `${mpTickets(total)} under ${mpN(items.length, "Jira item")}` : "" });
  const shown = MP_ALL ? items : items.slice(0, MP_TOP);
  const row = (e) => {
    const what = `<b>${esc(e.root)}</b> ${esc(e.summary || "(no summary)")}`;
    const sub = [e.type, mpTickets(e.keys.length)].filter(Boolean).map(esc).join(" · ");
    if (e.skipped) return `<li><span class="t">${what}<small>${sub} · Skipped: not pulled again. These rows still wait because no pull has shown them yet; clear them in the chat pull once it shows them.</small>`
      + `<span class="acts"><button class="link" type="button" data-act="map-undo-skip" data-root="${esc(e.root)}"${MP_BUSY ? " disabled" : ""}>Undo skip</button></span></span></li>`;
    const hint = mpHint(e);
    return `<li><span class="t">${what}<small>${sub}</small>${hint ? `<small>${esc(hint)}</small>` : ""}`
      + `<span class="acts"><button class="btn2" type="button" data-act="map-pick" data-root="${esc(e.root)}" aria-label="Map ${esc(e.root)} to a card"${MP_BUSY ? " disabled" : ""}>Map to a card…</button>`
      + `<button class="link" type="button" data-act="map-skip" data-root="${esc(e.root)}" aria-label="Skip ${esc(e.root)}"${MP_BUSY ? " disabled" : ""}>Skip</button></span></span></li>`;
  };
  const more = items.length > MP_TOP ? `<p class="viewall"><button class="link" type="button" data-act="map-more" aria-expanded="${MP_ALL}">${MP_ALL ? "Show fewer" : `Show all ${items.length} Jira items`}</button></p>` : "";
  return head + (items.length ? `<p class="muted u-mb10">They are not digested until you map each one to a card or skip it. Nothing here is decided for you.</p><ul class="rows maprows">${shown.map(row).join("")}</ul>${more}` : "")
    + mpResult();
}
UI.widget("sources.unmapped", () => mappingInner());

(() => {
  const focusResult = () => setTimeout(() => { const r = document.querySelector("[data-mp-result]"); if (r) r.focus(); }, 0);
  const redraw = async () => { await Live.refresh(["pullstatus"]).catch(() => Live.refresh([])); focusResult(); };
  const take = (out) => { MP = Object.assign({}, MP || {}, { items: out.items || [] }); };
  const logLine = (out) => out.logged === false ? [out.log_note || "The change was made but is not recorded in the history."] : [];

  const send = async (body) => {   // the dialog shows a refusal and stays open; the busy flag stops a second click from sending again
    if (MP_BUSY) throw new Error("A mapping is already being saved. Wait a moment.");
    MP_BUSY = true;
    try { return await Api.post("api/mapping", body); } finally { MP_BUSY = false; }
  };

  const mapNow = async (e, slug, title) => {
    const out = await send({ root: e.root, card: slug });
    take(out);
    MP_LAST = { root: e.root, card: slug, undo: true, warn: out.logged === false, head: `${e.root} now goes to ${out.card_title || title}`,
      lines: [`${mpTickets(out.moved.length)} moved there; the next pull digests ${out.moved.length === 1 ? "it" : "them"} on that card. Nothing was written to the card itself.`,
        "Undo takes the mapping back. Later, ask for it in the chat pull.", ...logLine(out)] };
    toast(`${e.root} mapped to ${out.card_title || title}.`);
    await redraw();
  };

  UI.action("map-pick", (el) => {
    const e = mpEntry(el.dataset.root); if (!e) return toast("That item is no longer waiting. The list was refreshed."), mpLoad();
    const cards = (MP.cards || []).map((c) => [c.slug, c.title]);
    if (!cards.length) return toast("There is no card to map to.");
    UI.dialog({ title: `Map ${e.root} to a card`, intro: `${e.summary || e.root}: ${mpTickets(e.keys.length)}. Choose the card; you confirm on the next step.`,
      fields: [{ name: "card", label: "Card", type: "select", required: true, options: [["", "Choose a card…"], ...cards], hint: mpHint(e) }],
      submit: "Next",
      onSubmit: (v) => {   // the confirmation opens once this sheet has closed
        const title = (cards.find((c) => c[0] === v.card) || [v.card, v.card])[1];
        setTimeout(() => UI.confirm({ title: `Map ${e.root} to ${title}?`, yes: "Map to this card",
          text: `Future changes to ${e.root} and every ticket under it go to ${title}. ${e.keys.length === 1 ? "Its waiting ticket moves" : `Its ${e.keys.length} waiting tickets move`} there now, and the next pull digests them on that card. Nothing is written to the card itself. You can undo this right after.`,
          onYes: () => mapNow(e, v.card, title) }), 0);
      } });
  });

  UI.action("map-skip", (el) => {
    const e = mpEntry(el.dataset.root); if (!e) return toast("That item is no longer waiting. The list was refreshed."), mpLoad();
    UI.confirm({ title: `Skip ${e.root}?`, yes: "Skip it",
      text: `${e.root} and everything under it are never pulled again. Of its ${mpTickets(e.keys.length)}, only rows a pull has already shown are cleared now; the others stay waiting, to be cleared in the chat pull once it has shown them. Undo stops the skip and puts the cleared rows back as they were, unless a newer change waits under the same ticket.`,
      onYes: async () => {
        const out = await send({ root: e.root, card: "skip" });
        take(out);
        const kept = out.kept.length ? [`${mpN(out.kept.length, "row")} ${out.kept.length === 1 ? "still waits" : "still wait"} because no pull has shown them yet: ${out.kept.slice(0, 6).join(", ")}${out.kept.length > 6 ? ", …" : ""}. Clear them in the chat pull once it shows them.`] : [];
        MP_LAST = { root: e.root, card: "skip", undo: true, warn: !!out.note || out.logged === false, head: `${e.root} is skipped: it will not be pulled again`,
          lines: [`${mpN(out.cleared.length, "waiting row")} cleared.`, ...kept, ...(out.note ? [out.note] : []),
            `Undo stops the skip${out.cleared.length ? " and puts these rows back" : ""}.`, ...logLine(out)] };
        toast(`${e.root} skipped.`);
        await redraw();
      } });
  });

  const skipBackLines = (out) => {
    const keys = (a) => a.slice(0, 6).join(", ") + (a.length > 6 ? ", …" : "");
    return [out.had_record === false ? (out.note || "No record of what this skip cleared, so no rows were put back.")
      : `${mpN(out.restored.length, "waiting row")} put back as ${out.restored.length === 1 ? "it was" : "they were"}.`,
      ...(out.kept_newer.length ? [`Left as they are, because a newer change waits under the same ticket: ${keys(out.kept_newer)}.`] : []),
      ...(out.unknown.length ? [`Not put back, because it is not known how they were when cleared: ${keys(out.unknown)}.`] : []),
      ...(out.had_record !== false && out.note ? [out.note] : []),
      "Changes made in Jira while it was skipped were not fetched; a ticket shows them when it next changes."];
  };
  const undo = async (root, card) => {
    const out = await send({ root, card, undo: true });
    take(out);
    MP_LAST = { root, card, undo: false, warn: out.logged === false, head: card === "skip" ? `The skip of ${root} is taken back` : `The mapping of ${root} is taken back`,
      lines: card === "skip" ? skipBackLines(out).concat(logLine(out)) : ["Its waiting tickets no longer go to that card and are listed here again.", ...logLine(out)] };
    if (card === "skip" && (out.kept_newer.length || out.unknown.length || out.had_record === false)) MP_LAST.warn = true;
    toast(MP_LAST.head + ".");
    await redraw();
  };
  UI.action("map-undo", (el) => undo(el.dataset.root, el.dataset.card).catch((er) => toast(er.message)));
  UI.action("map-undo-skip", (el) => {
    const root = el.dataset.root;
    UI.confirm({ title: `Undo the skip of ${root}?`, yes: "Undo skip", text: `${root} and everything under it are pulled again from now on. The rows this skip cleared are put back as they were, except where a newer change waits under the same ticket.`, onYes: () => undo(root, "skip") });
  });
  UI.action("map-more", () => { MP_ALL = !MP_ALL; return Live.refresh([]); });
  Live.onRefresh((parts) => { if (parts.includes("preview") || parts.includes("brief")) mpLoad(); });   // a fetch or a pull finished: the list may have changed
  UI.action("map-dismiss", () => { MP_LAST = null; return Live.refresh([]); });
})();
