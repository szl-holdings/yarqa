# Copyright 2026 SZL Holdings
# SPDX-License-Identifier: Apache-2.0
"""Live-or-SAMPLE data feeds for the yarqa Space.

ONE code path per data source. Each fetcher attempts a real, license-clean
public API and returns a result whose ``state`` is:

  * ``LIVE``   — the real feed responded with usable data (recorded ``source``).
  * ``SAMPLE`` — the feed was unreachable / errored / offline, so a clearly
    SAMPLE-labeled synthetic value is returned instead.

We NEVER label synthetic data ``LIVE``. The same code runs in the preview
sandbox and on the HF Space; only the badge differs based on REAL reachability.

License / attribution (cited in the UI too):
  * Open-Meteo  — CC BY 4.0     (https://open-meteo.com/en/license)
  * NOAA CO-OPS — U.S. public domain (https://tidesandcurrents.noaa.gov/api/)

No people/repo scraping; only these public physical-data APIs. Clean-room.
"""
from __future__ import annotations

import json
import math
import threading
import time
import urllib.request
import urllib.error
from concurrent.futures import Future, ThreadPoolExecutor, wait
from dataclasses import dataclass, field, asdict
from typing import Any

import numpy as np

# --- source registry (cited in the UI) ------------------------------------

MARINE_URL = (
    "https://marine-api.open-meteo.com/v1/marine"
    "?latitude=40.7&longitude=-70.0"
    "&hourly=ocean_current_velocity,ocean_current_direction&forecast_days=1"
)
WIND_URL = (
    "https://api.open-meteo.com/v1/forecast"
    "?latitude=40.7&longitude=-70.0"
    "&hourly=wind_speed_10m,wind_direction_10m&forecast_days=1"
)
NOAA_URL = (
    "https://api.tidesandcurrents.noaa.gov/api/prod/datagetter"
    "?date=latest&station=cb0102&product=currents"
    "&time_zone=gmt&units=metric&format=json"
)

SOURCES = {
    "marine": {
        "name": "Open-Meteo Marine — ocean current velocity/direction",
        "url": MARINE_URL,
        "attribution": "Open-Meteo (CC BY 4.0)",
        "license_url": "https://open-meteo.com/en/license",
    },
    "wind": {
        "name": "Open-Meteo Wind — 10 m wind speed/direction",
        "url": WIND_URL,
        "attribution": "Open-Meteo (CC BY 4.0)",
        "license_url": "https://open-meteo.com/en/license",
    },
    "noaa": {
        "name": "NOAA CO-OPS real-time currents — station cb0102 (Cape Henry)",
        "url": NOAA_URL,
        "attribution": "NOAA Tides & Currents (U.S. public domain)",
        "license_url": "https://tidesandcurrents.noaa.gov/api/",
    },
}

_TIMEOUT = 4.0  # socket inactivity, not an end-to-end deadline
_REFRESH_BUDGET = 5.0  # leave time for compute and transport before the UI aborts at 8 s
_MAX_JSON_BYTES = 1_048_576  # one MiB; public feed payloads are much smaller


@dataclass
class FeedResult:
    """One source reading with an honest LIVE/SAMPLE state."""

    key: str
    state: str                       # "LIVE" | "SAMPLE"
    name: str
    url: str
    attribution: str
    license_url: str
    fetched_utc: str
    # physical reading reduced to a current/flow vector (speed m/s, dir deg)
    speed_ms: float = 0.0
    direction_deg: float = 0.0
    detail: str = ""
    error: str = ""

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def _http_get_json(url: str) -> Any:
    req = urllib.request.Request(url, headers={"User-Agent": "yarqa-space/1.0"})
    with urllib.request.urlopen(req, timeout=_TIMEOUT) as r:
        declared = r.headers.get("Content-Length")
        if declared is not None:
            try:
                declared_bytes = int(declared)
            except (TypeError, ValueError):
                declared_bytes = None
            if declared_bytes is not None and declared_bytes > _MAX_JSON_BYTES:
                raise ValueError("feed response exceeds the JSON byte limit")
        payload = r.read(_MAX_JSON_BYTES + 1)
        if len(payload) > _MAX_JSON_BYTES:
            raise ValueError("feed response exceeds the JSON byte limit")
        return json.loads(payload.decode("utf-8"))


