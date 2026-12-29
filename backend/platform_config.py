"""
backend/platform_config.py — Single source of truth for everything that
varies by target platform (Instagram Reels, TikTok, YouTube Shorts,
YouTube long-form): frame dimensions, duration range, AI-video resolution,
default video/image split, scene-pacing guidance, visual composition
guidance, stock-asset orientation guidance, and metadata (caption/
title/description) voice.

Consumed by tasks.py (prompt substitution, image/video generation params,
Ken Burns canvas size) and cost_estimate.py (resolution-based video
pricing tier). The frontend keeps its own mirrored copy of the
duration/split defaults (needed before any API round-trip), but the
backend is the sole authority for dimensions/resolution — the client only
ever sends a platform id, never pixel dimensions.
"""

from typing import Optional

# ─────────────────────────────────────────────────────────────
# Scene-pacing guidance (step 3 — scene breakdown)
# ─────────────────────────────────────────────────────────────

SHORT_FORM_PACING_GUIDANCE = (
    'Target platform: short-form vertical video (Instagram Reels / TikTok / '
    'YouTube Shorts). Pace: fast-paced and punchy — hook the viewer in the '
    'first 2 seconds. Keep individual beats short (roughly 2-4 seconds each) '
    'with frequent visual cuts.'
)
LONG_FORM_PACING_GUIDANCE = (
    'Target platform: YouTube (long-form). Pace: standard documentary '
    'pacing — beats can run longer where the narration supports it.'
)

# ─────────────────────────────────────────────────────────────
# Visual composition guidance (steps 4 — asset planning, 8 — animation prompt)
# ─────────────────────────────────────────────────────────────

SHORT_FORM_COMPOSITION_GUIDANCE = (
    'FRAME: this is a 9:16 vertical frame. Favor close-up and '
    'portrait-friendly compositions (faces, hands, single focal subjects) '
    'over wide establishing shots, which lose most of their detail when '
    'cropped to vertical. When describing camera motion, favor subtle '
    'vertical push/pull/drift over wide horizontal pans, which feel '
    'unnatural in portrait video.'
)
LONG_FORM_COMPOSITION_GUIDANCE = (
    'FRAME: this is a 16:9 widescreen frame. Wide establishing shots, '
    'multi-subject compositions, and horizontal camera motion (pans, '
    'parallax) are all fine.'
)

SHORT_FORM_ASPECT_RATIO_TAG = 'vertical 9:16 aspect ratio'
LONG_FORM_ASPECT_RATIO_TAG = 'widescreen 16:9 aspect ratio'

# ─────────────────────────────────────────────────────────────
# Stock-asset orientation guidance (step 16 — creative director / EDL)
# ─────────────────────────────────────────────────────────────

LONG_FORM_ORIENTATION_PREFERENCE = (
    '- Prefer landscape (16:9) clips over portrait — this is a YouTube documentary'
)
SHORT_FORM_ORIENTATION_PREFERENCE = (
    '- Prefer portrait (9:16) clips over landscape — this is a short-form vertical video'
)

LONG_FORM_ORIENTATION_SELECTION_GUIDANCE = """ASPECT RATIO GUIDE (from the asset naming):
- q1_v1, q1_v2, q1_v3, q1_v4 = different video results from the same search query. Each is a DIFFERENT clip — check their individual resolution and duration in the inventory to pick the best one per scene
- Gemini_Generated_Image_*.png = AI generated image (check resolution in inventory)
- Portrait assets (height > width) = will be center-cropped to landscape. Acceptable but not ideal
- Higher resolution is always better (1920x1080 > 640x360 > 426x240)

SELECTION PRIORITY:
1. q1 or q2 variants (landscape, good resolution)
2. Gemini-generated images (usually high-res landscape)
3. q4 if no q1/q2 available
4. q3 only if nothing else exists (will need letterboxing)"""

