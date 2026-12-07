const [id,token]=location.hash.slice(1).split("/");
const pid=(id||"").split(".")[0];
const buttons=[...document.querySelectorAll("button")];
const $=x=>document.getElementById(x);
const esc=v=>String(v).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const names={grab:"GrabFood",ride:"Grab rides",airasia:"AirAsia",shopee:"Shopee"},icons={grab:"🍜",ride:"🚗",airasia:"✈️",shopee:"🛍️"};
async function request(path,extra){const r=await fetch(path,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify({id,token,...extra})});const d=await r.json();if(!r.ok)throw Error(d.error);return d}
function status(value){
  buttons.forEach(b=>{b.disabled=value!=="pending";b.hidden=value!=="pending"});
  if(value==="paid"){$("result").className="done";$("result").textContent="✅ Payment approved.";$("back").className="action cta";$("back").textContent="Back to Kawan →"}
  if(value==="declined"){$("result").className="";$("result").textContent="Payment declined. No orders were placed."}
}
buttons.forEach(b=>{b.disabled=true;b.onclick=async()=>{buttons.forEach(x=>x.disabled=true);
  try{const d=await request("/checkout/decision",{decision:b.dataset.choice});status(d.status);
    if(d.status==="paid"){const r=await fetch("/api/plans/"+pid+"/sync",{method:"POST",headers:{"Content-Type":"application/json"},body:"{}"});const order=await r.json();
      $("result").textContent=order.status==="completed"?"✅ Payment approved and all bookings confirmed. Receipts are saved in Kawan.":"✅ Payment approved. Kawan will confirm your bookings when you return."}}
  catch(e){$("result").textContent=e.message+" Reload to check.";buttons.forEach(x=>x.disabled=false)}}});
request("/checkout/details",{}).then(d=>{$("amount").textContent="RM "+(d.amount/100).toFixed(2);status(d.status)}).catch(e=>$("result").textContent=e.message);
// Show what is being paid for when this checkout belongs to the visitor's own Kawan workspace.
fetch("/api/state").then(r=>r.ok?r.json():null).then(s=>{
  const plan=s?.plans.find(p=>p.id===pid);if(!plan)return;
  $("items").innerHTML=plan.items.map(i=>{const d=i.details||{};const sub=[d.slot,d.scheduled,d.pickup&&d.destination?d.pickup+" → "+d.destination:d.delivery?"to "+d.delivery:"",d.voucher?d.voucher+" applied":""].filter(Boolean).join(" · ");
    return '<div class="row"><span class="svc-icon">'+(icons[i.provider]||"•")+'</span><div class="grow"><small>'+esc(names[i.provider]||i.provider)+'</small><strong>'+esc(i.title)+'</strong>'+(sub?'<br><span class="fine">'+esc(sub)+'</span>':'')+'</div><b class="cost-tag">RM '+(i.amount/100).toFixed(2)+'</b></div>'}).join("");
}).catch(()=>{});
