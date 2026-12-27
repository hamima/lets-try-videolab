"""
backend/tests/test_open_router_platform_params.py — Unit tests for the
platform-driven aspect_ratio wiring added to open_router/image.py and
open_router/video.py: both now request the selected platform's native
aspect ratio from OpenRouter, and generate_video() falls back to retrying
without it if the model rejects the value (aspect_ratio support is
model-dependent).
"""

from pathlib import Path

import pytest
import requests

from open_router import image as or_image
from open_router import video as or_video


class _FakeResponse:
    def __init__(self, json_data=None, content=b""):
        self._json = json_data or {}
        self.content = content

    def json(self):
        return self._json


@pytest.fixture
def sample_image(tmp_path: Path) -> Path:
    p = tmp_path / "frame.png"
    p.write_bytes(b"fake png bytes")
    return p


# ─────────────────────────────────────────────────────────────
# open_router/image.py
# ─────────────────────────────────────────────────────────────

def test_generate_image_includes_aspect_ratio_when_given(monkeypatch):
    captured = {}

    def fake_post(path, api_key, **kwargs):
        captured.update(kwargs.get("json", {}))
        return _FakeResponse({"data": [{"b64_json": "aGVsbG8="}]})

    monkeypatch.setattr(or_image.client, "post", fake_post)
    or_image.generate_image("a prompt", api_key="key", aspect_ratio="9:16")
    assert captured["aspect_ratio"] == "9:16"


def test_generate_image_omits_aspect_ratio_when_not_given(monkeypatch):
    captured = {}

    def fake_post(path, api_key, **kwargs):
        captured.update(kwargs.get("json", {}))
        return _FakeResponse({"data": [{"b64_json": "aGVsbG8="}]})

    monkeypatch.setattr(or_image.client, "post", fake_post)
    or_image.generate_image("a prompt", api_key="key")
    assert "aspect_ratio" not in captured


# ─────────────────────────────────────────────────────────────
# open_router/video.py
# ─────────────────────────────────────────────────────────────

def _completed_job_sequence(monkeypatch, posts: list):
    """Patch client.post to append each call's json payload to `posts` and
    return an immediately-"completed" job (skips the poll loop), and
    client.get to return the final video content."""

    def fake_post(path, api_key, **kwargs):
        posts.append(kwargs.get("json", {}))
        return _FakeResponse({
            "id": "job-1", "polling_url": "https://cdn/poll/job-1",
            "status": "completed", "unsigned_urls": ["https://cdn/video.mp4"],
        })

    def fake_get(path, api_key, absolute=False, **kwargs):
        return _FakeResponse(content=b"fake mp4 bytes")

    monkeypatch.setattr(or_video.client, "post", fake_post)
    monkeypatch.setattr(or_video.client, "get", fake_get)


def test_generate_video_includes_aspect_ratio_when_given(monkeypatch, sample_image):
    posts = []
    _completed_job_sequence(monkeypatch, posts)
    result = or_video.generate_video(sample_image, "a prompt", api_key="key", aspect_ratio="9:16")
    assert result == b"fake mp4 bytes"
    assert posts[0]["aspect_ratio"] == "9:16"


def test_generate_video_omits_aspect_ratio_when_not_given(monkeypatch, sample_image):
    posts = []
    _completed_job_sequence(monkeypatch, posts)
    or_video.generate_video(sample_image, "a prompt", api_key="key")
    assert "aspect_ratio" not in posts[0]


def test_generate_video_retries_without_aspect_ratio_on_http_error(monkeypatch, sample_image):
    posts = []
    call_count = {"n": 0}

    def fake_post(path, api_key, **kwargs):
        call_count["n"] += 1
        posts.append(dict(kwargs.get("json", {})))  # snapshot — video.py mutates payload in place on retry
        if call_count["n"] == 1:
            raise requests.HTTPError("400 unsupported aspect_ratio for this model")
        return _FakeResponse({
            "id": "job-1", "polling_url": "https://cdn/poll/job-1",
            "status": "completed", "unsigned_urls": ["https://cdn/video.mp4"],
        })

    def fake_get(path, api_key, absolute=False, **kwargs):
        return _FakeResponse(content=b"fake mp4 bytes")

    monkeypatch.setattr(or_video.client, "post", fake_post)
    monkeypatch.setattr(or_video.client, "get", fake_get)

    result = or_video.generate_video(sample_image, "a prompt", api_key="key", aspect_ratio="9:16")

    assert result == b"fake mp4 bytes"
    assert call_count["n"] == 2
    assert posts[0]["aspect_ratio"] == "9:16"  # first attempt tried it
    assert "aspect_ratio" not in posts[1]      # retry dropped it


def test_generate_video_reraises_http_error_when_no_aspect_ratio_was_set(monkeypatch, sample_image):
    # No aspect_ratio to drop and retry without — an HTTPError here is a
    # real failure, not a model-compatibility quirk, so it must propagate.
    def fake_post(path, api_key, **kwargs):
        raise requests.HTTPError("500 server error")

    monkeypatch.setattr(or_video.client, "post", fake_post)

    with pytest.raises(requests.HTTPError):
        or_video.generate_video(sample_image, "a prompt", api_key="key")