def _now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def _current_vector(
    data: dict, speed_key: str, direction_key: str, fetched_utc: str
) -> tuple[str, float, float]:
    """Use only the current GMT slot in Open-Meteo's hourly forecast."""
    if data.get("utc_offset_seconds", 0) != 0:
        raise ValueError("expected a UTC hourly forecast")
    hourly = data["hourly"]
    times, speeds, directions = hourly["time"], hourly[speed_key], hourly[direction_key]
    if not all(isinstance(values, list) for values in (times, speeds, directions)):
        raise ValueError("invalid hourly arrays")
    if len(times) != len(speeds) or len(times) != len(directions):
        raise ValueError("misaligned hourly arrays")
    # Both endpoints return UTC ISO minutes by default. Never take an adjacent
    # forecast when the current slot is missing, duplicated or incomplete.
    slot = fetched_utc[:13] + ":00"
    if times.count(slot) != 1:
        raise ValueError("missing or ambiguous current UTC hour")
    i = times.index(slot)
    speed, direction = float(speeds[i]), float(directions[i])
    _validate_vector(speed, direction)
    return slot, speed, direction


_SAMPLES = {
    "marine": (0.22, 78.0, "ocean current"),
    "wind": (4.1, 212.0, "wind"),
    "noaa": (0.116, 113.0, "current"),
}


def _sample(key: str, error: Exception) -> FeedResult:
    speed, direction, label = _SAMPLES[key]
    return FeedResult(
        key=key, state="SAMPLE", fetched_utc=_now(), **SOURCES[key],
        speed_ms=speed, direction_deg=direction,
        detail=f"SAMPLE / SIMULATED {label} (feed unavailable)",
        error=f"{type(error).__name__}: {error}",
    )


def _validate_vector(speed: float, direction: float) -> None:
    if not math.isfinite(speed) or speed < 0 or not 0 <= direction <= 360:
        raise ValueError("invalid feed speed or direction")


def fetch_marine() -> FeedResult:
    """Open-Meteo Marine — ocean current. km/h -> m/s."""
    s = SOURCES["marine"]
    try:
        data = _http_get_json(MARINE_URL)
        fetched = _now()
        slot, vel_kmh, direction = _current_vector(
            data, "ocean_current_velocity", "ocean_current_direction", fetched
        )
        speed_ms = vel_kmh / 3.6
        return FeedResult(state="LIVE", speed_ms=speed_ms, direction_deg=direction,
                          detail=f"current {vel_kmh:.2f} km/h @ {direction:.0f}deg "
                                 f"(t={slot} UTC)", key="marine", fetched_utc=fetched, **s)
    except Exception as e:  # offline / blocked / schema change -> honest SAMPLE
        return _sample("marine", e)


def fetch_wind() -> FeedResult:
    """Open-Meteo Wind — 10 m wind. km/h -> m/s."""
    s = SOURCES["wind"]
    try:
        data = _http_get_json(WIND_URL)
        fetched = _now()
        slot, spd_kmh, direction = _current_vector(
            data, "wind_speed_10m", "wind_direction_10m", fetched
        )
        speed_ms = spd_kmh / 3.6
        return FeedResult(state="LIVE", speed_ms=speed_ms, direction_deg=direction,
                          detail=f"wind {spd_kmh:.2f} km/h @ {direction:.0f}deg "
                                 f"(t={slot} UTC)", key="wind", fetched_utc=fetched, **s)
    except Exception as e:
        return _sample("wind", e)


def fetch_noaa() -> FeedResult:
    """NOAA CO-OPS real-time currents — cm/s -> m/s."""
    s = SOURCES["noaa"]
    base = dict(key="noaa", name=s["name"], url=s["url"],
                attribution=s["attribution"], license_url=s["license_url"],
                fetched_utc=_now())
    try:
        data = _http_get_json(NOAA_URL)
        rec = data["data"][0]
        speed_cms = float(rec["s"])
        direction = float(rec["d"])
        _validate_vector(speed_cms, direction)
        speed_ms = speed_cms / 100.0
        st = data.get("metadata", {}).get("name", "cb0102")
        return FeedResult(state="LIVE", speed_ms=speed_ms, direction_deg=direction,
                          detail=f"{st}: {speed_cms:.1f} cm/s @ {direction:.0f}deg "
                                 f"(t={rec.get('t','?')} GMT)", **base)
    except Exception as e:
        return _sample("noaa", e)


_FETCHERS = {"marine": fetch_marine, "wind": fetch_wind, "noaa": fetch_noaa}
_POOL = ThreadPoolExecutor(max_workers=len(_FETCHERS), thread_name_prefix="yarqa-feed")
_SUBMIT_LOCK = threading.Lock()
_PENDING: dict[str, Future[FeedResult]] = {}


def fetch_all() -> dict[str, FeedResult]:
    """Run all feeds against one deadline. Never publish a late result as fresh."""
    deadline = time.monotonic() + _REFRESH_BUDGET
    batch = {}
    # A slow DNS lookup or trickling response can outlive the socket timeout.
    # Never queue additional work for a provider until its old call exits.
    with _SUBMIT_LOCK:
        for key, fetch in _FETCHERS.items():
            if key not in _PENDING or _PENDING[key].done():
                batch[key] = _PENDING[key] = _POOL.submit(fetch)
    done, _ = wait(batch.values(), timeout=max(0.0, deadline - time.monotonic()))
    readings = {}
    for key in _FETCHERS:
        future = batch.get(key)
        if future is None or future not in done:
            readings[key] = _sample(key, TimeoutError("feed refresh deadline exceeded"))
        else:
            readings[key] = future.result()
    return readings


