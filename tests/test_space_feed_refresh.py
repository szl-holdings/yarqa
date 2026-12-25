# Copyright 2026 SZL Holdings
# SPDX-License-Identifier: Apache-2.0
"""Offline checks for the refresh path shared by the public Space endpoints."""
from __future__ import annotations

import json
from pathlib import Path
import re
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock, patch

from space import feeds


def live(key: str, speed: float = 0.5) -> feeds.FeedResult:
    return feeds.FeedResult(
        key=key, state="LIVE", speed_ms=speed, fetched_utc=feeds._now(),
        **feeds.SOURCES[key],
    )


class FeedRefreshTests(unittest.TestCase):
    def test_feed_budget_is_below_browser_abort_time(self):
        frontend = Path(feeds.__file__).parent / "static" / "js" / "app.js"
        abort = re.search(r"const API_TIMEOUT_MS = (\d+);", frontend.read_text(encoding="utf-8"))
        self.assertIsNotNone(abort)
        self.assertLess(feeds._TIMEOUT, feeds._REFRESH_BUDGET)
        self.assertLess(feeds._REFRESH_BUDGET * 1000, int(abort.group(1)))

    def test_sources_overlap_and_keep_their_identity(self):
        ready = threading.Barrier(3, timeout=2)

        def read(key):
            ready.wait()
            return live(key)

        providers = {k: lambda k=k: read(k) for k in feeds.SOURCES}
        with patch.object(feeds, "_PENDING", {}), patch.object(feeds, "_FETCHERS", providers):
            records = feeds.fetch_all()
        self.assertEqual(list(records), list(feeds.SOURCES))
        for key, record in records.items():
            self.assertEqual(record.key, key)
            self.assertEqual(record.state, "LIVE")

    def test_blocked_provider_is_bounded_and_its_late_read_is_discarded(self):
        release = threading.Event()

        def blocked():
            if not release.wait(timeout=3):
                raise AssertionError("refresh waited for stalled feed")
            return live("noaa", 1.0)

        provider = Mock(side_effect=lambda: live("noaa", 2.0) if release.is_set() else blocked())
        providers = {
            "marine": lambda: live("marine"),
            "wind": lambda: live("wind"),
            "noaa": provider,
        }
        with (
            patch.object(feeds, "_PENDING", {}),
            patch.object(feeds, "_FETCHERS", providers),
            patch.object(feeds, "_REFRESH_BUDGET", 0.25),
        ):
            cache = feeds.FeedCache()
            try:
                first = cache.get()
                second = cache.get(force=True)
                self.assertEqual(provider.call_count, 1)
                for batch in (first, second):
                    self.assertEqual(batch["marine"].state, "LIVE")
                    self.assertEqual(batch["wind"].state, "LIVE")
                    self.assertEqual(batch["noaa"].state, "SAMPLE")
                    self.assertIn("TimeoutError", batch["noaa"].error)
                    self.assertEqual(batch["noaa"].url, feeds.NOAA_URL)
            finally:
                release.set()
            feeds._PENDING["noaa"].result(timeout=2)
            self.assertEqual(cache.get()["noaa"].state, "SAMPLE")
            fresh = cache.get(force=True)
            self.assertEqual(fresh["noaa"].state, "LIVE")
            self.assertEqual(fresh["noaa"].speed_ms, 2.0)
            self.assertEqual(provider.call_count, 2)

    def test_all_providers_busy_return_labeled_samples_without_requeueing(self):
        from concurrent.futures import Future

        busy = {key: Future() for key in feeds.SOURCES}
        with patch.object(feeds, "_PENDING", busy), patch.object(feeds._POOL, "submit") as submit:
            batch = feeds.fetch_all()
            submit.assert_not_called()
        field = feeds.velocity_field_from_feeds(batch)
        self.assertEqual(field["state"], "SAMPLE")
        self.assertEqual(set(field["sources"]), set(feeds.SOURCES))
        json.dumps(field, allow_nan=False)

    def test_cold_readers_and_simultaneous_force_requests_share_a_refresh(self):
        cache = feeds.FeedCache()
        lock = cache._lock
        ready = threading.Barrier(6, timeout=3)

        class SynchronizedLock:
            def __enter__(self):
                ready.wait()
                lock.acquire()

            def __exit__(self, *_):
                lock.release()

        with (
            patch.object(cache, "_lock", SynchronizedLock()),
            patch.object(feeds, "fetch_all", side_effect=lambda: {"wind": live("wind")}) as read,
            ThreadPoolExecutor(max_workers=6) as clients,
        ):
            for expected, force in enumerate((False, True), start=1):
                batches = list(clients.map(cache.get, [force] * 6))
                self.assertEqual(read.call_count, expected)
                self.assertTrue(all(batch is batches[0] for batch in batches))

    def test_refresh_lifetime_starts_at_completion(self):
        cache = feeds.FeedCache(min_age=10, max_age=10)
        with (
            patch.object(feeds.time, "monotonic", side_effect=[0.0, 4.0, 12.0, 14.0, 15.0]),
            patch.object(feeds, "fetch_all", side_effect=lambda: {"wind": live("wind")}) as read,
        ):
            first = cache.get()
            self.assertIs(cache.get(), first)
            self.assertIsNot(cache.get(), first)
            self.assertEqual(read.call_count, 2)

    def test_bad_vectors_cannot_be_live_or_break_json(self):
        records = [
            (feeds.fetch_marine, {"hourly": {"time": ["a"], "ocean_current_velocity": [3.6],
                                            "ocean_current_direction": [None]}}),
            (feeds.fetch_wind, {"hourly": {"time": ["a"], "wind_speed_10m": [float("nan")],
                                          "wind_direction_10m": [40]}}),
            (feeds.fetch_noaa, {"data": [{"s": "inf", "d": "12"}]}),
            (feeds.fetch_noaa, {"data": [{"s": "12", "d": "361"}]}),
        ]
        for fetch, payload in records:
            with self.subTest(payload=payload), patch.object(feeds, "_http_get_json", return_value=payload):
                result = fetch()
                self.assertEqual(result.state, "SAMPLE")
                json.dumps(result.as_dict(), allow_nan=False)
        with patch.object(feeds, "_http_get_json", return_value={"data": [{"s": "12", "d": "0"}]}):
            self.assertEqual(feeds.fetch_noaa().state, "LIVE")
