# Copyright 2026 SZL Holdings
# SPDX-License-Identifier: Apache-2.0
"""Endpoint tests for the yarqa Space FastAPI app.

These run offline-safe: feeds may come up LIVE or SAMPLE depending on network
reachability, but the endpoints must always respond with a valid, HONEST shape
(badge in {LIVE, SAMPLE}, never synthetic-as-LIVE, no "proven" claims).
"""
import json
import sys
from pathlib import Path

import pytest

_SPACE = Path(__file__).resolve().parent.parent
_REPO = _SPACE.parent
for p in (str(_REPO), str(_SPACE)):
    if p not in sys.path:
        sys.path.insert(0, p)

from fastapi.testclient import TestClient  # noqa: E402
import app as space_app  # noqa: E402

client = TestClient(space_app.app)
VALID_STATES = {"LIVE", "SAMPLE"}


def _set_baked_revision(monkeypatch, tmp_path, revision):
    path = tmp_path / ".szl-source-revision"
    path.write_bytes(revision.encode("ascii"))
    monkeypatch.setattr(space_app, "_SOURCE_REVISION_FILE", path)


def test_build_info_exposes_only_an_exact_bound_revision(monkeypatch, tmp_path):
    revision = "a" * 40
    _set_baked_revision(monkeypatch, tmp_path, revision)

    r = client.get("/api/build-info")

    assert r.status_code == 200
    assert r.json() == {
        "service": "yarqa-space",
        "build": {"state": "OBSERVED", "revision": revision},
        "receipt_minted": False,
    }


@pytest.mark.parametrize(
    "revision",
    [
        "",
        "not-a-sha",
        "A" * 40,
        "f" * 39,
        "f" * 41,
        " " + "f" * 40,
        "f" * 40 + "\n",
        "\t" + "f" * 40,
    ],
)
def test_build_info_fails_closed_without_an_exact_revision(
    monkeypatch, tmp_path, revision
):
    _set_baked_revision(monkeypatch, tmp_path, revision)

    r = client.get("/api/build-info")

    assert r.status_code == 200
    assert r.json()["build"] == {"state": "UNAVAILABLE", "revision": None}
    assert r.json()["receipt_minted"] is False


def test_build_info_fails_closed_when_identity_file_is_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(
        space_app, "_SOURCE_REVISION_FILE", tmp_path / "does-not-exist"
    )

    r = client.get("/api/build-info")

    assert r.status_code == 200
    assert r.json()["build"] == {"state": "UNAVAILABLE", "revision": None}


def test_build_info_ignores_runtime_environment(monkeypatch, tmp_path):
    _set_baked_revision(monkeypatch, tmp_path, "b" * 40)
    monkeypatch.setenv("SZL_GIT_SHA", "c" * 40)

    r = client.get("/api/build-info")

    assert r.json()["build"] == {"state": "OBSERVED", "revision": "b" * 40}


def test_build_info_has_source_identity_security_headers(monkeypatch, tmp_path):
    _set_baked_revision(monkeypatch, tmp_path, "b" * 40)

    r = client.get("/api/build-info")

    assert r.status_code == 200
    assert r.headers["cache-control"] == "no-store"
    assert "default-src 'self'" in r.headers["content-security-policy"]
    assert r.headers["x-content-type-options"] == "nosniff"


def test_readyz_is_source_only_and_never_reads_feeds(monkeypatch, tmp_path):
    _set_baked_revision(monkeypatch, tmp_path, "a" * 40)

    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("/readyz must not query feeds or start inference")

    monkeypatch.setattr(space_app._CACHE, "get", fail_if_called)
    r = client.get("/readyz")
    assert r.status_code == 200
    assert r.json() == {
        "service": "yarqa-space",
        "ready": True,
        "readiness_scope": "DECLARED_SOURCE_REVISION_ONLY",
        "build": {"state": "OBSERVED", "revision": "a" * 40},
        "scientific_validation_ready": False,
        "receipt_minted": False,
    }
    assert r.headers["cache-control"] == "no-store"
    assert r.headers["x-content-type-options"] == "nosniff"


