"""
backend/tests/test_animate_single_asset_platform.py — Regression tests for
tasks._animate_single_asset()'s platform resolution: it walks back up from
asset_dir to the workspace to read pipeline_state.json's video_config,
since it's also called standalone (the "re-animate one asset" endpoint)
without a `state` dict already in scope — then threads the resolved
platform's dimensions/resolution/aspect_ratio into Ken Burns (ai_image
assets) or the AI video call (ai_video assets).
"""

import json
from pathlib import Path

import pytest

import tasks


def _seed_workspace(tmp_path: Path, video_config: dict | None) -> Path:
    ws = tmp_path
    state = {"completed": [], "failed": [], "domain": "political", "voice_id": "x"}
    if video_config is not None:
        state["video_config"] = video_config
    (ws / "pipeline_state.json").write_text(json.dumps(state))
    return ws


@pytest.fixture(autouse=True)
def no_mock_ai(monkeypatch):
    monkeypatch.setattr(tasks, "MOCK_AI", lambda: False)


def test_ai_image_asset_renders_at_platform_dimensions(tmp_path, monkeypatch):
    captured = {}

    def fake_render_ken_burns(image_path, out_path, direction, intensity, duration_seconds, width=1920, height=1080):
        captured["width"] = width
        captured["height"] = height
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"fake mp4")
        return out_path

    import ken_burns
    monkeypatch.setattr(ken_burns, "render_ken_burns", fake_render_ken_burns)

    ws = _seed_workspace(tmp_path, {
        "platform": "tiktok", "duration_min_seconds": 15, "duration_max_seconds": 30, "video_split_percent": 60,
    })
    asset_dir = ws / "assets" / "scene_1" / "asset_1"
    asset_dir.mkdir(parents=True)
    (asset_dir / "asset_meta.json").write_text(json.dumps({
        "asset_type": "ai_image", "ken_burns": "zoom_in", "intensity": 0.2, "duration": "5 seconds",
    }))
    (asset_dir / "image.png").write_bytes(b"fake png")

    out = tasks._animate_single_asset(asset_dir)

    assert out.exists()
    assert (captured["width"], captured["height"]) == (1080, 1920)


def test_ai_image_asset_renders_at_youtube_dimensions_when_no_video_config(tmp_path, monkeypatch):
    captured = {}

    def fake_render_ken_burns(image_path, out_path, direction, intensity, duration_seconds, width=1920, height=1080):
        captured["width"] = width
        captured["height"] = height
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"fake mp4")
        return out_path

    import ken_burns
    monkeypatch.setattr(ken_burns, "render_ken_burns", fake_render_ken_burns)

    ws = _seed_workspace(tmp_path, video_config=None)  # pre-feature run
    asset_dir = ws / "assets" / "scene_1" / "asset_1"
    asset_dir.mkdir(parents=True)
    (asset_dir / "asset_meta.json").write_text(json.dumps({
        "asset_type": "ai_image", "ken_burns": "zoom_in", "intensity": 0.2, "duration": "5 seconds",
    }))
    (asset_dir / "image.png").write_bytes(b"fake png")

    tasks._animate_single_asset(asset_dir)

    assert (captured["width"], captured["height"]) == (1920, 1080)


def test_ai_video_asset_requests_platform_resolution_and_aspect_ratio(tmp_path, monkeypatch):
    captured = {}

    def fake_generate_video(image_path, prompt, api_key, duration_seconds, resolution=None, aspect_ratio=None):
        captured["resolution"] = resolution
        captured["aspect_ratio"] = aspect_ratio
        return b"fake mp4 bytes"

    monkeypatch.setattr(tasks, "USE_OPENROUTER", lambda: True)
    monkeypatch.setattr(tasks, "OPENROUTER_API_KEY", lambda: "fake-key")
    import open_router.video as or_video
    monkeypatch.setattr(or_video, "generate_video", fake_generate_video)

    ws = _seed_workspace(tmp_path, {
        "platform": "instagram_reels", "duration_min_seconds": 15, "duration_max_seconds": 30, "video_split_percent": 60,
    })
    asset_dir = ws / "assets" / "scene_1" / "asset_1"
    asset_dir.mkdir(parents=True)
    (asset_dir / "asset_meta.json").write_text(json.dumps({"asset_type": "ai_video", "duration": "5 seconds"}))
    (asset_dir / "animated.txt").write_text("The camera pushes in slowly.")
    (asset_dir / "image.png").write_bytes(b"fake png")

    out = tasks._animate_single_asset(asset_dir)

    assert out.exists()
    assert captured["resolution"] == "1080p"
    assert captured["aspect_ratio"] == "9:16"


def test_corrupted_state_file_falls_back_to_youtube_defaults_rather_than_crashing(tmp_path, monkeypatch):
    captured = {}

    def fake_render_ken_burns(image_path, out_path, direction, intensity, duration_seconds, width=1920, height=1080):
        captured["width"] = width
        captured["height"] = height
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_bytes(b"fake mp4")
        return out_path

    import ken_burns
    monkeypatch.setattr(ken_burns, "render_ken_burns", fake_render_ken_burns)

    ws = tmp_path
    (ws / "pipeline_state.json").write_text("not valid json")
    asset_dir = ws / "assets" / "scene_1" / "asset_1"
    asset_dir.mkdir(parents=True)
    (asset_dir / "asset_meta.json").write_text(json.dumps({
        "asset_type": "ai_image", "ken_burns": "zoom_in", "intensity": 0.2, "duration": "5 seconds",
    }))
    (asset_dir / "image.png").write_bytes(b"fake png")

    out = tasks._animate_single_asset(asset_dir)

    assert out.exists()
    assert (captured["width"], captured["height"]) == (1920, 1080)
