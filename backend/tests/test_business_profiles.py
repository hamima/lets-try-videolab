"""
backend/tests/test_business_profiles.py — Regression tests for Business
Profile CRUD and the per-profile media repository (backend/profiles.py).

Storage lives under WORKSPACE_ROOT/<user_id>/profiles/<profile_id>/, a
sibling of that user's existing <domain>/<run_id>/ run folders rather than a
second top-level tree — see docs/business-profiles-plan.md for why.
"""

import json

import pytest
from fastapi.testclient import TestClient

import auth
import profiles as profiles_module
import settings as settings_module
import tasks


def _client(monkeypatch, tmp_path):
    monkeypatch.setattr(tasks, "BASE_DIR", tmp_path)
    monkeypatch.setattr(tasks, "DATA_DIR", tmp_path)
    monkeypatch.setattr(tasks, "WORKSPACE_ROOT", tmp_path / "workspace")
    monkeypatch.setattr(profiles_module, "DATA_DIR", tmp_path)
    monkeypatch.setattr(profiles_module, "WORKSPACE_ROOT", tmp_path / "workspace")
    monkeypatch.setattr(auth, "ADMINS_FILE", tmp_path / "admins.conf")
    monkeypatch.setattr(auth, "SESSIONS_FILE", tmp_path / "sessions.json")
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", tmp_path / "settings.json")
    auth._sessions.clear()
    return TestClient(tasks.app, base_url="https://testserver")


def _sign_in(client, monkeypatch, email):
    monkeypatch.setattr(
        auth, "verify_google_id_token",
        lambda credential: {"email": email, "email_verified": True},
    )
    resp = client.post("/tasks/auth/google", json={"credential": "fake-token"})
    assert resp.status_code == 200, resp.text
    return resp.json()


# ─────────────────────────────────────────────────────────────
# CRUD
# ─────────────────────────────────────────────────────────────

