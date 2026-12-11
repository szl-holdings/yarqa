# Ocean evidence atlas — linked scientific views

## Research design

An original YARQA integration, not a physical hologram or a claim of world-first discovery. The student-facing atlas is a bounded, read-only visualization of the exact public Argo fixture and the previously measured Nemotron comparison. It never connects a public browser to Ollama.

- **Three-dimensional view:** longitude and latitude describe the reported profile position, pressure (dbar) is displayed downward with a separate visual scale. No conversion to geometric depth, no subsurface horizontal location inference, no invented interpolation between samples. Four rejected profiles have surface markers only. The 54 admitted points derive from the original adjusted NetCDF fields.
- **Linked two-dimensional views:** choose profile and stored level using keyboard-accessible selectors, geographic marks or profile marks. Temperature/salinity graphs show source-reported adjusted errors on the horizontal axis and pressure errors vertically; these are not statistical confidence intervals. The 2D views remain operational without WebGL.
- **Evidence graph:** a selected record exposes source hash, profile index, level, adjusted measurement, QC, reported uncertainty, source receipt and any recorded model comparison. An unevaluated level is not a model success. The separate student report explorer exposes all 13 recorded cases, including the missing-level control.
- **Admission:** the exporter replays the five immutable Argo inputs and the recorded model decisions, checks source lineage, and refuses report drift. Browser verifies the pinned atlas bytes before enabling controls. Hash integrity does not establish scientific truth.

## Reproduce
From the already-qualified Python 3.12 classroom environment:
```sh
python export_ocean_atlas.py --lab /path/to/verified/student-lab --out ../../space/static/student-lab/atlas/atlas.json
```
The browser uses the existing repository-vendored Three.js r160 and same-origin JS/CSS. No new runtime dependencies, CDN, API token, student account or cloud inference. Atlas SHA-256: e611b98e6750820a9c8f9bdc6b9d1b08e8c302050894ccaf1d6225bd60183924.

## External research references (design concepts, no third-party code copied)
- [Gao, Ali, Foucart, Mirabito, Haley and Lermusiaux — MIT MSEAS, 3DSeaVizKit](https://mseas.mit.edu/?p=7357), multivariate ocean visualization and uncertainty. DOI 10.1016/j.ocemod.2026.102841.
- [Maze and Balem, argopy, JOSS 2020](https://doi.org/10.21105/joss.02425), [Euro-Argo source](https://github.com/euroargodev/argopy), data access and profile visualization.
- [Tucker, Giglio, Scanderbeg and Shen, Argovis, 2020](https://doi.org/10.1175/JTECH-D-19-0041.1), [examples](https://github.com/argovis/demo_notebooks), spatial/temporal profile selection.
- [Argo Online School](https://euroargodev.github.io/argoonlineschool/intro.html), educational workflow.
- [Argo official software catalog](https://argo.ucsd.edu/data/argo-software-tools/) and [data DOI](https://doi.org/10.17882/42182).

Public Hugging Face metadata and pinned README inspection, 2026-12-10 (six bounded search queries, no third-party application executed):
| Space | Inspected revision | License in observed card |
|---|---|---|
| [Major-TOM/Climate-Globe](https://huggingface.co/spaces/Major-TOM/Climate-Globe) | 01b8ae2ad88c7db23c9c611ac016ff77dd77e80c | Unspecified |
| [webml-community/semantic-globe-webgpu](https://huggingface.co/spaces/webml-community/semantic-globe-webgpu) | ee660431951402458a76851323485ec47bb60e47 | Unspecified |
| [AI-Dashboards/Graph.Visualization.Plotly.Sunbursts.Treemaps.WebGL](https://huggingface.co/spaces/AI-Dashboards/Graph.Visualization.Plotly.Sunbursts.Treemaps.WebGL) | 159dd2fd60ff21079ac9f81b21430d22c060f982 | Unspecified |
| [project-oceania/planktonzilla-taxonomy-explorer](https://huggingface.co/spaces/project-oceania/planktonzilla-taxonomy-explorer) | 70871e57f4f3f3332ee2e0b76992d299db047538 | MIT |
| [awacke1/HTML5.PyVis.Graph.Visualization](https://huggingface.co/spaces/awacke1/HTML5.PyVis.Graph.Visualization) | fe0e5772a013b206ae8a99db7bb24a96ab283624 | MIT |
| [imtruecxy/pointcloud-visualization](https://huggingface.co/spaces/imtruecxy/pointcloud-visualization) | d33f11b60c4f4d3a0e0864ef223bdc8bb99193ce | MIT |

Kimi K3.1 Pro via Ollama reviewed the public design summaries and suggested linked 3D/2D views, explicit uncertainty, deterministic QC, visible fixture counts and accessible evidence export. The original QC policy was retained; pressure-order diagnostics are separate, not added admission rules. The implementation and measured checks were performed through Desktop Commander. The candidate has no Dalhousie approval, physical holography, held-out validation or production deployment claim.
