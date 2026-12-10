"use strict";
const PINS = Object.freeze({
  "student_results.json": "1011440fa54a79e9f2472ed78b5aed9ab0259506ce39483791a74ed82ff1a42f",
  "nemotron_report.json": "3ac9b8ac51eaa6fb74bdac4198e247e448f4a6559ca3e7fffc1ba262d5e1e663"
});
const el = (id) => document.getElementById(id);
const labels = {exact:"Exact lookup",bm25:"BM25",attention_1:"YARQA · 1 compartment",attention_2:"YARQA · 2 compartments",attention_4:"YARQA · 4 compartments",nemotron:"Nemotron + independent gate"};
async function verified(name) {
  const res = await fetch(name,{cache:"no-store",credentials:"omit"});
  if (!res.ok) throw Error("report unavailable");
  const bytes = await res.arrayBuffer();
  if (bytes.byteLength > 200000) throw Error("report exceeds fixture limit");
  const digest = Array.from(new Uint8Array(await crypto.subtle.digest("SHA-256",bytes)), n=>n.toString(16).padStart(2,"0")).join("");
  if (digest !== PINS[name]) throw Error("report integrity mismatch");
  return JSON.parse(new TextDecoder().decode(bytes));
}
function text(id,value){el(id).textContent=value;}
function metricRow(name,answered,negative,recall) {
  const row=document.createElement("tr");
  [labels[name],answered,negative,recall].forEach((value,i)=>{
    const cell=document.createElement(i===0?"th":"td"); if(i===0) cell.scope="row";
    cell.textContent=value; row.append(cell);
  });
  el("metrics").append(row);
}
function summary(value,label) {
  const box=document.createElement("div"),v=document.createElement("strong"),l=document.createElement("span");
  v.textContent=value;l.textContent=label;box.append(v,l);el("summary").append(box);
}
function render(s,n) {
  if(n.classroom_report_sha256!==PINS["student_results.json"] || s.query_specs.length!==13 || n.rows.length!==13) throw Error("report pairing mismatch");
  summary(s.admitted_records,"admitted observations");summary(s.numerical_comparisons,"NumPy comparisons");summary(n.metrics.raw_correct+"/13","raw model correct");summary(n.metrics.negative_false_accepts+"/5","gated false accepts");
  for(const name of ["exact","bm25","attention_1","attention_2","attention_4"]) {
    const m=s.metrics[name];metricRow(name,m.answered_correctly+"/"+m.positive_queries,m.negative_false_accepts+"/"+m.negative_queries,m.recall_at_5.toFixed(3));
  }
  const m=n.metrics;metricRow("nemotron",m.gated_correct_answers+"/"+m.positive_cases,m.negative_false_accepts+"/"+m.negative_cases,"Not measured");
  text("lesson","Nemotron selected all eight positive records but proposed answers on all five negative cases. The independent source gate rejected those five. Narrower attention compartments lost some valid records.");
  s.query_specs.forEach((q,i)=>el("query").add(new Option("Cycle "+q[0]+" / level "+q[1]+" / "+q[2],String(i))));
  Object.keys(labels).forEach(name=>el("lane").add(new Option(labels[name],name)));
  function update(){
    const i=Number(el("query").value), lane=el("lane").value;
    const row=lane==="nemotron"?n.rows[i]:s.results[lane][i];
    const answer=lane==="nemotron"?row.result.answer:row.answer;
    const reason=lane==="nemotron"?row.result.reason:answer?"VERIFIED_ADMITTED_SOURCE":"NO_ADMITTED_TOP_RANKED_RECORD";
    const candidates=lane==="nemotron"?row.case.candidates:row.ranking.slice(0,5);
    text("verdict",answer?"ANSWER · admitted":"ABSTAIN · no admitted answer");
    el("verdict").className=answer?"answer":"abstain";
    text("proposal",lane==="nemotron"?"Recorded model proposal: "+String(row.proposal)+" · Gate: "+reason:"Deterministic result: "+reason);
    text("ranking","Candidates: "+(candidates.join(", ")||"none"));
    text("evidence",JSON.stringify(answer||{status:"ABSTAIN",reason},null,2));
    text("source",answer?"Original source: "+answer.source_url+" · SHA-256: "+answer.source_sha256:"No measurement asserted.");
  }
  el("query").addEventListener("change",update);el("lane").addEventListener("change",update);
  el("controls").disabled=false;update();
  text("status","MEASURED · FROZEN REPORTS · SHA-256 verified");
}
(async()=>{
  try{
    const [s,n]=await Promise.all([verified("student_results.json"),verified("nemotron_report.json")]);
    render(s,n);
  }catch(e){
    el("controls").disabled=true;el("metrics").replaceChildren();el("summary").replaceChildren();
    text("status","UNAVAILABLE · "+e.message);text("verdict","No verified result");text("evidence","Report verification failed. No measurements admitted.");
  }
})();
