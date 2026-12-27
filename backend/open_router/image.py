"""backend/open_router/image.py — Image generation via OpenRouter's Unified Image API."""

import base64

from . import client, models


def generate_image(prompt: str, api_key: str, model: str = models.IMAGE_MODEL, aspect_ratio: str | None = None) -> bytes:
    payload = {"model": model, "prompt": prompt}
    if aspect_ratio:
        payload["aspect_ratio"] = aspect_ratio
    resp = client.post("/images", api_key, json=payload)
    data = resp.json()["data"]
    if not data:
        raise RuntimeError("OpenRouter image generation returned no images")
    return base64.b64decode(data[0]["b64_json"])
