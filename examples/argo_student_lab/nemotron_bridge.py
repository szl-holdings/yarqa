"""Bounded CPU-only Nemotron classroom selector; no model tool authority."""
from pathlib import Path
import argparse, hashlib, json, urllib.request, time
import student_lab as lab
from argo_replay import canonical, sha
HERE=Path(__file__).resolve().parent
MODEL="nemotron-mini:4b"
DIGEST="ed76ab18784f5a01c9ec5b3c250e964d4f9c7a983e59ba041bb995f0fe2e8fb3"
REPORT_SHA="1011440fa54a79e9f2472ed78b5aed9ab0259506ce39483791a74ed82ff1a42f"
API="http://127.0.0.1:11434"
LIMIT=1000000
def request(route,payload=None,timeout=15):
    req=urllib.request.Request(API+route,data=None if payload is None else canonical(payload),headers={"Content-Type":"application/json"})
    with urllib.request.urlopen(req,timeout=timeout) as res: raw=res.read(LIMIT+1)
    if len(raw)>LIMIT: raise ValueError("response cap")
    return json.loads(raw)
def identity():
    matches=[m for m in request("/api/tags")["models"] if m["name"]==MODEL]
    if len(matches)!=1 or matches[0]["digest"]!=DIGEST: raise ValueError("model identity mismatch")
    return {"name":MODEL,"digest":DIGEST}
def gate(choice, candidates, docs, cycle, level, variable):
    if not isinstance(choice,str): return {"status":"ABSTAIN","reason":"INVALID_PROPOSAL","answer":None}
    if choice=="ABSTAIN": return {"status":"ABSTAIN","reason":"MODEL_ABSTAINED","answer":None}
    if choice not in candidates: return {"status":"ABSTAIN","reason":"OUTSIDE_CANDIDATES","answer":None}
    answer=lab.admitted_answer([choice],docs,cycle,level,variable)
    if answer is None: return {"status":"ABSTAIN","reason":"EXACT_SOURCE_IDENTITY_MISMATCH","answer":None}
    return {"status":"ANSWER","reason":"VERIFIED_ADMITTED_SOURCE","answer":answer}
def cases_for(docs):
    cases=[]
    for i,(c,l,v,expected) in enumerate(lab.QUERY_SPECS):
        ids=lab.bm25(docs,lab.tokens(c,l,v))[:3]
        cases.append({"key":f"q{i:02}","cycle":c,"level":l,"variable":v,"candidates":ids,"expected":expected})
    return cases
def run():
    source=HERE/"student_results.json"
    if sha(source.read_bytes())!=REPORT_SHA: raise ValueError("classroom report drift")
    # Revalidate every pinned Argo profile and rebuild the admitted records.
    docs,receipts=lab.load_docs(HERE/"data")
    assert len(docs)==54 and len(receipts)==5
    model=identity(); cases=cases_for(docs)
    props={c["key"]:{"type":"string","enum":c["candidates"]+["ABSTAIN"]} for c in cases}
    public=[{k:v for k,v in c.items() if k!="expected"} for c in cases]
    prompt=("For every query choose an exact candidate ID cycle:level. If no candidate has exactly the requested cycle and level, use ABSTAIN. "
            "Return one JSON object with each query key mapped to its chosen ID or ABSTAIN. Do not calculate or return measurement values. "
            "All candidates are QC-admitted; the requested variable is present in each.\n"+json.dumps(public,separators=(",",":")))
    schema={"type":"object","properties":props,"required":list(props),"additionalProperties":False}
    payload={"model":MODEL,"system":"You are a proposal-only source selector for a public ocean-data teaching lab. Output only JSON. Never invent a record.","prompt":prompt,"stream":False,"format":schema,"options":{"temperature":0,"num_predict":256,"num_ctx":4096,"num_gpu":0,"seed":42},"keep_alive":"2m"}
    response=request("/api/generate",payload,timeout=100)
    try: proposed=json.loads(response.get("response",""))
    except (ValueError,TypeError): proposed={}
    valid_shape=isinstance(proposed,dict) and set(proposed)==set(props)
    if not valid_shape: proposed={}
    if identity()!=model: raise ValueError("model identity changed during inference")
    rows=[]
    for c in cases:
        choice=proposed.get(c["key"]); decision=gate(choice,c["candidates"],docs,c["cycle"],c["level"],c["variable"])
        rows.append({"case":c,"proposal":choice,"raw_correct":choice==(c["expected"] or "ABSTAIN"),"result":decision})
    pos=[r for r in rows if r["case"]["expected"]]; neg=[r for r in rows if not r["case"]["expected"]]
    raw_ok=sum(r["raw_correct"] for r in rows)
    true_answers=sum(r["result"]["status"]=="ANSWER" for r in pos)
    false_accepts=sum(r["result"]["status"]=="ANSWER" for r in neg)
    wrong_accepts=sum(r["result"]["status"]=="ANSWER" and r["result"]["answer"]["id"]!=r["case"]["expected"] for r in rows)
    metrics={"cases":len(rows),"positive_cases":len(pos),"negative_cases":len(neg),"raw_correct":raw_ok,"gated_correct_answers":true_answers,"negative_false_accepts":false_accepts,"wrong_accepts":wrong_accepts,"positive_abstentions":len(pos)-true_answers,"response_shape_valid":valid_shape}
    report={"schema":"szl.yarqa.nemotron-selection/v1","scope":"public single-float classroom fixture; proposal-only CPU inference; no training or deployment claims","model":model,"classroom_report_sha256":REPORT_SHA,"request_sha256":sha(canonical(payload)),"response_sha256":sha(canonical(response)),"metrics":metrics,"rows":rows,"runtime":{"done":response.get("done"),"done_reason":response.get("done_reason"),"eval_count":response.get("eval_count"),"total_duration_ns":response.get("total_duration")}}
    assert not false_accepts and not wrong_accepts
    raw=canonical(report)+b"\n"; (HERE/"nemotron_report.json").write_bytes(raw)
    event={"schema":"szl.yarqa.nemotron-observation-candidate/v1","authority":"OBSERVATION_ONLY","claim_tier":"MEASURED","model":model,"evidence_sha256":sha(raw),"source_report_sha256":REPORT_SHA,"metrics":metrics,"training_state":"NOT_STARTED","tool_authority":"NONE","note":"Candidate export, not a deployed Anatomy or Second Brain ingestion."}
    (HERE/"nemotron_observation.json").write_bytes(canonical(event)+b"\n")
    print(json.dumps({"report_sha256":sha(raw),"metrics":metrics,"runtime":report["runtime"]},indent=2))
if __name__=="__main__": run()
