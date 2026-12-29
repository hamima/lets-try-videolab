"""
backend/profiles.py — Business Profiles: a per-user entity representing a
customer's business (name/address/website/Google Maps link + a short
description/industry used as prompt context), plus a per-profile media
repository the business can upload photos/videos to.

Storage reuses the existing per-user workspace root rather than introducing
a second top-level tree (`WORKSPACE_ROOT/<user_id>/profiles/<profile_id>/`,
alongside that user's existing `<domain>/<run_id>/` folders) — see
docs/business-profiles.md for the full rationale. Images are auto-captioned
via Gemini vision on upload so later video runs can automatically match a
scene's AI image brief against the business's own real photos (see
`_profile_media_candidates`/`_match_business_photo` in tasks.py).

Mounted at /tasks in the standalone app (tasks.py), alongside settings.py
and auth.py.
"""

import json
import mimetypes
import os
import shutil
import uuid
from datetime import datetime, timezone
from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel

import auth
from auth import CurrentUser

BASE_DIR = Path(__file__).parent.parent
# DATA_DIR/WORKSPACE_ROOT mirror tasks.py's — same persistent volume, same
# per-user root, so a profile really does live right next to that user's run
# folders (see docs/deployment-oracle-cloud.md).
DATA_DIR       = Path(os.environ.get("DATA_DIR", BASE_DIR))
WORKSPACE_ROOT = DATA_DIR / "workspace"

IMAGE_CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp", "image/gif"}
VIDEO_CONTENT_TYPES = {"video/mp4", "video/quicktime", "video/webm"}

PROFILE_FIELD_KEYS = ("name", "address", "website", "google_maps_url", "description", "industry")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


# ─────────────────────────────────────────────────────────────
# Profile storage
# ─────────────────────────────────────────────────────────────

def _profiles_dir(user_id: str) -> Path:
    return WORKSPACE_ROOT / user_id / "profiles"


def _profile_dir(user_id: str, profile_id: str) -> Path:
    return _profiles_dir(user_id) / profile_id


def _profile_file(user_id: str, profile_id: str) -> Path:
    return _profile_dir(user_id, profile_id) / "profile.json"


def list_profiles(user_id: str) -> list[dict]:
    root = _profiles_dir(user_id)
    if not root.exists():
        return []
    found = []
    for d in sorted(root.iterdir()):
        pf = d / "profile.json"
        if not pf.exists():
            continue
        try:
            found.append(json.loads(pf.read_text()))
        except Exception:
            continue
    found.sort(key=lambda p: p.get("created_at", ""), reverse=True)
    return found


def get_profile(user_id: str, profile_id: str) -> dict:
    pf = _profile_file(user_id, profile_id)
    if not pf.exists():
        raise RuntimeError(f"No business profile found for id '{profile_id}'")
    return json.loads(pf.read_text())


def create_profile(user_id: str, fields: dict) -> dict:
    name = (fields.get("name") or "").strip()
    if not name:
        raise ValueError("name is required")

    profile_id = uuid.uuid4().hex[:12]
    now = _now()
    profile = {"id": profile_id, "name": name, "created_at": now, "updated_at": now}
    for key in PROFILE_FIELD_KEYS:
        if key == "name":
            continue
        profile[key] = (fields.get(key) or "").strip()

    profile_dir = _profile_dir(user_id, profile_id)
    profile_dir.mkdir(parents=True, exist_ok=True)
    _profile_file(user_id, profile_id).write_text(json.dumps(profile, indent=2))
    return profile


def update_profile(user_id: str, profile_id: str, fields: dict) -> dict:
    profile = get_profile(user_id, profile_id)
    for key in PROFILE_FIELD_KEYS:
        if key in fields and fields[key] is not None:
            profile[key] = fields[key].strip() if isinstance(fields[key], str) else fields[key]
    if not (profile.get("name") or "").strip():
        raise ValueError("name is required")
    profile["updated_at"] = _now()
    _profile_file(user_id, profile_id).write_text(json.dumps(profile, indent=2))
    return profile


