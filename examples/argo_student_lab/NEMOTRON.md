# Nemotron + YARQA student lab extension

This bounded example connects the local NVIDIA Nemotron-mini 4B Ollama model to the already-qualified Argo teaching lab. It does not train model weights, execute model-proposed tools, or alter the shared production runtime.

## Run

Use the pinned CPU classroom environment from the base lab. Generate student_results.json with student_lab.py and verify the original Argo source files. A running local Ollama service must expose nemotron-mini:4b with digest ed76ab18784f5a01c9ec5b3c250e964d4f9c7a983e59ba041bb995f0fe2e8fb3. The example refuses drift in the exact model digest or classroom report bytes. The endpoint is fixed to loopback; no cloud or GPU fallback.

```sh
.venv/bin/python -m unittest -v test_nemotron_bridge
.venv/bin/python nemotron_bridge.py
.venv/bin/python verify_nemotron_report.py
```

The 13 convenience-selected teaching queries are **evaluation-only**. Do not use these cases for fine-tuning, prompt optimization, or claims of independent generalization. Future learning requires separately admitted training inputs and independently selected held-out floats/profiles, a frozen incumbent, regression thresholds, resource authorization, and a reviewed release.

## Measured result on Ubuntu, 2026-12-10

Nemotron proposed correct record selections for all eight positive cases but did not abstain correctly on the five negatives. The independent exact-source validator rejected all five negative proposals; 8/8 admitted correct answers, 0/5 false accepts, zero wrong accepted IDs. The model is not a qualified standalone scientific gate. The report preserves raw selections, rejection reasons, source identifiers and measurement values; the sanitized observation omits raw prompts and carries only hashes and metrics.

This is a classroom selection fixture, not a held-out general model benchmark. The model's candidate proposals are advisory. The deterministic validator is local YARQA example code, not an invocation of the separate szl-nemo E1–E10 witness. Observation export uses an example-specific candidate schema; Living Anatomy / Second Brain ingestion is NOT deployed. No actual weight update or continual training occurred. No university endorsement implied.

## Evidence routing

YARQA source receipt -> BM25 candidate IDs -> Nemotron proposal -> deterministic exact-source validation -> measured receipt -> sanitized observation candidate. An existing estate controller may later ingest a reviewed mapping to its own observation contract; this example supplies no tool authority and does not modify production.

## Student-facing report explorer

The Space release candidate at `/student-lab/` reads only the pinned classroom and Nemotron reports. The public viewer performs SHA-256 verification in the browser; the source bundle is immutable and the deploy workflow checks the route and report URLs. It is recorded evidence, not public live model inference. Generate the report projection with `python export_space_demo.py --lab . --output ../../space/static/student-lab`. The optional `check_space_viewer.py` runs browser checks against a loopback rehearsal, using Playwright 1.65.3 and an installed Chromium-compatible browser. See `space_browser_receipt.json` for the measured result.
