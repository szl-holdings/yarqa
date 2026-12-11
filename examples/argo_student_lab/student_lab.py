"""Small CPU-only teaching fixture. Not a held-out scientific benchmark."""
import hashlib, json, math, sys, argparse
from pathlib import Path
from collections import Counter
import numpy as np
import torch
from netCDF4 import Dataset
HERE=Path(__file__).resolve().parent
sys.path.insert(0,str(HERE/"vendor"))
import yarqa_attn
from prepare_kernel import PINS as KERNEL_PINS, SOURCE, HUB
from argo_replay import PINS, VARIABLES, UNITS, scalar, replay, verify, canonical, sha

def validate_vendor():
 for name,digest in KERNEL_PINS.items():
  assert sha((HERE/"vendor"/"yarqa_attn"/name).read_bytes())==digest

def load_docs(data):
 docs=[]; receipts=[]
 for name,digest in PINS.items():
  path=data/name
  receipt=replay(path); assert verify(path,receipt); receipts.append(receipt)
  payload=receipt["payload"]
  admitted=[]
  with Dataset(path) as ds:
   for i in range(payload["levels"]):
    if payload["data_mode"]!="D" or payload["position_qc"]!="1" or payload["time_qc"]!="1": continue
    m={}
    try:
     for var in VARIABLES:
      v,e,q=(ds[var+"_ADJUSTED"],ds[var+"_ADJUSTED_ERROR"],ds[var+"_ADJUSTED_QC"])
      val,err,qc=scalar(v[0,i]),scalar(e[0,i]),scalar(q[0,i])
      if v.units!=UNITS[var] or e.units!=UNITS[var] or err<0 or qc!="1": raise ValueError("not admitted")
      m[var]={"value":val,"error":err,"units":v.units,"qc":qc}
    except (ValueError,TypeError): continue
    cycle=payload["cycle"]; key=f"{cycle}:{i}"
    doc={"id":key,"cycle":cycle,"level":i,"tokens":[f"cycle_{cycle}",f"level_{i}","pressure","temperature","salinity"],"measurement":m,"source_sha256":digest,"source_url":payload["source_url"],"profile_index":0}
    admitted.append(doc)
  assert len(admitted)==payload["eligible"], "admission implementation disagrees with source replay"
  docs.extend(admitted)
 assert len({d["id"] for d in docs})==len(docs)
 return sorted(docs,key=lambda d:(d["cycle"],d["level"])),receipts

# Fixed, deliberately small pedagogical qrels: selected before running rankings.
# Positive IDs are explicit source indices, not relevance labels inferred from ranks.
QUERY_SPECS=[(50,0,"temperature","50:0"),(50,5,"pressure","50:5"),(50,12,"salinity","50:12"),(50,23,"temperature","50:23"),(50,27,"pressure","50:27"),(50,39,"salinity","50:39"),(50,46,"temperature","50:46"),(50,53,"salinity","50:53"),(1,0,"temperature",None),(2,0,"pressure",None),(10,0,"salinity",None),(20,0,"temperature",None),(50,54,"pressure",None)]
VARS={"temperature":"TEMP","pressure":"PRES","salinity":"PSAL"}

def tokens(c,l,v): return [f"cycle_{c}",f"level_{l}",v]
def exact(docs,c,l): return [d["id"] for d in docs if (d["cycle"],d["level"])==(c,l)]
def bm25(docs,query,k1=1.2,b=.75):
 n=len(docs); avg=sum(len(d["tokens"]) for d in docs)/n
 df=Counter(t for d in docs for t in set(d["tokens"]))
 scored=[]
 for d in docs:
  counts=Counter(d["tokens"]); score=0.
  for t in query:
   f=counts[t]; idf=math.log(1+(n-df[t]+.5)/(df[t]+.5))
   if f: score+=idf*f*(k1+1)/(f+k1*(1-b+b*len(d["tokens"])/avg))
  if score>0: scored.append((score,d["id"]))
 return [key for score,key in sorted(scored,key=lambda x:(-x[0],x[1]))]

def np_reference(q,k,v,canals):
 # Independent contiguous partition and stable softmax; no YARQA helpers.
 n=q.shape[2]; base,rem=divmod(n,canals); chunks=[]; start=0
 for c in range(canals):
  end=start+base+int(c<rem)
  a=q[:,:,start:end,:].astype(np.float64)
  b=k[:,:,start:end,:].astype(np.float64)
  vpart=v[:,:,start:end,:].astype(np.float64)
  s=(a@np.swapaxes(b,-1,-2))/math.sqrt(q.shape[-1])
  s-=s.max(axis=-1,keepdims=True); w=np.exp(s); w/=w.sum(axis=-1,keepdims=True)
  chunks.append(w@vpart); start=end
 return np.concatenate(chunks,axis=2)

