"""
backend/tests/test_platform_api.py — End-to-end integration tests of the
platform feature through FastAPI's actual request/response cycle:
/estimate-cost reflects the selected platform's resolution, POST /runs
accepts a platform and rejects an unknown one, and a started run's saved
video_config round-trips correctly including the new seconds-based fields.

Follows the same TestClient + monkeypatch pattern as
test_auth_integration.py.
"""

import json

from fastapi.testclient import TestClient

import auth
import settings as settings_module
import tasks


def _client(monkeypatch, tmp_path, admin_email="admin@gmail.com"):
    monkeypatch.setattr(tasks, "BASE_DIR", tmp_path)
    monkeypatch.setattr(tasks, "DATA_DIR", tmp_path)
    monkeypatch.setattr(tasks, "WORKSPACE_ROOT", tmp_path / "workspace")
    admins_file = tmp_path / "admins.conf"
    admins_file.write_text(admin_email + "\n")
    monkeypatch.setattr(auth, "ADMINS_FILE", admins_file)
    monkeypatch.setattr(auth, "SESSIONS_FILE", tmp_path / "sessions.json")
    monkeypatch.setattr(settings_module, "SETTINGS_FILE", tmp_path / "settings.json")
    settings_module.save({"MOCK_AI": True})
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
# GET /tasks/estimate-cost
# ─────────────────────────────────────────────────────────────

def test_estimate_cost_defaults_to_youtube_resolution_when_platform_omitted(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    with_platform = client.get("/tasks/estimate-cost", params={
        "duration_min": 180, "duration_max": 360, "video_split": 25, "platform": "youtube",
    })
    without_platform = client.get("/tasks/estimate-cost", params={
        "duration_min": 180, "duration_max": 360, "video_split": 25,
    })
    assert with_platform.status_code == without_platform.status_code == 200
    assert with_platform.json() == without_platform.json()


def test_estimate_cost_differs_by_platform_resolution(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    tiktok = client.get("/tasks/estimate-cost", params={
        "duration_min": 15, "duration_max": 30, "video_split": 60, "platform": "tiktok",
    }).json()
    # Same raw numbers, but interpreted as a (much shorter) run, at a
    # different (1080p vs 720p) resolution — should not coincidentally match.
    youtube = client.get("/tasks/estimate-cost", params={
        "duration_min": 15, "duration_max": 30, "video_split": 60, "platform": "youtube",
    }).json()
    assert tiktok != youtube
    assert tiktok["min_cost"] > youtube["min_cost"]  # 1080p rate + shorter-but-still-proportional cost


# ─────────────────────────────────────────────────────────────
# POST /tasks/runs
# ─────────────────────────────────────────────────────────────

def test_start_run_with_valid_platform_persists_video_config(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "user@gmail.com")

    resp = client.post("/tasks/runs", json={
        "domain": "political",
        "fresh": True,
        "preview_only": True,
        "video_config": {
            "platform": "tiktok",
            "duration_min_seconds": 15,
            "duration_max_seconds": 30,
            "video_split_percent": 60,
        },
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()

    ws = tmp_path / "workspace" / "user" / "political" / body["run_id"]
    state = json.loads((ws / "pipeline_state.json").read_text())
    assert state["video_config"] == {
        "platform": "tiktok",
        "duration_min_seconds": 15,
        "duration_max_seconds": 30,
        "video_split_percent": 60,
    }


def test_start_run_rejects_unknown_platform(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "user@gmail.com")

    resp = client.post("/tasks/runs", json={
        "domain": "political",
        "fresh": True,
        "preview_only": True,
        "video_config": {
            "platform": "not_a_real_platform",
            "duration_min_seconds": 15,
            "duration_max_seconds": 30,
            "video_split_percent": 60,
        },
    })
    assert resp.status_code == 400
    assert "not_a_real_platform" in resp.json()["detail"]


def test_start_run_without_video_config_still_works(monkeypatch, tmp_path):
    # Back-compat / defensive: video_config is Optional on StartRunRequest.
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "user@gmail.com")

    resp = client.post("/tasks/runs", json={"domain": "political", "fresh": True, "preview_only": True})
    assert resp.status_code == 200, resp.text

    ws = tmp_path / "workspace" / "user" / "political" / resp.json()["run_id"]
    state = json.loads((ws / "pipeline_state.json").read_text())
    assert state["video_config"] is None
    # _normalize_video_config reading it back resolves to today's defaults.
    assert tasks._normalize_video_config(state["video_config"])["platform"] == "youtube"


def test_start_run_rejects_unknown_domain_before_validating_platform(monkeypatch, tmp_path):
    # Domain validation already existed; platform validation shouldn't
    # short-circuit or otherwise interfere with it.
    client = _client(monkeypatch, tmp_path)
    _sign_in(client, monkeypatch, "user@gmail.com")

    resp = client.post("/tasks/runs", json={
        "domain": "not_a_real_domain",
        "fresh": True,
        "preview_only": True,
        "video_config": {
            "platform": "youtube",
            "duration_min_seconds": 180,
            "duration_max_seconds": 360,
            "video_split_percent": 25,
        },
    })
    assert resp.status_code == 400
    assert "not_a_real_domain" in resp.json()["detail"]