def delete_profile(user_id: str, profile_id: str) -> None:
    profile_dir = _profile_dir(user_id, profile_id)
    if not profile_dir.exists():
        raise RuntimeError(f"No business profile found for id '{profile_id}'")
    shutil.rmtree(profile_dir)


# ─────────────────────────────────────────────────────────────
# Media repository
# ─────────────────────────────────────────────────────────────

def _media_dir(user_id: str, profile_id: str) -> Path:
    return _profile_dir(user_id, profile_id) / "media"


def _kind_from_content_type(content_type: Optional[str]) -> Optional[str]:
    if content_type in IMAGE_CONTENT_TYPES:
        return "image"
    if content_type in VIDEO_CONTENT_TYPES:
        return "video"
    return None


def list_media(user_id: str, profile_id: str) -> list[dict]:
    """Returns each item's metadata plus an internal `path` (Path) to the
    stored file. Callers serving this over the API must drop `path` and
    substitute a servable URL instead (see `_serialize_media` below) —
    it's only here for in-process use (e.g. tasks.py's business-photo
    matching, which reads the file directly off disk)."""
    media_root = _media_dir(user_id, profile_id)
    if not media_root.exists():
        return []
    items = []
    for d in sorted(media_root.iterdir()):
        meta_path = d / "meta.json"
        if not meta_path.exists():
            continue
        try:
            meta = json.loads(meta_path.read_text())
        except Exception:
            continue
        files = [f for f in d.iterdir() if f.name != "meta.json"]
        if not files:
            continue
        meta["path"] = files[0]
        items.append(meta)
    items.sort(key=lambda m: m.get("created_at", ""), reverse=True)
    return items


def get_media_item(user_id: str, profile_id: str, item_id: str) -> dict:
    for item in list_media(user_id, profile_id):
        if item["id"] == item_id:
            return item
    raise RuntimeError(f"No media item found for id '{item_id}'")


def _gemini_api_key() -> str:
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    import settings as _settings
    return _settings.load().get("GEMINI_API_KEY", "")


def _caption_image(image_path: Path) -> Optional[str]:
    """Best-effort caption via Gemini vision, for later business-photo
    matching against a scene's AI image brief. Returns None (never raises)
    on any failure — a failed caption must not block the upload itself; the
    item is still saved and just won't be eligible for automatic matching
    until it has one."""
    try:
        from google import genai
        from google.genai import types

        client = genai.Client(api_key=_gemini_api_key())
        mime, _ = mimetypes.guess_type(str(image_path))
        response = client.models.generate_content(
            model="gemini-2.5-pro",
            contents=[
                types.Part.from_bytes(data=image_path.read_bytes(), mime_type=mime or "image/jpeg"),
                "Describe this photo in one plain sentence, for later matching it against "
                "video scene briefs. Mention the concrete subject and setting (e.g. "
                "'storefront exterior with red awning', 'barista making a latte at the "
                "counter'). No preamble, no markdown — just the sentence.",
            ],
        )
        caption = (response.text or "").strip()
        return caption or None
    except Exception:
        return None


def add_media(user_id: str, profile_id: str, filename: str, content_type: Optional[str], data: bytes) -> dict:
    get_profile(user_id, profile_id)  # raises RuntimeError (-> 404) if missing

    kind = _kind_from_content_type(content_type)
    if kind is None:
        raise ValueError(f"Unsupported file type: {content_type or 'unknown'}")

    item_id = uuid.uuid4().hex[:12]
    item_dir = _media_dir(user_id, profile_id) / item_id
    item_dir.mkdir(parents=True, exist_ok=True)

    ext = mimetypes.guess_extension(content_type or "") or Path(filename).suffix or ""
    stored_path = item_dir / f"file{ext}"
    stored_path.write_bytes(data)

    caption = _caption_image(stored_path) if kind == "image" else None

    meta = {"id": item_id, "filename": filename, "kind": kind, "caption": caption, "created_at": _now()}
    (item_dir / "meta.json").write_text(json.dumps(meta, indent=2))
    meta["path"] = stored_path
    return meta


def delete_media(user_id: str, profile_id: str, item_id: str) -> None:
    item_dir = _media_dir(user_id, profile_id) / item_id
    if not item_dir.exists():
        raise RuntimeError(f"No media item found for id '{item_id}'")
    shutil.rmtree(item_dir)


