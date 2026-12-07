// Service handoffs stay inside the demo. Only the chosen landmark travels with an order.
const servicePages={shopee:"shop",grab:"food",airasia:"flights",ride:"rides",payment:"payments"};
const serviceTitles={shop:"Open Shopee",food:"Order food",flights:"Manage flights",rides:"Book a Grab",payments:"Payments"};
const landmarks=[
  ["UTM main campus",1.559,103.639],["Senai Airport",1.641,103.670],
  ["JB Sentral",1.463,103.764],["Sibu Airport",2.262,111.985],
  ["Sibu town centre",2.288,111.831],["KL Sentral",3.134,101.687],
  ["Penang Airport",5.297,100.277]
];
function nearestDemoPlace(latitude,longitude){
  const radians=x=>x*Math.PI/180;
  const distances=landmarks.map(([name,lat,lon])=>{
    const h=Math.sin(radians(lat-latitude)/2)**2+
      Math.cos(radians(latitude))*Math.cos(radians(lat))*Math.sin(radians(lon-longitude)/2)**2;
    return {name,km:12742*Math.asin(Math.sqrt(Math.min(1,h)))};
  });
  return distances.sort((a,b)=>a.km-b.km)[0];
}
let locationRequest=0;
const dialog=$("area-dialog");
function setArea(value){
  window.kawanArea=value.trim();
  document.querySelector(".area-label").textContent=value||"Add area";
  document.querySelector(".tool[data-area]")?.classList.toggle("has-area",!!value);window.renderFacts?.();
  if(location.hash==="#food")$("delivery").value=value;
  if(location.hash==="#rides")$("pickup").value=value;
  dialog.close();
}
document.querySelectorAll("[data-area]").forEach(b=>b.onclick=()=>{
  $("area-text").value=window.kawanArea||"";
  $("geo-status").textContent="Only your chosen area will be shared with the companion.";
  dialog.showModal();
});
dialog.addEventListener("close",()=>{locationRequest++;$("locate").disabled=false});
$("close-area").onclick=()=>dialog.close();
$("clear-area").onclick=()=>setArea("");
$("use-area").onclick=()=>{const v=$("area-text").value.trim();if(v)setArea(v);else $("geo-status").textContent="Enter an area or choose Clear."};
$("locate").onclick=()=>{
  if(!window.isSecureContext||!navigator.geolocation){$("geo-status").textContent="Location is unavailable. Enter a landmark below.";return}
  const seq=++locationRequest;
  $("locate").disabled=true;$("geo-status").textContent="Waiting for location permission…";
  navigator.geolocation.getCurrentPosition(pos=>{
    if(seq!==locationRequest)return;
    $("locate").disabled=false;
    const place=nearestDemoPlace(pos.coords.latitude,pos.coords.longitude);
    if(place.km>35){$("geo-status").textContent="No demo landmark nearby. Enter your pickup or delivery point.";return}
    $("area-text").value=place.name;
    $("geo-status").textContent="Nearest demo landmark: "+place.name+" (about "+place.km.toFixed(1)+" km away, straight line). Edit it if your meeting point differs.";
  },err=>{
    if(seq!==locationRequest)return;
    $("locate").disabled=false;
    $("geo-status").textContent=err.code===1?"Location permission was declined. Enter a landmark below.":"Location could not be determined. Enter a landmark below.";
  },{maximumAge:60000,timeout:10000,enableHighAccuracy:false});
};
function handoffs(){
  const view=$("planview"), plan=state?.plans.find(p=>p.id===active);
  if(!plan||plan.reminder||!view.firstElementChild)return;
  view.querySelector(".handoff")?.remove();
  const links=new Set(plan.items.map(i=>servicePages[i.provider]).filter(Boolean));
  const q=plan.prompt;
  if(/ride|taxi|pickup|airport|grab\s+to|grabcar|叫车|机场/i.test(q))links.add("rides");
  if(/flight|airplane|senai|airasia|航班|机票/i.test(q))links.add("flights");
  if(/food|meal|makan|lunch|dinner|点餐/i.test(q))links.add("food");
  if(plan.items.length||/payment|wallet|receipt|bayar|付款/i.test(q))links.add("payments");
  const nav=document.createElement("div");nav.className="handoff";
  for(const page of links){const a=document.createElement("a");a.href="#"+page;a.textContent=serviceTitles[page]+" ↗";nav.append(a)}
  view.firstElementChild.append(nav);
}
function orderRows(plans,action){
  return plans.map(p=>'<div class="row"><div><small>'+escapeHTML(p.checked_in?"Checked in":p.status)+'</small>'+escapeHTML(p.prompt)+' · '+money(p.total)+'</div>'+action(p)+'</div>').join("");
}
function showDraft(id){
  active=id;localStorage.setItem("kawan.plan",id);location.hash="desk";renderPlan();handoffs();
  requestAnimationFrame(()=>$("planview").scrollIntoView({block:"nearest"}));
}
function updateServices(){
  if(!state)return;
  const plans=state.plans;
  const flights=plans.filter(p=>p.status==="completed"&&p.items.some(i=>i.provider==="airasia"));
  $("bookings").innerHTML="<h3>Confirmed flights</h3>"+(orderRows(flights,p=>p.checked_in?"Demo boarding pass · "+escapeHTML(p.operations.find(o=>o.provider==="airasia")?.reference||p.id):'<button data-checkin="'+p.id+'">Demo check-in</button>')||"Your paid flight bookings will appear here.");
  const rides=plans.filter(p=>p.status==="completed"&&p.items.some(i=>i.provider==="ride"));
  $("trips").innerHTML="<h3>Booked rides</h3>"+(orderRows(rides,()=>'<span class="pill">Simulated ride</span>')||"Your confirmed rides will appear here.");
  const payable=plans.filter(p=>p.items.length&&p.status!=="unavailable");
  $("wallet").innerHTML=orderRows(payable,p=>{
    const payment=p.operations.find(o=>o.provider==="payment");
    if(p.status==="draft")return '<button data-review="'+p.id+'">Review order</button>';
    if(p.status==="checkout")return '<div class="actions">'+(payment?.status==="pending"?'<a class="action" href="'+escapeHTML(payment.checkout_url)+'" target="_blank" rel="noopener">Open checkout ↗</a>':'')+'<button data-sync="'+p.id+'">Check status</button></div>';
    return '<span>'+escapeHTML(payment?.reference||p.status)+'</span>';
  })||'<p>No orders yet. <a href="#food">Choose a meal</a> to try checkout.</p>';
  for(const row of $("services").querySelectorAll(".row")){
    if(row.querySelector("a"))continue;
    const entry=Object.keys(names).find(k=>names[k]===row.querySelector("b")?.textContent);
    if(!servicePages[entry])continue;
    const a=document.createElement("a");a.href="#"+servicePages[entry];a.textContent="Open demo ↗";row.append(a);
  }
  handoffs();
}
window.updateServices=updateServices;
document.addEventListener("click",event=>{
  const b=event.target.closest("button");if(!b)return;
  if(b.dataset.review)showDraft(b.dataset.review);
  if(b.dataset.checkin)run(b,async()=>{await api("/api/demo/check-in",{id:b.dataset.checkin});await refresh()});
  if(b.dataset.sync)run(b,async()=>{try{await api("/api/plans/"+b.dataset.sync+"/sync",{})}finally{await refresh()}});
});
window.addEventListener("hashchange",()=>{
  if(location.hash==="#rides"&&!$("pickup").value)$("pickup").value=window.kawanArea||"";
  if(location.hash==="#food"&&!$("delivery").value)$("delivery").value=window.kawanArea||"";
  if(location.hash==="#payments")run(null,refresh);
  handoffs();
});
const demos=[["shop-form","shopee","product",["shipping"]],["food-form","grab","meal",["delivery"]],["flight-form","airasia","flight",[]],["ride-form","ride","car",["pickup","destination"]]];
for(const [form,service,select,fields] of demos){
  $(form).onsubmit=event=>{
    event.preventDefault();run(event.submitter,async()=>{
      const data={service,offer:$(select).value};
      for(const field of fields)data[field==="shipping"?"delivery":field]=$(field).value.trim();
      const result=await api("/api/demo/draft",data);await refresh();showDraft(result.id);
    });
  };
}
run(null,async()=>{
  const catalog=await api("/api/demo/catalog");
  for(const [,service,select] of demos){
    for(const item of catalog[service])$(select).add(new Option(item.title+" · "+money(item.amount),item.id));
  }
  updateServices();
});
