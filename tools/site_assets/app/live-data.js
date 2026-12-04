/* live.js (2026-11-11): runs after the mock's app files and before its first screen. It fills the mock's data from window.__LIVE
   (the live endpoints and static.json), defines the few screens that need live content, and saves changes through the live APIs. */
var LV = {};
/* The data build is a function so a save can re-read part of the server's data and run it again (Live.refresh in platform.js). */
window.rebuildLive = function () {
  const L = window.__LIVE || {};
  const T = L.tasks || { today: REAL.today, tasks: [], groups: [], suggestions: { items: [] }, dismissed: [], rev: 0 };
  const X = L.extra || { meetings: [], followups: {}, people: [] };
  const S0 = L.stat || { features: [], questions: [], recent: [], health: [], docs: 0, topics: 0, built: "" };
  const today = localToday();   // the week, the countdown and "overdue" follow this computer's date, not a date generated earlier
  try { ST.flat = localStorage.getItem('mantis-flat') === '1'; } catch (e) {}
  const D = (s) => new Date(s + "T12:00:00");
  const isoOf = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
  const plus = (s, n) => { const d = D(s); d.setDate(d.getDate() + n); return isoOf(d); };
  const day = (s) => `${D(s).getDate()} ${MONTHS[D(s).getMonth()]}`;
  const when = (s) => { if (!s) return ""; const d = new Date(s); return `${d.getDate()} ${MONTHS[d.getMonth()]}, ${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`; };
  const plural = (n, a, b) => `${n} ${n === 1 ? a : (b || a + "s")}`;
  const mut = (arr, items) => { arr.length = 0; arr.push(...items); };

  // ---- the week ----
  const WK = ["Mon", "Tue", "Wed", "Thu", "Fri"];
  const dow = (D(today).getDay() + 6) % 7, mon = plus(today, -dow + (dow > 4 ? 7 : 0)), weekDates = [0, 1, 2, 3, 4].map((i) => plus(mon, i));
  window.TODAY_D = WK[Math.min(dow, 4)];
  Object.keys(DATES).forEach((k) => delete DATES[k]); WK.forEach((d, i) => (DATES[d] = day(weekDates[i])));

  // ---- tasks: what is on today's list, in the mock's shape; LV.ids says which live task each one is ----
  const groups = {}; (T.groups || []).forEach((g) => (groups[g.id] = g));
  const openT = (t) => t.status === "todo" || t.status === "doing" || t.status === "blocked";   // New, In progress, Blocked (Done tasks are read below)
  const mineOpen = T.tasks.filter((t) => openT(t) && (!t.day || t.day <= today)).sort((a, b) => (a.order || 0) - (b.order || 0));
  /* A task you reopened from Done in this visit joins the end of the list, so no other task changes its place while changes are waiting to be saved. */
  const reopened = (ST.reopened || []).map((id) => T.tasks.find((t) => t.id === id)).filter((t) => t && !mineOpen.includes(t));
  const mine = mineOpen.concat(reopened);
  LV.ids = mine.map((t) => t.id); LV.base = JSON.parse(JSON.stringify(T)); LV.rev = T.rev;
  mut(REAL.tasks, mine.map((t) => ({ t: t.title, p: t.priority || "none", g: (groups[t.group] || {}).name || "Other tasks", due: t.due || "", ask: t.contact || "", n: (t.comments || []).map((c) => c.text).join(" ").slice(0, 420), est: t.estimate || 0, rem: t.remind_on || "", src: t.source || "", s: t.status })));
  const doneOn = (d) => T.tasks.filter((t) => t.status === "done" && t.done_at === d).length;
  mut(EXTRA.week, weekDates.map((d) => ({ d, due: 0, done: doneOn(d) })));
  EXTRA.carried = mine.filter((t) => t.day && t.day < today).length;
  mut(EXTRA.sugg, ((T.suggestions || {}).items || []).map((s) => ({ id: s.id, t: s.title, why: (s.why || "").slice(0, 150), say: (s.say || "").slice(0, 320), p: s.priority || "", min: s.estimate || 0 })));
  const doneAll = T.tasks.filter((t) => t.status === "done").sort((a, b) => (b.done_at || "").localeCompare(a.done_at || ""));
  LV.doneRows = doneAll.filter((t) => !(ST.reopened || []).includes(t.id) && !(ST.laterStatus || {})[t.id]).map((t) => ({ id: t.id, t: t.title, d: t.done_at || "", g: (groups[t.group] || {}).name || "" }));   // done before this page was opened: the Done column of the board
  LV.laterN = T.tasks.filter((t) => (openT(t) || (ST.laterStatus || {})[t.id]) && t.day && t.day > today && !(ST.reopened || []).includes(t.id)).length;   // open and planned for a later day: not on the plan, not lost
  EXTRA.archN = doneAll.length; mut(EXTRA.arch, doneAll.slice(0, 6).map((t) => ({ t: t.title, d: t.done_at || "" })));

  // ---- meetings: this week's occurrences ----
  const now = new Date(), meetings = [];
  (X.meetings || []).forEach((m) => {
    if (!m.next || !m.time) return;
    const nx = D(m.next), idx = (nx.getDay() + 6) % 7; if (idx > 4) return;
    const diff = Math.round((D(weekDates[idx]) - nx) / 864e5); if (diff % (7 * (m.every || 1)) !== 0) return;
    const ag = [];
    (m.agenda || []).forEach((s) => s.items.forEach((it) => ag.push([it.text, (it.note || "").replace(/\s*\([^)]*\)\s*$/, "")])));
    meetings.push({ d: WK[idx], date: weekDates[idx], n: m.name, t: m.time, w: m.attendees || [], why: m.purpose || "", scope: m.scope || "", ag, key: m.key, id: m.id, at: new Date(weekDates[idx] + "T" + m.time + ":00") });
  });
  meetings.sort((a, b) => a.at - b.at);
  const nextM = meetings.find((m) => m.at >= now); if (nextM) nextM.next = true;   // the same meeting todayPlan returns as `next`
  mut(MEET, meetings); LV.nextM = nextM;

  // ---- who we are waiting on ----
  const fu = X.followups || {};
  Object.keys(WANT).forEach((k) => delete WANT[k]);
  Object.entries(fu).forEach(([name, v]) => {
    const w = (v.items || []).filter((i) => i.status === "open" && i.kind === "wait"); if (!w.length) return;
    const since = Math.max(...w.map((i) => Math.round((D(today) - D(i.created || today)) / 864e5)));
    WANT[name] = { since: plural(since, "day"), n: since, items: w.map((i) => i.topic) };
  });
  const wantSorted = Object.entries(WANT).sort((a, b) => b[1].n - a[1].n); Object.keys(WANT).forEach((k) => delete WANT[k]); wantSorted.forEach(([k, v]) => (WANT[k] = v));
  mut(PEOPLE, (X.people || []).slice(0, 40).map((p) => ({ name: p.name, role: p.role || p.team || "", waiting: (WANT[p.name] || {}).items ? WANT[p.name].items.length : 0 })));
  Object.keys(NEXTM).forEach((k) => delete NEXTM[k]);
  meetings.forEach((m) => (m.w || []).forEach((p) => { if (!NEXTM[p] && m.at >= now) NEXTM[p] = `${m.n}, ${m.d} ${m.t}`; }));
  NEXTM["You"] = "Not waiting on others";

  // ---- what changed (the last pull) ----
  const brief = (L.brief || {}).last, filters = (L.filters || {}).filters || [];
  const feat = {}; (S0.features || []).forEach((f) => (feat[f.slug] = f));
  UI.topicSlugs.clear(); (S0.topicsList || []).forEach((t) => UI.topicSlugs.add(t.slug));
  const short = (t) => String(t || "").replace(/\s*\([^)]*\)\s*$/, "").split(":")[0];
  const overdueG = new Set(mine.filter((t) => t.due && t.due < today && t.group && groups[t.group]).map((t) => groups[t.group].card));
  mut(TOPICS, ((brief || {}).cards || []).filter((c) => !c.lines.every((l) => /^(no (real |new )?change|nothing (changed|new))/i.test(l.trim()))).slice(0, 8).map((c) => ({
    t: short(c.title), s: c.lines[0] || "", tag: ["Discovery", "Refinement", "Build"][(feat[c.slug] || {}).stage] || "", hot: overdueG.has(c.slug), more: c.lines.slice(1).join(" "), slug: c.slug })));
  LV.pullAt = brief ? when(brief.at) : ""; LV.pullAtRaw = brief ? brief.at : "";
  const cnt = (type, k) => filters.filter((f) => f.type === type).reduce((a, f) => a + ((f.last_counts || {})[k] || 0), 0);
  LV.counts = { jn: cnt("jira", "new"), jc: cnt("jira", "changed"), cn: cnt("confluence", "new"), cc: cnt("confluence", "changed") };

  // ---- features and the questions about them ----
  mut(FEATS, (S0.features || []).filter((f) => f.following && !f.archived).map((f) => ({ title: short(f.title), stage: f.stage, priority: f.priority, sources: f.sources, slug: f.slug })));
  LV.nFeat = FEATS.length; LV.nTopics = S0.topics || 0; LV.featSub = `${plural(FEATS.length, "feature")} you follow.`;
  const hashMeet = {};
  (X.meetings || []).forEach((m) => (m.agenda || []).forEach((s) => s.items.forEach((it) => { const k = ((it.href || "").match(/#k=([0-9a-f]+)/) || [])[1]; if (k && !hashMeet[k]) hashMeet[k] = m.name; })));
  const pend = new Set(((L.pending || {}).pending) || []);
  mut(QALL, (S0.questions || []).map((q) => ({ q: q.q, who: q.who, feat: q.feat, fa: q.fa || "", fs: q.fs || [], pri: q.pri, how: q.how || "", st: q.status || "", meet: hashMeet[q.k] || "Not on an agenda" })));
  mut(QCTX, (S0.questions || []).map((q) => [q.ctx || "", q.src.length ? q.src : ["Open item"]]));
  LV.qIds = (S0.questions || []).map((q) => q.id);
  (S0.questions || []).forEach((q, i) => { if (pend.has(q.id)) ST.ans[i] = "Sent earlier"; });
  QOPT.who = ["Anyone", ...new Set(QALL.map((q) => q.who))]; QOPT.feat = ["All features", ...new Set(QALL.map((q) => q.feat))];
  const youN = QALL.filter((q) => q.who === "You").length, otherN = QALL.length - youN;
  LV.qHead = `<b>${youN} not waiting on others.</b> ${otherN} waiting on a named person. Nothing here is assigned to you.`;
  TABS.find((t) => t[0] === "questions")[2] = undefined;   // no count on the navigation: a question being unowned is not work assigned to you

  // ---- sources ----
  mut(FILT, filters.map((f) => ({ label: f.label, kind: f.type === "jira" ? "Jira" : "Confluence", found: f.last_counts ? `${f.last_counts.new || 0} new · ${f.last_counts.changed || 0} changed` : "not run yet", on: !!f.active, id: f.id })));
  mut(RECENT, (S0.recent || []).map((r) => ({ title: r.title, kind: r.kind, feat: r.feat, date: r.date })));
  const pb = (L.brief || {}).pending || {};
  LV.inboxN = pb.files || 0;
  LV.pullLine = brief ? `A pull reads the searches switched on below. Last pull found <b class="u-c-ink">${LV.counts.jn + LV.counts.cn} new</b>, ${LV.counts.jc + LV.counts.cc} changed. ${LV.inboxN ? `<button class="link" data-inbox>${plural(LV.inboxN, "file is", "files are")} waiting in the inbox.</button>` : "Nothing waiting in the inbox."}` : "No pull yet.";
  // ---- the pull: one status for Today and Sources (api/pull-status), one button. While "pull" is in paused_jobs the button copies the chat command;
  // it never claims to run a pull. Phases: never, fetch_failed, fetch_partial, fetched, in_progress (awaiting approval in chat), attention, applied.
  const PS = L.pullstatus || null, paused = ((L.jobs || {}).paused || []).includes("pull");
  const PHASE = { never: ["No pull yet", "Say the chat command to start the first one."], fetch_failed: ["Fetch failed", "Nothing was read from Jira or Confluence. Check the connection, then pull again."],
    fetch_partial: ["Fetch partial", "One source was read and the other failed. What was read is waiting; nothing is applied."], fetched: ["Fetched, awaiting preview", "New material is waiting. The next step is the preview in chat: no knowledge is written before you say apply."],
    in_progress: ["Awaiting your approval", "A pull is open in chat. Nothing is written to cards or registers until you say apply."], attention: ["Applied, with items needing attention", "The last pull is applied. Some items need you; they are not a failed fetch."],
    applied: ["Applied", "The last pull is applied and nothing is left waiting."],
    fetching: ["Fetching and previewing", "Reading Jira and Confluence and drafting the preview. Nothing is written to your knowledge."],
    preview_ready: ["Preview ready", "Approve the cards you want applied. No knowledge is written before you press Apply."] };
  const phase = PS ? PS.phase : (brief ? "applied" : "never");
  LV.pullPhase = phase; LV.pullPaused = paused; LV.pullBusy = phase === "in_progress" || phase === "fetching";
  LV.pullBtn = `<button class="btn" data-pull${LV.pullBusy ? ' aria-disabled="true"' : ""} title="Reads Jira and Confluence and drafts a preview. It updates the local mirror, the pull state and the preview; knowledge is written only when you apply. The full pull runs in chat.">${phase === "in_progress" ? "Pull open in chat" : phase === "fetching" ? "Fetching…" : "Fetch and preview"}</button>`;
  const stepAt = { never: 0, fetching: 0, fetch_failed: 0, fetch_partial: 0, fetched: 1, preview_ready: 2, in_progress: 2, attention: 4, applied: 4 }[phase];   // the step now under way; 4 = all done
  const steps = ["Pull", "Preview", "Apply", "Updated"].map((n, k) => `<li data-s="${k < stepAt ? "done" : k === stepAt ? (phase.startsWith("fetch_") ? "bad" : "now") : ""}"${k === stepAt ? ' aria-current="step"' : ""}>${n}</li>`).join("");
  const lastTxt = brief ? `${esc(LV.pullAt)}${(brief.since) ? ", covering changes since " + esc(when(brief.since)) : ""}` : "";
  const fe = PS ? PS.errors || {} : {};
  const inbox = PS ? PS.inbox || { to_read: [], deferred: [] } : { to_read: [], deferred: [] };
  const fetchedN = PS ? (PS.fetched.jira || 0) + (PS.fetched.confluence || 0) : 0;
  /* Tickets no card owns: this page has no control to map them (the full pull in chat suggests a card for each), so it says so and offers the chat command instead of pointing at a control that is not here. */
  const loose = (n) => /belong to no card|no card owns/i.test(n);
  const attnOf = (arr) => arr.length ? `<ul class="rows">${arr.map((n) => loose(n) ? `<li class="attn"><span class="t">${esc(n.replace(/:?\s*map them to a card or skip them on Sources\.?$/i, "."))}<small>Not digested. Mapping them to a card is done in the full pull in chat, not on this page.</small></span><button class="link" data-act="pull-copy-chat">Copy chat command</button></li>` : `<li class="${/so say if you want|behind their cards/i.test(n) ? "note" : "attn"}"><span class="t">${esc(n)}</span></li>`).join("")}</ul>` : "";
  LV.pullStatusHtml = `<div class="card-h"><h2>Pull status</h2></div>`
    + `<ol class="pstep" aria-label="Pull steps">${steps}</ol>`
    + `<p class="pstate ${phase.startsWith("fetch_") ? "bad" : phase === "attention" || phase === "in_progress" ? "attn" : ""}" role="status"><b>${PHASE[phase][0]}</b><span class="muted">${PHASE[phase][1]}</span></p>`
    + '<details class="hdet u-mb10"><summary>How this works</summary><p class="muted"><b>Fetch and preview</b> (the button above) reads Jira and Confluence and drafts only digest sections, card paragraphs and source copies. It updates the local mirror, the pull state and the preview, but writes no knowledge until you apply an approved preview. A backup is taken first and each applied card can be undone. The full pull, with questions, status changes and headlines, runs in Claude Code chat.</p></details>'
    + '<p class="muted u-mb10">The full pull runs in chat: <button class="link" data-act="pull-copy-chat">Copy chat command</button></p>'
    + `<ul class="rows">${brief ? `<li><span class="t">Last applied pull<small>${lastTxt}</small></span></li>` : ""}`
    + `<li><span class="t">Fetched in the latest pull<small>${PS ? (fetchedN ? `${PS.fetched.jira} Jira · ${PS.fetched.confluence} Confluence waiting to be read` : "Nothing waiting to be read") + (PS.fetched.at ? " · last fetch " + esc(when(PS.fetched.at)) : "") : "Not available"}</small></span></li>`
    + Object.entries(fe).map(([t, e]) => `<li class="attn"><span class="t">${esc(t === "jira" ? "Jira" : "Confluence")} fetch failed<small>${esc(when(e.at))}: ${esc(e.message)}</small></span></li>`).join("")
    + `</ul>`   // unmapped tickets are listed once, under "Needs you" below
    + ((PS ? PS.needs : (brief || {}).needs || []).length ? `<h3 class="muted u-mt12 u-mb6">Needs you (${(PS ? PS.needs : brief.needs).length})</h3>${attnOf(PS ? PS.needs : brief.needs)}` : "");
  LV.pullInboxHtml = `<ul class="rows"><li><span class="t">${inbox.to_read.length ? `${plural(inbox.to_read.length, "file")} to read on the next pull` : "Nothing to read on the next pull"}<small>${inbox.to_read.map(esc).join(" · ")}</small></span></li>`
    + (inbox.deferred.length ? `<li><span class="t">${plural(inbox.deferred.length, "file")} deferred by you<small>${inbox.deferred.map(esc).join(" · ")}. A pull does not read ${inbox.deferred.length === 1 ? "it" : "them"} until you lift the setting.</small></span></li>` : "") + `</ul>`;
  LV.pullSig = PS ? [PS.phase, (PS.last || {}).at, (PS.fetched || {}).at, PS.run_open].join("|") : "";
  LV.pullStrip = `<p class="pstrip"><a href="#sources">Pull: <b>${PHASE[phase][0]}</b>${brief ? " · last " + esc(LV.pullAt) : ""}</a></p>`;
  const health = S0.health || [];
  const HG = { needs: "Needs you", quality: "Data quality", system: "System maintenance" }, groupsH = S0.health_groups || [], nHealth = groupsH.length ? groupsH.reduce((n, g) => n + g.items.length, 0) : health.length;
  LV.nHealth = nHealth;
  LV.healthHtml = nHealth ? `<div class="hist rise" style="--i:3"><button class="gh hh" data-hh><span class="pulse"></span><span class="nm">${plural(nHealth, "thing needs", "things need")} a look</span>${CHEV}</button><div class="acc"><div class="in">`
    + (groupsH.length ? groupsH.map((g) => `<h3 class="muted u-mt12 u-mb6">${HG[g.group]} (${g.items.length})</h3><ul class="rows">${g.items.map((h) => `<li${h.state ? ` class="h-${esc(h.state)}"` : ""}><span class="t">${esc(h.text)}<details class="hdet"><summary>Details</summary><p class="muted">${esc(h.detail)}${h.link ? ` <a href="${esc(h.link)}">Open</a>` : ""}</p></details></span></li>`).join("")}</ul>`).join("") : `<ul class="rows">${health.map((h) => `<li><span class="t">${esc(h)}</span></li>`).join("")}</ul>`)
    + `</div></div></div>` : "";

  // ---- growth ----
  const gf = (L.growth || {}).framework || { areas: [] }, aname = {}; (gf.areas || []).forEach((a) => (aname[a.key] = a.name));
  mut(GROWD, ((L.growth || {}).items || []).map((i) => ({ id: i.id, past: !!i.past, kind: i.kind, title: i.title, why: (i.why || i.outcome || "").slice(0, 400), areas: (i.areas || []).map((a) => aname[a] || a), state: i.state, hold: i.hold_until || "" })));
  mut(DECLINED, (L.growth || {}).declined || []);   // dismissed entries kept for a while so they can be restored
  if ((gf.areas || []).length) mut(AREAS, gf.areas.map((a) => ({ name: a.name, n: GROWD.filter((g) => g.areas.includes(a.name) && g.state !== "proposed").length })));

  // ---- sentences on Today ----
  LV.dateLong = D(today).toLocaleDateString(undefined, { weekday: "long", day: "numeric", month: "long" });
  const plan = todayPlan(meetings, now, today, plus(today, 1), esc, plural);   // one clock: `now`, `today` and each meeting's `at` are all this computer's local time
  LV.todayLater = plan.later;
  LV.nextLine = plan.line;
  const nw = nextM ? (nextM.date === today ? "Today" : nextM.date === plus(today, 1) ? "Tomorrow" : nextM.d) + " " + nextM.t : "";
  LV.nextAt = nextM ? nextM.at : null; LV.nextWhen = nw;
  LV.nextCard = nextM ? `<div class="card-h"><h2>Next meeting</h2><span class="mono muted" id="cd">${esc(nw)}</span></div><h3 class="u-fs-20 u-mb8">${esc(nextM.n)}</h3><p class="u-mb16 muted">${esc((nextM.w || []).slice(0, 3).join(", "))}. ${nextM.ag.length ? `${nextM.ag.length} agenda ${nextM.ag.length === 1 ? "item" : "items"} recorded.` : "No agenda items recorded."}</p>${nextM.ag.length ? `<ul class="rows u-mb12">${nextM.ag.slice(0, 2).map((x) => `<li><span class="t">${esc(x[0])}</span></li>`).join("")}</ul>` : ""}<a class="btn" href="#meetings" data-gomeet="${MEET.indexOf(nextM)}">Prepare${nextM.ag.length > 2 ? ` · all ${nextM.ag.length} agenda items` : ""}</a>`
    : `<div class="card-h"><h2>Next meeting</h2></div><p class="muted">No more meetings this week.</p>`;
  const moreW = Math.max(0, Object.keys(WANT).length - 3);
  LV.moreWaitingHtml = moreW ? `<a class="more" href="#questions">${plural(moreW, "more person", "more people")}</a>` : "";
  const think = S0.thinking || [];   // "How Mantis thinks": five answers, each line with the file it came from (tools/thinking.py, read-only)
  LV.thinkingHtml = think.length ? `<div class="hist rise"><button class="gh hh" data-hh><span class="nm">How Mantis thinks</span>${CHEV}</button><div class="acc"><div class="in">${think.map((s) => `<h3 class="muted u-mb6">${esc(s.question)}</h3><ul class="rows">${s.lines.map((l) => `<li><span class="t">${esc(l.text)}${l.source ? `<details class="hdet"><summary>Details</summary><p class="muted">Evidence: ${esc(l.source)}</p></details>` : ""}</span></li>`).join("")}</ul>`).join("")}</div></div></div>` : "";
  LV.healthNeeds = ((groupsH.find((g) => g.group === "needs") || {}).items || []).length;   // only what the owner can act on marks the settings button
  LV.healthLink = nHealth ? `<a href="#health">${plural(nHealth, "item needs", "items need")} a look in System health</a>` : "";
};
window.rebuildLive();

/* ---- screens that need live content: Changes, Sources, a feature page ---- */
function changesInner() {
  const c = LV.counts;
  return `<div class="card-h"><h2>What changed</h2><span class="hint mono">${LV.pullAt ? "From the pull of " + LV.pullAt : "No pull yet"}</span></div>` +
    (LV.pullAt ? `<div class="mini"><span>Jira <b>${c.jn}</b> new · <b>${c.jc}</b> changed</span><span>Confluence <b>${c.cn}</b> new · <b>${c.cc}</b> changed</span></div>` : "") +
    (TOPICS.length ? TOPICS.slice(0, 3).map((x, i) => topicRow(x, i)).join("") + `<div class="acc more-acc"><div class="in">${TOPICS.slice(3).map((x, i) => topicRow(x, i + 3)).join("")}</div></div>` + (TOPICS.length > 3 ? `<button class="more" data-more>${TOPICS.length - 3} more topics</button>` : "") : `<p class="zero">${LV.pullAt ? "Nothing new since the pull before." : "No pull yet. Press Start a pull."}</p>`);
}
function topicRow(x) {
  return `<div class="tp"><button class="tph hh" data-tp>${x.hot ? '<span class="pulse" title="Ties to an overdue task"></span>' : '<span class="sp"></span>'}<span class="t"><b>${esc(x.t)}</b><small>${esc(x.s)}</small></span><span class="tag">${esc(x.tag)}</span>${CHEV}</button><div class="acc"><div class="in"><p class="tpb">${x.more ? esc(x.more) + " " : ""}<span class="srcl">Source: pull of ${esc(LV.pullAt)}</span><a href="${UI.cardUrl(x.slug)}">Open card</a></p></div></div></div>`;
}
