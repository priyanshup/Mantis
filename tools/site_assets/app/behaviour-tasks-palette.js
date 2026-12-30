/* v6 behaviour: add and edit tasks, drag between groups, inbox, command palette, zing */
const REDUCED=matchMedia("(prefers-reduced-motion: reduce)").matches;
const go=h=>{ if(location.hash==="#"+h) show(h); else location.hash=h; };
function updInbox(){ const n=inboxCount(); $$("[data-ibadge]").forEach(b=>{ b.textContent=n; b.hidden=!n; }); }   /* the inbox count on every Sources link (sidebar, menu, phone bar) */
const _rr=rerenderPlan; rerenderPlan=function(openDecide){ const inp=$("#addin"), val=inp?inp.value:"", foc=inp&&document.activeElement===inp; _rr(openDecide); const n=$("#addin"); if(n){ n.value=val; if(foc) n.focus(); syncAdd(); } };

/* quick add */
function syncAdd(){ const o=$("#addopts"); if(o){ o.innerHTML=addOptsHtml(); const f=ST.addf; o.classList.toggle("has",!!(($("#addin")||{}).value||Object.keys(f.man).length||$(".pop"))); } }
function resetAdd(){ ST.addf={p:"medium",due:"",g:"Other tasks",ask:"",man:{},auto:{}}; syncAdd(); }
function addTask(){ const inp=$("#addin"), v=inp.value.trim(); if(!v){ toast("Type the task first"); return; } const f=ST.addf, k=2000+ST.nid++;
  const x={k,t:v,p:f.p,due:f.due,g:f.g,ask:f.ask,n:"",est:0,rem:"",src:"Added by you"}; ST.newTasks.push(x); ST.openName=x.g; inp.value=""; resetAdd(); rerenderPlan(); $("#addin").focus();
  const row=$(`#plan .trow[data-k="${k}"]`); if(row){ row.classList.add("flash"); setTimeout(()=>row.classList.remove("flash"),1900); }
  toast(`Added to ${x.g}`,()=>{ ST.edits[k]=Object.assign(ST.edits[k]||{},{del:true}); rerenderPlan(); }); }
function openAo(btn,kind){ $$(".pop").forEach(p=>p.remove()); const r=btn.getBoundingClientRect(), pop=document.createElement("div"); pop.className="pop"; pop.setAttribute("role","menu"); let h="";
  if(kind==="due"){ openCal(btn,{value:ST.addf.due,onPick:iso=>{ ST.addf.man.due=true; ST.addf.due=iso; syncAdd(); const i=$("#addin"); i&&i.focus(); }}); return; }
  if(kind==="p") h=["high","medium","low"].map(p=>`<button data-aov="p:${p}" class="${ST.addf.p===p?"cur":""}">${PN[p]}</button>`).join("");
  if(kind==="due") h=[["0","Today"],["1","Tomorrow"],["7","Next week"],["x","No date"]].map(([v,l])=>`<button data-aov="due:${v}">${l}</button>`).join("");
  if(kind==="g"){ pop.classList.add("gpop"); h=`<input class="field" data-gq placeholder="Find or create a group" autocomplete="off"><div class="gopts" id="gopts">${gOpts("")}</div>`; }
  pop.innerHTML=h; pop.style.left=(r.left+scrollX)+"px"; pop.style.top=(r.bottom+scrollY+6)+"px"; document.body.appendChild(pop); const i=pop.querySelector("input"); if(i) i.focus(); }
function gOpts(q){ const ql=q.trim().toLowerCase(), names=groupNames(), feats=FEATS.map(f=>f.title).filter(n=>!names.includes(n)), has=n=>!ql||n.toLowerCase().includes(ql);
  const rows=[...names.filter(has).map(n=>[n,"Group"]),...feats.filter(has).map(n=>[n,"Feature card"])]; const exact=[...names,...feats].some(n=>n.toLowerCase()===ql);
  if(q.trim()&&!exact) rows.push([q.trim(),"Create new group"]);
  return rows.map((r,i)=>`<button data-aov="g:${esc(r[0])}" class="${i===0?"sel":""} ${ST.addf.g===r[0]?"cur":""}">${r[1]==="Create new group"?"Create “"+esc(r[0])+"”":esc(r[0])}<span class="hint">${r[1]}</span></button>`).join("")||`<p class="u-p-8 zero">Nothing yet. Keep typing to create it.</p>`; }
