/* motion-delight.js: the tab underline and a few small things. Transform and opacity only; durations come from the motion tokens. */
let segRaf;   /* the next frame in which the tab underlines are placed (start.js) */
/* 1. one sliding underline for every tab group */
const initSegs=()=>$$(".seg").forEach(placeSeg);
/* 4. tasks: snooze, bring back, tick and row linked */
document.addEventListener("click",e=>{ const t=e.target; let b;
  if(b=t.closest("[data-snooze]")){ const k=+b.dataset.snooze, li=b.closest("li"), prev=ST.edits[k]?{...ST.edits[k]}:null; ST.edits[k]=Object.assign(ST.edits[k]||{},{due:addDays(1),snz:true}); collapse(li,()=>rerenderPlan()); toast("Moved to tomorrow",()=>{ if(prev) ST.edits[k]=prev; else delete ST.edits[k]; rerenderPlan(); }); return; }
  if(b=t.closest("[data-unsnz]")){ const k=+b.dataset.unsnz; ST.edits[k]=Object.assign(ST.edits[k]||{},{snz:false}); rerenderPlan(); toast("Back in today's plan"); return; }
  if(b=t.closest("[data-copy]")){ if(b.classList.contains("copied")) return; const old=b.textContent; if(b.children.length) return; b.classList.add("copied"); b.textContent="Copied"; setTimeout(()=>{ b.textContent=old; b.classList.remove("copied"); },1300); }
  if(b=t.closest("[data-act=growth-add-selected],[data-act=growth-add]")){ setTimeout(()=>$$("#gtabs .m").forEach(m=>{ m.classList.remove("bump"); void m.offsetWidth; m.classList.add("bump"); }),b.dataset.act==="growth-add"?30:580); }
  if(b=t.closest("[data-raise]")){ setTimeout(()=>{ const all=$$("[data-raise]"), ul=all[0]&&all[0].closest("ul"); if(!ul) return; const old=ul.parentElement.querySelector(".allr"); const done=all.every(x=>x.getAttribute("aria-pressed")==="true"); if(done&&!old) ul.insertAdjacentHTML("afterend",'<p class="allr">That is all of them.</p>'); if(!done&&old) old.remove(); },20); }
});   // end of the click handler (the mock pull block that closed it was removed)
setInterval(()=>updCd(),30000);
/* 7. small things */
{ let s=false; addEventListener("scroll",()=>{ const n=s?scrollY>6:scrollY>28; if(n!==s){ s=n; $(".top").classList.toggle("scrolled",s); } },{passive:true}); }
/* 5. no entrance replay: main.enter plays when the screen changes (a different hash), not when the same screen is drawn again (a filter, a refresh of the data). */
{ let shownHash=null, done=0; const m=document.querySelector("main");
  if(m) new MutationObserver(()=>{ if(!m.classList.contains("enter")) return; const h=location.hash||"#today"; if(shownHash===h) m.classList.remove("enter"); else { clearTimeout(done); done=setTimeout(()=>m.classList.remove("enter"),600); } shownHash=h; }).observe(m,{attributes:true,attributeFilter:["class"]}); }
