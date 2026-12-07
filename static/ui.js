const $=id=>document.getElementById(id);
const money=n=>"RM "+(n/100).toFixed(2);
const names={grab:"GrabFood",ride:"Grab rides",airasia:"AirAsia",shopee:"Shopee",payment:"Payment"};
const icons={grab:"🍜",ride:"🚗",airasia:"✈️",shopee:"🛍️",payment:"💳"};
const statusText={draft:"Ready to review",checkout:"Awaiting payment",completed:"Confirmed",declined:"Payment declined",advice:"Reply",unavailable:"Unavailable"};
const escapeHTML=value=>String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let state,active=localStorage.getItem("kawan.plan");
async function api(path,data){
  const response=await fetch(path,data===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  let value={};try{value=await response.json()}catch{throw Error(response.status>=500?"Kawan is waking up or busy. Please try again in a few seconds.":"Unexpected response from the server.")}
  if(!response.ok)throw Error(value.error||"Request failed");return value;
}
const pages=["desk","activity","memory","connections","food","flights","rides","payments","shop","reminders","insights"];
function route(){
  const tab=pages.includes(location.hash.slice(1))?location.hash.slice(1):"desk";
  document.querySelectorAll(".page").forEach(p=>p.hidden=p.id!==tab);
  document.querySelectorAll("nav a").forEach(a=>a.classList.toggle("active",a.hash==="#"+tab));
  if(tab==="insights")window.loadInsights?.();
}
const localDay=new Intl.DateTimeFormat("en-MY",{timeZone:"Asia/Kuala_Lumpur",weekday:"short",day:"numeric",month:"short",year:"numeric"});
const localClock=new Intl.DateTimeFormat("en-MY",{timeZone:"Asia/Kuala_Lumpur",hour:"numeric",minute:"2-digit",hour12:true});

/* Toast notices: every module writes to #notice; this keeps messages visible and lets them fade. */
let noticeTimer;
new MutationObserver(()=>{
  const box=$("notice");clearTimeout(noticeTimer);
  if(!box.textContent)return;
  box.classList.toggle("good",/saved|enabled|thanks|approved|confirmed/i.test(box.textContent));
  noticeTimer=setTimeout(()=>{box.textContent=""},box.classList.contains("good")?3500:9000);
}).observe($("notice"),{childList:true,characterData:true,subtree:true});
$("notice").addEventListener("click",()=>{$("notice").textContent=""});

function highlight(value){
 const parts=String(value).split(/(RM\s*\d+(?:\.\d{1,2})?|\b\d{1,2}:\d{2}(?:\s?[ap]m)?\b|\b\d{1,2}\s?[ap]m\b)/gi);
 return parts.map((part,index)=>index%2?'<mark class="'+(/^RM/i.test(part)?'cost-tag':'time-tag')+'">'+escapeHTML(part)+'</mark>':escapeHTML(part)).join("");
}
const STEP=/^\s*[-•*]?\s*(?:(\d{4}-\d{2}-\d{2})\s+)?(\d{1,2}:\d{2}(?:\s?[AaPp][Mm])?|To arrange)\s*(?:—|–|-|:|\s{2,})\s*(.+)$/;
function timeline(lines){
 let lastDay="";
 return '<ol class="timeline">'+lines.map(([,day,time,text])=>{
   const dayLabel=day&&day!==lastDay?'<span class="tl-day">'+escapeHTML(localDay.format(new Date(day+"T12:00:00+08:00")))+'</span>':"";
   if(day)lastDay=day;
   return '<li>'+dayLabel+'<time>'+escapeHTML(time)+'</time><span>'+highlight(text)+'</span></li>';
 }).join("")+'</ol>';
}
function brief(text){
 const body=String(text||"").trim();
 const lines=body.split("\n");
 const steps=[],seen=new Set(),other=[];
 for(const line of lines){
   const m=line.match(STEP);
   if(m){const k=m[2]+m[3].slice(0,24);if(!seen.has(k)){seen.add(k);steps.push(m)}}
   else if(line.trim()&&!/^details:?$/i.test(line.trim()))other.push(line.trim());
 }
 const prose=other.join("\n");
 const first=prose.match(/^.{1,210}?(?:[.!?](?=\s|$)|[。！？]|\n|$)/u)?.[0].trim()
    || (prose.length>210?prose.slice(0,180).replace(/\s+\S*$/,"")+"…":prose);
 let rest=prose.startsWith(first)?prose.slice(first.length).trim():prose;
 let weather="";
 rest=rest.split("\n").filter(line=>{
   if(/^(Open-Meteo for|Forecast unavailable)/.test(line)){const rain=Number(line.match(/rain probability (\d+)/)?.[1]??-1);weather='<p class="weather">'+(rain>=50?"🌧️ ":rain>=0?"🌤️ ":"☁️ ")+escapeHTML(line)+(rain>=50?" Bring an umbrella and leave a little earlier.":"")+'</p>';return false}
   return true;
 }).join("\n").trim();
 return '<p class="brief">'+highlight(first)+'</p>'+weather+(steps.length>=2?timeline(steps):"")+(rest?'<details class="more"><summary>More details</summary><div>'+highlight(rest)+'</div></details>':'');
}
function reminderCard(plan){
 const r=plan.reminder;
 if(r.status==="saved"){
   const due=new Date(r.due*1000);
   return '<article class="panel alarm-card"><div class="receipt-head"><span class="saved-label">✓ Reminder saved</span></div><h2>'+escapeHTML(r.title)+'</h2><div class="alarm-when"><time datetime="'+due.toISOString()+'">'+localClock.format(due)+'</time><span>'+localDay.format(due)+' · MYT</span></div>'+(r.inferred?'<p class="clock-note">AM/PM was inferred from your request.</p>':'')+'<a class="reminder-link" href="#reminders">View reminders →</a></article>';
 }
 return '<article class="panel alarm-card"><h2>'+escapeHTML(r.title)+'</h2><p>When should I remind you?</p><form class="quick-time" data-reminder="'+plan.id+'"><label>Date (MYT)<input name="date" type="date" required value="'+escapeHTML(r.date)+'"></label><label>Time<input name="time" type="time" required></label><button>Save reminder</button></form></article>';
}
function feedbackBox(plan){
 const rated=state.feedback?.[plan.id];
 if(rated)return '<div class="feedback done">'+(rated>0?"👍":"👎")+' Thanks — your feedback helps us improve Kawan.</div>';
 return '<form class="feedback" data-feedback="'+plan.id+'"><span>Was this helpful?</span><button type="button" class="ghost" data-rate="1" aria-label="Helpful">👍</button><button type="button" class="ghost" data-rate="-1" aria-label="Not helpful">👎</button><input name="comment" maxlength="500" placeholder="Optional: what would make it better?" hidden><button name="send" hidden>Send</button></form>';
}
function thinking(){
 const name=escapeHTML(state?.memory?.name||"Pip");
 $("planview").innerHTML='<article class="panel thinking-card" aria-busy="true"><div class="dots"><i></i><i></i><i></i></div><p id="think-line">'+name+' is reading your request…</p><div class="skeleton"></div><div class="skeleton short"></div></article>';
 const steps=["Checking merchant catalogs…","Comparing prices in sen…","Checking your budget and preferences…","Putting your plan together…"];
 let i=0;return setInterval(()=>{const el=$("think-line");if(el)el.textContent=steps[i++%steps.length]},1600);
}
function howItWorks(){
 return '<ol class="how" aria-label="How Kawan works"><li><b>Ask in your own words</b><span>English, Bahasa Melayu or 中文 — type or speak.</span></li><li><b>Review one plan</b><span>Prices, vouchers, timing and your budget, checked for you.</span></li><li><b>Approve once</b><span>One test payment books every service together.</span></li></ol>';
}
function stepper(status){
 const at={draft:0,checkout:1,declined:1,completed:3}[status]??0;
 return '<ol class="stepper'+(status==="declined"?" failed":"")+'" aria-label="Progress">'+["Review plan","Pay once","Confirmed"].map((s,i)=>'<li class="'+(i<at?"done":i===at?"now":"")+'"'+(i===at?' aria-current="step"':'')+'>'+s+'</li>').join("")+'</ol>';
}
function mood(plan){
 const el=$("bubble");if(!el||!state)return;
 const greet={draft:"Here’s your plan — have a look below, then approve once.",checkout:"Waiting for your payment approval. I’ll check as soon as you’re back.",completed:"All booked! Your receipts are saved in Activity.",declined:"No worries — nothing was charged. Ask me again anytime.",advice:"I’ve answered below. Want me to book anything?",unavailable:"I couldn’t find that in the demo catalog — try one of the quick taps."};
 el.textContent=document.body.classList.contains("thinking")?"Give me a moment — checking prices, vouchers and your budget…":plan?(plan.reminder?"Reminder noted. I’ll nudge you on time.":greet[plan.status]||greet.draft):"Hi! I can plan food, rides, flights and shopping in one go.";
}
function renderFacts(){
 const box=$("facts");if(!box||!state)return;const m=state.memory;
 box.innerHTML=[m.budget?"💰 Budget "+money(m.budget):"💰 No budget cap",m.mild?"🌿 Mild food":"🌶️ Any spice",window.kawanArea?"📍 "+window.kawanArea:""].filter(Boolean).map(x=>'<li>'+escapeHTML(x)+'</li>').join("");
}
window.renderFacts=renderFacts;
function count(){const n=$("prompt").value.length,c=$("count");c.textContent=n+" / 800";c.classList.toggle("near",n>700)}
$("prompt").addEventListener("input",count);
function greeting(){const h=Number(new Intl.DateTimeFormat("en-GB",{timeZone:"Asia/Kuala_Lumpur",hour:"numeric",hourCycle:"h23"}).format(new Date()));return h<5?"Good night":h<12?"Good morning":h<18?"Good afternoon":"Good evening"}
function renderPlan(){
 const plan=state.plans.find(p=>p.id===active);
 const view=$("planview");
 mood(plan);
 if(!plan){view.innerHTML=howItWorks();return}
 if(plan.reminder){view.innerHTML=reminderCard(plan);return}
 const who=escapeHTML(state.memory.name||"Pip");
 if(["advice","unavailable"].includes(plan.status)){view.innerHTML='<article class="panel reply"><div class="receipt-head"><h2>'+who+' says</h2><span class="pill">'+escapeHTML(statusText[plan.status])+'</span></div><p class="asked">“'+escapeHTML(plan.prompt)+'”</p>'+brief(plan.answer)+feedbackBox(plan)+'</article>';return}
 const payment=plan.operations.find(op=>op.provider==="payment");
 const lines=plan.items.map(i=>{
   const detail=i.details||{};
   const op=plan.operations.find(o=>o.provider===i.provider&&(!detail.slot||o.id?.endsWith("."+detail.slot.toLowerCase())));
   const schedule=detail.scheduled?'<span class="schedule">'+highlight(detail.scheduled)+' MYT</span>':'';
   const route=detail.pickup&&detail.destination?'<span class="schedule">'+escapeHTML(detail.pickup)+' → '+escapeHTML(detail.destination)+'</span>':detail.delivery&&!detail.scheduled?'<span class="schedule">Deliver to '+escapeHTML(detail.delivery)+'</span>':'';
   const voucher=detail.voucher?'<span class="voucher">🏷️ '+escapeHTML(detail.voucher)+' applied</span>':'';
   const opState=op?'<span class="op op-'+escapeHTML(op.status)+'">'+escapeHTML(op.status)+'</span>':'';
   return '<div class="row quote-line"><span class="svc-icon" aria-hidden="true">'+(icons[i.provider]||"•")+'</span><div class="grow"><small>'+escapeHTML([names[i.provider],detail.slot].filter(Boolean).join(" · "))+'</small><strong>'+escapeHTML(i.title)+'</strong>'+route+schedule+voucher+opState+'</div><b class="cost-tag">'+money(i.amount)+'</b></div>';
 }).join("");
 let buttons="",banner="";
 if(plan.status==="draft")buttons='<button class="cta" data-job="checkout">Agree & pay '+money(plan.total)+'</button><span class="fine">Test payment · no real money moves</span>';
 if(plan.status==="checkout"){
   if(payment?.status==="pending")buttons='<a class="action cta" href="'+escapeHTML(payment.checkout_url)+'">Open checkout ↗</a> ';
   buttons+='<button class="secondary" data-job="sync">I’ve paid — check status</button>';
   banner='<div class="banner wait">⏳ Waiting for payment approval. Kawan checks automatically when you come back.</div>';
 }
 if(plan.status==="completed")banner='<div class="banner ok">✅ Paid and confirmed. Your receipts are saved in Activity.</div>';
 if(plan.status==="declined")banner='<div class="banner bad">Payment was declined, so no orders were placed. Ask again to start a fresh plan.</div>';
 const receipts=plan.operations.filter(o=>o.reference&&o.status!=="pending");
 view.innerHTML='<article class="panel plan-card status-'+escapeHTML(plan.status)+'"><div class="receipt-head"><h2>Your plan</h2><span class="pill">'+escapeHTML(statusText[plan.status]||plan.status)+'</span></div><p class="asked">“'+escapeHTML(plan.prompt)+'”</p>'+stepper(plan.status)+banner+brief(plan.answer)+lines+'<div class="quote-total"><b>Total</b><strong>'+money(plan.total)+'</strong></div><div class="actions">'+buttons+'</div>'+(receipts.length?'<div class="receipts"><small>RECEIPTS</small>'+receipts.map(o=>'<p>'+(icons[o.provider]||"")+' '+names[o.provider]+' · '+escapeHTML(o.status)+' · <code>'+escapeHTML(o.reference)+'</code></p>').join("")+'</div>':'')+(["completed","draft"].includes(plan.status)?feedbackBox(plan):"")+'</article>';
}
document.addEventListener("submit",event=>{
 const form=event.target.closest("form[data-reminder]");
 if(!form)return;
 event.preventDefault();
 run(event.submitter,async()=>{
   await api("/api/plans/"+form.dataset.reminder+"/reminder",{due:form.elements.date.value+"T"+form.elements.time.value});
   await refresh();await loadAlarms();
 });
});
document.addEventListener("submit",event=>{
 const form=event.target.closest("form[data-feedback]");
 if(!form)return;
 event.preventDefault();
 run(event.submitter,async()=>{
   await api("/api/feedback",{id:form.dataset.feedback,rating:Number(form.dataset.rating||1),comment:form.elements.comment.value});
   await refresh();$("notice").textContent="Thanks for the feedback!";
 });
});
document.addEventListener("click",event=>{
 const b=event.target.closest("[data-rate]");if(!b)return;
 const form=b.closest("form");form.dataset.rating=b.dataset.rate;
 form.querySelectorAll("[data-rate]").forEach(x=>x.classList.toggle("chosen",x===b));
 form.elements.comment.hidden=false;form.elements.send.hidden=false;form.elements.comment.focus();
});
function statusRow(p){
 const label=p.reminder?"Reminder":statusText[p.status]||p.status;
 const icon=p.reminder?"⏰":p.items.length?icons[p.items[0].provider]:"💬";
 return '<div class="row history-row"><span class="svc-icon" aria-hidden="true">'+icon+'</span><div class="grow"><small class="st-'+escapeHTML(p.status)+'">'+escapeHTML(label)+'</small>'+escapeHTML(p.prompt)+'</div><button class="secondary" data-open="'+p.id+'">'+(p.items.length?money(p.total):'Open')+' ↗</button></div>';
}
async function refresh(){
 state=await api("/api/state");const m=state.memory;$("petname").textContent=m.name;$("engine").textContent=state.model==="ILMU companion"?"✦ Powered by ILMU":"Offline demo planner";
 const f=$("prefs").elements;f.nickname.value=m.name;f.budget.value=m.budget?m.budget/100:"";f.mild.checked=!!m.mild;
 $("history").innerHTML=state.plans.length?state.plans.map(statusRow).join(""):'<div class="empty"><p>Your plans and receipts will appear here after your first request.</p><a class="action" href="#desk">Ask '+escapeHTML(m.name)+' something →</a></div>';
 $("services").innerHTML=Object.entries(state.providers).map(([key,mode])=>'<div class="row"><span class="svc-icon" aria-hidden="true">'+icons[key]+'</span><div class="grow"><b>'+names[key]+'</b></div><span class="pill">'+escapeHTML(mode)+'</span></div>').join("");
 renderFacts();renderPlan();window.updateServices?.()
}
async function run(button,task){
 if(button?.disabled)return;if(button)button.disabled=true;$("notice").textContent="";
 try{await task()}catch(e){$("notice").textContent=e.message}finally{if(button)button.disabled=false;$("petstate").textContent="Ready to help";document.body.classList.remove("thinking");mood(state?.plans.find(p=>p.id===active))}
}
$("composer").onsubmit=e=>{e.preventDefault();run($("planbtn"),async()=>{
 const prompt=$("prompt").value.trim();const area=window.kawanArea||"";let entry=JSON.parse(sessionStorage.getItem("kawan.v5.intent")||"null");
 if(!entry||entry.prompt!==prompt||entry.area!==area){entry={prompt,area,key:crypto.randomUUID()};sessionStorage.setItem("kawan.v5.intent",JSON.stringify(entry))}
 $("petstate").textContent="Thinking…";document.body.classList.add("thinking");active=null;mood();
 const timer=thinking();$("planview").scrollIntoView({behavior:"smooth",block:"nearest"});
 let p;try{p=await api("/api/plans",entry)}catch(err){sessionStorage.removeItem("kawan.v5.intent");$("planview").innerHTML="";throw err}finally{clearInterval(timer)}
 active=p.id;localStorage.setItem("kawan.plan",active);await refresh();if(state.plans.find(row=>row.id===active)?.reminder)await loadAlarms();$("planview").scrollIntoView({behavior:"smooth",block:"nearest"})
})};
$("prompt").addEventListener("keydown",e=>{if(e.key==="Enter"&&(e.ctrlKey||e.metaKey)){e.preventDefault();$("composer").requestSubmit()}});
$("prefs").onsubmit=e=>{e.preventDefault();run(e.submitter,async()=>{const f=$("prefs").elements;await api("/api/preferences",{name:f.nickname.value,budget:Math.round(Number(f.budget.value)*100),mild:f.mild.checked});sessionStorage.removeItem("kawan.v5.intent");await refresh();$("notice").textContent="Preferences saved."})};
document.addEventListener("click",e=>{const b=e.target.closest("button");if(!b)return;
 if(b.dataset.prompt){$("prompt").value=b.dataset.prompt;count();$("prompt").focus();if(b.dataset.go!==undefined)$("composer").requestSubmit()}
 if(b.dataset.open){active=b.dataset.open;localStorage.setItem("kawan.plan",active);location.hash="desk";renderPlan();requestAnimationFrame(()=>$("planview").scrollIntoView({block:"nearest"}))}
 if(b.dataset.job)run(b,async()=>{let order;try{order=await api("/api/plans/"+active+"/"+b.dataset.job,{})}finally{await refresh()}const payment=order.operations.find(o=>o.provider==="payment");if(b.dataset.job==="checkout"&&payment?.status==="pending")location.assign(payment.checkout_url);else if(b.dataset.job==="sync"&&order.status==="checkout")$("notice").textContent="Payment is still waiting for approval. Open checkout to approve it."})
});
/* Returning from checkout: settle the payment without making the user press anything. */
let syncing=false;
async function autoSync(){
 if(syncing||document.visibilityState!=="visible"||!state)return;
 const waiting=state.plans.filter(p=>p.status==="checkout");
 if(!waiting.length)return;
 syncing=true;
 try{
   for(const p of waiting){try{await api("/api/plans/"+p.id+"/sync",{})}catch{}}
   const before=new Map(waiting.map(p=>[p.id,p.status]));
   await refresh();
   const done=state.plans.find(p=>before.has(p.id)&&p.status==="completed");
   if(done)$("notice").textContent="Payment approved — your orders are confirmed.";
 }finally{syncing=false}
}
document.addEventListener("visibilitychange",autoSync);window.addEventListener("focus",autoSync);
window.addEventListener("hashchange",route);$("today").textContent=new Date().toLocaleDateString("en-MY",{timeZone:"Asia/Kuala_Lumpur",weekday:"long",day:"numeric",month:"long"});$("greet").textContent=greeting();route();run(null,async()=>{await refresh();await autoSync()});
