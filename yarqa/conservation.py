# Copyright 2026 SZL Holdings
# SPDX-License-Identifier: Apache-2.0
#
# Yarqa — plug-flow compartmentalization.
#
# Original SZL implementation; numpy-only. No third-party source copied.
"""Flux-conservation contract for plug-flow compartment networks.

`yarqa` reduces a CFD velocity field to a network of plug-flow compartments.
Reactor-engineering practice demands one invariant of such a network that the
compartmentalizer itself never checks: **what flows into a compartment must
flow out of it**. A compartment network that silently creates or destroys
material is physically meaningless, however pretty its receipts are. This
module adds that missing contract.

What the contract checks
------------------------
1. **Interface bookkeeping (exact).** Every internal face flux cancels
   pairwise, and the sum of all compartment nets is exactly zero. This is a
   discrete identity of the flux operator, verified to floating-point
   exactness in every report.
2. **Per-compartment closure (judged where knowable).** For each compartment
   that does NOT touch the domain boundary, the net signed flux it exchanges
   with the other compartments must balance: ``|net| <= rtol * through + atol``.
   Compartments that contain a cell with fewer neighbors than the mesh's
   maximum adjacency degree are **not judged** — the mesh model carries no
   geometry for missing (domain-boundary) faces, so their true budget is
   unknowable, and the contract declines to guess. If no compartment can be
   judged at all, the verdict is UNVERIFIABLE, never a rubber-stamped CONSERVED.

Honest limits (disclosed, never overclaimed)
--------------------------------------------
- The flux operator is the **unit-face-area two-point proxy**
  ``f_ij = dot(0.5*(u_i + u_j), c_j - c_i)``. The ``Mesh`` model has no face
  areas or normals, so absolute magnitudes are mesh-geometry-relative. The
  verdicts are scale-free: all checks are relative imbalances against the
  compartment's own through-flow.
- "Touches the domain boundary" is the degree-deficit heuristic: a cell whose
  neighbor count is below the mesh's maximum adjacency degree. A mesh with
  interior holes is indistinguishable from one with a domain boundary under
  this heuristic; such compartments are simply not judged.
- This is an integrity/consistency contract over the *given* field and
  labels. It is NOT a CFD correctness proof, NOT validation of the velocity
  data, and NOT a license to act. It never upgrades the estate's evidence
  level: a CONSERVED report means "the compartment network closes its own
  books", nothing more.
- The closure cross-check compares two separate accumulation machineries
  (``interface_fluxes``/``cell_divergences`` vs the per-compartment face
  walk) over the SAME disclosed two-point flux formula. It therefore catches
  accumulation/implementation divergence between the two paths; it cannot
  catch a defect in the flux formula itself, which is disclosed as a proxy
  and lies outside this contract's scope (the ``Mesh`` model carries no
  face areas or normals from which an independent operator could be built).
- Cell corners are unused by the flux operator (centers and velocities only).
- Adjacency is validated before any verdict (symmetric, in-range, no
  self-loops, no duplicate edges); a caller-supplied ``connection_map`` that
  violates this is refused, never guessed at. ``mesh_field_digest`` hashes
  the mesh object (centers, velocities, neighbor lists); if a caller
  overrides the adjacency with a custom ``connection_map``, that override is
  not part of the digest.

Statuses (fail-closed)
----------------------
- ``CONSERVED`` — bookkeeping exact and every judged compartment balances.
- ``VIOLATED`` — at least one judged compartment fails its budget, or the
  exact bookkeeping identity fails (an implementation bug, reported honestly).
- ``UNVERIFIABLE`` — degenerate inputs (non-finite data, duplicate adjacent
  centers, empty mesh, no interfaces, no judgable compartment, label shape
  mismatch). Never a guess, never a fabricated green.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass, field

import numpy as np

from .core import Mesh, build_connection_map

__all__ = [
    "STATUS_CONSERVED",
    "STATUS_VIOLATED",
    "STATUS_UNVERIFIABLE",
    "DEFAULT_RTOL",
    "DEFAULT_ATOL",
    "CONSERVATION_SCHEMA",
    "CompartmentBudget",
    "ConservationReport",
    "ConservationGate",
    "ConservationViolation",
    "interface_fluxes",
    "cell_divergences",
    "conservation_report",
    "mesh_field_digest",
    "labels_digest",
]

STATUS_CONSERVED = "CONSERVED"
STATUS_VIOLATED = "VIOLATED"
STATUS_UNVERIFIABLE = "UNVERIFIABLE"

#: Relative budget tolerance against each judged compartment's through-flow.
DEFAULT_RTOL = 1e-6
#: Absolute net-flux tolerance (applies when a compartment has zero through-flow).
DEFAULT_ATOL = 1e-9
#: Tolerance for the exact telescoping identity (relative to the relevant
#: compartment's own flux scale for closure, and to the mesh-wide scale for
#: the sum-of-nets identity).
BOOKKEEPING_RTOL = 1e-12

CONSERVATION_SCHEMA = "yarqa.conservation.v1"


# ---------------------------------------------------------------------------
# Flux operator (unit-face-area two-point proxy, disclosed above)
# ---------------------------------------------------------------------------

def _validate_adjacency(mesh: Mesh, adj: list[np.ndarray]) -> None:
    """Fail-closed precondition check on adjacency used for a verdict.

    ``build_connection_map`` already guarantees all of this; a caller-supplied
    ``connection_map`` might not. Every property below is load-bearing for the
    verdict: an asymmetric map makes the budget path (which walks both
    directions) disagree with ``interface_fluxes`` (which keeps one unique
    face per pair), a duplicate edge double-counts a flux, and a self-loop or
    out-of-range id is undefined input. Any violation must refuse to judge
    (raise; the gate converts this to UNVERIFIABLE), never guess.
    """
    if len(adj) != mesh.n:
        raise ValueError("connection_map must have one entry per cell")
    seen: set[tuple[int, int]] = set()
    for i in range(mesh.n):
        for entry in adj[i]:
            j = int(entry)
            if j < 0 or j >= mesh.n:
                raise ValueError(f"connection_map entry {i}->{j} is out of range")
            if j == i:
                raise ValueError(f"connection_map entry {i}->{j} is a self-loop")
            key = (i, j)
            if key in seen:
                raise ValueError(f"connection_map contains duplicate edge {i}->{j}")
            seen.add(key)
    for i, j in seen:
        if (j, i) not in seen:
            raise ValueError(
                f"connection_map is not symmetric: edge {i}->{j} lacks its reverse"
            )


def interface_fluxes(
    mesh: Mesh,
    connection_map: list[np.ndarray] | None = None,
) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """Signed interface fluxes for every unique face ``i < j``.

    ``f_ij = dot(0.5*(u_i + u_j), c_j - c_i)`` — positive means the face
    transports from cell ``i`` toward cell ``j``. Internal faces of a
    compartment cancel pairwise inside any budget sum; this function is the
    single source of truth for every downstream check.

    Returns ``(src, dst, flux)`` integer/float arrays, one entry per unique
    face, with ``src < dst`` in sorted face order.
    """
    adj = connection_map if connection_map is not None else build_connection_map(mesh)
    _validate_adjacency(mesh, adj)
    src: list[int] = []
    dst: list[int] = []
    flux: list[float] = []
    centers = mesh.centers
    velocities = mesh.velocities
    for i in range(mesh.n):
        for j in adj[i]:
            j = int(j)
            if j <= i:
                continue
            delta = centers[j] - centers[i]
            avg_u = 0.5 * (velocities[i] + velocities[j])
            src.append(i)
            dst.append(j)
            flux.append(float(np.dot(avg_u, delta)))
    return (
        np.asarray(src, dtype=int),
        np.asarray(dst, dtype=int),
        np.asarray(flux, dtype=float),
    )


def cell_divergences(
    mesh: Mesh,
    connection_map: list[np.ndarray] | None = None,
) -> np.ndarray:
    """Net signed outflux per cell over its present faces.

    ``div[i] = sum_j f_ij`` over present neighbors ``j`` (antisymmetric by
    construction: ``f_ji = -f_ij``), so ``sum(div) == 0`` exactly. Cells
    adjacent to the domain boundary have missing faces the mesh cannot see;
    their divergence therefore excludes the unknowable boundary flux.
    """
    src, dst, flux = interface_fluxes(mesh, connection_map)
    div = np.zeros(mesh.n, dtype=float)
    np.add.at(div, src, flux)
    np.add.at(div, dst, -flux)
    return div


# ---------------------------------------------------------------------------
# Input digests (tamper-evident, deterministic bytes)
# ---------------------------------------------------------------------------

def mesh_field_digest(mesh: Mesh) -> str:
    """SHA-256 over the exact field and topology bytes of the mesh object.

    Self-delimiting: shape metadata and field separators are hashed, so two
    meshes cannot collide by splitting one contiguous byte stream differently,
    and the neighbor lists (the topology the verdict actually uses when no
    caller override is supplied) are part of the identity.  Numeric bytes are
    canonicalized to explicit little-endian (``<f8`` / ``<i8``) so identical
    meshes digest identically regardless of host byte order (audit R5-K2).
    """
    centers = np.ascontiguousarray(mesh.centers, dtype="<f8")
    velocities = np.ascontiguousarray(mesh.velocities, dtype="<f8")
    rows = [np.sort(np.asarray(row, dtype="<i8")) for row in mesh.neighbors]
    neighbors = np.concatenate(rows) if rows else np.zeros(0, dtype="<i8")
    h = hashlib.sha256()
    h.update(b"yarqa.mesh.v1|")
    h.update(f"centers{tuple(centers.shape)}|".encode("ascii"))
    h.update(centers.tobytes())
    h.update(f"|velocities{tuple(velocities.shape)}|".encode("ascii"))
    h.update(velocities.tobytes())
    h.update(f"|neighbors{tuple(neighbors.shape)}|".encode("ascii"))
    h.update(neighbors.tobytes())
    return h.hexdigest()


def labels_digest(labels: np.ndarray) -> str:
    """SHA-256 over the exact label bytes, self-delimited by shape.

    Labels are canonicalized to explicit little-endian ``<i8`` so identical
    label arrays digest identically regardless of host byte order.
    """
    arr = np.ascontiguousarray(labels, dtype="<i8")
    h = hashlib.sha256()
    h.update(b"yarqa.labels.v1|")
    h.update(f"labels{tuple(arr.shape)}|".encode("ascii"))
    h.update(arr.tobytes())
    return h.hexdigest()


def _canonical(obj: object) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), allow_nan=False)


def _norm_float(x: float) -> float:
    """Canonical serialization float: collapse IEEE ``-0.0`` to ``0.0``.

    ``-0.0`` and ``0.0`` compare equal but serialize differently; the report
    digest must depend on values, not on signed-zero spelling.
    """
    return float(x) + 0.0


def _norm_opt(x: float | None) -> float | None:
    """Nullable variant of :func:`_norm_float` for optional tolerances."""
    return None if x is None else _norm_float(x)


def _sanitize_tol(x: object) -> float | None:
    """Fail-closed tolerance for receipts: a finite float, or ``None``.

    A malformed tolerance (``None``, a string, ``nan``, ``inf``) must never
    crash the fail-closed receipt path: it is reported as ``null`` in
    ``to_dict()`` instead, honestly recording that no valid tolerance was
    supplied. Only genuine numeric scalars (Python or numpy) are recorded;
    a string that happens to parse as a number is still a malformed input.
    """
    if isinstance(x, bool) or not isinstance(
        x, (int, float, np.integer, np.floating)
    ):
        return None
    v = float(x)
    if not np.isfinite(v):
        return None
    return v + 0.0


# ---------------------------------------------------------------------------
# Budgets and report
# ---------------------------------------------------------------------------

@dataclass
class CompartmentBudget:
    """One compartment's network-visible flux budget.

    ``inflow``/``outflow`` count only faces shared with OTHER compartments;
    internal faces cancel exactly and are not reported. ``net = outflow -
    inflow`` equals the sum of cell divergences over the compartment (exact
    telescoping identity, cross-checked as ``closure_residual``).
    """

    compartment: int
    n_cells: int
    touches_domain_boundary: bool
    judged: bool
    inflow: float
    outflow: float
    net: float
    through_flow: float
    relative_imbalance: float | None
    passes: bool | None
    closure_residual: float


@dataclass
class ConservationReport:
    """Full verdict of the conservation contract over one (mesh, labels)."""

    mesh_digest: str
    labels_dig: str
    n_cells: int
    n_compartments: int
    budgets: list[CompartmentBudget] = field(default_factory=list)
    judged_count: int = 0
    violated_compartments: list[int] = field(default_factory=list)
    unjudged_boundary_compartments: int = 0
    bookkeeping_residual: float = 0.0
    bookkeeping_ok: bool = False
    flux_scale: float = 0.0
    status: str = STATUS_UNVERIFIABLE
    reason: str = ""
    rtol: float | None = DEFAULT_RTOL
    atol: float | None = DEFAULT_ATOL

    def to_dict(self) -> dict:
        return {
            "schema": CONSERVATION_SCHEMA,
            "status": self.status,
            "reason": self.reason,
            "mesh_digest": self.mesh_digest,
            "labels_digest": self.labels_dig,
            "n_cells": self.n_cells,
            "n_compartments": self.n_compartments,
            "judged_count": self.judged_count,
            "violated_compartments": list(self.violated_compartments),
            "unjudged_boundary_compartments": self.unjudged_boundary_compartments,
            "bookkeeping_residual": _norm_float(self.bookkeeping_residual),
            "bookkeeping_ok": self.bookkeeping_ok,
            "flux_scale": _norm_float(self.flux_scale),
            "rtol": _norm_opt(self.rtol),
            "atol": _norm_opt(self.atol),
            "budgets": [
                {
                    "compartment": b.compartment,
                    "n_cells": b.n_cells,
                    "touches_domain_boundary": b.touches_domain_boundary,
                    "judged": b.judged,
                    "inflow": _norm_float(b.inflow),
                    "outflow": _norm_float(b.outflow),
                    "net": _norm_float(b.net),
                    "through_flow": _norm_float(b.through_flow),
                    "relative_imbalance": (
                        None
                        if b.relative_imbalance is None
                        else _norm_float(b.relative_imbalance)
                    ),
                    "passes": b.passes,
                    "closure_residual": _norm_float(b.closure_residual),
                }
                for b in self.budgets
            ],
        }

    def digest(self) -> str:
        """SHA-256 over the canonical report JSON (tamper-evident summary).

        Canonical: sorted keys, no whitespace, signed zeros collapsed to
        ``0.0`` (see :func:`_norm_float`), so the digest depends on the
        report's values, not on serialization artifacts.
        """
        return hashlib.sha256(_canonical(self.to_dict()).encode("utf-8")).hexdigest()


class ConservationViolation(RuntimeError):
    """Raised by :meth:`ConservationGate.require` when the contract fails.

    Fail-closed helper for pipelines: anything other than a judged, passing
    CONSERVED verdict raises, so a caller cannot accidentally proceed on an
    UNVERIFIABLE or VIOLATED network.
    """


# ---------------------------------------------------------------------------
# Report computation
# ---------------------------------------------------------------------------

def conservation_report(
    mesh: Mesh,
    labels: np.ndarray,
    *,
    rtol: float = DEFAULT_RTOL,
    atol: float = DEFAULT_ATOL,
    connection_map: list[np.ndarray] | None = None,
) -> ConservationReport:
    """Compute the conservation contract verdict for ``labels`` on ``mesh``.

    Structural problems (bad shapes, non-finite data, degenerate geometry)
    raise ``ValueError`` — this function reports *findings*; the fail-closed
    wrapper is :meth:`ConservationGate.check`, which converts any error into
    an UNVERIFIABLE report and never crashes.

    Parameters
    ----------
    mesh : Mesh
    labels : (N,) integer array
        Compartment id per cell (any ids; grouped by unique value).
    rtol, atol : float
        Budget tolerance: ``|net| <= rtol * through + atol`` for every judged
        compartment.
    connection_map : optional
        Precomputed adjacency from :func:`yarqa.core.build_connection_map`.
    """
    if (
        isinstance(rtol, bool)
        or not isinstance(rtol, (int, float, np.integer, np.floating))
    ) or (
        isinstance(atol, bool)
        or not isinstance(atol, (int, float, np.integer, np.floating))
    ):
        # Numeric scalars only.  Without this guard ``np.isfinite`` would raise
        # ``TypeError`` on strings/objects, deviating from the documented
        # ``ValueError`` error contract (audit LAP196 R4-K1).
        raise ValueError("rtol and atol must be numeric scalars")
    if not (np.isfinite(rtol) and np.isfinite(atol)):
        raise ValueError("rtol and atol must be finite")
    if rtol < 0 or atol < 0:
        raise ValueError("rtol and atol must be non-negative")
    # Canonicalize scalar spelling (int / np.integer / np.floating) to Python
    # float: a numpy-scalar tolerance would otherwise leak numpy booleans into
    # ``passes`` and make the report digest depend on the caller's scalar type
    # rather than on values (pinned by TestAuditFixesLAP196R4).
    rtol = float(rtol)
    atol = float(atol)
    labels = np.asarray(labels)
    if labels.ndim != 1 or labels.shape[0] != mesh.n:
        raise ValueError(
            f"labels must be a ({mesh.n},) 1-D array, got shape {labels.shape}"
        )
    if labels.dtype.kind not in "iu":
        raise ValueError(
            f"labels must have an integer dtype, got dtype {labels.dtype!r}"
        )
    if mesh.n == 0:
        raise ValueError("empty mesh: nothing to verify")
    if not (np.all(np.isfinite(mesh.centers)) and np.all(np.isfinite(mesh.velocities))):
        raise ValueError("non-finite centers or velocities: fluxes undefined")

    adj = connection_map if connection_map is not None else build_connection_map(mesh)
    _validate_adjacency(mesh, adj)

    # Unique faces, once.
    src, dst, flux = interface_fluxes(mesh, adj)
    if len(flux) == 0:
        raise ValueError("no interfaces: conservation is vacuous, not verified")

    # Degenerate geometry: an edge whose endpoints coincide makes the proxy
    # flux silently zero for real transport — refuse to judge that.
    deltas = mesh.centers[dst] - mesh.centers[src]
    if np.any(np.linalg.norm(deltas, axis=1) == 0.0):
        raise ValueError(
            "degenerate mesh: adjacent cells share a center; flux undefined"
        )

    div = cell_divergences(mesh, adj)
    flux_scale = float(np.max(np.abs(flux))) if len(flux) else 0.0

    degrees = np.array([len(a) for a in adj], dtype=int)
    max_degree = int(degrees.max()) if mesh.n else 0
    cell_is_boundary = degrees < max_degree

    unique_labels = np.unique(labels)
    budgets: list[CompartmentBudget] = []
    bookkeeping_residual = 0.0
    # Compartments whose closure residual exceeds their OWN compartment flux
    # scale (audit R5-K1): a mesh-wide scale would let one huge face mask a
    # bookkeeping defect in every smaller compartment.
    closure_failures: list[int] = []

    for c in unique_labels:
        cid = int(c)
        members = np.flatnonzero(labels == cid)
        touches = bool(np.any(cell_is_boundary[members]))

        # Budget from inter-compartment faces (i in C, j not in C).
        inflow = 0.0
        outflow = 0.0
        max_face = 0.0
        for i in members:
            i = int(i)
            for j in adj[i]:
                j = int(j)
                if labels[j] == c:
                    continue  # internal face: cancels exactly, not reported
                f = _face_flux(mesh, i, j)
                if f > 0.0:
                    outflow += f
                else:
                    inflow += -f
                max_face = max(max_face, abs(f))
        net_faces = outflow - inflow

        # Same net from cell divergences (exact telescoping identity).
        net_divs = float(div[members].sum())
        residual = abs(net_divs - net_faces)
        bookkeeping_residual = max(bookkeeping_residual, residual)

        through = max(inflow, outflow)
        # Per-compartment identity tolerance: scaled by this compartment's
        # own divergence and face magnitudes (floored at 1.0 like the global
        # check), never by an unrelated mesh-wide maximum flux.
        local_scale = max(
            1.0,
            float(np.max(np.abs(div[members]))) if members.size else 0.0,
            max_face,
            through,
        )
        if residual > BOOKKEEPING_RTOL * local_scale:
            closure_failures.append(cid)
        judged = not touches
        rel_imb: float | None = None
        passes: bool | None = None
        if judged:
            if through > 0.0:
                rel_imb = abs(net_divs) / through
                passes = abs(net_divs) <= rtol * through + atol
            else:
                rel_imb = None  # zero through-flow: relative undefined
                passes = abs(net_divs) <= atol

        budgets.append(
            CompartmentBudget(
                compartment=cid,
                n_cells=int(members.size),
                touches_domain_boundary=touches,
                judged=judged,
                inflow=float(inflow),
                outflow=float(outflow),
                net=float(net_divs),
                through_flow=float(through),
                relative_imbalance=rel_imb,
                passes=passes,
                closure_residual=float(residual),
            )
        )

    budgets.sort(key=lambda b: b.compartment)

    # Global identities: sum of nets must be exactly zero (each inter face is
    # counted +f and -f across the two compartments; internal faces cancel).
    total_net = float(sum(b.net for b in budgets))
    bookkeeping_ok = (
        abs(total_net) <= BOOKKEEPING_RTOL * max(flux_scale, 1.0)
        and not closure_failures
    )

    judged_budgets = [b for b in budgets if b.judged]
    violated = [b.compartment for b in judged_budgets if b.passes is False]
    unjudged = sum(1 for b in budgets if not b.judged)

    if not bookkeeping_ok:
        status = STATUS_VIOLATED
        parts = []
        if abs(total_net) > BOOKKEEPING_RTOL * max(flux_scale, 1.0):
            parts.append(
                "sum of compartment nets "
                f"({total_net:.3e}) exceeds the exact-identity tolerance"
            )
        if closure_failures:
            parts.append(
                f"{len(closure_failures)} compartment(s) with closure residual "
                f"above their own compartment flux scale (worst "
                f"{bookkeeping_residual:.3e})"
            )
        reason = "bookkeeping identity failed: " + "; ".join(parts)
    elif not judged_budgets:
        status = STATUS_UNVERIFIABLE
        reason = (
            "no compartment can be judged: every compartment touches the "
            "domain boundary (or the labels form none), and the mesh model "
            "carries no geometry for missing faces; refusing to rubber-stamp"
        )
    elif violated:
        status = STATUS_VIOLATED

        def _imbalance_key(b: CompartmentBudget) -> float:
            # Zero-through-flow violators rank by absolute net (they are
            # pure source/sink failures, the worst kind); others relative.
            if b.through_flow > 0.0:
                return abs(b.net) / b.through_flow
            return float("inf") if abs(b.net) > atol else 0.0

        worst = max(
            (b for b in judged_budgets if b.passes is False),
            key=_imbalance_key,
        )
        worst_desc = (
            f"relative imbalance {worst.relative_imbalance:.3e} "
            f"> rtol {rtol:.1e}"
            if worst.relative_imbalance is not None
            else f"absolute net {abs(worst.net):.3e} > atol {atol:.1e} "
            "with zero through-flow (pure source/sink)"
        )
        reason = (
            f"{len(violated)} judged compartment(s) fail their budget "
            f"(worst: compartment {worst.compartment}, {worst_desc}); "
            f"ids: {violated}"
        )
    else:
        status = STATUS_CONSERVED
        reason = (
            f"bookkeeping exact ({total_net:.1e} residual); all "
            f"{len(judged_budgets)} judged compartment(s) balance within "
            f"rtol {rtol:.1e}; {unjudged} boundary-touching compartment(s) "
            "reported but not judged (missing-face flux unknowable)"
        )

    return ConservationReport(
        mesh_digest=mesh_field_digest(mesh),
        labels_dig=labels_digest(labels),
        n_cells=int(mesh.n),
        n_compartments=len(budgets),
        budgets=budgets,
        judged_count=len(judged_budgets),
        violated_compartments=violated,
        unjudged_boundary_compartments=unjudged,
        bookkeeping_residual=float(bookkeeping_residual),
        bookkeeping_ok=bookkeeping_ok,
        flux_scale=flux_scale,
        status=status,
        reason=reason,
        rtol=rtol,
        atol=atol,
    )


def _face_flux(mesh: Mesh, i: int, j: int) -> float:
    """Signed flux from cell ``i`` toward neighbor ``j`` (unit-area proxy)."""
    delta = mesh.centers[j] - mesh.centers[i]
    avg_u = 0.5 * (mesh.velocities[i] + mesh.velocities[j])
    return float(np.dot(avg_u, delta))


# ---------------------------------------------------------------------------
# Fail-closed gate
# ---------------------------------------------------------------------------

class ConservationGate:
    """Fail-closed adjudicator: never raises on data, never fakes green.

    ``check`` converts every error (bad shapes, non-finite data, degenerate
    geometry, library bugs) into an UNVERIFIABLE report carrying the reason,
    so an agent pipeline can branch on status without exception handling.
    The fail-closed receipt is always serializable: a malformed tolerance is
    recorded as ``null`` (see :func:`_sanitize_tol`), never as a crash.
    ``require`` is the pipeline guard: it raises :class:`ConservationViolation`
    for anything other than a judged CONSERVED verdict.
    """

    def check(
        self,
        mesh: Mesh,
        labels: np.ndarray,
        *,
        rtol: float = DEFAULT_RTOL,
        atol: float = DEFAULT_ATOL,
        connection_map: list[np.ndarray] | None = None,
    ) -> ConservationReport:
        try:
            return conservation_report(
                mesh,
                labels,
                rtol=rtol,
                atol=atol,
                connection_map=connection_map,
            )
        except Exception as exc:  # fail-closed: any fault -> UNVERIFIABLE
            mesh_dig = ""
            n_cells = 0
            try:
                mesh_dig = mesh_field_digest(mesh)
            except Exception:
                mesh_dig = ""
            try:
                n_cells = int(mesh.n)
            except Exception:
                n_cells = 0
            try:
                labels_arr = np.asarray(labels)
                dig = (
                    labels_digest(labels_arr)
                    if labels_arr.dtype.kind in "iu"
                    else ""
                )
            except Exception:
                dig = ""
            return ConservationReport(
                mesh_digest=mesh_dig,
                labels_dig=dig,
                n_cells=n_cells,
                n_compartments=0,
                status=STATUS_UNVERIFIABLE,
                reason=f"fail-closed: {type(exc).__name__}: {exc}",
                rtol=_sanitize_tol(rtol),
                atol=_sanitize_tol(atol),
            )

    def require(
        self,
        mesh: Mesh,
        labels: np.ndarray,
        *,
        rtol: float = DEFAULT_RTOL,
        atol: float = DEFAULT_ATOL,
        connection_map: list[np.ndarray] | None = None,
    ) -> ConservationReport:
        report = self.check(
            mesh, labels, rtol=rtol, atol=atol, connection_map=connection_map
        )
        if report.status != STATUS_CONSERVED or report.judged_count == 0:
            raise ConservationViolation(
                f"conservation contract not satisfied: status={report.status} "
                f"judged={report.judged_count}: {report.reason}"
            )
        return report