function setAdd(kind,val){ if(kind==="g") ST.extraGroups.add(val); const f=ST.addf; f.man[kind]=true; if(kind==="due") f.due=val==="x"?"":addDays(+val); else f[kind]=val; syncAdd(); $$(".pop").forEach(p=>p.remove()); const i=$("#addin"); i&&i.focus(); }
document.addEventListener("input",e=>{ if(e.target.dataset&&e.target.dataset.gq!==undefined){ $("#gopts").innerHTML=gOpts(e.target.value); return; } if(e.target.id!=="addin") return; const r=parseTask(e.target.value), f=ST.addf; f.auto={};
  [["p","medium"],["due",""],["g","Other tasks"]].forEach(([k,d])=>{ if(!f.man[k]){ if(r[k]!==undefined){ f[k]=r[k]; f.auto[k]=true; } else f[k]=d; } }); f.ask=r.ask||""; syncAdd(); });
document.addEventListener("keydown",e=>{
  if(e.target.id==="tf-t"&&e.key==="Enter"){ e.preventDefault(); saveTask($(".tf")); return; }
  if(e.target.id==="addin"&&e.key==="Enter"){ e.preventDefault(); addChecked(); return; }
  if(e.target.dataset&&e.target.dataset.gq!==undefined){ const o=$$("#gopts button"); let i=o.findIndex(x=>x.classList.contains("sel"));
    if(e.key==="ArrowDown"||e.key==="ArrowUp"){ e.preventDefault(); o.forEach(x=>x.classList.remove("sel")); i=e.key==="ArrowDown"?Math.min(i+1,o.length-1):Math.max(i-1,0); if(o[i]){ o[i].classList.add("sel"); o[i].scrollIntoView({block:"nearest"}); } return; }
    if(e.key==="Enter"){ e.preventDefault(); const t=o[Math.max(i,0)]; if(t){ const [k,v]=t.dataset.aov.split(/:(.+)/); setAdd(k,v); } return; } }
  if(e.target.dataset&&e.target.dataset.edit!==undefined&&(e.key==="Enter"||e.key===" ")){ e.preventDefault(); openTask(+e.target.dataset.edit); return; }
  if(e.key==="Escape"&&e.target.id==="addin"){ e.target.blur(); return; }
  if(e.key.toLowerCase()==="n"&&!e.ctrlKey&&!e.metaKey&&!e.altKey&&!/INPUT|TEXTAREA|SELECT/.test((document.activeElement||{}).tagName||"")&&!layer.innerHTML){ e.preventDefault(); go("tasks"); setTimeout(()=>{ const i=$("#addin"); if(i){ i.focus(); i.scrollIntoView({block:"center",behavior:REDUCED?"auto":"smooth"}); } },location.hash==="#tasks"?0:420); } });

/* editor */
function openTask(k){ const x=allTasks().find(t=>t.k===k); if(!x) return; const fromAll=!!$(".drawer.fix"); ST.backAll=fromAll; drawer("Edit task",taskForm(x),"wide"); if(fromAll) $(".drawer .hd").insertAdjacentHTML("afterbegin",'<button class="link back" data-backall>← All tasks</button>'); $$("[data-grow]").forEach(growEl); }
function saveTask(f){ const k=+f.dataset.k, g=$("#tf-g").value.trim(); if(!$("#tf-t").value.trim()){ toast("A task needs a name"); return; }
  if(g&&!groupNames().includes(g)) ST.extraGroups.add(g); const pe=$("#tf-p .on"), ee=$("#tf-e .on");
  ST.edits[k]=Object.assign(ST.edits[k]||{},{t:$("#tf-t").value.trim(),p:pe?pe.dataset.tfp:"medium",due:$("#tf-due").dataset.v||"",g:g||"Other tasks",n:$("#tf-n").value,ask:$("#tf-ask").value,rem:$("#tf-rem").dataset.v||"",est:ee?+ee.dataset.tfe:0});
  const sp=$("#tf-s .on"); if(sp&&sp.dataset.tfs!==statusOf(taskByK(k))) ST.status[k]=sp.dataset.tfs;
  ST.openName=ST.edits[k].g; afterEdit(); rerenderPlan(); LV.saveNow().then(ok=>{ if(ok) toast("Saved"); }); }

