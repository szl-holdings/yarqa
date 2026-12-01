"""Bounded public feed response regression tests."""
from __future__ import annotations

import sys
from pathlib import Path

import pytest

_SPACE = Path(__file__).resolve().parents[1]
if str(_SPACE) not in sys.path:
    sys.path.insert(0, str(_SPACE))

import feeds


class _Response:
    def __init__(self, payload: bytes, content_length: str | None = None) -> None:
        self._payload = payload
        self.headers = {} if content_length is None else {"Content-Length": content_length}
        self.read_sizes: list[int | None] = []

    def __enter__(self) -> _Response:
        return self

    def __exit__(self, *_args: object) -> None:
        return None

    def read(self, amount: int | None = None) -> bytes:
        self.read_sizes.append(amount)
        if amount is None:
            return self._payload
        return self._payload[:amount]


def test_http_get_json_rejects_declared_oversize_before_read(monkeypatch):
    response = _Response(b'{"ok": true}', str(feeds._MAX_JSON_BYTES + 1))
    monkeypatch.setattr(feeds.urllib.request, "urlopen", lambda *_args, **_kwargs: response)

    with pytest.raises(ValueError, match="byte limit"):
        feeds._http_get_json("https://example.test/feed")

    assert response.read_sizes == []


def test_http_get_json_reads_one_sentinel_byte_and_rejects_oversize(monkeypatch):
    response = _Response(b"x" * (feeds._MAX_JSON_BYTES + 1))
    monkeypatch.setattr(feeds.urllib.request, "urlopen", lambda *_args, **_kwargs: response)

    with pytest.raises(ValueError, match="byte limit"):
        feeds._http_get_json("https://example.test/feed")

    assert response.read_sizes == [feeds._MAX_JSON_BYTES + 1]


def test_http_get_json_accepts_bounded_json(monkeypatch):
    response = _Response(b'{"ok": true}')
    monkeypatch.setattr(feeds.urllib.request, "urlopen", lambda *_args, **_kwargs: response)

    assert feeds._http_get_json("https://example.test/feed") == {"ok": True}
    assert response.read_sizes == [feeds._MAX_JSON_BYTES + 1]
