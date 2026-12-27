"""
backend/tests/test_cost_estimate_resolution.py — Regression tests for
cost_estimate.py's platform-driven changes: the AI-video rate now depends
on the selected platform's resolution (720p YouTube vs 1080p short-form),
and durations are now seconds-in everywhere (converted to minutes
internally for the existing per-minute formula).
"""

import pytest

import cost_estimate as ce


def test_1080p_costs_more_than_720p_for_identical_inputs():
    cost_720p = ce.estimate_cost(total_minutes=5, video_split_percent=50, video_resolution="720p")
    cost_1080p = ce.estimate_cost(total_minutes=5, video_split_percent=50, video_resolution="1080p")
    assert cost_1080p > cost_720p


def test_1080p_rate_is_exactly_double_720p_rate():
    # $0.10/s at 720p vs $0.20/s at 1080p (see open_router/models.py) — a
    # pure-video run (100% split) isolates just that rate from the flat
    # overhead/narration/image terms shared by both calls.
    only_video_720p = ce.estimate_cost(total_minutes=10, video_split_percent=100, video_resolution="720p") - ce.FLAT_OVERHEAD
    only_video_1080p = ce.estimate_cost(total_minutes=10, video_split_percent=100, video_resolution="1080p") - ce.FLAT_OVERHEAD
    narration = ce.NARRATION_RATE_PER_MINUTE * 10
    assert (only_video_1080p - narration) == pytest.approx((only_video_720p - narration) * 2)


def test_default_resolution_is_720p():
    assert ce.estimate_cost(5, 50) == ce.estimate_cost(5, 50, video_resolution="720p")


def test_unknown_resolution_falls_back_to_720p_rate():
    assert ce.estimate_cost(5, 50, video_resolution="4K") == ce.estimate_cost(5, 50, video_resolution="720p")


def test_estimate_cost_range_converts_seconds_to_minutes():
    # 3-6 minutes expressed in seconds should match the old minutes-based call.
    from_seconds = ce.estimate_cost_range(3 * 60, 6 * 60, 25, "720p")
    from_minutes_equivalent = {
        "min_cost": round(ce.estimate_cost(3, 25, "720p"), 2),
        "max_cost": round(ce.estimate_cost(6, 25, "720p"), 2),
    }
    assert from_seconds == from_minutes_equivalent


def test_estimate_cost_range_short_form_defaults_are_sane():
    result = ce.estimate_cost_range(15, 30, 60, "1080p")
    assert 0 < result["min_cost"] < result["max_cost"]


def test_youtube_default_range_matches_pre_feature_behavior():
    # Locks in that YouTube's defaults (3-6 min, 25% split, 720p) weren't
    # disturbed by the resolution/seconds refactor.
    result = ce.estimate_cost_range(3 * 60, 6 * 60, 25, "720p")
    assert result == {"min_cost": 6.05, "max_cost": 11.95}
