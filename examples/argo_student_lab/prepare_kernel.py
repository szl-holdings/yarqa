"""Reproduce three-file YARQA-ATTN provider parity; do not mutate Hub."""
from pathlib import Path
import hashlib,json,urllib.request
HERE=Path(__file__).resolve().parent
SOURCE="85e1b63be190c6c6b383f964669784e9d7da2b45"
HUB="8db034c7b82e3d71a74a66ca4b493ff601c315b3"
PINS={"__init__.py":"56a4f1d3aadc08ecc58378bfa9ede1691cfab7e59a90a27ac9135747db4f64d8","_chain.py":"6e4f6dcd94fb554fefca00d7897792161c1a7b506c524c41df12cb5376287b7e","attn.py":"5bd079a88ca35eebaee0568aaf7e90c8dd40bfaac453761805624336fc0a7d53"}
def get(url,cap=2000000):
 with urllib.request.urlopen(url,timeout=20) as r: b=r.read(cap+1)
 if len(b)>cap: raise ValueError("response too large")
 return b
def sha(b): return hashlib.sha256(b).hexdigest()
def main():
 target=HERE/"vendor"/"yarqa_attn"; target.mkdir(parents=True,exist_ok=True)
 rows=[]
 for name,expected in PINS.items():
  git=get(f"https://raw.githubusercontent.com/szl-holdings/YARQA-ATTN/{SOURCE}/torch-ext/yarqa_attn/{name}")
  assert sha(git)==expected
  variants={}
  for variant in ("torch-cpu","torch-universal"):
   provider=get(f"https://huggingface.co/kernels/SZLHOLDINGS/YARQA-ATTN/resolve/{HUB}/build/{variant}/yarqa_attn/{name}")
   assert provider==git
   variants[variant]=sha(provider)
  (target/name).write_bytes(git)
  rows.append({"file":name,"source_sha256":expected,"provider":variants})
 license_bytes=get(f"https://raw.githubusercontent.com/szl-holdings/YARQA-ATTN/{SOURCE}/LICENSE")
 (HERE/"vendor"/"LICENSE").write_bytes(license_bytes)
 binding="UNAVAILABLE"
 try:
  b=get(f"https://huggingface.co/kernels/SZLHOLDINGS/YARQA-ATTN/resolve/{HUB}/SZL_SOURCE_BINDING.json")
  binding="PRESENT_UNVALIDATED"
 except Exception as e: binding="UNAVAILABLE:"+type(e).__name__
 evidence={"source_revision":SOURCE,"hub_revision":HUB,"matched_files":6,"files":rows,"formal_source_binding":binding,"license_sha256":sha(license_bytes),"scope":"three Python files across two build variants; no provider mutation or official loader qualification"}
 (HERE/"kernel_parity.json").write_text(json.dumps(evidence,sort_keys=True,indent=2)+"\n")
 print(json.dumps(evidence))
if __name__=="__main__": main()