/* drag between groups */
function moveTaskTo(k,gname,tk,before){ initManual(); const snap=JSON.stringify(ST.manual), prev=ST.edits[k]?{...ST.edits[k]}:null, ps=ST.sort;
  Object.values(ST.manual.items).forEach(a=>{ const i=a.indexOf(k); if(i>=0) a.splice(i,1); }); const arr=(ST.manual.items[gname]=ST.manual.items[gname]||[]);
  if(tk==null) arr.push(k); else { let i=arr.indexOf(tk); if(i<0) i=arr.length; if(!before) i++; arr.splice(i,0,k); }
  if(!ST.manual.groups.includes(gname)) ST.manual.groups.push(gname); ST.edits[k]=Object.assign(ST.edits[k]||{},{g:gname}); ST.sort="mine"; ST.openName=gname; rerenderPlan();
  toast(gname==="Other tasks"?"Taken out of its group":`Moved to ${gname}`,()=>{ ST.manual=JSON.parse(snap); if(prev) ST.edits[k]=prev; else delete ST.edits[k]; ST.sort=ps; rerenderPlan(); }); }
document.addEventListener("dragstart",()=>{ const p=$("#plan"); if(p) p.classList.add("drag-on"); });
document.addEventListener("dragend",()=>{ const p=$("#plan"); if(p) p.classList.remove("drag-on"); $$(".drop-on,.over").forEach(x=>x.classList.remove("drop-on","over")); });
document.addEventListener("dragover",e=>{ const d=ST.drag; if(!d||d.t!=="row") return; d.x=null; let el;
  if(el=e.target.closest("[data-dropz]")){ if(d.g!=="Other tasks"&&d.g!=="__flat"){ e.preventDefault(); e.stopImmediatePropagation(); clearIns(); el.classList.add("over"); d.x={zone:true}; } return; }
  el=e.target.closest("#plan .trow[draggable]"); if(el&&+el.dataset.k!==d.k&&el.closest(".grp").dataset.name!==d.g){ e.preventDefault(); e.stopImmediatePropagation(); const r=el.getBoundingClientRect(), before=(e.clientY-r.top)<r.height/2; clearIns(); $$(".drop-on").forEach(x=>x.classList.remove("drop-on")); el.classList.add(before?"ins-before":"ins-after"); d.x={tk:+el.dataset.k,g:el.closest(".grp").dataset.name,before}; return; }
  const gh=e.target.closest("#plan .gh"), g=gh&&gh.closest(".grp"); if(g&&g.dataset.name!==d.g){ e.preventDefault(); e.stopImmediatePropagation(); clearIns(); $$(".drop-on").forEach(x=>x.classList.remove("drop-on")); g.classList.add("drop-on"); d.x={g:g.dataset.name,tk:null}; } },true);
document.addEventListener("drop",e=>{ const d=ST.drag; if(!d||!d.x) return; e.preventDefault(); e.stopImmediatePropagation(); const x=d.x; ST.drag=null; clearIns(); $$(".drop-on,.over").forEach(y=>y.classList.remove("drop-on","over")); const p=$("#plan"); p&&p.classList.remove("drag-on");
  if(x.zone) moveTaskTo(d.k,"Other tasks",null,false); else moveTaskTo(d.k,x.g,x.tk,x.before); },true);

