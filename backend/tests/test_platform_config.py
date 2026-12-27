"""
backend/tests/test_platform_config.py — Unit tests for platform_config.py,
the single source of truth for everything that varies by target platform
(Instagram Reels, TikTok, YouTube Shorts, YouTube long-form).
"""

import pytest

import platform_config as pc


# ─────────────────────────────────────────────────────────────
# platform_config() resolution + back-compat fallback
# ─────────────────────────────────────────────────────────────

def test_youtube_is_16_9_minutes_720p():
    cfg = pc.platform_config("youtube")
    assert cfg["aspect_ratio"] == "16:9"
    assert (cfg["width"], cfg["height"]) == (1920, 1080)
    assert cfg["duration_display_unit"] == "minutes"
    assert cfg["video_resolution"] == "720p"
    # Matches today's pre-feature-only behavior exactly.
    assert (cfg["duration_min_seconds"], cfg["duration_max_seconds"]) == (2 * 60, 30 * 60)
    assert (cfg["default_duration_min_seconds"], cfg["default_duration_max_seconds"]) == (3 * 60, 6 * 60)
    assert cfg["default_video_split_percent"] == 25


@pytest.mark.parametrize("platform", ["instagram_reels", "tiktok", "youtube_shorts"])
def test_short_form_platforms_share_identical_technical_config(platform):
    cfg = pc.platform_config(platform)
    youtube_cfg = pc.platform_config("youtube")
    assert cfg["aspect_ratio"] == "9:16"
    assert (cfg["width"], cfg["height"]) == (1080, 1920)
    assert cfg["duration_display_unit"] == "seconds"
    assert cfg["video_resolution"] == "1080p"
    assert (cfg["duration_min_seconds"], cfg["duration_max_seconds"]) == (5, 90)
    assert (cfg["default_duration_min_seconds"], cfg["default_duration_max_seconds"]) == (15, 30)
    assert cfg["default_video_split_percent"] == 60
    # The only things that should differ between the 3 short-form platforms.
    assert cfg["label"] != youtube_cfg["label"]
    assert cfg["metadata_voice"] == platform


@pytest.mark.parametrize("bad_platform", [None, "", "not_a_real_platform"])
def test_unknown_or_missing_platform_falls_back_to_youtube(bad_platform):
    assert pc.platform_config(bad_platform) == pc.platform_config("youtube")


def test_all_platform_table_entries_resolve_to_themselves():
    for platform in pc.PLATFORM_CONFIG:
        assert pc.platform_config(platform) is pc.PLATFORM_CONFIG[platform]


# ─────────────────────────────────────────────────────────────
# format_duration_range()
# ─────────────────────────────────────────────────────────────

def test_format_duration_range_uses_minutes_for_youtube():
    assert pc.format_duration_range("youtube", 180, 360) == "between 3 and 6 minutes"


@pytest.mark.parametrize("platform", ["instagram_reels", "tiktok", "youtube_shorts"])
def test_format_duration_range_uses_seconds_for_short_form(platform):
    assert pc.format_duration_range(platform, 15, 30) == "between 15 and 30 seconds"


def test_format_duration_range_falls_back_to_youtube_unit_for_unknown_platform():
    assert pc.format_duration_range("bogus", 120, 240) == "between 2 and 4 minutes"


def test_format_duration_range_rounds_non_whole_minutes():
    # Legacy-minutes-converted-to-seconds back-compat path can produce
    # second counts that aren't exact minute multiples in theory — rounding
    # keeps the rendered prompt text readable either way.
    assert pc.format_duration_range("youtube", 100, 200) == "between 2 and 3 minutes"


# ─────────────────────────────────────────────────────────────
# metadata_instructions()
# ─────────────────────────────────────────────────────────────

def test_metadata_instructions_distinct_per_platform():
    texts = {p: pc.metadata_instructions(p) for p in pc.PLATFORM_CONFIG}
    assert len(set(texts.values())) == len(texts), "every platform should get its own metadata voice"


@pytest.mark.parametrize(
    "platform,expected_key",
    [
        ("youtube", '"youtube"'),
        ("youtube_shorts", '"youtube_shorts"'),
        ("instagram_reels", '"instagram_reels"'),
        ("tiktok", '"tiktok"'),
    ],
)
def test_metadata_instructions_json_shape_keyed_by_platform(platform, expected_key):
    assert expected_key in pc.metadata_instructions(platform)


def test_metadata_instructions_short_form_schema_has_no_youtube_only_fields():
    for platform in ("instagram_reels", "tiktok"):
        text = pc.metadata_instructions(platform)
        assert "caption" in text
        assert '"tags"' not in text  # YouTube-only field, shouldn't leak into short-form schema


def test_metadata_instructions_unknown_platform_falls_back_to_youtube():
    assert pc.metadata_instructions("bogus") == pc.metadata_instructions("youtube")
