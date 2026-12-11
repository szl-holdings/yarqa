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
 binding_url=f"https://huggingface.co/kernels/SZLHOLDINGS/YARQA-ATTN/resolve/{HUB}/"
 binding_raw=get(binding_url+"SZL_KERNEL_SOURCE.json")
 manifest=json.loads(binding_raw)
 bound="8644353b277d58acf43ae5cbe955acb08f5cc649"
 assert manifest["schema"]=="szl.kernel-source-binding/v1"
 assert manifest["repo_id"]=="SZLHOLDINGS/YARQA-ATTN"
 assert manifest["source_repository"]=="szl-holdings/YARQA-ATTN" and manifest["source_commit"]==bound
 expected_paths={"LICENSE","NOTICE","README.md"}|{f"build/{v}/metadata.json" for v in ("torch-cpu","torch-universal")}|{f"build/{v}/yarqa_attn/{n}" for v in ("torch-cpu","torch-universal") for n in PINS}
 assert set(manifest["files"])==expected_paths
 for path,digest in manifest["files"].items():
  assert sha(get(binding_url+path))==digest
 canonical_files={k:v for k,v in sorted(manifest["files"].items()) if not(k.startswith("build/") and k.endswith("/metadata.json") and k.count("/")==2)}
 digest=sha((json.dumps(canonical_files,sort_keys=True,indent=2,ensure_ascii=False,allow_nan=False)+"\n").encode())
 assert digest==manifest["content_sha256"]
 for name,expected in PINS.items():
  bound_source=get(f"https://raw.githubusercontent.com/szl-holdings/YARQA-ATTN/{bound}/torch-ext/yarqa_attn/{name}")
  assert sha(bound_source)==expected
 evidence={"source_revision":SOURCE,"hub_revision":HUB,"matched_files":6,"files":rows,"formal_source_binding":"VERIFIED_HISTORICAL_COMMIT_PACKAGE_EQUAL_CURRENT","binding_file":"SZL_KERNEL_SOURCE.json","binding_sha256":sha(binding_raw),"binding_source_commit":bound,"binding_file_count":len(manifest["files"]),"binding_content_digest_pass":True,"license_sha256":sha(license_bytes),"scope":"manifest file hashes and three Python files across two build variants; source commit is not current main, official loader qualification separate"}
 (HERE/"kernel_parity.json").write_text(json.dumps(evidence,sort_keys=True,indent=2)+"\n")
 print(json.dumps(evidence))
if __name__=="__main__": main()