def test_create_then_get_profile_round_trips(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")

    resp = client.post("/tasks/profiles", json={
        "name": "Rosa's Bakery",
        "address": "12 Main St",
        "website": "https://rosasbakery.example",
        "google_maps_url": "https://maps.example/rosas",
        "description": "A cozy neighborhood bakery known for sourdough.",
        "industry": "bakery",
    })
    assert resp.status_code == 200, resp.text
    created = resp.json()
    assert created["name"] == "Rosa's Bakery"
    assert created["id"]

    get_resp = client.get(f"/tasks/profiles/{created['id']}")
    assert get_resp.status_code == 200
    assert get_resp.json() == created


def test_profile_is_stored_under_the_users_workspace_root(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    user = _sign_in(client, monkeypatch, "owner@gmail.com")

    resp = client.post("/tasks/profiles", json={"name": "Rosa's Bakery"})
    profile_id = resp.json()["id"]

    expected = tmp_path / "workspace" / user["user_id"] / "profiles" / profile_id / "profile.json"
    assert expected.exists()
    assert json.loads(expected.read_text())["name"] == "Rosa's Bakery"


def test_create_requires_non_blank_name(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")

    resp = client.post("/tasks/profiles", json={"name": "   "})
    assert resp.status_code == 400


def test_list_profiles_returns_only_current_users_profiles(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    client.post("/tasks/profiles", json={"name": "Rosa's Bakery"})
    client.post("/tasks/auth/logout")

    _sign_in(client, monkeypatch, "other@gmail.com")
    client.post("/tasks/profiles", json={"name": "Other Business"})

    listing = client.get("/tasks/profiles").json()
    assert [p["name"] for p in listing] == ["Other Business"]


def test_update_profile_patches_only_given_fields(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = client.post("/tasks/profiles", json={"name": "Rosa's Bakery", "industry": "bakery"}).json()["id"]

    resp = client.put(f"/tasks/profiles/{profile_id}", json={"website": "https://rosas.example"})
    assert resp.status_code == 200, resp.text
    updated = resp.json()
    assert updated["website"] == "https://rosas.example"
    assert updated["industry"] == "bakery"  # untouched field preserved


def test_update_rejects_blanking_out_the_name(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = client.post("/tasks/profiles", json={"name": "Rosa's Bakery"}).json()["id"]

    resp = client.put(f"/tasks/profiles/{profile_id}", json={"name": "   "})
    assert resp.status_code == 400


def test_delete_profile_removes_it(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = client.post("/tasks/profiles", json={"name": "Rosa's Bakery"}).json()["id"]

    resp = client.delete(f"/tasks/profiles/{profile_id}")
    assert resp.status_code == 200

    assert client.get(f"/tasks/profiles/{profile_id}").status_code == 404


# ─────────────────────────────────────────────────────────────
# Ownership isolation — a user can't read/write another user's profile
# ─────────────────────────────────────────────────────────────

def test_cannot_read_another_users_profile_via_guessed_id(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = client.post("/tasks/profiles", json={"name": "Rosa's Bakery"}).json()["id"]
    client.post("/tasks/auth/logout")

    _sign_in(client, monkeypatch, "attacker@gmail.com")
    assert client.get(f"/tasks/profiles/{profile_id}").status_code == 404
    assert client.put(f"/tasks/profiles/{profile_id}", json={"name": "Hijacked"}).status_code == 404
    assert client.delete(f"/tasks/profiles/{profile_id}").status_code == 404


# ─────────────────────────────────────────────────────────────
# Media repository
# ─────────────────────────────────────────────────────────────

@pytest.fixture(autouse=True)
def stub_captioning(monkeypatch):
    """Most tests don't care about real Gemini vision calls — stub a fixed
    caption so upload tests are deterministic and don't depend on whatever
    AI dependency happens to be installed in this environment."""
    monkeypatch.setattr(profiles_module, "_caption_image", lambda path: "a fixed test caption")


def test_upload_image_gets_captioned_and_listed(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = client.post("/tasks/profiles", json={"name": "Rosa's Bakery"}).json()["id"]

    resp = client.post(
        f"/tasks/profiles/{profile_id}/media",
        files={"file": ("storefront.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    )
    assert resp.status_code == 200, resp.text
    item = resp.json()
    assert item["kind"] == "image"
    assert item["caption"] == "a fixed test caption"
    assert item["url"] == f"/tasks/profiles/{profile_id}/media/{item['id']}/file"

    listing = client.get(f"/tasks/profiles/{profile_id}/media").json()
    assert len(listing) == 1
    assert listing[0]["id"] == item["id"]


def test_upload_video_is_stored_without_a_caption(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = client.post("/tasks/profiles", json={"name": "Rosa's Bakery"}).json()["id"]

    resp = client.post(
        f"/tasks/profiles/{profile_id}/media",
        files={"file": ("walkthrough.mp4", b"fake-mp4-bytes", "video/mp4")},
    )
    assert resp.status_code == 200, resp.text
    item = resp.json()
    assert item["kind"] == "video"
    assert item["caption"] is None


def test_upload_rejects_unsupported_content_type(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = client.post("/tasks/profiles", json={"name": "Rosa's Bakery"}).json()["id"]

    resp = client.post(
        f"/tasks/profiles/{profile_id}/media",
        files={"file": ("notes.txt", b"hello", "text/plain")},
    )
    assert resp.status_code == 400


def test_upload_to_nonexistent_profile_404s(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")

    resp = client.post(
        "/tasks/profiles/does-not-exist/media",
        files={"file": ("storefront.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    )
    assert resp.status_code == 404


def test_caption_image_degrades_gracefully_without_the_ai_dependency(monkeypatch, tmp_path):
    """_caption_image must never raise — a captioning failure (missing
    dependency, bad API key, network error, ...) must not block the upload
    itself. This exercises the real function (no stub), relying on whatever
    this environment actually has installed."""
    image_path = tmp_path / "test.jpg"
    image_path.write_bytes(b"not a real image")
    monkeypatch.undo()  # drop the autouse stub for this one test
    result = profiles_module._caption_image(image_path)
    assert result is None or isinstance(result, str)


def test_delete_media_item_removes_it_from_listing(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = client.post("/tasks/profiles", json={"name": "Rosa's Bakery"}).json()["id"]
    item_id = client.post(
        f"/tasks/profiles/{profile_id}/media",
        files={"file": ("storefront.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    ).json()["id"]

    resp = client.delete(f"/tasks/profiles/{profile_id}/media/{item_id}")
    assert resp.status_code == 200

    assert client.get(f"/tasks/profiles/{profile_id}/media").json() == []
    assert client.get(f"/tasks/profiles/{profile_id}/media/{item_id}/file").status_code == 404


def test_serve_media_file_returns_bytes_and_no_store_cache_header(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = client.post("/tasks/profiles", json={"name": "Rosa's Bakery"}).json()["id"]
    item_id = client.post(
        f"/tasks/profiles/{profile_id}/media",
        files={"file": ("storefront.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    ).json()["id"]

    resp = client.get(f"/tasks/profiles/{profile_id}/media/{item_id}/file")
    assert resp.status_code == 200
    assert resp.content == b"fake-jpeg-bytes"
    assert resp.headers["cache-control"] == "private, no-store"


def test_cannot_list_or_fetch_another_users_media(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = client.post("/tasks/profiles", json={"name": "Rosa's Bakery"}).json()["id"]
    item_id = client.post(
        f"/tasks/profiles/{profile_id}/media",
        files={"file": ("storefront.jpg", b"fake-jpeg-bytes", "image/jpeg")},
    ).json()["id"]
    client.post("/tasks/auth/logout")

    _sign_in(client, monkeypatch, "attacker@gmail.com")
    assert client.get(f"/tasks/profiles/{profile_id}/media").status_code == 404
    assert client.get(f"/tasks/profiles/{profile_id}/media/{item_id}/file").status_code == 404
