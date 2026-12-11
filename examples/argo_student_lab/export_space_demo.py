"""Project only exact, previously measured classroom report bytes into the Space."""
import argparse
import hashlib
import json
from pathlib import Path
PINS = {
    "student_results.json": "1011440fa54a79e9f2472ed78b5aed9ab0259506ce39483791a74ed82ff1a42f",
    "nemotron_report.json": "3ac9b8ac51eaa6fb74bdac4198e247e448f4a6559ca3e7fffc1ba262d5e1e663",
}
def export(lab: Path, output: Path) -> dict:
    data = {}
    for name, expected in PINS.items():
        raw = (lab / name).read_bytes()
        if len(raw) > 200_000 or hashlib.sha256(raw).hexdigest() != expected:
            raise ValueError("pinned report mismatch: " + name)
        data[name] = raw
    classroom, nemotron = (json.loads(data[name]) for name in PINS)
    if nemotron["classroom_report_sha256"] != PINS["student_results.json"]:
        raise ValueError("report lineage mismatch")
    if len(classroom["query_specs"]) != 13 or len(nemotron["rows"]) != 13:
        raise ValueError("fixture denominator mismatch")
    manifest = {"schema":"szl.yarqa.student-space-report/v1","scope":"recorded classroom reports; no live model endpoint","files":{name:{"sha256":PINS[name],"bytes":len(raw)} for name,raw in data.items()}}
    output.mkdir(parents=True,exist_ok=True)
    for name,raw in data.items():
        (output / name).write_bytes(raw)
    (output / "manifest.json").write_text(json.dumps(manifest,sort_keys=True,indent=2)+"\n")
    return manifest
if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--lab",type=Path,required=True);p.add_argument("--output",type=Path,required=True)
    a=p.parse_args();print(json.dumps(export(a.lab,a.output),indent=2))