SHORT_FORM_ORIENTATION_SELECTION_GUIDANCE = """ASPECT RATIO GUIDE (from the asset naming):
- q1_v1, q1_v2, q1_v3, q1_v4 = different video results from the same search query. Each is a DIFFERENT clip — check their individual resolution and duration in the inventory to pick the best one per scene
- Gemini_Generated_Image_*.png = AI generated image (generated natively in the target vertical aspect ratio — check resolution in inventory)
- Landscape assets (width > height) = will be center-cropped to portrait, losing the sides of the frame. Acceptable but not ideal
- Higher resolution is always better

SELECTION PRIORITY:
1. q1 or q2 variants that are already portrait/vertical, good resolution
2. Gemini-generated images (generated natively vertical)
3. q4 if no better portrait option available
4. A landscape clip only if nothing portrait exists (will need center-cropping, losing detail on the sides)"""

# ─────────────────────────────────────────────────────────────
# Publishing-metadata voice (step 19 — platform metadata)
# ─────────────────────────────────────────────────────────────

YOUTUBE_METADATA_INSTRUCTIONS = """Generate YouTube publishing metadata optimised for this content.

Rules:
- Title: max 100 characters, no cheap clickbait, no ALL CAPS spam
- Description: 200–300 words total. First 2 sentences must hook the viewer (they appear in search previews). Include a "What you'll learn:" bullet section. End with a call to action (like + subscribe). Add a placeholder line "⏱ TIMESTAMPS" where chapter markers will go.
- Hashtags: 5–8 tags, mix of broad and topic-specific
- Tags: 10–15 SEO keyword phrases (no # prefix), mix of broad and long-tail

Return ONLY valid JSON — no markdown fences, no extra text:

{
  "youtube": {
    "title": "...",
    "description": "...",
    "hashtags": ["#...", "..."],
    "tags": ["...", "..."]
  }
}"""

YOUTUBE_SHORTS_METADATA_INSTRUCTIONS = """Generate YouTube Shorts publishing metadata optimised for this content.

Rules:
- Title: max 60 characters (Shorts titles truncate aggressively in the app), punchy and specific
- Description: 1–3 short sentences, no "What you'll learn" bullet section — Shorts descriptions get little visibility, keep it tight
- Hashtags: 3–5 tags, must include #Shorts, mix with one or two broad tags and topic-specific ones

Return ONLY valid JSON — no markdown fences, no extra text:

{
  "youtube_shorts": {
    "title": "...",
    "description": "...",
    "hashtags": ["#Shorts", "..."]
  }
}"""

INSTAGRAM_REELS_METADATA_INSTRUCTIONS = """Generate Instagram Reels publishing metadata optimised for this content.

Rules:
- Caption: 80–150 words, hook in the first line (it's the only part shown before "...more"), conversational tone, end with a soft call to action (save / share / follow)
- Hashtags: 8–15 tags, mix of broad discovery tags and niche/topic-specific tags, Instagram hashtag conventions (no spaces)

Return ONLY valid JSON — no markdown fences, no extra text:

{
  "instagram_reels": {
    "caption": "...",
    "hashtags": ["#...", "..."]
  }
}"""

TIKTOK_METADATA_INSTRUCTIONS = """Generate TikTok publishing metadata optimised for this content.

Rules:
- Caption: 50–100 words, casual and trend-aware voice, hook in the first line, end with a soft call to action (follow / comment)
- Hashtags: 3–6 tags only (TikTok rewards fewer, more targeted hashtags) — mix one broad reach tag with niche/topic-specific ones

Return ONLY valid JSON — no markdown fences, no extra text:

{
  "tiktok": {
    "caption": "...",
    "hashtags": ["#...", "..."]
  }
}"""

_METADATA_INSTRUCTIONS_BY_VOICE = {
    "youtube": YOUTUBE_METADATA_INSTRUCTIONS,
    "youtube_shorts": YOUTUBE_SHORTS_METADATA_INSTRUCTIONS,
    "instagram_reels": INSTAGRAM_REELS_METADATA_INSTRUCTIONS,
    "tiktok": TIKTOK_METADATA_INSTRUCTIONS,
}