@pytest.mark.parametrize("revision", ["", "not-a-sha", "A" * 40, "f" * 40 + "\n"])
def test_readyz_unbound_source_is_503(monkeypatch, tmp_path, revision):
    _set_baked_revision(monkeypatch, tmp_path, revision)
    r = client.get("/readyz")
    assert r.status_code == 503
    assert r.json() == {
        "service": "yarqa-space",
        "ready": False,
        "readiness_scope": "DECLARED_SOURCE_REVISION_ONLY",
        "build": {"state": "UNAVAILABLE", "revision": None},
        "scientific_validation_ready": False,
        "receipt_minted": False,
    }
    assert r.headers["cache-control"] == "no-store"


def test_readyz_fails_closed_when_source_file_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(space_app, "_SOURCE_REVISION_FILE", tmp_path / "missing")
    r = client.get("/readyz")
    assert r.status_code == 503
    assert r.json()["ready"] is False
    assert r.json()["build"] == {"state": "UNAVAILABLE", "revision": None}


def test_livez_is_local_only(monkeypatch):
    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("/livez must not resolve external feeds")

    monkeypatch.setattr(space_app._CACHE, "get", fail_if_called)
    r = client.get("/livez")
    assert r.status_code == 200
    assert r.json() == {
        "ok": True,
        "service": "yarqa-space",
        "check": "liveness",
        "yarqa_version": space_app.yarqa.__version__,
        "yarqa_package_source": space_app._YARQA_PACKAGE_SOURCE,
    }


def test_openapi_version_matches_the_loaded_yarqa_package():
    r = client.get("/openapi.json")
    assert r.status_code == 200
    assert r.json()["info"]["version"] == space_app.yarqa.__version__


def test_healthz_source_of_truth():
    r = client.get("/healthz")
    assert r.status_code == 200
    j = r.json()
    assert j["ok"] is True
    assert j["service"] == "yarqa-space"
    # HARD honesty: engineering-method tier, never proven / locked / locked-8.
    h = j["honesty"]
    assert h["tier"] == "engineering-method-cfd"
    assert h["proven_badge"] is False
    assert h["locked_theorem"] is False
    assert h["in_locked_8"] is False
    assert "integrity" in h["receipts_assert"].lower()
    assert h["Lambda"] == "Conjecture 1"
    assert h["Khipu"] == "Conjecture 2"
    assert h["SLSA"] == "L1"


def test_feeds_states_are_honest():
    j = client.get("/api/feeds").json()
    assert set(j["sources"]) == {"marine", "wind", "noaa"}
    for k, s in j["sources"].items():
        assert s["state"] in VALID_STATES
        assert s["url"].startswith("https://")
        assert s["attribution"]            # cited
        # If SAMPLE, it must carry an error reason (never silent synthetic-LIVE)
        if s["state"] == "SAMPLE":
            assert s["error"], f"SAMPLE feed {k} must record why it is sample"


def test_compartments_field_and_receipt():
    j = client.get("/api/compartments?align_threshold=0.2&top_k=8").json()
    assert j["state"] in VALID_STATES
    assert j["n_compartments"] >= 1
    assert len(j["labels"]) == len(j["centers"]) == len(j["velocities"])
    assert len(j["receipt_digest"]) == 64       # sha-256 hex
    # receipt is honest about its tier
    assert "NOT a locked theorem" in j["receipt"]["claim_tier"]
    assert "proven" not in j["receipt"]["claim_tier"].lower()


def test_compartments_threshold_changes_partition():
    a = client.get("/api/compartments?align_threshold=0.0").json()["n_compartments"]
    b = client.get("/api/compartments?align_threshold=0.8").json()["n_compartments"]
    # stricter alignment yields at least as many compartments
    assert b >= a


def test_agentic_loop_steps_have_receipts():
    j = client.get("/api/agentic?n_obs=6").json()
    assert j["state"] in VALID_STATES
    assert len(j["steps"]) == 6
    for s in j["steps"]:
        assert s["decision"] in {"ALLOW", "DENY"}
        assert len(s["yarqa_receipt_digest"]) == 64
        assert "not a proof" in s["notes"].lower()


def test_chain_builds_and_verifies():
    j = client.get("/api/chain?n_obs=5").json()
    assert j["verify"]["ok"] is True
    assert len(j["links"]) == 5
    assert "NOT a locked theorem" in j["claim_tier"]
    # links are hash-linked: each prev_digest matches the previous digest
    links = j["links"]
    for i in range(1, len(links)):
        assert links[i]["prev_digest"] == links[i - 1]["digest"]


