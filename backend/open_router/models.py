"""
backend/open_router/models.py — Hardcoded OpenRouter model slugs.

The Settings UI only exposes the API key + the USE_OPENROUTER toggle;
which model backs each capability is a code-level decision, not a
user-configurable one.
"""

BASE_URL = "https://openrouter.ai/api/v1"

TEXT_MODEL  = "google/gemini-4-hydrogen"
IMAGE_MODEL = "google/gemini-3.1-flash-image"
# Wan2.2-I2V-A14B (the open-weights model the self-hosted RunPod server runs) is not
# available on OpenRouter. alibaba/wan-2.6 was the closest Wan model OpenRouter hosted,
# but OpenRouter retired it (confirmed 2026-12-17: GET /api/v1/videos/models no longer
# lists it, and calls now 404 with "No endpoints found for alibaba/wan-2.6"). Its direct
# successor is alibaba/wan-3.0 — same pricing tier and still supports first_frame/
# last_frame image-to-video. Verified against GET /api/v1/videos/models.
VIDEO_MODEL = "alibaba/wan-3.0"
VIDEO_MODEL_SUPPORTED_DURATIONS = tuple(range(2, 31))
# Image-to-video pricing for wan-3.0 is $0.10/s at 720p vs $0.20/s at 1080p (the
# implicit default when "resolution" is omitted). 480p is also supported ($0.05/s)
# per GET /api/v1/videos/models, but 720p is kept as the quality/cost tradeoff point.
VIDEO_MODEL_RESOLUTION = "720p"
# gemini-3.1-flash-tts-preview shuts down 2026-12-18 (Google's deprecation
# schedule) — gemini-3.8-flash-tts is the named successor, same 30 voices.
TTS_MODEL   = "google/gemini-3.8-flash-tts"
TTS_VOICE   = "Kore"
MUSIC_MODEL = "google/lyria-3-clip-preview"
