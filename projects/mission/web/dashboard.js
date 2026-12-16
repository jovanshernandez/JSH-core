"use strict";
const el = id => document.getElementById(id);
const replay = location.pathname === "/demo" || location.pathname.startsWith("/demo/") ||
  !["127.0.0.1","localhost","[::1]"].includes(location.hostname);
const grafana = "http://127.0.0.1:13000";
const labels = {healthy:"Healthy", slow:"Payment delay", errors:"Partial failure", outage:"Full outage"};
const controls = [...document.querySelectorAll("[data-scenario]")];
const usd = cents => "$" + (cents/100).toLocaleString("en-US");
const time = ts => new Date(ts * 1000).toISOString().slice(11,19);
const now = () => Math.floor(Date.now()/1000);
let scenario = "healthy", until = 0, historyRows = [], paused = false, generation = 0;
el("mode").textContent = replay ? "Browser simulation" : "Local telemetry";
el("intro").textContent = replay
  ? "Synthetic orders · Interactive simulation in this browser · Last 60 seconds"
  : "Live lab · Synthetic orders · Last 60 seconds";
if (!replay) {
  el("external").textContent = "Grafana ↗";
  el("external").href = grafana + "/d/core-checkout/checkout";
}

// Synthetic requests mirror the lab's four requests per second and fixed basket.
function simulatedSecond(ts, kind) {
  return Array.from({length:4}, (_,i) => {
    const n = ts * 4 + i;
    const failed = kind === "outage" || (kind === "errors" && n % 3 === 0);
    const slow = kind === "slow";
    return {
      ts, scenario:kind, status:failed ? 503 : 200,
      duration_ms: slow ? 780 + n*37 % 141 : 40 + n*29 % 61,
      trace_id: "sim-" + n.toString(16).padStart(12,"0"),
      outcome: failed ? "error" : slow ? "slow" : "ok"
    };
  });
}
function metrics(rows) {
  const total = rows.length;
  const error = rows.filter(r => r.outcome==="error").length;
  const slow = rows.filter(r => r.outcome==="slow").length;
  const timing = rows.map(r=>r.duration_ms).sort((a,b)=>a-b);
  return {total, error, slow, ok:total-error-slow, ts:rows[0].ts,
    success_pct:100*(total-error)/total, revenue_cents:7500*(total-error),
    at_risk_cents:7500*error, p95_ms:timing[Math.ceil(.95*total)-1]};
}
function simulate() {
  const t = now();
  const start = Math.max((historyRows.at(-1)?.[0].ts ?? t - 120)+1, t-119);
  for (let s=start; s<=t; s++) {
    if (s>=until) scenario="healthy";
    historyRows.push(simulatedSecond(s,scenario));
  }
  historyRows = historyRows.slice(-120);
  const rows = historyRows.slice(-60).flat();
  render({...metrics(rows), latest:rows.slice(-20).reverse(), scenario,
    remaining_seconds:Math.max(0,until-t)},historyRows.map(metrics));
}