def test_chain_tamper_is_detected():
    chain_json = client.get("/api/chain?n_obs=5").json()["chain_json"]
    # clean re-verify
    clean = client.post("/api/chain/verify", json={"chain_json": chain_json}).json()
    assert clean["verify"]["ok"] is True
    # tamper link 2 -> chain must break at index 2
    tampered = client.post(
        "/api/chain/verify",
        json={"chain_json": chain_json, "tamper_index": 2, "tamper_field": "route_score"},
    ).json()
    assert tampered["tampered"] is True
    assert tampered["verify"]["ok"] is False
    assert tampered["verify"]["first_broken_index"] == 2



@pytest.mark.parametrize(
    "path",
    [
        "/api/agentic?n_obs=0",
        "/api/agentic?n_obs=65",
        "/api/chain?n_obs=1000000",
        "/api/forecast?horizon=0",
        "/api/forecast?horizon=25",
        "/api/compartments?top_k=0",
        "/api/compartments?top_k=129",
        "/api/compartments?align_threshold=1.5",
        "/api/compartments?align_threshold=nan",
        "/api/forecast?align_threshold=-2",
    ],
)
def test_public_api_rejects_out_of_range_work_before_any_computation(monkeypatch, path):
    def fail_if_called(*_args, **_kwargs):
        raise AssertionError("an out-of-range request must be rejected before any work")

    monkeypatch.setattr(space_app._CACHE, "get", fail_if_called)
    r = client.get(path)
    assert r.status_code == 422


def test_public_api_accepts_the_ui_ranges_and_the_bounds():
    for path in (
        "/api/compartments?align_threshold=0&top_k=1",
        "/api/compartments?align_threshold=0.9&top_k=16",
        f"/api/compartments?top_k={space_app.MAX_TOP_K}",
        "/api/forecast?align_threshold=0.9&horizon=12",
        f"/api/forecast?horizon={space_app.MAX_HORIZON}",
        f"/api/agentic?n_obs={space_app.MAX_OBSERVATIONS}",
        f"/api/chain?n_obs={space_app.MAX_OBSERVATIONS}",
    ):
        assert client.get(path).status_code == 200, path
    assert len(client.get("/api/forecast?horizon=12").json()["projected"]) == 12


@pytest.mark.parametrize(
    "chain_json",
    [
        "not json", "[]", '"text"', '{"links": [1]}', '{"links": [{"index": "x"}]}',
        # json.loads yields inf here and int(inf) raises OverflowError, not ValueError
        '{"links": [{"index": 1e400}]}', '{"links": [{"index": -Infinity}]}',
        "[" * 5000,
    ],
)
def test_chain_verify_rejects_malformed_chain_json(chain_json):
    r = client.post("/api/chain/verify", json={"chain_json": chain_json})
    assert r.status_code == 422
    assert "receipt chain" in r.json()["detail"]


def test_chain_verify_rejects_oversized_chain_json():
    too_big = "x" * (space_app.MAX_CHAIN_JSON_CHARS + 1)
    r = client.post("/api/chain/verify", json={"chain_json": too_big})
    assert r.status_code == 422


def test_chain_verify_never_tampers_a_non_object_step():
    link = {"index": 0, "prev_digest": "0" * 64, "step": "route_score", "digest": "d"}
    r = client.post(
        "/api/chain/verify",
        json={
            "chain_json": json.dumps({"links": [link]}),
            "tamper_index": 0,
            "tamper_field": "route",
        },
    )
    assert r.status_code == 200
    assert r.json()["tampered"] is False
    assert r.json()["verify"]["ok"] is False  # the forged digest still fails


def test_space_readme_states_the_enforced_bounds():
    readme = " ".join((_SPACE / "README.md").read_text(encoding="utf-8").split())
    for fragment in (
        f"`n_obs` 1–{space_app.MAX_OBSERVATIONS}",
        f"`horizon` 1–{space_app.MAX_HORIZON}",
        f"`top_k` 1–{space_app.MAX_TOP_K}",
        f"at most {space_app.MAX_CHAIN_JSON_CHARS:,} characters",
    ):
        assert fragment in readme, fragment

