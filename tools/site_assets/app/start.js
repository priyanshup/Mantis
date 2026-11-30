/* start.js: runs last. Every function exists by now, so the first screen is drawn once, with the final versions.
   Observers that call functions defined in several files start here, not earlier: the loader adds script tags to the page, and an
   observer started too soon ran before its functions existed and threw (the "Something went wrong" flash on load). */
new MutationObserver(m=>{ cancelAnimationFrame(segRaf); segRaf=requestAnimationFrame(()=>{ initSegs(); updCd(); }); }).observe(document.body,{childList:true,subtree:true,attributes:true,attributeFilter:["aria-pressed"]});
initSegs(); updCd();
show(location.hash.slice(1));

/* A page left open past midnight (or a laptop woken the next day) shows yesterday's week. When the date changes, load the page again. */
const dayCheck=()=>{ if(localToday()!==REAL.today) location.reload(); };
setInterval(dayCheck,60000); document.addEventListener("visibilitychange",()=>{ if(!document.hidden) dayCheck(); });

/* After a pull is applied in chat, the page catches up by itself: counts, cards, tasks and the brief are read again. Only a read; it never starts anything. */
setInterval(async()=>{ if(document.hidden||!window.__LIVE.served) return;
  const p=await fetch("api/pull-status",{cache:"no-store"}).then(r=>r.ok?r.json():null).catch(()=>null); if(!p) return;
  const sig=[p.phase,(p.last||{}).at,(p.fetched||{}).at,p.run_open].join("|"); if(!LV.pullSig||sig===LV.pullSig) return;
  const applied=(p.last||{}).at&&(p.last||{}).at!==LV.pullAtRaw&&(p.phase==="applied"||p.phase==="attention");
  try{ await Live.refresh(["tasks","extra","growth","filters","brief","jobs","pullstatus","stat"]); toast(applied?"The pull was applied. Today, the cards, your tasks and the brief are refreshed.":"Pull status updated: "+LV.pullPhase.replace("_"," ")+"."); }
  catch(e){ toast("The pull changed, but the page could not refresh: "+e.message+" Reload it."); } },20000);