# --- caching with jitter ----------------------------------------------------

class FeedCache:
    """Caches feed reads, refreshing on a jittered 10-15 s interval."""

    def __init__(self, min_age: float = 10.0, max_age: float = 15.0) -> None:
        import random
        self._random = random.Random(7)
        self._min, self._max = min_age, max_age
        self._cache: dict[str, FeedResult] = {}
        self._next_refresh = 0.0
        self._lock = threading.Lock()
        self._generation = 0
        self._hour = ""

    def _interval(self) -> float:
        return self._random.uniform(self._min, self._max)

    def get(self, force: bool = False) -> dict[str, FeedResult]:
        # Concurrent HTTP requests, including manual refreshes, share one batch.
        observed = self._generation
        with self._lock:
            hour = _now()[:13]
            if observed == self._generation and (
                force or not self._cache or time.monotonic() >= self._next_refresh
                or self._hour != hour
            ):
                self._cache = fetch_all()
                self._hour = hour
                self._next_refresh = time.monotonic() + self._interval()
                self._generation += 1
            # A slow sibling or a reader waiting on the lock can cross the hour.
            # Share the batch without spending another refresh budget.
            finished = _now()[:13]
            if finished != self._hour:
                batch = self._cache.copy()
                for key in ("marine", "wind"):
                    record = batch.get(key)
                    if record and record.state == "LIVE" and record.fetched_utc[:13] != finished:
                        batch[key] = _sample(key, ValueError("UTC hour changed during refresh"))
                return batch
            return self._cache


# --- live/sample velocity field for yarqa.compartmentalize ------------------

def velocity_field_from_feeds(
    feeds: dict[str, FeedResult], nx: int = 14, ny: int = 9
) -> dict[str, Any]:
    """Build a 2D velocity field over a small lat/lon grid from the feeds.

    Each feed's (speed, direction) becomes a vector vx=v*cos(theta),
    vy=v*sin(theta) (compass deg -> math rad). The three vectors are blended
    across the grid with smooth spatial weights (marine dominates the seaward
    side, NOAA the coastal side, wind a uniform shear), giving a genuine,
    physically-motivated field. The overall state is LIVE if ANY source is LIVE
    (those vectors are real); the field never claims LIVE off purely SAMPLE data.

    Returns a JSON-serializable dict: centers, velocities, neighbors (CSR),
    plus the field ``state`` and the contributing sources.
    """
    def vec(fr: FeedResult) -> tuple[float, float]:
        th = math.radians(fr.direction_deg)
        # compass: 0deg = +y (north), 90deg = +x (east); map to math xy
        vx = fr.speed_ms * math.sin(th)
        vy = fr.speed_ms * math.cos(th)
        return vx, vy

    m = vec(feeds["marine"])
    w = vec(feeds["wind"])
    n = vec(feeds["noaa"])
    # scale wind down — it shears the surface, not the bulk current
    w = (w[0] * 0.05, w[1] * 0.05)

    centers: list[list[float]] = []
    vels: list[list[float]] = []

    def idx(i: int, j: int) -> int:
        return i * ny + j

    for i in range(nx):
        for j in range(ny):
            x = i / (nx - 1)         # 0..1 downstream / seaward
            centers.append([float(i), float(j)])
            # seaward weight grows with x; coastal weight is its complement
            wsea = x
            wcoast = 1.0 - x
            vx = wsea * m[0] + wcoast * n[0] + w[0]
            vy = wsea * m[1] + wcoast * n[1] + w[1]
            # gentle centerline convergence so compartments are non-trivial
            vy += -0.04 * (j - (ny - 1) / 2.0) * (0.3 + 0.7 * x)
            vels.append([vx, vy])

    neighbors_flat: list[int] = []
    neighbors_off: list[int] = [0]
    for i in range(nx):
        for j in range(ny):
            nb: list[int] = []
            if i > 0: nb.append(idx(i - 1, j))
            if i < nx - 1: nb.append(idx(i + 1, j))
            if j > 0: nb.append(idx(i, j - 1))
            if j < ny - 1: nb.append(idx(i, j + 1))
            neighbors_flat.extend(nb)
            neighbors_off.append(len(neighbors_flat))

    any_live = any(f.state == "LIVE" for f in feeds.values())
    return {
        "state": "LIVE" if any_live else "SAMPLE",
        "nx": nx, "ny": ny,
        "centers": centers,
        "velocities": vels,
        "neighbors_flat": neighbors_flat,
        "neighbors_offsets": neighbors_off,
        "sources": {k: v.as_dict() for k, v in feeds.items()},
    }
