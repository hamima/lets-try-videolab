"""
backend/tests/test_business_photo_matching.py — Regression tests for
automatic business-photo matching in Step 7 image generation
(tasks._profile_media_candidates / _match_business_photo /
_apply_business_media_match, wired into _run_imagen_generation).

A run with an attached Business Profile tries to match each asset's AI
image brief against the business's own captioned photos before falling
back to Imagen/OpenRouter — harmless (falls straight through) when no
profile is attached or nothing matches well.
"""

import json
from pathlib import Path

import pytest

import profiles as profiles_module
import tasks


# ─────────────────────────────────────────────────────────────
# _profile_media_candidates
# ─────────────────────────────────────────────────────────────

def test_no_candidates_when_no_profile_attached(tmp_path, monkeypatch):
    monkeypatch.setattr(profiles_module, "WORKSPACE_ROOT", tmp_path / "workspace")
    ws = tmp_path / "workspace" / "owner" / "business_campaign" / "run-1"
    ws.mkdir(parents=True)

    assert tasks._profile_media_candidates(ws, state={}) == []


def test_candidates_exclude_videos_and_uncaptioned_images(tmp_path, monkeypatch):
    monkeypatch.setattr(profiles_module, "WORKSPACE_ROOT", tmp_path / "workspace")
    ws = tmp_path / "workspace" / "owner" / "business_campaign" / "run-1"
    ws.mkdir(parents=True)

    profile = profiles_module.create_profile("owner", {"name": "Rosa's Bakery"})
    for filename, content_type, caption in [
        ("storefront.jpg", "image/jpeg", "the bakery storefront"),
        ("uncaptioned.jpg", "image/jpeg", None),
        ("walkthrough.mp4", "video/mp4", None),
    ]:
        monkeypatch.setattr(profiles_module, "_caption_image", lambda p, c=caption: c)
        profiles_module.add_media("owner", profile["id"], filename, content_type, b"bytes")

    candidates = tasks._profile_media_candidates(ws, state={"profile_id": profile["id"]})
    assert [c["filename"] for c in candidates] == ["storefront.jpg"]


# ─────────────────────────────────────────────────────────────
# _match_business_photo
# ─────────────────────────────────────────────────────────────

def _candidates():
    return [
        {"id": "abc123", "caption": "the bakery storefront at dusk"},
        {"id": "def456", "caption": "a tray of fresh croissants"},
    ]


def test_match_returns_the_candidate_gemini_picks(monkeypatch):
    monkeypatch.setattr(tasks, "_gemini_generate", lambda prompt: "def456")
    match = tasks._match_business_photo("close-up of pastries in a display case", _candidates())
    assert match["id"] == "def456"


def test_match_returns_none_when_gemini_says_none(monkeypatch):
    monkeypatch.setattr(tasks, "_gemini_generate", lambda prompt: "NONE")
    assert tasks._match_business_photo("a spaceship launching", _candidates()) is None


def test_match_returns_none_when_gemini_reply_is_unparseable(monkeypatch):
    monkeypatch.setattr(tasks, "_gemini_generate", lambda prompt: "sure, how about def456?")
    assert tasks._match_business_photo("anything", _candidates()) is None


def test_match_returns_none_on_gemini_failure(monkeypatch):
    def boom(prompt):
        raise RuntimeError("network error")
    monkeypatch.setattr(tasks, "_gemini_generate", boom)
    assert tasks._match_business_photo("anything", _candidates()) is None


def test_match_returns_none_with_no_candidates():
    assert tasks._match_business_photo("anything", []) is None


# ─────────────────────────────────────────────────────────────
# _apply_business_media_match
# ─────────────────────────────────────────────────────────────