def test_forecast_labels_projected_honestly():
    j = client.get("/api/forecast?horizon=6").json()
    assert j["state"] in VALID_STATES
    assert all(p["kind"] == "DATA" for p in j["history"])
    assert all(p["kind"] == "PROJECTED" for p in j["projected"])
    assert len(j["projected"]) == 6
    assert "honest" in j["note"].lower() or "projected" in j["note"].lower()


def test_static_index_served():
    r = client.get("/")
    assert r.status_code == 200
    assert "yarqa" in r.text.lower()


def test_vendored_three_is_r160_zero_cdn():
    # sovereign: THREE served from our own static path, not a CDN
    r = client.get("/lib/three.min.js")
    assert r.status_code == 200
    assert "REVISION = '160'" in r.text
    # index references the local vendored copy, never an external CDN
    idx = client.get("/").text
    assert "./lib/three.min.js" in idx
    assert "cdn" not in idx.lower()


def test_security_headers_present():
    # SAFE-NOW hardening (R2): real headers on every response, incl. /healthz.
    r = client.get("/healthz")
    assert r.status_code == 200
    h = r.headers
    csp = h["content-security-policy"]
    assert "default-src 'self'" in csp
    assert "object-src 'none'" in csp
    # frame-ancestors permits the legit HF embed but is not wide open
    assert "frame-ancestors 'self' https://huggingface.co https://*.hf.space" in csp
    assert h["x-content-type-options"] == "nosniff"
    assert h["referrer-policy"] == "strict-origin-when-cross-origin"
    assert h["strict-transport-security"].startswith("max-age=")
    # NOT X-Frame-Options: DENY (that would break the HF iframe embed)
    assert h.get("x-frame-options", "").upper() != "DENY"


def test_cors_not_wildcard_but_allows_hf_embed():
    # An allowed cross-origin (an *.hf.space sibling) is echoed back...
    r = client.get("/healthz", headers={"Origin": "https://szlholdings-a11oy.hf.space"})
    aco = r.headers.get("access-control-allow-origin", "")
    assert aco != "*"
    assert aco == "https://szlholdings-a11oy.hf.space"
    assert r.status_code == 200  # public read still served
    # A random untrusted origin is NOT granted an ACAO header, but the read
    # itself still succeeds (CORS only gates cross-site *browser* JS).
    r2 = client.get("/healthz", headers={"Origin": "https://evil.example.com"})
    assert r2.headers.get("access-control-allow-origin") in (None, "")
    assert r2.status_code == 200



def test_student_evidence_space_projection():
    """Frozen classroom reports are exact and remain distinguishable from live feeds."""
    import hashlib

    root = client.get("/")
    assert root.status_code == 200
    assert 'href="./student-lab/"' in root.text
    page = client.get("/student-lab/")
    assert page.status_code == 200
    assert "Recorded classroom experiment, not live model inference" in page.text
    assert '<script src="lab.js" defer></script>' in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert "'unsafe-inline'" not in page.headers["content-security-policy"].split("script-src", 1)[1].split(";", 1)[0]
    manifest_response = client.get("/student-lab/manifest.json")
    assert manifest_response.status_code == 200
    manifest = manifest_response.json()
    assert manifest["schema"] == "szl.yarqa.student-space-report/v1"
    expected = {
        "student_results.json": "1011440fa54a79e9f2472ed78b5aed9ab0259506ce39483791a74ed82ff1a42f",
        "nemotron_report.json": "3ac9b8ac51eaa6fb74bdac4198e247e448f4a6559ca3e7fffc1ba262d5e1e663",
    }
    assert set(manifest["files"]) == set(expected)
    reports = {}
    for name, digest in expected.items():
        response = client.get("/student-lab/" + name)
        assert response.status_code == 200
        assert hashlib.sha256(response.content).hexdigest() == digest
        assert manifest["files"][name] == {"sha256": digest, "bytes": len(response.content)}
        reports[name] = response.json()
    lab = reports["student_results.json"]
    model = reports["nemotron_report.json"]
    assert len(lab["query_specs"]) == len(model["rows"]) == 13
    assert lab["admitted_records"] == 54
    assert model["classroom_report_sha256"] == expected["student_results.json"]
    assert model["metrics"]["raw_correct"] == 8
    assert model["metrics"]["gated_correct_answers"] == 8
    assert model["metrics"]["negative_false_accepts"] == 0
    for case, row in zip(lab["query_specs"], model["rows"]):
        assert case == [row["case"][k] for k in ("cycle", "level", "variable", "expected")]
        if case[3] is None:
            assert row["result"]["status"] == "ABSTAIN"
            assert row["result"]["answer"] is None
    assert client.get("/student-lab/lab.js").status_code == 200
    assert client.get("/student-lab/lab.css").status_code == 200


