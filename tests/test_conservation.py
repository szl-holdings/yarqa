# Copyright 2026 SZL Holdings
# SPDX-License-Identifier: Apache-2.0
"""Conservation-contract tests for yarqa.conservation (LAP196).

Contract scope: interface bookkeeping identities (exact), per-compartment
closure (judged where knowable), fail-closed statuses (never a fabricated
green), digest stability, and honest UNVERIFIABLE verdicts for degenerate
inputs and for labelings in which no compartment can be judged.
"""
from __future__ import annotations

import json
import math

import numpy as np
import pytest

from yarqa.core import Mesh, build_connection_map, compartmentalize
from yarqa.meshio import sample_channel_mesh
from yarqa.conservation import (
    DEFAULT_ATOL,
    DEFAULT_RTOL,
    STATUS_CONSERVED,
    STATUS_UNVERIFIABLE,
    STATUS_VIOLATED,
    CompartmentBudget,
    ConservationGate,
    ConservationReport,
    ConservationViolation,
    cell_divergences,
    conservation_report,
    interface_fluxes,
    labels_digest,
    mesh_field_digest,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def make_grid(nx: int, ny: int, vel_fn) -> Mesh:
    """Structured nx*ny unit grid with a per-cell velocity callback."""
    centers = np.array(
        [[float(i), float(j)] for i in range(nx) for j in range(ny)]
    )

    def idx(i: int, j: int) -> int:
        return i * ny + j

    neighbors = []
    for i in range(nx):
        for j in range(ny):
            nb = []
            if i > 0:
                nb.append(idx(i - 1, j))
            if i < nx - 1:
                nb.append(idx(i + 1, j))
            if j > 0:
                nb.append(idx(i, j - 1))
            if j < ny - 1:
                nb.append(idx(i, j + 1))
            neighbors.append(np.asarray(nb, dtype=int))
    vel = np.array([vel_fn(i, j) for i in range(nx) for j in range(ny)])
    return Mesh(centers, vel, neighbors)


def uniform_flow(nx: int = 12, ny: int = 8) -> Mesh:
    return make_grid(nx, ny, lambda i, j: [1.0, 0.0])


def solenoidal_flow(nx: int = 8, ny: int = 8) -> Mesh:
    # Stream-function field psi = sin(x) sin(y):
    # u = dpsi/dy = sin(x) cos(y), v = -dpsi/dx = -cos(x) sin(y).
    return make_grid(
        nx,
        ny,
        lambda i, j: [math.sin(i) * math.cos(j), -math.cos(i) * math.sin(j)],
    )


def interior_block_labels(mesh: Mesh, nx: int, ny: int, x0, x1, y0, y1) -> np.ndarray:
    """Compartment 0 = the interior block [x0,x1) x [y0,y1); every other cell
    is its own single-cell compartment."""
    n = nx * ny
    labels = np.arange(n + 1, dtype=int)[1:]  # ids 1..n, unique per cell

    def idx(i: int, j: int) -> int:
        return i * ny + j

    for i in range(x0, x1):
        for j in range(y0, y1):
            labels[idx(i, j)] = 0
    return labels


GATE = ConservationGate()


# ---------------------------------------------------------------------------
# Exact bookkeeping identities
# ---------------------------------------------------------------------------

class TestBookkeepingIdentities:
    def test_face_fluxes_unique_sorted(self):
        mesh = uniform_flow(6, 5)
        src, dst, flux = interface_fluxes(mesh)
        assert len(src) == len(dst) == len(flux)
        assert np.all(src < dst)
        # every face appears exactly once
        pairs = sorted(zip(src.tolist(), dst.tolist()))
        assert len(set(pairs)) == len(pairs)

    def test_flux_antisymmetry_via_divergences(self):
        mesh = solenoidal_flow(6, 6)
        src, dst, flux = interface_fluxes(mesh)
        div = cell_divergences(mesh)
        rebuilt = np.zeros_like(div)
        np.add.at(rebuilt, src, flux)
        np.add.at(rebuilt, dst, -flux)
        assert np.array_equal(div, rebuilt)

    def test_total_divergence_telescopes_to_zero(self):
        mesh = sample_channel_mesh(12, 8, seed=0)
        div = cell_divergences(mesh)
        assert abs(float(div.sum())) <= 1e-12

    def test_report_bookkeeping_residual_is_exact(self):
        mesh = uniform_flow(8, 6)
        labels = compartmentalize(mesh)
        report = conservation_report(mesh, labels)
        assert report.bookkeeping_ok is True
        assert report.bookkeeping_residual <= 1e-12 * max(report.flux_scale, 1.0)
        for b in report.budgets:
            assert abs(b.closure_residual) <= 1e-12 * max(report.flux_scale, 1.0)


# ---------------------------------------------------------------------------
# CONSERVED cases
# ---------------------------------------------------------------------------

class TestConserved:
    def test_uniform_flow_manual_labels_conserve(self):
        # Natural uniform-flow labels give boundary-touching columns (see
        # TestFailClosed); an interior-block labeling proves the green path.
        nx, ny = 12, 8
        mesh = uniform_flow(nx, ny)
        labels = interior_block_labels(mesh, nx, ny, 3, 9, 2, 6)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_CONSERVED, report.reason
        assert report.judged_count > 0

    def test_solenoidal_flow_conserve(self):
        mesh = solenoidal_flow(8, 8)
        labels = compartmentalize(mesh)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_CONSERVED, report.reason
        assert report.judged_count > 0

    def test_zero_velocity_mesh_conserves_trivially(self):
        mesh = make_grid(6, 6, lambda i, j: [0.0, 0.0])
        labels = compartmentalize(mesh)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_CONSERVED, report.reason
        for b in report.budgets:
            if b.judged:
                assert b.relative_imbalance is None  # zero through-flow
                assert b.passes is True

    def test_3d_manual_labels_conserve(self):
        # 3-D generalization: cubes on a 6x6x6 lattice, uniform flow along x,
        # interior-block compartment 0 + single-cell compartments.
        nx, ny, nz = 6, 6, 6
        centers, neighbors, vel = [], [], []

        def idx(i, j, k):
            return (i * ny + j) * nz + k

        for i in range(nx):
            for j in range(ny):
                for k in range(nz):
                    centers.append([float(i), float(j), float(k)])
                    nb = []
                    if i > 0:
                        nb.append(idx(i - 1, j, k))
                    if i < nx - 1:
                        nb.append(idx(i + 1, j, k))
                    if j > 0:
                        nb.append(idx(i, j - 1, k))
                    if j < ny - 1:
                        nb.append(idx(i, j + 1, k))
                    if k > 0:
                        nb.append(idx(i, j, k - 1))
                    if k < nz - 1:
                        nb.append(idx(i, j, k + 1))
                    neighbors.append(np.asarray(nb, dtype=int))
                    vel.append([1.0, 0.0, 0.0])
        mesh = Mesh(np.array(centers), np.array(vel), neighbors)
        labels = np.arange(1, mesh.n + 1, dtype=int)
        for i in range(2, 4):
            for j in range(1, 5):
                for k in range(1, 5):
                    labels[idx(i, j, k)] = 0
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_CONSERVED, report.reason
        assert 0 in [b.compartment for b in report.budgets if b.judged]

    def test_corners_do_not_change_the_verdict(self):
        base = uniform_flow(6, 6)
        corners = []
        h = 0.5
        for c in base.centers:
            corners.append(
                np.array(
                    [
                        [c[0] - h, c[1] - h],
                        [c[0] + h, c[1] - h],
                        [c[0] - h, c[1] + h],
                        [c[0] + h, c[1] + h],
                    ]
                )
            )
        with_corners = Mesh(base.centers, base.velocities, base.neighbors, corners)
        labels = compartmentalize(base)
        r1 = conservation_report(base, labels)
        r2 = conservation_report(with_corners, labels)
        assert r1.status == r2.status
        assert r1.digest() == r2.digest()  # corners unused by the operator

    def test_precomputed_connection_map_same_result(self):
        mesh = uniform_flow(7, 5)
        labels = compartmentalize(mesh)
        r1 = conservation_report(mesh, labels)
        r2 = conservation_report(
            mesh, labels, connection_map=build_connection_map(mesh)
        )
        assert r1.digest() == r2.digest()


# ---------------------------------------------------------------------------
# VIOLATED cases (the contract catches real imbalance)
# ---------------------------------------------------------------------------

class TestViolated:
    def test_sample_channel_field_is_caught(self):
        # The SAMPLE synthetic field is deliberately compressible (speed ramps
        # in x). An interior-block labeling exposes it: the contract must
        # report VIOLATED, not rubber-stamp our own sample data.
        nx, ny = 12, 8
        mesh = sample_channel_mesh(nx, ny, seed=0)
        labels = interior_block_labels(mesh, nx, ny, 3, 9, 2, 6)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_VIOLATED, report.reason
        assert 0 in report.violated_compartments

    def test_interior_ramp_block_violates(self):
        # Uniform flow plus an x-ramp inside an interior block: the block
        # exports more than it imports, judged because it never touches the
        # domain boundary.
        nx, ny = 6, 6

        def vel(i, j):
            ux = 1.0
            if 2 <= i <= 3 and 1 <= j <= 4:
                ux = 1.0 + 0.25 * (i - 1)  # 1.25 at i=2, 1.5 at i=3
            return [ux, 0.0]

        mesh = make_grid(nx, ny, vel)
        labels = interior_block_labels(mesh, nx, ny, 2, 4, 1, 5)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_VIOLATED, report.reason
        assert 0 in report.violated_compartments
        block = next(b for b in report.budgets if b.compartment == 0)
        assert block.judged is True
        assert block.touches_domain_boundary is False
        assert block.net > 0  # net exporter: outflow exceeds inflow

    def test_rtol_sensitivity_flips_verdict(self):
        nx, ny = 6, 6
        eps = 2e-8

        def vel(i, j):
            ux = 1.0
            if i == 2 and 1 <= j <= 4:
                ux = 1.0 + eps
            if i == 3 and 1 <= j <= 4:
                ux = 1.0 + 2 * eps
            return [ux, 0.0]

        mesh = make_grid(nx, ny, vel)
        labels = interior_block_labels(mesh, nx, ny, 2, 4, 1, 5)
        loose = conservation_report(mesh, labels, rtol=1e-6)
        strict = conservation_report(mesh, labels, rtol=1e-13)
        assert loose.status == STATUS_CONSERVED, loose.reason
        assert strict.status == STATUS_VIOLATED, strict.reason

    def test_violated_reason_names_ids_and_worst(self):
        nx, ny = 6, 6

        def vel(i, j):
            ux = 1.0
            if 2 <= i <= 3 and 1 <= j <= 4:
                ux = 1.0 + 0.25 * (i - 1)
            return [ux, 0.0]

        mesh = make_grid(nx, ny, vel)
        labels = interior_block_labels(mesh, nx, ny, 2, 4, 1, 5)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_VIOLATED
        assert "worst: compartment" in report.reason
        assert str(report.violated_compartments) in report.reason
        assert 0 in report.violated_compartments

    def test_zero_throughflow_judged_compartment_passes_only_if_net_zero(self):
        # Exact identity: a judged compartment with zero inter-compartment
        # through-flow always has net exactly 0 (its boundary faces all carry
        # zero flux), so it passes on the absolute tolerance. Verify the
        # identity on a zero-velocity field with single-cell compartments.
        mesh = make_grid(6, 6, lambda i, j: [0.0, 0.0])
        labels = np.arange(mesh.n, dtype=int)  # every cell its own compartment
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_CONSERVED
        for b in report.budgets:
            if b.judged:
                assert b.through_flow == 0.0
                assert b.net == 0.0
                assert b.passes is True
                assert b.relative_imbalance is None


# ---------------------------------------------------------------------------
# UNVERIFIABLE / fail-closed cases
# ---------------------------------------------------------------------------

class TestFailClosed:
    def test_uniform_flow_natural_columns_unverifiable(self):
        # Natural uniform-flow labels give one boundary-touching column per
        # x-station: nothing is judgable, and the contract must say so instead
        # of rubber-stamping a vacuous green.
        mesh = uniform_flow(12, 8)
        labels = compartmentalize(mesh)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_UNVERIFIABLE, report.reason
        assert report.judged_count == 0
        assert "no compartment can be judged" in report.reason

    def test_sample_field_natural_labels_never_conserve(self):
        # The SAMPLE synthetic field is compressible (speed ramps in x).
        # Under its natural compartmentalization the contract either finds a
        # judgable compartment and reports VIOLATED, or finds none and reports
        # UNVERIFIABLE — it must never stamp the compressible field CONSERVED.
        mesh = sample_channel_mesh(12, 8, seed=0)
        labels = compartmentalize(mesh)
        report = conservation_report(mesh, labels)
        assert report.status != STATUS_CONSERVED
        if report.status == STATUS_VIOLATED:
            assert report.violated_compartments
        else:
            assert report.status == STATUS_UNVERIFIABLE
            assert report.judged_count == 0

    def test_single_compartment_touching_boundary_unverifiable(self):
        mesh = uniform_flow(8, 6)
        labels = np.zeros(mesh.n, dtype=int)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_UNVERIFIABLE
        assert report.judged_count == 0

    def test_gate_never_raises_on_nan(self):
        mesh = uniform_flow(6, 6)
        labels = compartmentalize(mesh)
        mesh.velocities[3, 0] = float("nan")
        report = GATE.check(mesh, labels)
        assert report.status == STATUS_UNVERIFIABLE
        assert report.reason

    def test_gate_never_raises_on_inf_centers(self):
        mesh = uniform_flow(6, 6)
        mesh.centers[2, 1] = float("inf")
        labels = np.zeros(mesh.n, dtype=int)
        report = GATE.check(mesh, labels)
        assert report.status == STATUS_UNVERIFIABLE

    def test_gate_never_raises_on_duplicate_centers(self):
        mesh = uniform_flow(6, 6)
        # cells 3 = (0,3) and 4 = (0,4) are face neighbors; collapse them.
        mesh.centers[3] = mesh.centers[4]
        labels = np.arange(mesh.n, dtype=int)
        report = GATE.check(mesh, labels)
        assert report.status == STATUS_UNVERIFIABLE

    def test_gate_never_raises_on_bad_labels_shape(self):
        mesh = uniform_flow(6, 6)
        labels = np.zeros(mesh.n + 3, dtype=int)
        report = GATE.check(mesh, labels)
        assert report.status == STATUS_UNVERIFIABLE

    def test_gate_never_raises_on_float_labels(self):
        mesh = uniform_flow(6, 6)
        labels = np.zeros(mesh.n, dtype=float)
        report = GATE.check(mesh, labels)
        assert report.status == STATUS_UNVERIFIABLE

    def test_direct_report_raises_on_bad_labels(self):
        mesh = uniform_flow(6, 6)
        with pytest.raises(ValueError):
            conservation_report(mesh, np.zeros(mesh.n + 1, dtype=int))
        with pytest.raises(ValueError):
            conservation_report(mesh, np.zeros(mesh.n, dtype=float))

    def test_gate_never_raises_on_empty_mesh(self):
        mesh = Mesh(
            np.zeros((0, 2)), np.zeros((0, 2)), []
        )
        labels = np.zeros(0, dtype=int)
        report = GATE.check(mesh, labels)
        assert report.status == STATUS_UNVERIFIABLE
        assert "empty" in report.reason.lower()

    def test_no_interfaces_is_unverifiable(self):
        # Isolated cells: conservation is vacuous, not verified.
        centers = np.array([[0.0, 0.0], [1.0, 0.0], [2.0, 0.0]])
        vel = np.ones((3, 2))
        mesh = Mesh(centers, vel, [np.array([], dtype=int)] * 3)
        labels = np.arange(3, dtype=int)
        report = GATE.check(mesh, labels)
        assert report.status == STATUS_UNVERIFIABLE
        assert "vacuous" in report.reason.lower() or "no interfaces" in report.reason.lower()

    def test_negative_tolerance_rejected(self):
        mesh = uniform_flow(6, 6)
        labels = np.arange(mesh.n, dtype=int)
        with pytest.raises(ValueError):
            conservation_report(mesh, labels, rtol=-1e-3)
        with pytest.raises(ValueError):
            conservation_report(mesh, labels, atol=-1e-3)

    def test_require_raises_on_violated(self):
        mesh = sample_channel_mesh(12, 8, seed=0)
        labels = interior_block_labels(mesh, 12, 8, 3, 9, 2, 6)
        with pytest.raises(ConservationViolation):
            GATE.require(mesh, labels)

    def test_require_raises_on_unverifiable(self):
        mesh = sample_channel_mesh(12, 8, seed=0)
        labels = compartmentalize(mesh)
        with pytest.raises(ConservationViolation):
            GATE.require(mesh, labels)

    def test_require_returns_conserved_report(self):
        nx, ny = 12, 8
        mesh = uniform_flow(nx, ny)
        labels = interior_block_labels(mesh, nx, ny, 3, 9, 2, 6)
        report = GATE.require(mesh, labels)
        assert report.status == STATUS_CONSERVED


# ---------------------------------------------------------------------------
# Report structure, digests, serialization
# ---------------------------------------------------------------------------

class TestReportStructure:
    def _uniform_report(self):
        # Solenoidal field: mixed judged/unjudged compartments (verified by
        # the seat mirror), so the structure tests exercise both branches.
        mesh = solenoidal_flow(8, 8)
        labels = compartmentalize(mesh)
        return mesh, labels, conservation_report(mesh, labels)

    def test_budgets_partition_all_cells(self):
        mesh, _, report = self._uniform_report()
        assert sum(b.n_cells for b in report.budgets) == mesh.n
        ids = [b.compartment for b in report.budgets]
        assert ids == sorted(ids)
        assert len(ids) == len(set(ids))
        assert report.n_compartments == len(report.budgets)

    def test_boundary_flag_set_correctly(self):
        _, _, report = self._uniform_report()
        flagged = [b for b in report.budgets if b.touches_domain_boundary]
        unflagged = [b for b in report.budgets if not b.touches_domain_boundary]
        assert flagged and unflagged  # both branches exercised
        assert all(b.judged is False for b in flagged)
        assert all(b.judged is True for b in unflagged)
        assert report.unjudged_boundary_compartments == len(flagged)
        assert report.judged_count == len(unflagged)

    def test_digest_is_stable_and_hex(self):
        mesh, labels, report = self._uniform_report()
        d1 = report.digest()
        d2 = conservation_report(mesh, labels).digest()
        assert d1 == d2
        assert len(d1) == 64
        int(d1, 16)  # pure hex

    def test_digest_changes_with_labels(self):
        mesh = uniform_flow(8, 6)
        l1 = compartmentalize(mesh)
        l2 = l1.copy()
        l2[0] = l2[0] + 1000  # relabel one cell
        assert conservation_report(mesh, l1).digest() != conservation_report(mesh, l2).digest()

    def test_digest_changes_with_field(self):
        m1 = uniform_flow(6, 6)
        m2 = uniform_flow(6, 6)
        m2.velocities[0, 0] = 2.0
        labels = np.arange(m1.n, dtype=int)
        assert mesh_field_digest(m1) != mesh_field_digest(m2)
        assert labels_digest(labels) == labels_digest(labels.copy())

    def test_digest_embeds_tolerances(self):
        mesh = uniform_flow(8, 6)
        labels = compartmentalize(mesh)
        assert (
            conservation_report(mesh, labels, rtol=1e-6).digest()
            != conservation_report(mesh, labels, rtol=1e-7).digest()
        )

    def test_to_dict_is_json_serializable(self):
        _, _, report = self._uniform_report()
        payload = json.dumps(report.to_dict(), sort_keys=True)
        loaded = json.loads(payload)
        assert loaded["schema"] == "yarqa.conservation.v1"
        assert loaded["status"] == report.status
        assert len(loaded["budgets"]) == report.n_compartments

    def test_reasons_are_populated(self):
        mesh = solenoidal_flow(8, 8)
        labels = compartmentalize(mesh)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_CONSERVED
        assert report.reason  # even a green verdict explains itself
        bad = GATE.check(uniform_flow(6, 6), np.zeros(99, dtype=int))
        assert bad.status == STATUS_UNVERIFIABLE
        assert bad.reason

    def test_unverifiable_report_serializes(self):
        report = GATE.check(uniform_flow(6, 6), np.zeros(99, dtype=int))
        payload = json.dumps(report.to_dict())
        assert json.loads(payload)["status"] == STATUS_UNVERIFIABLE

    def test_status_constants(self):
        assert STATUS_CONSERVED == "CONSERVED"
        assert STATUS_VIOLATED == "VIOLATED"
        assert STATUS_UNVERIFIABLE == "UNVERIFIABLE"
        assert DEFAULT_RTOL == 1e-6
        assert DEFAULT_ATOL == 1e-9


# ---------------------------------------------------------------------------
# Regressions pinned from the SZL-LAP196-KIMI-AUDIT-R1 chain (K1-K4)
# ---------------------------------------------------------------------------

class TestAuditFixesLAP196R1:
    """Each test here was a Kimi R1 finding, adjudicated and fixed.

    K1 (high): asymmetric/malformed caller-supplied adjacency could yield a
    wrong CONSERVED; now refused. K2 (medium): non-finite tolerances weakened
    the budget check; now rejected. K3 (medium): digests were not
    self-delimiting and ignored topology; now shape-delimited and
    topology-aware. K4 (low): -0.0 vs 0.0 changed the report digest; now
    canonicalized.
    """

    def _asymmetric_map(self):
        mesh = uniform_flow(4, 3)
        adj = build_connection_map(mesh)
        # edge (3, 6) exists; drop its reverse 6->3 to make the map asymmetric.
        assert 6 in adj[3] and 3 in adj[6]
        adj[6] = np.array([j for j in adj[6] if j != 3], dtype=int)
        return mesh, adj

    def test_k1_asymmetric_map_rejected_by_interface_fluxes(self):
        mesh, adj = self._asymmetric_map()
        with pytest.raises(ValueError):
            interface_fluxes(mesh, adj)

    def test_k1_asymmetric_map_rejected_by_report(self):
        mesh, adj = self._asymmetric_map()
        labels = np.arange(mesh.n, dtype=int)
        with pytest.raises(ValueError):
            conservation_report(mesh, labels, connection_map=adj)

    def test_k1_asymmetric_map_fail_closed_via_gate(self):
        mesh, adj = self._asymmetric_map()
        labels = np.arange(mesh.n, dtype=int)
        report = GATE.check(mesh, labels, connection_map=adj)
        assert report.status == STATUS_UNVERIFIABLE
        assert "symmetric" in report.reason

    def test_k1_self_loop_rejected(self):
        mesh = uniform_flow(4, 3)
        adj = build_connection_map(mesh)
        adj[3] = np.append(adj[3], 3)
        labels = np.arange(mesh.n, dtype=int)
        report = GATE.check(mesh, labels, connection_map=adj)
        assert report.status == STATUS_UNVERIFIABLE
        assert "self-loop" in report.reason

    def test_k1_out_of_range_rejected(self):
        mesh = uniform_flow(4, 3)
        adj = build_connection_map(mesh)
        adj[3] = np.append(adj[3], 999)
        labels = np.arange(mesh.n, dtype=int)
        report = GATE.check(mesh, labels, connection_map=adj)
        assert report.status == STATUS_UNVERIFIABLE
        assert "out of range" in report.reason

    def test_k1_duplicate_edge_rejected(self):
        mesh = uniform_flow(4, 3)
        adj = build_connection_map(mesh)
        adj[3] = np.append(adj[3], adj[3][0])
        labels = np.arange(mesh.n, dtype=int)
        report = GATE.check(mesh, labels, connection_map=adj)
        assert report.status == STATUS_UNVERIFIABLE
        assert "duplicate" in report.reason

    def test_k2_nonfinite_tolerance_rejected(self):
        mesh = uniform_flow(6, 6)
        labels = np.arange(mesh.n, dtype=int)
        with pytest.raises(ValueError):
            conservation_report(mesh, labels, rtol=float("inf"))
        with pytest.raises(ValueError):
            conservation_report(mesh, labels, atol=float("nan"))
        report = GATE.check(mesh, labels, rtol=float("inf"))
        assert report.status == STATUS_UNVERIFIABLE
        assert "finite" in report.reason

    def test_k3_labels_digest_is_shape_canonical(self):
        # Same contiguous bytes, different shape: must not collide.
        flat = np.array([1, 2, 3, 4], dtype=np.int64)
        square = np.array([[1, 2], [3, 4]], dtype=np.int64)
        assert flat.tobytes() == square.tobytes()
        assert labels_digest(flat) != labels_digest(square)
        assert labels_digest(flat) == labels_digest(flat.copy())

    def test_k3_mesh_digest_includes_topology(self):
        centers = np.array([[0.0, 0.0], [1.0, 0.0], [0.0, 1.0]])
        vel = np.ones((3, 2))
        m1 = Mesh(centers, vel, [np.array([1, 2]), np.array([0]), np.array([0])])
        m2 = Mesh(centers, vel, [np.array([1]), np.array([0, 2]), np.array([0])])
        assert mesh_field_digest(m1) != mesh_field_digest(m2)

    def test_k3_mesh_digest_is_shape_canonical(self):
        # Two VALID meshes with the same contiguous byte stream for
        # centers+velocities AND for the concatenated neighbor rows, but
        # different (N, D): the old digest collided, the self-delimiting
        # digest must not.
        a = Mesh(
            np.array([[0.0, 1.0], [2.0, 3.0], [4.0, 5.0], [6.0, 7.0]]),
            np.array([[8.0, 9.0], [10.0, 11.0], [12.0, 13.0], [14.0, 15.0]]),
            [np.array([10]), np.array([11]), np.array([12]), np.array([13])],
        )
        b = Mesh(
            np.array([[0.0, 1.0, 2.0, 3.0], [4.0, 5.0, 6.0, 7.0]]),
            np.array([[8.0, 9.0, 10.0, 11.0], [12.0, 13.0, 14.0, 15.0]]),
            [np.array([10, 11]), np.array([12, 13])],
        )
        assert a.centers.shape == (4, 2) and b.centers.shape == (2, 4)
        stream_a = (
            a.centers.tobytes() + a.velocities.tobytes()
            + b"".join(r.tobytes() for r in a.neighbors)
        )
        stream_b = (
            b.centers.tobytes() + b.velocities.tobytes()
            + b"".join(r.tobytes() for r in b.neighbors)
        )
        assert stream_a == stream_b
        assert mesh_field_digest(a) != mesh_field_digest(b)

    def test_k4_signed_zero_canonical_in_to_dict(self):
        mesh = make_grid(6, 6, lambda i, j: [0.0, 0.0])
        labels = np.arange(mesh.n, dtype=int)
        report = GATE.require(mesh, labels)
        assert report.status == STATUS_CONSERVED
        report.budgets[0].net = -0.0
        d = report.to_dict()
        assert math.copysign(1.0, d["budgets"][0]["net"]) == 1.0
        assert d["budgets"][0]["net"] == 0.0


# ---------------------------------------------------------------------------
# Regressions pinned from the SZL-LAP196-KIMI-AUDIT-R2 chain (K1)
# ---------------------------------------------------------------------------

class TestAuditFixesLAP196R2:
    """R2 K1 (medium): fail-closed receipts must always serialize.

    A malformed tolerance (None/nan/inf) previously flowed raw into the
    fallback ConservationReport, so to_dict()/digest() could crash while
    producing the very receipt that documents the failure. The gate now
    sanitizes tolerances to finite floats or None (serialized as null).
    """

    def test_fail_closed_report_with_none_tolerance_serializes(self):
        mesh = uniform_flow(6, 6)
        labels = np.arange(mesh.n, dtype=int)
        report = GATE.check(mesh, labels, rtol=None)
        assert report.status == STATUS_UNVERIFIABLE
        d = report.to_dict()
        assert d["rtol"] is None
        assert d["atol"] == DEFAULT_ATOL
        assert len(report.digest()) == 64  # digest does not raise either

    def test_fail_closed_report_with_nan_tolerance_serializes(self):
        mesh = uniform_flow(6, 6)
        labels = np.arange(mesh.n, dtype=int)
        report = GATE.check(mesh, labels, atol=float("nan"))
        assert report.status == STATUS_UNVERIFIABLE
        d = report.to_dict()
        assert d["atol"] is None
        assert d["rtol"] == DEFAULT_RTOL
        assert len(report.digest()) == 64

    def test_fail_closed_report_with_string_tolerance_serializes(self):
        mesh = uniform_flow(6, 6)
        labels = np.arange(mesh.n, dtype=int)
        report = GATE.check(mesh, labels, rtol="1e-6")  # type: ignore[arg-type]
        assert report.status == STATUS_UNVERIFIABLE
        d = report.to_dict()
        assert d["rtol"] is None

    def test_success_reports_keep_finite_tolerances(self):
        mesh = uniform_flow(6, 6)
        labels = np.arange(mesh.n, dtype=int)
        report = GATE.require(mesh, labels)
        d = report.to_dict()
        assert d["rtol"] == DEFAULT_RTOL
        assert d["atol"] == DEFAULT_ATOL


# ---------------------------------------------------------------------------
# Adjudicated REJECTED findings from the SZL-LAP196-KIMI-AUDIT-R3 chain
# ---------------------------------------------------------------------------

class TestAuditAdjudicationsLAP196R3:
    """R3 K1 (high) was REJECTED by seat adjudication; tests pin the evidence.

    The claim: the closure cross-check reuses the same face-flux
    implementation, so a shared sign/telescoping error would be
    self-confirming. Rejection grounds, made executable here:
    (1) a GLOBAL sign-convention error cannot change any verdict, because
    every pass criterion compares |net| against through-flow; (2) the two
    budget paths (interface_fluxes inline vs _face_flux) are separate
    implementations, and their divergence is exactly what closure_residual
    catches; (3) the contract claims bookkeeping integrity only, never
    physical CFD correctness (disclosed in the module docstring).
    """

    def test_global_sign_flip_cannot_change_verdicts(self):
        # Negating every velocity is a global sign-convention flip of the
        # proxy operator: statuses, judged sets, pass/fail, and relative
        # imbalances must be invariant.
        mesh = sample_channel_mesh(12, 8, seed=0)
        labels = interior_block_labels(mesh, 12, 8, 3, 9, 2, 6)
        r1 = conservation_report(mesh, labels)
        flipped = sample_channel_mesh(12, 8, seed=0)
        flipped.velocities = -flipped.velocities
        r2 = conservation_report(flipped, labels)
        assert r1.status == r2.status == STATUS_VIOLATED
        assert r1.violated_compartments == r2.violated_compartments
        assert r1.judged_count == r2.judged_count
        assert r1.bookkeeping_ok == r2.bookkeeping_ok
        for b1, b2 in zip(r1.budgets, r2.budgets):
            assert b1.passes == b2.passes
            assert b1.judged == b2.judged
            # through-flow and relative imbalance are sign-invariant;
            # net and inflow/outflow flip sign exactly.
            assert b1.through_flow == b2.through_flow
            assert b1.net == pytest.approx(-b2.net)
            if b1.relative_imbalance is not None:
                assert b1.relative_imbalance == pytest.approx(b2.relative_imbalance)

    def test_operator_divergence_between_paths_is_caught(self, monkeypatch):
        # If the two budget derivations ever disagree (here: a sabotaged,
        # non-antisymmetric _face_flux), the closure residual must fail the
        # bookkeeping identity and the verdict must say so - the cross-check
        # is load-bearing for exactly the divergence kimi claimed it cannot
        # see.
        import yarqa.conservation as cons

        def vel(i, j):
            ux = 1.0
            if 2 <= i <= 3 and 1 <= j <= 4:
                ux = 1.0 + 0.25 * (i - 1)
            return [ux, 0.0]

        mesh = make_grid(6, 6, vel)
        labels = interior_block_labels(mesh, 6, 6, 2, 4, 1, 5)

        def broken_face_flux(mesh, i, j):
            # Non-antisymmetric: drops the neighbor-average, so f(i,j) may
            # differ from -f(j,i) wherever velocities vary.
            delta = mesh.centers[j] - mesh.centers[i]
            return float(np.dot(mesh.velocities[i], delta))

        monkeypatch.setattr(cons, "_face_flux", broken_face_flux)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_VIOLATED
        assert report.bookkeeping_ok is False
        assert report.bookkeeping_residual > 0.0
        assert "bookkeeping identity failed" in report.reason


class TestAuditFixesLAP196R4:
    """Regressions pinned for kimi audit round R4 (K1, ACCEPT).

    K1: ``np.isfinite(rtol)`` raised ``TypeError`` (not the documented
    ``ValueError``) when a caller passed a string/object tolerance to
    :func:`conservation_report` directly.  Fixed with strict numeric typing
    before the finiteness check, mirroring ``_sanitize_tol``.
    """

    def test_string_tolerance_raises_valueerror_not_typerror(self):
        mesh = uniform_flow(4, 4)
        labels = interior_block_labels(mesh, 4, 4, 1, 3, 1, 3)
        for bad in ("1e-6", None, object(), True, [0.5]):
            with pytest.raises(ValueError):
                conservation_report(mesh, labels, rtol=bad)
            with pytest.raises(ValueError):
                conservation_report(mesh, labels, atol=bad)

    def test_numeric_scalar_tolerances_still_accepted(self):
        import numpy as np

        mesh = uniform_flow(4, 4)
        labels = interior_block_labels(mesh, 4, 4, 1, 3, 1, 3)
        # numpy scalars and ints are valid numeric inputs, unlike strings.
        r1 = conservation_report(mesh, labels, rtol=np.float64(0.05), atol=np.int64(0))
        r2 = conservation_report(mesh, labels, rtol=0.05, atol=0)
        assert r1.status == r2.status
        assert r1.digest() == r2.digest()


class TestAuditFixesLAP196R5:
    """Regressions pinned for kimi audit round R5 (K1 + K2, both ACCEPT).

    K1 (high): the closure identity was only checked against a mesh-wide flux
    scale, so one huge face could mask a bookkeeping defect in every smaller
    compartment (CONSERVED despite a failed per-compartment telescoping
    identity).  Fixed with a per-compartment tolerance scaled by that
    compartment's own divergences and face fluxes.

    K2 (low): mesh/label digests hashed native-endian bytes.  Fixed by
    canonicalizing to explicit little-endian (<f8 / <i8) before hashing.
    """

    def test_small_compartment_closure_defect_not_masked_by_huge_face(
        self, monkeypatch
    ):
        import yarqa.conservation as cons

        nx, ny = 10, 8
        # A full row of huge but UNIFORM x-flux drives the mesh-wide flux
        # scale up (masking the injected defect from the OLD mesh-global
        # tolerance) while every cell's divergence stays exactly zero, so
        # the only defect in the field is the one injected below.
        mesh = make_grid(
            nx,
            ny,
            lambda i, j: [1e7, 0.0] if j == 0 else [1.0, 0.0],
        )
        labels = interior_block_labels(mesh, nx, ny, 3, 7, 2, 6)
        block_cell = 4 * ny + 4  # inside compartment 0, away from the corner
        other_cell = 1 * ny + (ny - 1)  # single-cell boundary compartment
        delta = 1e-6  # above local scale tolerance, below mesh-global one

        real_div = cons.cell_divergences

        def patched_div(mesh_, connection_map=None):
            div = np.array(real_div(mesh_, connection_map), dtype=float)
            div[block_cell] += delta
            div[other_cell] -= delta  # keeps sum(div) == 0 (total_net clean)
            return div

        monkeypatch.setattr(cons, "cell_divergences", patched_div)
        report = conservation_report(mesh, labels)

        # The defect is below the mesh-global threshold: the exact hole K1
        # described (a mesh-wide scale cannot see it).
        assert report.bookkeeping_residual == pytest.approx(delta)
        assert (
            report.bookkeeping_residual
            < cons.BOOKKEEPING_RTOL * max(report.flux_scale, 1.0)
        )
        # ... but the per-compartment identity check must catch it.
        assert report.status == STATUS_VIOLATED
        assert report.bookkeeping_ok is False
        assert "own compartment flux scale" in report.reason

    def test_healthy_heterogeneous_mesh_still_conserved(self):
        # The stricter per-compartment check must not false-flag a genuine
        # field: same heterogeneous mesh as above, no injected defect. A
        # uniform-per-row x-flux has exactly zero divergence everywhere, so
        # the verdict must stay CONSERVED despite the 1e7 flux row.
        nx, ny = 10, 8
        mesh = make_grid(
            nx,
            ny,
            lambda i, j: [1e7, 0.0] if j == 0 else [1.0, 0.0],
        )
        labels = interior_block_labels(mesh, nx, ny, 3, 7, 2, 6)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_CONSERVED
        assert report.bookkeeping_ok is True

    def test_digests_are_endian_canonical(self):
        # K2: identical values must digest identically regardless of the
        # input arrays' byte order.
        mesh = uniform_flow(4, 4)
        be_mesh = Mesh(
            centers=mesh.centers.astype(">f8"),
            velocities=mesh.velocities.astype(">f8"),
            neighbors=mesh.neighbors,
        )
        assert mesh_field_digest(be_mesh) == mesh_field_digest(mesh)
        labels = np.arange(mesh.n) % 3
        assert labels_digest(labels.astype(">i8")) == labels_digest(labels)


class TestAuditAdjudicationsLAP196R6:
    """Executable evidence pinned for kimi audit round R6 adjudications.

    K1 (REJECTED): claimed a closure defect in an unjudged (boundary)
    compartment could still yield CONSERVED.  The status logic takes the
    bookkeeping branch before any budget branch, and the per-compartment
    closure check applies to every compartment, judged or not.  The first
    test pins the counter-example: a defect localized entirely to unjudged
    compartments (total_net clean) must block CONSERVED.

    K2 (REJECTED as out of disclosed scope): the closure cross-check shares
    the disclosed two-point flux formula by design; the module docstring
    now states this explicitly.  Within scope, the R3 tests already pin
    that divergence between the two accumulation paths is caught.

    K3 (withdrawn by the auditor itself): its residual coverage note is
    adopted below - a direct conservation_report ValueError test for
    degenerate geometry.
    """

    def test_unjudged_compartment_closure_defect_blocks_conserved(
        self, monkeypatch
    ):
        import yarqa.conservation as cons

        nx, ny = 10, 8
        mesh = make_grid(nx, ny, lambda i, j: [1e7, 0.0] if j == 0 else [1.0, 0.0])
        labels = interior_block_labels(mesh, nx, ny, 3, 7, 2, 6)
        # Two boundary (unjudged) single-cell compartments in the small-flux
        # region; the injections cancel globally but break each cell's own
        # telescoping identity.
        cell_a = 0 * ny + 7  # (0, 7): top row, boundary
        cell_b = (nx - 1) * ny + 7  # (9, 7): top row, boundary
        delta = 1e-6

        real_div = cons.cell_divergences

        def patched_div(mesh_, connection_map=None):
            div = np.array(real_div(mesh_, connection_map), dtype=float)
            div[cell_a] += delta
            div[cell_b] -= delta  # total_net stays clean
            return div

        monkeypatch.setattr(cons, "cell_divergences", patched_div)
        report = conservation_report(mesh, labels)
        assert report.status == STATUS_VIOLATED
        assert report.bookkeeping_ok is False
        assert "own compartment flux scale" in report.reason
        # Every judged compartment itself is healthy: the verdict comes from
        # the bookkeeping branch, exactly as the contract promises.
        judged = [b for b in report.budgets if b.judged]
        assert len(judged) >= 1
        assert all(b.passes is True for b in judged)

    def test_direct_report_raises_valueerror_on_degenerate_geometry(self):
        mesh = uniform_flow(6, 6)
        mesh.centers[3] = mesh.centers[4]  # adjacent cells share a center
        labels = interior_block_labels(mesh, 6, 6, 1, 5, 1, 5)
        with pytest.raises(ValueError, match="degenerate"):
            conservation_report(mesh, labels)