def test_apply_match_writes_image_and_provenance(tmp_path):
    asset_dir = tmp_path / "assets" / "scene_1" / "asset_1"
    asset_dir.mkdir(parents=True)
    (asset_dir / "asset_meta.json").write_text(json.dumps({
        "asset_type": "ai_image", "ken_burns": "zoom_in", "intensity": 0.2, "duration": "5 seconds",
    }))
    source = tmp_path / "source.jpg"
    source.write_bytes(b"real photo bytes")

    tasks._apply_business_media_match(asset_dir, {"id": "abc123", "path": source})

    assert (asset_dir / "image.png").read_bytes() == b"real photo bytes"
    meta = json.loads((asset_dir / "asset_meta.json").read_text())
    assert meta["image_source"] == "business_media"
    assert meta["source_media_id"] == "abc123"
    assert meta["ken_burns"] == "zoom_in"  # existing fields preserved


# ─────────────────────────────────────────────────────────────
# Integration: _run_imagen_generation
# ─────────────────────────────────────────────────────────────

def _seed_asset(ws: Path, scene: str, asset: str, prompt: str) -> Path:
    asset_dir = ws / "assets" / f"scene_{scene}" / f"asset_{asset}"
    asset_dir.mkdir(parents=True)
    (asset_dir / "generated.txt").write_text(prompt)
    (asset_dir / "asset_meta.json").write_text(json.dumps({
        "asset_type": "ai_image", "ken_burns": "zoom_in", "intensity": 0.2, "duration": "5 seconds",
    }))
    return asset_dir


def test_matched_asset_skips_ai_generation_entirely(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "MOCK_AI", lambda: False)
    monkeypatch.setattr(tasks, "USE_OPENROUTER", lambda: False)
    monkeypatch.setattr(profiles_module, "WORKSPACE_ROOT", tmp_path / "workspace")

    ws = tmp_path / "workspace" / "owner" / "business_campaign" / "run-1"
    asset_dir = _seed_asset(ws, "1", "1", "a bakery storefront at dusk")

    profile = profiles_module.create_profile("owner", {"name": "Rosa's Bakery"})
    monkeypatch.setattr(profiles_module, "_caption_image", lambda p: "the bakery storefront at dusk")
    source = profiles_module.add_media("owner", profile["id"], "storefront.jpg", "image/jpeg", b"real photo bytes")

    monkeypatch.setattr(tasks, "_gemini_generate", lambda prompt: source["id"])

    # If matching didn't skip the generation branches below, this would try
    # to `from google import genai` (not installed in this environment) and
    # raise — proving the AI path was never reached.
    tasks._run_imagen_generation({"id": "7"}, ws, {"profile_id": profile["id"]})

    assert (asset_dir / "image.png").read_bytes() == b"real photo bytes"
    meta = json.loads((asset_dir / "asset_meta.json").read_text())
    assert meta["image_source"] == "business_media"


def test_unmatched_asset_falls_back_to_mock_generation(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "MOCK_AI", lambda: True)
    monkeypatch.setattr(profiles_module, "WORKSPACE_ROOT", tmp_path / "workspace")

    ws = tmp_path / "workspace" / "owner" / "business_campaign" / "run-1"
    asset_dir = _seed_asset(ws, "1", "1", "a spaceship launching at night")

    profile = profiles_module.create_profile("owner", {"name": "Rosa's Bakery"})
    monkeypatch.setattr(profiles_module, "_caption_image", lambda p: "the bakery storefront at dusk")
    profiles_module.add_media("owner", profile["id"], "storefront.jpg", "image/jpeg", b"real photo bytes")

    monkeypatch.setattr(tasks, "_gemini_generate", lambda prompt: "NONE")

    tasks._run_imagen_generation({"id": "7"}, ws, {"profile_id": profile["id"]})

    assert (asset_dir / "image.png").exists()
    meta = json.loads((asset_dir / "asset_meta.json").read_text())
    assert "image_source" not in meta  # came from mock generation, not business media


def test_run_without_a_profile_is_unaffected(tmp_path, monkeypatch):
    monkeypatch.setattr(tasks, "MOCK_AI", lambda: True)

    ws = tmp_path / "workspace" / "owner" / "political" / "run-1"
    asset_dir = _seed_asset(ws, "1", "1", "a vault door")

    tasks._run_imagen_generation({"id": "7"}, ws, {})

    assert (asset_dir / "image.png").exists()
