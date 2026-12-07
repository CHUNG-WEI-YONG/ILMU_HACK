// Aggregated, anonymous usage for the team's demo and judging evidence.
window.loadInsights=()=>run(null,async()=>{
  const d=await api("/api/insights");
  const pct=d.helpful+d.not_helpful?Math.round(100*d.helpful/(d.helpful+d.not_helpful))+"%":"–";
  const cards=[["Visitors",d.visitors],["People who made a plan",d.active_users],["Plans built",d.plans],["Orders paid & confirmed",d.orders],["Reminders set",d.reminders],[pct,"Rated helpful ("+(d.helpful+d.not_helpful)+" ratings)"]];
  $("insight-cards").innerHTML=cards.map(([k,v],i)=>i===5?'<div class="stat"><strong>'+escapeHTML(k)+'</strong><small>'+escapeHTML(v)+'</small></div>':'<div class="stat"><strong>'+escapeHTML(v)+'</strong><small>'+escapeHTML(k)+'</small></div>').join("");
  const max=Math.max(1,...d.days.map(x=>x.plans));
  $("insight-days").innerHTML=d.days.length?d.days.map(x=>'<div class="bar-row"><span>'+escapeHTML(x.day.slice(5))+'</span><div class="bar"><i style="width:'+(100*x.plans/max)+'%"></i></div><b>'+x.plans+'</b><small>'+x.people+' ppl</small></div>').join(""):"<p>No plans yet.</p>";
  const label=k=>k.split("+").map(s=>(icons[s]||"")+" "+(names[s]||s)).join(" + ");
  const total=Object.values(d.services).reduce((a,b)=>a+b,0)||1;
  $("insight-services").innerHTML=Object.entries(d.services).map(([k,v])=>'<div class="bar-row"><span class="wide">'+escapeHTML(label(k))+'</span><div class="bar"><i style="width:'+(100*v/total)+'%"></i></div><b>'+v+'</b></div>').join("")||"<p>No plans yet.</p>";
  $("insight-comments").innerHTML=d.comments.map(c=>'<blockquote>'+(c.rating>0?"👍":"👎")+" "+escapeHTML(c.comment)+'<small>'+escapeHTML(localDay.format(new Date(c.ts*1000)))+'</small></blockquote>').join("")||"<p>No written feedback yet. Ask testers to rate their plan on the Desk.</p>";
});
if(location.hash==="#insights")window.loadInsights();
