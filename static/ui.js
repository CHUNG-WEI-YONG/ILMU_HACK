const $=id=>document.getElementById(id);
const money=n=>"RM "+(n/100).toFixed(2);
const names={grab:"GrabFood",ride:"Grab rides",airasia:"AirAsia",shopee:"Shopee",payment:"Payment"};
const escapeHTML=value=>String(value).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
let state,active=localStorage.getItem("kawan.plan");
async function api(path,data){
  const response=await fetch(path,data===undefined?{}:{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(data)});
  const value=await response.json();if(!response.ok)throw Error(value.error||"Request failed");return value;
}
function route(){
  const tab=["desk","activity","memory","connections","food","flights","rides","payments","shop","reminders"].includes(location.hash.slice(1))?location.hash.slice(1):"desk";
  document.querySelectorAll(".page").forEach(p=>p.hidden=p.id!==tab);
  document.querySelectorAll("nav a").forEach(a=>a.classList.toggle("active",a.hash==="#"+tab));
}
const localDay=new Intl.DateTimeFormat("en-MY",{timeZone:"Asia/Kuala_Lumpur",weekday:"short",day:"numeric",month:"short",year:"numeric"});
const localClock=new Intl.DateTimeFormat("en-MY",{timeZone:"Asia/Kuala_Lumpur",hour:"numeric",minute:"2-digit",hour12:true});