/* clicks */
document.addEventListener("click",e=>{ const t=e.target; let b;
  if(b=t.closest("[data-edit]")){ openTask(+b.dataset.edit); return; }
  if(b=t.closest("[data-tfp]")){ $$("#tf-p .chip").forEach(x=>x.classList.toggle("on",x===b)); return; }
  if(b=t.closest("[data-tfs]")){ $$("#tf-s .chip").forEach(x=>{ x.classList.toggle("on",x===b); x.setAttribute("aria-pressed",x===b); }); return; }
  if(b=t.closest("[data-tfe]")){ $$("#tf-e .chip").forEach(x=>x.classList.toggle("on",x===b)); return; }
  if(b=t.closest("[data-tfd]")){ setDate($("#tf-due"),b.dataset.tfd==="x"?"":addDays(+b.dataset.tfd)); return; }
  if(b=t.closest("[data-tfmore]")){ $("#tf-more").classList.toggle("open"); return; }
  if(b=t.closest("[data-tfsave]")){ saveTask(b.closest(".tf")); return; }
  if(b=t.closest("[data-tfdone]")){ const k=+b.closest(".tf").dataset.k; afterEdit(); doneTask(k); return; }
  if(b=t.closest("[data-tfdel]")){ const k=+b.closest(".tf").dataset.k, prev=ST.edits[k]?{...ST.edits[k]}:null; ST.edits[k]=Object.assign(ST.edits[k]||{},{del:true}); afterEdit(); rerenderPlan(); toast("Task deleted",()=>{ if(prev) ST.edits[k]=prev; else delete ST.edits[k]; rerenderPlan(); }); return; }
  if(b=t.closest("[data-ao]")){ const o=$(".pop"); if(o&&o.dataset.ao===b.dataset.ao){ o.remove(); return; } openAo(b,b.dataset.ao); const p=$(".pop"); if(p) p.dataset.ao=b.dataset.ao; return; }
  if(b=t.closest("[data-aov]")){ const [k,v]=b.dataset.aov.split(/:(.+)/); setAdd(k,v); return; }
  if(b=t.closest("[data-inbox]")){ ST.sview="Inbox"; go("sources"); return; }
  if(b=t.closest("[data-ibx]")){ const id=b.dataset.ibx; if(id[0]==="p") ST.inbox.splice(+id.slice(1),1); else delete ST.ans[id.slice(1)]; (($("#dbody")||$("#inboxlist"))||{}).innerHTML=inboxHtml(); const sb=$("#sbar"); if(sb) sb.outerHTML=sbarHtml(); return; } });

document.addEventListener("click",()=>setTimeout(updInbox,0));

/* command palette: what is on this computer already (actions, pages, features, questions, people, meetings, tasks, documents, sources), grouped by type. No model, no new data.
   Documents come from the same index the content pages' search box uses (search.json), so Ctrl K finds a page, epic or note on both halves of the site.
   Ask Mantis (a paid model call) is never a result: it is a separate button, never selected, never reached by the arrows or Enter. Here it only hands the
   question to the content pages' search box (Library), where the call starts on a click on its Ask row or Ctrl+Enter, as it always has. */