# ─────────────────────────────────────────────────────────────
# Router
# ─────────────────────────────────────────────────────────────

router = APIRouter(tags=["profiles"])


class ProfileFields(BaseModel):
    name: Optional[str] = None
    address: Optional[str] = None
    website: Optional[str] = None
    google_maps_url: Optional[str] = None
    description: Optional[str] = None
    industry: Optional[str] = None


def _media_url(profile_id: str, item: dict) -> str:
    return f"/tasks/profiles/{profile_id}/media/{item['id']}/file"


def _serialize_media(profile_id: str, item: dict) -> dict:
    return {
        "id": item["id"],
        "filename": item["filename"],
        "kind": item["kind"],
        "caption": item.get("caption"),
        "created_at": item.get("created_at"),
        "url": _media_url(profile_id, item),
    }


@router.get("/profiles")
def list_profiles_endpoint(current_user: CurrentUser = Depends(auth.get_current_user)):
    return list_profiles(current_user.user_id)


@router.post("/profiles")
def create_profile_endpoint(body: ProfileFields, current_user: CurrentUser = Depends(auth.get_current_user)):
    try:
        return create_profile(current_user.user_id, body.model_dump())
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/profiles/{profile_id}")
def get_profile_endpoint(profile_id: str, current_user: CurrentUser = Depends(auth.get_current_user)):
    try:
        return get_profile(current_user.user_id, profile_id)
    except RuntimeError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.put("/profiles/{profile_id}")
def update_profile_endpoint(
    profile_id: str, body: ProfileFields, current_user: CurrentUser = Depends(auth.get_current_user)
):
    try:
        return update_profile(current_user.user_id, profile_id, body.model_dump(exclude_unset=True))
    except RuntimeError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.delete("/profiles/{profile_id}")
def delete_profile_endpoint(profile_id: str, current_user: CurrentUser = Depends(auth.get_current_user)):
    try:
        delete_profile(current_user.user_id, profile_id)
    except RuntimeError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"message": "Business profile deleted"}


@router.get("/profiles/{profile_id}/media")
def list_media_endpoint(profile_id: str, current_user: CurrentUser = Depends(auth.get_current_user)):
    try:
        get_profile(current_user.user_id, profile_id)
    except RuntimeError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return [_serialize_media(profile_id, item) for item in list_media(current_user.user_id, profile_id)]


@router.post("/profiles/{profile_id}/media")
async def upload_media_endpoint(
    profile_id: str,
    file: UploadFile = File(...),
    current_user: CurrentUser = Depends(auth.get_current_user),
):
    data = await file.read()
    try:
        item = add_media(current_user.user_id, profile_id, file.filename or "upload", file.content_type, data)
    except RuntimeError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))
    return _serialize_media(profile_id, item)


@router.delete("/profiles/{profile_id}/media/{item_id}")
def delete_media_endpoint(
    profile_id: str, item_id: str, current_user: CurrentUser = Depends(auth.get_current_user)
):
    try:
        get_profile(current_user.user_id, profile_id)
        delete_media(current_user.user_id, profile_id, item_id)
    except RuntimeError as e:
        raise HTTPException(status_code=404, detail=str(e))
    return {"message": "Media item deleted"}


@router.get("/profiles/{profile_id}/media/{item_id}/file")
def serve_media_file(
    profile_id: str, item_id: str, current_user: CurrentUser = Depends(auth.get_current_user)
):
    try:
        get_profile(current_user.user_id, profile_id)
        item = get_media_item(current_user.user_id, profile_id, item_id)
    except RuntimeError as e:
        raise HTTPException(status_code=404, detail=str(e))
    mime, _ = mimetypes.guess_type(str(item["path"]))
    return FileResponse(
        path=str(item["path"]),
        media_type=mime or "application/octet-stream",
        # Per-user private media served through Cloudflare's proxy — without
        # this, the edge can cache it by path/extension (see the animate
        # endpoint fix in docs/connect-oracle-cloudflare-servers.md's
        # troubleshooting section for exactly this failure mode).
        headers={"Cache-Control": "private, no-store"},
    )
