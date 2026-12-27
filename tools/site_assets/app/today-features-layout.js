/* v11: week back in the right column (whole week, vertical), Features as a ruled list, plainer people lines */


const raiseRow=(i,j,a)=>`<li class="trow ${ST.raised.has(i+"-"+j)?"done":""}"><button class="ck" data-raise="${i}-${j}" aria-pressed="${ST.raised.has(i+"-"+j)}" aria-label="Mark as raised">${CK}</button><span class="t clamp">${esc(a[0])}</span><span class="when">${esc(a[1])}</span></li>`;
function meetDetail(i){ const m=MEET[i], names=m.w.slice(0,4).join(", ")+(m.w.length>4?` and ${m.w.length-4} more`:"");
  return `<button class="link mback" data-act="meeting-back">← All meetings</button><div class="card-h"><h2>${esc(m.n)}</h2><span class="mono muted">${DATES[m.d]?esc(DATES[m.d])+", ":""}${m.d} ${m.t}</span><button class="link" data-act="meeting-edit" data-id="${esc(m.id)}">Edit</button></div><p class="u-maxw-60ch">${m.why?esc(m.why):`<span class="muted">No purpose is recorded for this meeting.</span>`}</p>
  <h2 class="u-m-22-0-4">Discussion items</h2>${meetAgendaHtml(i)}
  <div class="u-mt18 acts"><button class="btn2" data-take data-mi-take="${i}">Capture takeaways</button></div>
  <details class="hdet u-mt18"><summary>Participants and supporting context</summary><p class="mono muted">${esc(m.w.join(", ")||"No attendees recorded.")}</p><p class="muted">${m.scope==="one_to_one"?"One-to-one: includes your follow-ups for this person.":m.scope==="group"?"Group meeting: lists questions and changes on its subjects. A follow-up for one attendee appears only if it is tied to those subjects.":""}</p></details>`; }
/* Capture takeaways opens a focused form. Saving writes one file to the inbox for the next pull: no knowledge, Jira or publication changes now. */
function takeawaysForm(i){ const m=MEET[i];
  return `<div id="take"><label class="lbl" for="tk-title">Title</label><input id="tk-title" class="field" value="${esc(m.n)}, ${DATES[m.d]}"><label class="lbl" for="tk-text">Takeaways</label><textarea id="tk-text" class="u-minh-110 field" data-grow placeholder="What was said or decided."></textarea><div class="acts"><button class="btn" data-savetake>Save to inbox</button><span class="hint">Saved to the inbox and processed on the next pull. It is not written to knowledge, Jira or any published page.</span></div></div>`; }
document.addEventListener("click",e=>{ const b=e.target.closest&&e.target.closest(".frow[data-f]"); if(b&&b.dataset.f==="Promotions") location.hash="promotions"; });