function highlight(value){
 const parts=String(value).split(/(RM\s*\d+(?:\.\d{1,2})?|\b\d{1,2}:\d{2}(?:\s?[ap]m)?\b|\b\d{1,2}\s?[ap]m\b)/gi);
 return parts.map((part,index)=>index%2?'<mark class="'+(/^RM/i.test(part)?'cost-tag':'time-tag')+'">'+escapeHTML(part)+'</mark>':escapeHTML(part)).join("");
}
function brief(text){
 const body=String(text||"").trim();
 const first=body.match(/^.{1,210}?(?:[.!?](?=\s|$)|[。！？]|\n|$)/u)?.[0].trim()
    || (body.length>210?body.slice(0,180).replace(/\s+\S*$/,"")+"…":body);
 const rest=body.startsWith(first)?body.slice(first.length).trim():body;
 return '<p class="brief">'+highlight(first)+'</p>'+(rest?'<details class="more"><summary>More details</summary><div>'+highlight(rest)+'</div></details>':'');
}
function reminderCard(plan){
 const r=plan.reminder;
 if(r.status==="saved"){
   const due=new Date(r.due*1000);
   return '<article class="panel alarm-card"><div class="receipt-head"><span class="saved-label">✓ Reminder saved</span></div><h2>'+escapeHTML(r.title)+'</h2><div class="alarm-when"><time datetime="'+due.toISOString()+'">'+localClock.format(due)+'</time><span>'+localDay.format(due)+' · MYT</span></div>'+(r.inferred?'<p class="clock-note">AM/PM was inferred from your request.</p>':'')+'<a class="reminder-link" href="#reminders">View reminders →</a></article>';
 }
 return '<article class="panel alarm-card"><h2>'+escapeHTML(r.title)+'</h2><p>When should I remind you?</p><form class="quick-time" data-reminder="'+plan.id+'"><label>Date (MYT)<input name="date" type="date" required value="'+escapeHTML(r.date)+'"></label><label>Time<input name="time" type="time" required></label><button>Save reminder</button></form></article>';
}
function renderPlan(){
 const plan=state.plans.find(p=>p.id===active);
 const view=$("planview");
 if(!plan){view.innerHTML="";return}
 if(plan.reminder){view.innerHTML=reminderCard(plan);return}
 if(["advice","unavailable"].includes(plan.status)){view.innerHTML='<article class="panel"><h2>Companion reply</h2>'+brief(plan.answer)+'</article>';return}
 const payment=plan.operations.find(op=>op.provider==="payment");
 const lines=plan.items.map(i=>{
   const detail=i.details||{};
   const op=plan.operations.find(o=>o.provider===i.provider&&(!detail.slot||o.id?.endsWith("."+detail.slot.toLowerCase())));
   const schedule=detail.scheduled?'<span class="schedule">'+highlight(detail.scheduled)+' MYT</span>':'';
   return '<div class="row quote-line"><div><small>'+escapeHTML([names[i.provider],detail.slot].filter(Boolean).join(" · "))+'</small><strong>'+escapeHTML(i.title)+'</strong>'+schedule+(op?' · '+escapeHTML(op.status):'')+'</div><b class="cost-tag">'+money(i.amount)+'</b></div>';
 }).join("");
 let buttons="";
 if(plan.status==="draft")buttons='<button data-job="checkout">Agree & pay '+money(plan.total)+'</button>';
 if(plan.status==="checkout"){
   if(payment?.status==="pending")buttons='<a class="action" href="'+escapeHTML(payment.checkout_url)+'" target="_blank" rel="noopener noreferrer">Open checkout ↗</a> ';
   buttons+='<button class="secondary" data-job="sync">Check payment & orders</button>';
 }
 view.innerHTML='<article class="panel"><div class="receipt-head"><h2>Your plan</h2><span class="pill">'+escapeHTML(plan.status)+'</span></div>'+brief(plan.answer)+lines+'<div class="quote-total"><b>Total</b><strong>'+money(plan.total)+'</strong></div><div class="actions">'+buttons+'</div>'+plan.operations.filter(o=>o.reference).map(o=>'<p>'+names[o.provider]+' · '+escapeHTML(o.status)+' · <code>'+escapeHTML(o.reference)+'</code></p>').join("")+'</article>';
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
async function refresh(){
 state=await api("/api/state");const m=state.memory;$("petname").textContent=m.name;$("engine").textContent=state.model;
 const f=$("prefs").elements;f.nickname.value=m.name;f.budget.value=m.budget?m.budget/100:"";f.mild.checked=!!m.mild;
 $("history").innerHTML=state.plans.length?state.plans.map(p=>'<div class="row"><div><small>'+escapeHTML(p.status)+'</small>'+escapeHTML(p.prompt)+'</div><button class="secondary" data-open="'+p.id+'">'+(p.status==='advice'?'Read reply':money(p.total))+' ↗</button></div>').join(""):'<p>Your plans and receipts will appear here after your first request.</p>';
 $("services").innerHTML=Object.entries(state.providers).map(([key,mode])=>'<div class="row"><div><b>'+names[key]+'</b></div><span class="pill">'+escapeHTML(mode)+'</span></div>').join("");
 renderPlan();window.updateServices?.()
}
async function run(button,task){
 if(button?.disabled)return;if(button)button.disabled=true;$("notice").textContent="";
 try{await task()}catch(e){$("notice").textContent=e.message}finally{if(button)button.disabled=false;$("petstate").textContent="Ready to help"}
}
$("composer").onsubmit=e=>{e.preventDefault();run($("planbtn"),async()=>{
 const prompt=$("prompt").value.trim();const area=window.kawanArea||"";let entry=JSON.parse(sessionStorage.getItem("kawan.v5.intent")||"null");
 if(!entry||entry.prompt!==prompt||entry.area!==area){entry={prompt,area,key:crypto.randomUUID()};sessionStorage.setItem("kawan.v5.intent",JSON.stringify(entry))}
 $("petstate").textContent="Planning…";active=null;renderPlan();let p;try{p=await api("/api/plans",entry)}catch(err){sessionStorage.removeItem("kawan.v5.intent");throw err}active=p.id;localStorage.setItem("kawan.plan",active);await refresh();if(state.plans.find(row=>row.id===active)?.reminder)await loadAlarms();$("planview").scrollIntoView({behavior:"smooth",block:"nearest"})
})};
$("prefs").onsubmit=e=>{e.preventDefault();run(e.submitter,async()=>{const f=$("prefs").elements;await api("/api/preferences",{name:f.nickname.value,budget:Math.round(Number(f.budget.value)*100),mild:f.mild.checked});sessionStorage.removeItem("kawan.v5.intent");await refresh();$("notice").textContent="Preferences saved."})};
document.addEventListener("click",e=>{const b=e.target.closest("button");if(!b)return;
 if(b.dataset.prompt){$("prompt").value=b.dataset.prompt;$("prompt").focus()}
 if(b.dataset.open){active=b.dataset.open;localStorage.setItem("kawan.plan",active);location.hash="desk";renderPlan()}
 if(b.dataset.job)run(b,async()=>{let order;try{order=await api("/api/plans/"+active+"/"+b.dataset.job,{})}finally{await refresh()}const payment=order.operations.find(o=>o.provider==="payment");if(b.dataset.job==="checkout"&&payment?.status==="pending")location.assign(payment.checkout_url)})
});
window.addEventListener("hashchange",route);$("today").textContent=new Date().toLocaleDateString("en-MY",{weekday:"long",day:"numeric",month:"long"});route();run(null,refresh);