function plot(points) {
  const chart = el("chart");
  const width = Math.max(284,chart.clientWidth), height=235;
  const left=46, dx=(width-left-2)/120;
  chart.setAttribute("viewBox","0 0 "+width+" "+height);
  const layer = document.createDocumentFragment();
  function put(type,attrs,text) {
    const n = document.createElementNS("http://www.w3.org/2000/svg",type);
    for (const [key,v] of Object.entries(attrs)) n.setAttribute(key,v);
    if (text) n.textContent=text;
    layer.append(n);
  }
  const ms = Math.max(1000,...points.map(p=>p.p95_ms));
  const y = n=>204-63*n/ms;
  function line(pos,label,color="var(--line)") {
    put("line",{x1:left,y1:pos,x2:width,y2:pos,stroke:color,"stroke-dasharray":"4 4"});
    put("text",{x:0,y:pos+4,fill:"var(--dim)"},label);
  }
  line(15,"100%");line(55,"50%");line(95,"0%");
  put("text",{x:0,y:122,fill:"var(--blue)"},"p95 latency · ms");
  line(141,String(Math.ceil(ms)));line(y(500),"500","var(--amber)");line(204,"0");
  const last = points.at(-1)?.ts;
  let path="", prev=null;
  for (const p of points) {
    if (!p.total || last-p.ts>119) continue;
    const x=left+dx*(119-last+p.ts);
    let top=95;
    for (const [key,color] of [["ok","mint"],["slow","amber"],["error","red"]]) {
      const h=80*p[key]/p.total;
      top-=h;
      if (h) put("rect",{x,y:top,width:dx*.88,height:h,fill:"var(--"+color+")"});
    }
    path+=(prev===p.ts-1?"L":"M")+(x+dx/2)+" "+y(p.p95_ms)+" ";
    prev=p.ts;
  }
  if(path) put("path",{d:path,stroke:"var(--blue)","stroke-width":2,fill:"none"});
  for(const [f,txt] of [[0,"−2 min"],[.5,"−1 min"],[1,"Now"]])
    put("text",{x:left+f*(width-left),y:227,fill:"var(--dim)","text-anchor":f===0?"start":f===1?"end":"middle"},txt);
  chart.replaceChildren(layer);
}
function freeze(value) {
  paused=value;
  el("freeze").textContent=value?"Resume list":"Pause list";
  if (!value) el("selection").hidden=true;
}
el("freeze").onclick=()=>freeze(!paused);
function select(row) {
  freeze(true);
  el("selection").hidden=false;
  el("details").textContent=time(row.ts)+" UTC · "+labels[row.scenario]+" · HTTP "+row.status+" · "+row.duration_ms+" ms";
  el("trace").textContent=row.trace_id;
  if (!replay) {
    el("inspect").hidden=false;
    const pane={trace:{datasource:"tempo",queries:[{refId:"A",queryType:"traceql",query:row.trace_id,
      datasource:{type:"tempo",uid:"tempo"}}],range:{from:"now-1h",to:"now"}}};
    el("inspect").href=grafana+"/explore?orgId=1&schemaVersion=1&panes="+encodeURIComponent(JSON.stringify(pane));
  }
}
function render(s,points) {
  const tone=s.error?"bad":s.slow?"warn":"good";
  const state=s.error?"Orders failing":s.slow?"Checkout delayed":"Within target";
  el("health").className="badge "+(s.total?tone:"");
  el("health").textContent=s.total?state:"Awaiting orders";
  el("success").textContent=s.total?s.success_pct.toFixed(1)+"%":"—";
  el("count").textContent=(s.total-s.error)+" of "+s.total+" orders";
  el("value").textContent=usd(s.revenue_cents);
  el("risk").textContent=usd(s.at_risk_cents);
  el("risk").className=s.error?"bad":"";
  el("failures").textContent=s.error+" failed attempts";
  el("latency").textContent=s.total?Math.round(s.p95_ms)+" ms":"—";
  el("latency").className=s.p95_ms>500?"warn":"";
  el("slows").textContent=s.slow+" slow successes";
  el("story").textContent=s.error?"Some payments failed in the last minute. Reconcile the affected orders before retrying."
    :s.slow?"Payments completed slowly. Inspect traces to see where checkout exceeded 500 ms."
    :s.total?"All observed orders completed within 500 ms. Try a payment delay to see the impact.":"Waiting for traffic.";
  controls.forEach(b=>b.setAttribute("aria-pressed", String(b.dataset.scenario===s.scenario)));
  el("timer").textContent=s.scenario==="healthy"?"Normal traffic": "Auto-reset in "+Math.ceil(s.remaining_seconds)+"s";
  if (s.scenario==="healthy" && (s.error || s.slow))
    el("timer").textContent="Restored · 60s rolling window";
  plot(points);
  if (paused || el("rows").contains(document.activeElement)) return;
  el("rows").replaceChildren();
  for(const row of s.latest) {
    const tr=el("rows").insertRow();
    for(const v of [time(row.ts),labels[row.scenario],{ok:"On time",slow:"Slow",error:"Failed"}[row.outcome],row.status,row.duration_ms+" ms"])
      tr.insertCell().textContent=v;
    tr.cells[2].className={ok:"good",slow:"warn",error:"bad"}[row.outcome];
    const button=document.createElement("button");
    button.textContent=row.trace_id.slice(0,8)+"…"+row.trace_id.slice(-4);
    button.onclick=()=>select(row);
    tr.insertCell().append(button);
  }
}
async function request(path,opts={}) {
  const response=await fetch(path,{cache:"no-store",signal:AbortSignal.timeout(4000),...opts});
  if(!response.ok) throw Error(response.status);
  return response.json();
}
async function tick() {
  if(replay) return simulate();
  const token=generation;
  try {
    const [status,history]=await Promise.all([request("/api/status"),request("/api/history")]);
    if(token!==generation)return;
    render(status,history.points);
    el("mode").textContent="Live lab";
  } catch {
    el("mode").textContent="Disconnected";
    el("health").textContent="Data unavailable";
    el("health").className="badge warn";
    el("story").textContent="Updates paused. Figures show the last available sample.";
    el("timer").textContent="Reconnecting…";
  }
}
for (const b of controls) b.onclick=async()=>{
  const kind=b.dataset.scenario;
  el("notice").textContent="";
  if(replay) {
    simulate();
    scenario=kind;
    until=kind==="healthy"?0:now()+60;
    historyRows.pop();
    simulate();
    return;
  }
  generation++;
  controls.forEach(c=>c.disabled=true);
  try{
    await request("/api/scenario/"+kind,{method:"POST",body:"{}",headers:{"Content-Type":"application/json","X-Lab":"1"}});
    await tick();
  } catch {el("notice").textContent="Change failed. Check the local lab and retry.";}
  finally {controls.forEach(c=>c.disabled=false);}
};
async function poll(){await tick();setTimeout(poll,1000);}
poll();