def test_student_report_export_rejects_drift(tmp_path):
    import importlib.util
    import shutil

    spec = importlib.util.spec_from_file_location(
        "student_projection", _REPO / "examples/argo_student_lab/export_space_demo.py"
    )
    projection = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(projection)
    source = tmp_path / "source"
    source.mkdir()
    for name in projection.PINS:
        shutil.copyfile(_SPACE / "static/student-lab" / name, source / name)
    output = tmp_path / "out"
    projection.export(source, output)
    assert (output / "manifest.json").read_bytes() == (_SPACE / "static/student-lab/manifest.json").read_bytes()
    for name in projection.PINS:
        assert (output / name).read_bytes() == (source / name).read_bytes()
    (source / "nemotron_report.json").write_bytes(b"{}")
    rejected = tmp_path / "rejected"
    with pytest.raises(ValueError, match="pinned report mismatch"):
        projection.export(source, rejected)
    assert not rejected.exists()



def test_ocean_atlas_projection_and_lineage():
    """Atlas geometry must represent admitted stored measurements only."""
    import hashlib
    import math

    page = client.get("/student-lab/atlas/")
    assert page.status_code == 200
    assert "Pressure is in decibars, not geometric depth" in page.text
    assert '<script src="../../lib/three.min.js" defer></script>' in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert 'href="atlas/"' in client.get("/student-lab/").text
    data = client.get("/student-lab/atlas/atlas.json")
    assert data.status_code == 200
    assert hashlib.sha256(data.content).hexdigest() == "e611b98e6750820a9c8f9bdc6b9d1b08e8c302050894ccaf1d6225bd60183924"
    atlas = data.json()
    classroom = client.get("/student-lab/student_results.json")
    nemotron = client.get("/student-lab/nemotron_report.json")
    assert atlas["classroom_sha256"] == hashlib.sha256(classroom.content).hexdigest()
    assert atlas["nemotron_sha256"] == hashlib.sha256(nemotron.content).hexdigest()
    assert atlas["schema"] == "szl.yarqa.ocean-evidence-atlas/v1"
    assert len(atlas["points"]) == 54
    assert len({p["id"] for p in atlas["points"]}) == 54
    assert [p["eligible"] for p in atlas["profiles"]] == [0, 0, 0, 0, 54]
    assert sum(p["levels"] for p in atlas["profiles"]) == 274
    assert sum(p["rejected"] for p in atlas["profiles"]) == 220
    assert all(p["cycle"] == 50 and p["profile_index"] == 0 for p in atlas["points"])
    profile = atlas["profiles"][-1]
    for p in atlas["points"]:
        assert p["source_sha256"] == profile["source_sha256"]
        assert set(p["measurement"]) == {"PRES", "TEMP", "PSAL"}
        for value in p["measurement"].values():
            assert value["qc"] == "1"
            assert math.isfinite(value["value"])
            assert math.isfinite(value["error"]) and value["error"] >= 0
    assert atlas["diagnostics"]["pressure_min"] == 27
    assert atlas["diagnostics"]["pressure_max"] == 1975
    assert len(atlas["comparisons"]) == 13
    assert [r["gate"] for r in atlas["comparisons"][-5:]] == ["ABSTAIN"] * 5
    for row, result in zip(atlas["comparisons"], nemotron.json()["rows"]):
        assert row["proposal"] == result["proposal"]
        assert row["reason"] == result["result"]["reason"]
    assert client.get("/student-lab/atlas/atlas.js").status_code == 200
    assert client.get("/student-lab/atlas/atlas.css").status_code == 200
