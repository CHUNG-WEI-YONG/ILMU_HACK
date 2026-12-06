const mytInput=stamp=>new Date((stamp+8*3600)*1000).toISOString().slice(0,16);
let reminders=[],registration=null,pushKey="";
if("serviceWorker" in navigator && window.isSecureContext)navigator.serviceWorker.register("/sw.js").then(()=>navigator.serviceWorker.ready).then(r=>registration=r).catch(()=>{});
async function loadAlarms(){
 const data=await api("/api/reminders");reminders=data.alarms;pushKey=data.push_key;
 $("alarm-list").innerHTML=reminders.map(r=>'<div class="row"><div><b>'+escapeHTML(r.title)+'</b><br>'+localDay.format(new Date(r.due*1000))+' · <span class="time-tag">'+localClock.format(new Date(r.due*1000))+'</span>'+' MYT</div><span class="pill">'+escapeHTML(r.state)+'</span></div>').join("")||"No reminders yet.";
}
$("alarm-date").value=mytInput(Math.ceil(Date.now()/60000)*60+60);
$("alarm-form").onsubmit=e=>{e.preventDefault();run(e.submitter,async()=>{
 await api("/api/reminders",{due:$("alarm-date").value,title:$("alarm-title").value});
 await loadAlarms();$("notice").textContent="Reminder saved (Malaysia time).";
})};
$("notify-enable").onclick=async()=>{
 const label=$("notification-mode");
 if(!window.isSecureContext||!("Notification" in window)){label.textContent="Device notifications unavailable. Keep Kawan open for in-app reminders.";return}
 try{
  if(await Notification.requestPermission()!=="granted"){label.textContent="Permission unavailable. Keep Kawan open for in-app reminders.";return}
  await loadAlarms();
  label.textContent="Device notifications enabled while Kawan is open.";
  if(!registration||!pushKey||!("PushManager" in window))return;
  const chars=atob(pushKey.replace(/-/g,"+").replace(/_/g,"/")+"=".repeat((4-pushKey.length%4)%4));
  let sub=await registration.pushManager.getSubscription();
  if(!sub)sub=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:Uint8Array.from(chars,c=>c.charCodeAt(0))});
  await api("/api/reminders/subscribe",sub.toJSON());
  label.textContent="Background reminders enabled on this device.";
 }catch{label.textContent="Background push is unavailable. Keep this page open for reminders."}
};
let checking=false;
async function checkTimers(){
 if(checking||!reminders.some(r=>["pending","open app"].includes(r.state)&&r.due<=Date.now()/1000))return;
 checking=true;
 try{
   const {alerts}=await api("/api/reminders/due",{});
   for(const a of alerts){
     $("notice").textContent="Reminder: "+a.title;
     if(window.Notification?.permission==="granted"){
       const opts={body:a.title,tag:"kawan-"+a.id};
       if(registration)await registration.showNotification("Kawan reminder",opts);else new Notification("Kawan reminder",opts);
     }
   }
   await loadAlarms();
 }catch{}finally{checking=false}
}
setInterval(checkTimers,2000);
window.addEventListener("focus",()=>loadAlarms().then(checkTimers).catch(()=>{}));
window.addEventListener("hashchange",()=>{if(location.hash==="#reminders")run(null,loadAlarms)});
loadAlarms().catch(()=>{});

function attachExtras(){
 const plan=state?.plans.find(p=>p.id===active),article=$("planview").firstElementChild;
 if(!plan||!article||article.querySelector(".plan-extras"))return;
 const box=document.createElement("div");box.className="plan-extras";
 const ride=plan.items.find(i=>i.details?.departure);
 if(ride&&plan.status==="draft"){
   const d=ride.details;
   box.innerHTML+='<details><summary>Adjust trip details</summary><form class="panel narrow"><label>Pickup<input name="pickup" required maxlength="100" value="'+escapeHTML(d.pickup)+'"></label><label>Airport<select name="airport">'+["Senai Airport","Sibu Airport","Penang Airport","KLIA"].map(k=>'<option '+(k===d.destination?'selected':'')+'>'+k+'</option>').join("")+'</select></label><label>Departure (MYT)<input name="departure" type="time" required value="'+escapeHTML(d.departure)+'"></label><button>Update itinerary</button></form></details>';
   box.querySelector("form").onsubmit=e=>{e.preventDefault();run(e.submitter,async()=>{
     const trip=Object.fromEntries(new FormData(e.target));const saved=await api("/api/plans",{key:crypto.randomUUID(),prompt:plan.prompt,area:trip.pickup,trip});await refresh();showDraft(saved.id);
   })};
 }
 article.append(box);
}
new MutationObserver(()=>attachExtras()).observe($("planview"),{childList:true,subtree:true});
$("inspect-api").onclick=()=>run($("inspect-api"),async()=>{
 const key=$("api-service").value;const path="/api/demo/services/"+key;
 $("api-path").textContent="GET "+path;$("api-output").textContent=JSON.stringify(await api(path),null,2);
});


document.addEventListener("click",event=>{
 const link=event.target.closest("[data-inspect]");if(!link)return;
 $("api-service").value=link.dataset.inspect;$("demo-explorer").open=true;$("inspect-api").click();
 requestAnimationFrame(()=>$("demo-explorer").scrollIntoView({block:"nearest"}));
});
