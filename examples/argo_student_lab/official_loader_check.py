"""Optional fresh anonymous Hub loader check. Use kernels==0.19.1 and CPU torch==2.15.0+cpu in an isolated environment."""
import json, hashlib, os
from pathlib import Path
import torch, kernels
from kernels import get_kernel
from prepare_kernel import HUB, PINS
HERE=Path(__file__).resolve().parent
if os.environ.get("HF_HUB_DISABLE_IMPLICIT_TOKEN")!="1":
    raise RuntimeError("Set HF_HUB_DISABLE_IMPLICIT_TOKEN=1 before launching the check")
torch.set_num_threads(1)
attn=get_kernel("SZLHOLDINGS/YARQA-ATTN",revision=HUB,trust_remote_code=["SZLHOLDINGS/YARQA-ATTN"])
base=Path(attn.__file__).parent
for name,digest in PINS.items():
    assert hashlib.sha256((base/name).read_bytes()).hexdigest()==digest
r=attn.selfcheck()
assert r["ok"],r
report={"status":"PASS","hub_revision":HUB,"kernels_version":kernels.__version__,"torch_version":torch.__version__,"official_loader":True,"package_files_verified":len(PINS),"selfcheck":r}
(HERE/"official_loader_receipt.json").write_text(json.dumps(report,sort_keys=True,indent=2)+"\n")
print(json.dumps(report,indent=2))