# ─────────────────────────────────────────────────────────────
# Platform table
# ─────────────────────────────────────────────────────────────

DEFAULT_PLATFORM = "youtube"

_SHORT_FORM_BASE = {
    "form": "short",
    "aspect_ratio": "9:16",
    "width": 1080,
    "height": 1920,
    "duration_min_seconds": 5,
    "duration_max_seconds": 90,
    "default_duration_min_seconds": 15,
    "default_duration_max_seconds": 30,
    "duration_display_unit": "seconds",
    "video_resolution": "1080p",
    "default_video_split_percent": 60,
    "pacing_guidance": SHORT_FORM_PACING_GUIDANCE,
    "composition_guidance": SHORT_FORM_COMPOSITION_GUIDANCE,
    "aspect_ratio_tag": SHORT_FORM_ASPECT_RATIO_TAG,
    "orientation_preference": SHORT_FORM_ORIENTATION_PREFERENCE,
    "orientation_selection_guidance": SHORT_FORM_ORIENTATION_SELECTION_GUIDANCE,
}

_LONG_FORM_BASE = {
    "form": "long",
    "aspect_ratio": "16:9",
    "width": 1920,
    "height": 1080,
    "duration_min_seconds": 2 * 60,
    "duration_max_seconds": 30 * 60,
    "default_duration_min_seconds": 3 * 60,
    "default_duration_max_seconds": 6 * 60,
    "duration_display_unit": "minutes",
    "video_resolution": "720p",
    "default_video_split_percent": 25,
    "pacing_guidance": LONG_FORM_PACING_GUIDANCE,
    "composition_guidance": LONG_FORM_COMPOSITION_GUIDANCE,
    "aspect_ratio_tag": LONG_FORM_ASPECT_RATIO_TAG,
    "orientation_preference": LONG_FORM_ORIENTATION_PREFERENCE,
    "orientation_selection_guidance": LONG_FORM_ORIENTATION_SELECTION_GUIDANCE,
}

PLATFORM_CONFIG = {
    "instagram_reels": {**_SHORT_FORM_BASE, "label": "Instagram Reels", "metadata_voice": "instagram_reels"},
    "tiktok":          {**_SHORT_FORM_BASE, "label": "TikTok",          "metadata_voice": "tiktok"},
    "youtube_shorts":  {**_SHORT_FORM_BASE, "label": "YouTube Shorts",  "metadata_voice": "youtube_shorts"},
    "youtube":         {**_LONG_FORM_BASE,  "label": "YouTube",         "metadata_voice": "youtube"},
}

# Platforms the Campaign flow (business_campaign domain) may use — short-form
# only, per product decision (see docs/business-profiles-plan.md). Derived
# from the "form" marker above rather than hardcoded platform names, so a
# future short-form platform addition is automatically included.
SHORT_FORM_PLATFORMS = frozenset(p for p, cfg in PLATFORM_CONFIG.items() if cfg["form"] == "short")


def platform_config(platform: Optional[str]) -> dict:
    """Resolve a platform id to its config, defaulting unknown/missing
    platforms to 'youtube' — the only behavior that existed before this
    feature, and the back-compat fallback for runs saved before 'platform'
    existed in video_config."""
    return PLATFORM_CONFIG.get(platform or "", PLATFORM_CONFIG[DEFAULT_PLATFORM])


def format_duration_range(platform: Optional[str], min_seconds: int, max_seconds: int) -> str:
    """Render a human-readable duration range for prompt substitution, in
    whichever unit a human would actually use for that platform."""
    cfg = platform_config(platform)
    if cfg["duration_display_unit"] == "minutes":
        return f"between {round(min_seconds / 60)} and {round(max_seconds / 60)} minutes"
    return f"between {min_seconds} and {max_seconds} seconds"


def metadata_instructions(platform: Optional[str]) -> str:
    voice = platform_config(platform)["metadata_voice"]
    return _METADATA_INSTRUCTIONS_BY_VOICE[voice]
