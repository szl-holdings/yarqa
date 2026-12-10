# Argo evidence lab — Winter 2027 (candidate)
CPU-only teaching exercise for Dalhousie. No university endorsement or course approval is implied.

## What students do
1. Download the five pinned public Argo NetCDF files. Verify every SHA-256; stop if source bytes drift.
2. Inspect profile 0 in each file. Admit only delayed-mode, valid time/position QC 1, adjusted pressure/temperature/salinity QC 1, exact units and finite nonnegative uncertainty.
3. Trace one admitted answer to float, cycle, profile/level, original variable, value, units, QC and uncertainty. Explain why four files produce abstention.
4. Compare exact lookup, BM25 and untrained lexical YARQA-ATTN ranking with 1, 2 and 4 contiguous compartments using the same 13 frozen query specifications.
5. Reproduce the independent NumPy attention comparison; explain why narrow partitions lose relevant records. Show a negative result rather than relaxing the policy.
6. Modify an evidence receipt, recompute its hash, and verify that replay against the original source rejects it.

## Quickstart (Linux x86-64, Python 3.12; CPU)
The observed dependency versions are in requirements.observed.txt. uv is optional but was used in the verified Ubuntu run. Do not install on a shared system Python.
```sh
uv venv --python 3.12 .venv
uv pip install --python .venv/bin/python --index https://download.pytorch.org/whl/cpu 'torch==2.15.0+cpu'
grep -v '^torch==' requirements.observed.txt > requirements.non-torch.txt
uv pip install --python .venv/bin/python -r requirements.non-torch.txt
.venv/bin/python prepare_kernel.py
.venv/bin/python argo_replay.py --fetch --data data --out source_receipts.json
.venv/bin/python student_lab.py
.venv/bin/python -m unittest -v test_student_lab
.venv/bin/python make_view.py
```
Open student_lab.html in a browser; the view is offline and reads a frozen report, not a live inference service. After first setup, the Python lab runs offline. Installations on Windows/macOS and a clean external workstation are not yet qualified. Dependency versions are observed pins, not a cross-platform wheel hash lock.

## Measured on Ubuntu (2026-12-10)
- 5 convenience-selected files, 274 stored levels at profile index 0, 54 admitted, 220 rejected. One file has an additional profile that is outside this lab.
- 8 positive and 5 negative queries; exact/BM25/attention 1 compartment: 8/8; 2 compartments: 4/8; 4 compartments: 3/8. No negative false accepts across the five lanes.
- 39 attention/NumPy comparisons; max absolute error approximately 1.62e-8. Twelve regression tests passed.
- Repeated local report bytes match SHA-256 1011440fa54a79e9f2472ed78b5aed9ab0259506ce39483791a74ed82ff1a42f. Cross-platform floating-point byte identity is not promised.
- Six kernel file copies match pinned Git source. The actual provider binding is SZL_KERNEL_SOURCE.json. Its 11 listed file hashes and content digest verify. It binds earlier source 8644353b277d58acf43ae5cbe955acb08f5cc649; the three package files match current source 85e1b63be190c6c6b383f964669784e9d7da2b45. The official immutable Kernel Hub loader also passed in a separate Python 3.12 environment using kernels 0.19.1 and CPU PyTorch 2.15.0+cpu, with all three imported files verified. This still is not exact current-main commit binding.

## Optional official loader verification

Use a separate Python 3.12 environment with CPU torch 2.15.0+cpu, kernels 0.19.1 and numpy 2.5.5. Use an empty dedicated HF_HOME and run HF_HUB_DISABLE_IMPLICIT_TOKEN=1 python official_loader_check.py. The receipt is separate from the offline lab.

## Scope
This is a deliberately tiny instructor fixture, not an independent held-out benchmark, scientific population estimate, trained retrieval model, CFD validation, GPU benchmark, or public runtime admission. Exact identifier lookup is expected to outperform or tie approximate rankers on this task. A single-float convenience sample cannot support generalization. No external API credentials, private data, or student PII are needed. Never upload student work or identify students without explicit institutional approval.
The original source remains with Argo GDAC; no raw NetCDF files are committed in the candidate branch. The manifest pins the exact retrieved bytes. For long-term course availability, arrange an approved frozen archive with attribution.
Argo data DOI: https://doi.org/10.17882/42182 ; dataset access and user guidance: https://argo.ucsd.edu/data/
YARQA: https://github.com/szl-holdings/yarqa
YARQA-ATTN: https://github.com/szl-holdings/YARQA-ATTN
