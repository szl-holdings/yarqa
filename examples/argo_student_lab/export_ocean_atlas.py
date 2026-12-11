"""Build the bounded atlas from pinned Argo files, never generated measurements."""
import argparse, hashlib, json, math, sys
from pathlib import Path
CLASSROOM = "1011440fa54a79e9f2472ed78b5aed9ab0259506ce39483791a74ed82ff1a42f"
NEMOTRON = "3ac9b8ac51eaa6fb74bdac4198e247e448f4a6559ca3e7fffc1ba262d5e1e663"

def digest(b): return hashlib.sha256(b).hexdigest()
def raw_report(lab, name, expected):
    raw=(lab/name).read_bytes()
    if digest(raw)!=expected: raise ValueError("report bytes changed: "+name)
    return json.loads(raw)

def build(lab, out):
    sys.path.insert(0,str(lab))
    import student_lab
    import verify_nemotron_report
    from argo_replay import PINS
    classroom=raw_report(lab,"student_results.json",CLASSROOM)
    nemotron=raw_report(lab,"nemotron_report.json",NEMOTRON)
    docs,receipts=student_lab.load_docs(lab/"data")
    # Replay the source-bound recorded proposals independently from the model.
    # The verifier's HERE is the directory of the imported lab.
    assert verify_nemotron_report.verify()["status"]=="PASS"
    assert len(docs)==54 and len(receipts)==5 and receipts==classroom["profile_receipts"]
    profiles=[]
    for rec in receipts:
        p=rec["payload"]
        profiles.append({**{k:p[k] for k in ("cycle","float_wmo","profile_index","profile_count","latitude","longitude","time_utc","eligible","rejected","levels","source_sha256","source_url","status","rejection_reason_counts")},"receipt_sha256":rec["receipt_sha256"]})
    assert [p["eligible"] for p in profiles]==[0,0,0,0,54]
    profile_by_cycle={p["cycle"]:p for p in profiles}
    points=[]
    seen=set()
    for d in docs:
        p=profile_by_cycle[d["cycle"]]
        assert d["source_sha256"]==p["source_sha256"] and d["profile_index"]==p["profile_index"]
        assert d["id"] not in seen; seen.add(d["id"])
        for m in d["measurement"].values():
            assert m["qc"]=="1" and math.isfinite(m["value"]) and math.isfinite(m["error"]) and m["error"]>=0
        points.append({k:d[k] for k in ("id","cycle","level","measurement","source_sha256","profile_index")})
    comparisons=[]
    for q,r in zip(classroom["query_specs"],nemotron["rows"]):
        assert q==[r["case"][k] for k in ("cycle","level","variable","expected")]
        comparisons.append({"query":q,"proposal":r["proposal"],"gate":r["result"]["status"],"reason":r["result"]["reason"],"raw_correct":r["raw_correct"]})
    pressures=[p["measurement"]["PRES"]["value"] for p in points]
    data={"schema":"szl.yarqa.ocean-evidence-atlas/v1","scope":"single float, convenience-selected profile index 0; schematic spatial display; recorded model results, not live inference","argo_doi":"https://doi.org/10.17882/42182","classroom_sha256":CLASSROOM,"nemotron_sha256":NEMOTRON,"profiles":profiles,"points":points,"comparisons":comparisons,"diagnostics":{"profile_count":5,"levels":274,"eligible":54,"rejected":220,"pressure_min":min(pressures),"pressure_max":max(pressures),"pressure_non_decreasing_in_admitted_storage_order":all(a<=b for a,b in zip(pressures,pressures[1:])),"distinct_record_ids":len(seen)}}
    raw=(json.dumps(data,sort_keys=True,separators=(",",":"),allow_nan=False)+"\n").encode()
    out.parent.mkdir(parents=True,exist_ok=True);out.write_bytes(raw)
    return {"sha256":digest(raw),"bytes":len(raw),"profiles":len(profiles),"points":len(points),"source_receipts":len(receipts),"model_cases":len(comparisons)}
if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument("--lab",type=Path,required=True);parser.add_argument("--out",type=Path,required=True)
    a=parser.parse_args();print(json.dumps(build(a.lab.resolve(),a.out),indent=2))
