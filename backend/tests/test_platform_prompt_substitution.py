"""
backend/tests/test_platform_prompt_substitution.py — Integration-style
regression tests that every domain's platform-aware prompt templates (03
scene-breakdown, 04 asset-planning, 08 animation-prompt, 16 creative-
director/EDL, 19 platform-metadata) actually resolve for every platform —
no leftover {{template_var}} left unsubstituted, which would otherwise
silently ship a literal "{{pacing_guidance}}" string into a real LLM
prompt.

These read the real prompt files on disk (not fixtures) across all 8
domains, so a future prompt edit that typos a variable name or drops a
substitution call gets caught here rather than in production.
"""

import json
import re
from pathlib import Path

import pytest

import tasks

DOMAINS = [
    "political", "general_knowledge", "science", "business",
    "history", "sports", "technology", "general",
]
PLATFORMS = ["instagram_reels", "tiktok", "youtube_shorts", "youtube"]

TEMPLATE_VAR_RE = re.compile(r"{{\w+}}")


@pytest.fixture
def capture_prompt(monkeypatch):
    """Stub out the real Gemini call and capture the final prompt text sent
    to it, without making a network call."""
    captured = {}

    def fake_generate(prompt, model=None):
        captured["prompt"] = prompt
        # Step 16 requires valid JSON output; everything else just stores
        # whatever text comes back, so a fixed minimal JSON body is safe
        # for every step this test exercises.
        return "{}"

    monkeypatch.setattr(tasks, "_gemini_generate", fake_generate)
    return captured


def _video_config(platform: str) -> dict:
    return {
        "platform": platform,
        "duration_min_seconds": 15,
        "duration_max_seconds": 30,
        "video_split_percent": 60,
    }


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("platform", PLATFORMS)
@pytest.mark.parametrize("step_id", ["3", "4", "16", "19"])
def test_gemini_step_prompt_fully_substituted(tmp_path, monkeypatch, capture_prompt, domain, platform, step_id):
    monkeypatch.setattr(tasks, "MOCK_AI", lambda: False)
    ws: Path = tmp_path
    (ws / "story_script.md").write_text("A story.")
    (ws / "scene_plan.md").write_text("")
    (ws / "research_dossier.md").write_text("dossier")
    (ws / "asset_inventory.txt").write_text("inv")
    (ws / "narration_timing.json").write_text("{}")

    state = {"domain": domain, "video_config": _video_config(platform)}
    step = tasks.STEPS_BY_ID[step_id]
    tasks._run_gemini_step(step, ws, state)

    leftover = TEMPLATE_VAR_RE.findall(capture_prompt["prompt"])
    assert leftover == [], f"unsubstituted template vars in {domain}/step {step_id}/{platform}: {leftover}"


@pytest.mark.parametrize("domain", DOMAINS)
@pytest.mark.parametrize("platform", PLATFORMS)
def test_animation_prompt_step_fully_substituted(tmp_path, monkeypatch, capture_prompt, domain, platform):
    monkeypatch.setattr(tasks, "MOCK_AI", lambda: False)
    ws: Path = tmp_path
    (ws / "story_script.md").write_text("A story about things.")
    (ws / "asset_manifest.md").write_text("")
    asset_dir = ws / "assets" / "scene_1" / "asset_1"
    asset_dir.mkdir(parents=True)
    (asset_dir / "asset_meta.json").write_text(json.dumps({"asset_type": "ai_video", "duration": "5 seconds"}))
    (asset_dir / "generated.txt").write_text("A dramatic shot of a building.")

    state = {"domain": domain, "video_config": _video_config(platform)}
    step = tasks.STEPS_BY_ID["8"]
    tasks._run_animation_prompt_step(step, ws, state)

    leftover = TEMPLATE_VAR_RE.findall(capture_prompt["prompt"])
    assert leftover == [], f"unsubstituted template vars in {domain}/step 8/{platform}: {leftover}"


def test_all_eight_domains_have_a_platform_metadata_prompt_file():
    # Regression lock for a pre-existing gap this feature's refactor
    # incidentally surfaced and fixed: the "general" domain had no
    # 02b_platform_metadata.md at all, so step 19 was already broken for it.
    for domain in DOMAINS:
        assert tasks.resolve_prompt_file("19", domain, "02b_platform_metadata.md").exists()
