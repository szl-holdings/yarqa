"""Offline verification of recorded Nemotron proposal decisions against the exact Argo bytes."""
import json
from pathlib import Path
from nemotron_bridge import HERE, MODEL, DIGEST, REPORT_SHA, gate, cases_for
from argo_replay import sha
import student_lab as lab
def verify():
    rpath=HERE/"nemotron_report.json"
    raw=rpath.read_bytes()
    report=json.loads(raw)
    observation=json.loads((HERE/"nemotron_observation.json").read_bytes())
    assert observation["evidence_sha256"]==sha(raw)
    assert report["schema"]=="szl.yarqa.nemotron-selection/v1"
    assert report["model"]=={"name":MODEL,"digest":DIGEST}
    assert observation["model"]==report["model"]
    assert observation["authority"]=="OBSERVATION_ONLY" and observation["tool_authority"]=="NONE"
    assert observation["training_state"]=="NOT_STARTED"
    assert report["classroom_report_sha256"]==REPORT_SHA==sha((HERE/"student_results.json").read_bytes())
    docs,receipts=lab.load_docs(HERE/"data")
    assert len(docs)==54 and len(receipts)==5
    cases=cases_for(docs)
    assert len(report["rows"])==len(cases)==13
    raw_correct=correct=negative_false=wrong=positive_abstentions=0
    for c,row in zip(cases,report["rows"]):
        assert c==row["case"]
        proposal=row["proposal"]
        result=gate(proposal,c["candidates"],docs,c["cycle"],c["level"],c["variable"])
        assert row["result"]==result
        raw_ok=proposal==(c["expected"] or "ABSTAIN")
        assert row["raw_correct"]==raw_ok
        raw_correct+=raw_ok
        answered=result["status"]=="ANSWER"
        correct+=bool(c["expected"] and answered and result["answer"]["id"]==c["expected"])
        wrong+=bool(answered and result["answer"]["id"]!=c["expected"])
        negative_false+=bool(not c["expected"] and answered)
        positive_abstentions+=bool(c["expected"] and not answered)
    observed={"cases":13,"positive_cases":8,"negative_cases":5,"raw_correct":raw_correct,"gated_correct_answers":correct,"negative_false_accepts":negative_false,"wrong_accepts":wrong,"positive_abstentions":positive_abstentions}
    for k,v in observed.items(): assert report["metrics"][k]==v and observation["metrics"][k]==v
    assert wrong==negative_false==0
    return {"status":"PASS","scope":"offline replay of recorded proposals, not a fresh LLM invocation or authenticated telemetry","report_sha256":sha(raw),"metrics":observed}
if __name__=="__main__": print(json.dumps(verify(),indent=2))