def attention_rank(docs,query,canals):
 # Untrained lexical feature construction; identity V encodes document position.
 # Query occupies index 0. Later compartments cannot see it by construction.
 vocab={t:i for i,t in enumerate(sorted({t for d in docs for t in d["tokens"]}))}
 n=len(docs)+1; dim=max(n,len(vocab)); q=np.zeros((1,1,n,dim),np.float32); k=np.zeros_like(q); v=np.zeros_like(q)
 for t in set(query):
  if t in vocab: q[0,0,0,vocab[t]]=1.
 for j,d in enumerate(docs,1):
  for t in set(d["tokens"]): k[0,0,j,vocab[t]]=1.
  v[0,0,j,j]=1.
 chain=yarqa_attn.ReceiptChain()
 out=yarqa_attn.yarqa_attn(torch.from_numpy(q),torch.from_numpy(k),torch.from_numpy(v),canals,chain=chain).numpy()
 ref=np_reference(q,k,v,canals); err=float(np.max(np.abs(ref-out)))
 assert np.allclose(out,ref,atol=1e-5,rtol=1e-5)
 assert chain.verify()==(True,2,-1)
 weights=out[0,0,0,1:n]
 ranking=[docs[j]["id"] for j in sorted(range(len(docs)),key=lambda j:(-float(weights[j]),docs[j]["id"])) if weights[j]>0.]
 return ranking,err,chain.head()

def admitted_answer(ranking,docs,c,l,v):
 # Ranking is never authority; exact source identity must agree with requested record.
 if not ranking: return None
 d=next(d for d in docs if d["id"]==ranking[0])
 if (d["cycle"],d["level"])!=(c,l): return None
 return {"id":d["id"],"measurement":d["measurement"][VARS[v]],"source_sha256":d["source_sha256"],"source_url":d["source_url"],"profile_index":d["profile_index"],"level_index":d["level"]}

def summarize(rows):
 pos=[r for r in rows if r["expected"] is not None]; neg=[r for r in rows if r["expected"] is None]
 return {"positive_queries":len(pos),"negative_queries":len(neg),"recall_at_5":sum(r["expected"] in r["ranking"][:5] for r in pos)/len(pos),"mrr":sum(1/(r["ranking"].index(r["expected"])+1) if r["expected"] in r["ranking"] else 0 for r in pos)/len(pos),"answered_correctly":sum(r["answer"] is not None and r["answer"]["id"]==r["expected"] for r in pos),"negative_false_accepts":sum(r["answer"] is not None for r in neg),"abstained_positive":sum(r["answer"] is None for r in pos)}

def run(data):
 validate_vendor(); torch.set_num_threads(1); torch.use_deterministic_algorithms(True)
 kernel=yarqa_attn.selfcheck(); assert kernel["ok"]
 docs,receipts=load_docs(data)
 assert len(docs)==54
 assert len(receipts)==5
 # Negative replay controls; a modified receipt remains invalid even if rehashed.
 for rec in receipts:
  import copy
  altered=copy.deepcopy(rec); altered["payload"]["eligible"]+=1
  altered["receipt_sha256"]=sha(canonical(altered["payload"]))
  f=data/Path(rec["payload"]["source_url"]).name
  assert not verify(f,altered)
 lanes={name:[] for name in ["exact","bm25","attention_1","attention_2","attention_4"]}
 errors=[]
 for c,l,v,expected in QUERY_SPECS:
  q=tokens(c,l,v)
  # This fixture's qrels are required to agree with the pinned admitted source index.
  assert exact(docs,c,l)==([expected] if expected else [])
  for name,ranking in [("exact",exact(docs,c,l)),("bm25",bm25(docs,q))]:
   lanes[name].append({"query":[c,l,v],"expected":expected,"ranking":ranking,"answer":admitted_answer(ranking,docs,c,l,v)})
  for n in (1,2,4):
   ranking,error,head=attention_rank(docs,q,n); errors.append(error)
   lanes[f"attention_{n}"].append({"query":[c,l,v],"expected":expected,"ranking":ranking,"answer":admitted_answer(ranking,docs,c,l,v),"kernel_chain_head":head,"max_abs_vs_numpy":error})
 summary={name:summarize(rows) for name,rows in lanes.items()}
 assert all(s["negative_false_accepts"]==0 for s in summary.values())
 assert summary["exact"]["answered_correctly"]==8
 report={"scope":"convenience-selected single-float classroom fixture, not population inference, model training, held-out benchmark, or production runtime integration","source_revision":SOURCE,"kernel_hub_revision":HUB,"kernel_selfcheck":kernel,"max_abs_vs_independent_numpy":max(errors),"numerical_comparisons":len(errors),"receipt_replays":len(receipts),"altered_rehashed_receipts_rejected":len(receipts),"admitted_records":len(docs),"profile_receipts":receipts,"query_specs":QUERY_SPECS,"metrics":summary,"results":lanes,"versions":{"python":sys.version.split()[0],"numpy":np.__version__,"torch":torch.__version__}}
 return report

def main():
 p=argparse.ArgumentParser(description=__doc__); p.add_argument("--data",type=Path,default=HERE/"data"); p.add_argument("--out",type=Path,default=HERE/"student_results.json"); args=p.parse_args()
 report=run(args.data); body=canonical(report)
 args.out.write_bytes(body+b"\n")
 print(json.dumps({"status":"PASS","report_sha256":sha(args.out.read_bytes()),"numerical_comparisons":report["numerical_comparisons"],"max_abs_vs_independent_numpy":report["max_abs_vs_independent_numpy"],"metrics":report["metrics"]},indent=2))
if __name__=="__main__": main()