const SEARCH_CAP=3, SEARCH_ALL=new Set(), SEARCH_ORDER=["Actions","Pages","Features","Questions","People","Meetings","Tasks","Documents","Sources"];
const DOC_KIND={"Confluence page":"Confluence page","Epic":"Epic","Story":"Story","Knowledge doc":"Notes and prep","Mantis doc":"About Mantis"};
let SIDX=null; const loadSidx=()=>SIDX?Promise.resolve(SIDX):fetch("search.json",{cache:"no-store"}).then(r=>r.ok?r.json():[]).then(d=>(SIDX=Array.isArray(d)?d:[])).catch(()=>(SIDX=[]));
const ASK_DRAFT="mantis-ask-draft";   // read once by the content pages' search box (pages/js/palette.js), which opens with the question typed and nothing started
function askHandOff(q){ try{ sessionStorage.setItem(ASK_DRAFT,q); }catch(e){ toast("Could not hand the question over. Open Library and press Ctrl K."); return; } location.href="library.html"; }
function search(){ if(!layer.innerHTML) ST.ret=document.activeElement&&document.activeElement!==document.body?document.activeElement:$("#b-find"); layer.innerHTML=`<div class="scrim"></div><div class="srch" role="dialog" aria-label="Search and commands"><input id="cmdq" placeholder="Search, or type a command" autocomplete="off" role="combobox" aria-expanded="true" aria-controls="cmdl" aria-autocomplete="list"><ul class="rows" id="cmdl" role="listbox" aria-label="Results"></ul></div>`; layer.querySelector(".scrim").onclick=close; const inp=$("#cmdq"); let sel=0, items=[];
  const all=()=>[{g:"Actions",l:"Add a task",h:"Quick add on Tasks",a:()=>{ close(); go("tasks"); setTimeout(()=>{ const i=$("#addin"); i&&i.focus(); },420); }},{g:"Actions",l:"Capture a note, file or follow-up",h:"Opens Capture",a:()=>{ close(); UI.invoke("capture-open"); }},{g:"Actions",l:"Fetch and preview updates",h:"Opens Sources, Updates",a:()=>{ close(); ST.sview="Updates"; go("sources"); }},{g:"Actions",l:"Open the inbox",h:"Captured notes and files",a:()=>{ close(); ST.sview="Inbox"; go("sources"); }},{g:"Actions",l:"Keyboard shortcuts",h:"",a:()=>{ close(); showKeys(); }},
    ...UI.navItems().map(x=>({g:"Pages",l:"Go to "+x.label,h:"",a:()=>{ close(); if(x.href) location.href=x.href; else if(x.action){ const b=$("#b-"+x.action); if(b) b.click(); } else go(x.id); }})),
    ...FEATS.map(f=>({g:"Features",l:f.title,h:STAGES[f.stage]||"",a:()=>{ close(); location.href=UI.cardUrl(f.slug); }})),
    ...QALL.map((q,i)=>({g:"Questions",l:q.q,h:[q.who==="You"?"Not waiting on others":q.who,fassoc(q)].join(" · "),a:()=>{ close(); QF.who="Anyone"; QF.feat="All features"; QF.pri="Any priority"; ST.qOwn="all"; ST.qx.add(i); go("questions"); }})),
    ...PEOPLE.map(p=>({g:"People",l:p.name,h:p.role,a:()=>{ close(); QF.who=p.name; QF.feat="All features"; QF.pri="Any priority"; ST.qGroup="Who"; ST.qOwn="all"; go("questions"); }})),
    ...MEET.map((m,i)=>({g:"Meetings",l:m.n,h:m.d+" "+m.t,a:()=>{ close(); go("meetings"); setTimeout(()=>{ const r=$(`[data-mi="${i}"]`); if(r) r.click(); },60); }})),
    ...allTasks().map(x=>({g:"Tasks",l:x.t,h:TLABEL[statusOf(x)]+(x.g&&x.g!=="Other tasks"?" · "+x.g:""),a:()=>openTask(x.k)})),
    ...(SIDX||[]).filter(r=>DOC_KIND[r.k]&&r.u).map(r=>({g:"Documents",l:r.t,x:((r.x||"")+" "+(r.w||"")).toLowerCase(),h:DOC_KIND[r.k]+(r.w?" · "+r.w:""),a:()=>{ close(); location.href=r.u; }})),
    ...FILT.map(f=>({g:"Sources",l:f.label,h:f.kind+" · "+f.found,a:()=>{ close(); go("sources"); }})),...RECENT.map(r=>({g:"Sources",l:r.title,h:r.kind+" · "+r.date,a:()=>{ close(); go("sources"); }}))];
  const draw=()=>{ const q=inp.value.trim().toLowerCase(), base=all(), terms=q.split(/\s+/).filter(Boolean), hits=q?base.filter(x=>x.l.toLowerCase().includes(q)||(x.x!==undefined&&q.length>2&&terms.every(t=>x.l.toLowerCase().includes(t)||x.x.includes(t)))):base.filter(x=>x.g==="Actions"||x.g==="Pages").slice(0,9), by={};
    hits.forEach(x=>(by[x.g]=by[x.g]||[]).push(x)); items=[]; let html="";
    SEARCH_ORDER.filter(g=>by[g]).forEach(g=>{ const rows=SEARCH_ALL.has(g)?by[g]:by[g].slice(0,SEARCH_CAP); html+=`<li class="sgh" role="presentation">${g}<span class="m">${by[g].length>rows.length?`${rows.length} of ${by[g].length}`:by[g].length}</span></li>`; rows.forEach(x=>{ items.push(x); html+=`<li id="ci${items.length-1}" role="option" aria-selected="${items.length-1===sel}" class="${items.length-1===sel?"sel":""}" data-ci="${items.length-1}"><span class="t clamp">${esc(x.l)}</span>${x.h?`<span class="hint">${esc(x.h)}</span>`:""}</li>`; });
      if(by[g].length>rows.length){ const more={g,l:`Show all ${by[g].length} in ${g}`,h:"",a:()=>{ SEARCH_ALL.add(g); draw(); inp.focus(); }}; items.push(more); html+=`<li id="ci${items.length-1}" role="option" aria-selected="${items.length-1===sel}" class="${items.length-1===sel?"sel":""} smore" data-ci="${items.length-1}"><span class="t">${esc(more.l)}</span></li>`; } });
    const am=((window.__LIVE||{}).jobs||{}).ask_model, raw=inp.value.trim(), ask=raw.length>2?`<li class="sgh ask" role="presentation"><button type="button" class="btn2" data-askhand><span class="paid">Paid</span>Ask Mantis: ${esc(raw.endsWith("?")?raw:raw+"?")}</button><span class="hint">One paid model call, run by ${am?esc(am):"the default model (none is set for Ask)"}. It sends your question and the best-matching passages from your sources (about 4,000 tokens). This opens the question in Library; nothing runs until you press Ask there or Ctrl+Enter.</span></li>`:"";
    html+=`<li class="sgh note" role="presentation">Searches pages, features, questions, people, meetings, tasks, documents and sources on this computer. Enter opens the highlighted result; it never asks a model.</li>`+ask;
    sel=Math.min(sel,Math.max(0,items.length-1)); $("#cmdl").innerHTML=items.length?html:`<li><span class="t muted">Nothing found${q?` for "${esc(inp.value.trim())}"`:""}. Decisions and diagrams are in Library.</span></li>`+ask; inp.setAttribute("aria-activedescendant",items.length?"ci"+sel:""); const s=$("#cmdl .sel"); if(s) s.scrollIntoView({block:"nearest"}); };
  inp.oninput=()=>{ sel=0; SEARCH_ALL.clear(); draw(); }; inp.onkeydown=e=>{ if(e.key==="ArrowDown"){ e.preventDefault(); sel=Math.min(sel+1,items.length-1); draw(); } if(e.key==="ArrowUp"){ e.preventDefault(); sel=Math.max(sel-1,0); draw(); } if(e.key==="Enter"&&(e.ctrlKey||e.metaKey)){ e.preventDefault(); const b=$("#cmdl [data-askhand]"); if(b) b.click(); return; } if(e.key==="Enter"&&items[sel]){ items[sel].a(); } };
  $("#cmdl").onclick=e=>{ if(e.target.closest("[data-askhand]")){ const q=inp.value.trim(); close(); askHandOff(q); return; } const li=e.target.closest("[data-ci]"); if(li) items[+li.dataset.ci].a(); }; draw(); UI.focusLayer(layer.querySelector(".srch"),"#cmdq");
  if(!SIDX) loadSidx().then(()=>{ if($("#cmdq")===inp) draw(); }); }
$("#b-find").onclick=search;

updInbox();
const afterEdit=()=>{ if(ST.backAll){ drawer("All tasks",allTab("Open"),"wide fix"); } else close(); };
document.addEventListener("click",e=>{ if(e.target.closest("[data-backall]")) drawer("All tasks",allTab("Open"),"wide fix"); });
document.addEventListener("click",e=>{ if(e.target.closest("[data-dupadd]")){ ST.dup.hold=""; addTask(); } });   /* Add anyway on a held likely duplicate */
