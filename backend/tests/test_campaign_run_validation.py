"""
backend/tests/test_campaign_run_validation.py — Regression tests for the
Generate flow's Campaign tab: POST /tasks/runs with domain="business_campaign"
requires a valid profile_id + purpose and a short-form platform, and
snapshots the resolved Business Profile + purpose into the new run's
pipeline_state.json. A Business Profile may also be optionally attached to a
classic (non-campaign) domain run without a purpose.
"""

import json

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
    # ENABLE_FULL_PIPELINE defaults to false, so a valid POST /runs just
    # provisions the workspace and returns — no background thread/real AI
    # calls to worry about in these tests.
    monkeypatch.setattr(tasks, "ENABLE_FULL_PIPELINE", lambda: False)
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


def _create_profile(client) -> str:
    resp = client.post("/tasks/profiles", json={"name": "Rosa's Bakery", "industry": "bakery"})
    assert resp.status_code == 200, resp.text
    return resp.json()["id"]


def test_campaign_domain_is_registered():
    assert tasks.CAMPAIGN_DOMAIN in tasks.SUPPORTED_DOMAINS
    assert tasks.CAMPAIGN_DOMAIN in tasks.DOMAIN_VOICE_MAP


def test_campaign_run_requires_profile_id(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")

    resp = client.post("/tasks/runs", json={
        "domain": "business_campaign", "fresh": True,
        "purpose": "Black Friday 40% off sale",
        "video_config": {
            "platform": "tiktok", "duration_min_seconds": 15, "duration_max_seconds": 30,
            "video_split_percent": 60,
        },
    })
    assert resp.status_code == 400
    assert "profile_id" in resp.json()["detail"]


def test_campaign_run_requires_nonblank_purpose(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = _create_profile(client)

    resp = client.post("/tasks/runs", json={
        "domain": "business_campaign", "fresh": True,
        "profile_id": profile_id, "purpose": "   ",
        "video_config": {
            "platform": "tiktok", "duration_min_seconds": 15, "duration_max_seconds": 30,
            "video_split_percent": 60,
        },
    })
    assert resp.status_code == 400
    assert "purpose" in resp.json()["detail"]


def test_campaign_run_rejects_long_form_platform(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = _create_profile(client)

    resp = client.post("/tasks/runs", json={
        "domain": "business_campaign", "fresh": True,
        "profile_id": profile_id, "purpose": "Grand opening",
        "video_config": {
            "platform": "youtube", "duration_min_seconds": 180, "duration_max_seconds": 360,
            "video_split_percent": 25,
        },
    })
    assert resp.status_code == 400
    assert "short-form" in resp.json()["detail"]


def test_campaign_run_rejects_unknown_profile(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "owner@gmail.com")

    resp = client.post("/tasks/runs", json={
        "domain": "business_campaign", "fresh": True,
        "profile_id": "does-not-exist", "purpose": "Grand opening",
        "video_config": {
            "platform": "tiktok", "duration_min_seconds": 15, "duration_max_seconds": 30,
            "video_split_percent": 60,
        },
    })
    assert resp.status_code == 404


def test_valid_campaign_run_snapshots_profile_and_purpose(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    user = _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = _create_profile(client)

    resp = client.post("/tasks/runs", json={
        "domain": "business_campaign", "fresh": True,
        "profile_id": profile_id, "purpose": "Black Friday 40% off sale",
        "video_config": {
            "platform": "tiktok", "duration_min_seconds": 15, "duration_max_seconds": 30,
            "video_split_percent": 60,
        },
    })
    assert resp.status_code == 200, resp.text
    run_id = resp.json()["run_id"]

    ws = tmp_path / "workspace" / user["user_id"] / "business_campaign" / run_id
    state = json.loads((ws / "pipeline_state.json").read_text())
    assert state["profile_id"] == profile_id
    assert state["business_profile"]["name"] == "Rosa's Bakery"
    assert state["campaign_purpose"] == "Black Friday 40% off sale"


def test_profile_can_be_optionally_attached_to_a_classic_domain_run(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    user = _sign_in(client, monkeypatch, "owner@gmail.com")
    profile_id = _create_profile(client)

    resp = client.post("/tasks/runs", json={"domain": "political", "fresh": True, "profile_id": profile_id})
    assert resp.status_code == 200, resp.text
    run_id = resp.json()["run_id"]

    ws = tmp_path / "workspace" / user["user_id"] / "political" / run_id
    state = json.loads((ws / "pipeline_state.json").read_text())
    assert state["profile_id"] == profile_id
    assert "campaign_purpose" not in state  # no purpose given, nothing to snapshot


def test_classic_domain_run_without_a_profile_is_unaffected(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    user = _sign_in(client, monkeypatch, "owner@gmail.com")

    resp = client.post("/tasks/runs", json={"domain": "political", "fresh": True})
    assert resp.status_code == 200, resp.text
    run_id = resp.json()["run_id"]

    ws = tmp_path / "workspace" / user["user_id"] / "political" / run_id
    state = json.loads((ws / "pipeline_state.json").read_text())
    assert "profile_id" not in state
    assert "business_profile" not in state
