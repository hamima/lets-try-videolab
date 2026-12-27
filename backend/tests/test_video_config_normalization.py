"""
backend/tests/test_video_config_normalization.py — Regression tests for
tasks._normalize_video_config(), the back-compat seam that lets runs saved
before the platform feature existed (no 'platform' or '*_seconds' fields,
possibly the legacy 'duration_min_minutes'/'duration_max_minutes' fields
instead) keep behaving exactly as YouTube long-form did before this
feature shipped.
"""

import tasks


def test_none_config_defaults_to_youtube():
    cfg = tasks._normalize_video_config(None)
    assert cfg["platform"] == "youtube"
    assert cfg["duration_min_seconds"] == 3 * 60
    assert cfg["duration_max_seconds"] == 6 * 60
    assert cfg["video_split_percent"] == 25


def test_empty_dict_config_defaults_to_youtube():
    cfg = tasks._normalize_video_config({})
    assert cfg["platform"] == "youtube"
    assert cfg["duration_min_seconds"] == 3 * 60
    assert cfg["duration_max_seconds"] == 6 * 60


def test_legacy_minutes_fields_are_converted_to_seconds():
    legacy = {"duration_min_minutes": 10, "duration_max_minutes": 15, "video_split_percent": 40}
    cfg = tasks._normalize_video_config(legacy)
    assert cfg["platform"] == "youtube"
    assert cfg["duration_min_seconds"] == 10 * 60
    assert cfg["duration_max_seconds"] == 15 * 60
    assert cfg["video_split_percent"] == 40  # untouched — already present


def test_legacy_minutes_fields_preserved_alongside_new_seconds_fields():
    # Normalization adds the new fields without deleting the old ones — the
    # function is a read-time seam, not a migration that rewrites state.json.
    legacy = {"duration_min_minutes": 3, "duration_max_minutes": 6, "video_split_percent": 25}
    cfg = tasks._normalize_video_config(legacy)
    assert cfg["duration_min_minutes"] == 3
    assert cfg["duration_max_minutes"] == 6


def test_new_style_config_passes_through_unchanged():
    new_style = {
        "platform": "tiktok",
        "duration_min_seconds": 15,
        "duration_max_seconds": 30,
        "video_split_percent": 60,
    }
    cfg = tasks._normalize_video_config(dict(new_style))
    assert cfg == new_style


def test_missing_video_split_percent_defaults_from_platform():
    cfg = tasks._normalize_video_config({"platform": "tiktok", "duration_min_seconds": 15, "duration_max_seconds": 30})
    assert cfg["video_split_percent"] == 60  # tiktok's default, not youtube's 25


def test_does_not_mutate_the_input_dict():
    original = {"platform": "youtube"}
    tasks._normalize_video_config(original)
    assert original == {"platform": "youtube"}
