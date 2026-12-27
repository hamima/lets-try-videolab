"""
backend/tests/test_music_prompt_editable.py — Regression test for making
step 12 (Music Prompt) editable in the UI, the same way Research/Scene
Plan/Subtitles/Asset Plan already are.

The backend already supported this generically — STEP_CONTENT_CONFIG's
"12" entry is kind "text", and update_step_content()'s allowed-kinds list
already included "text" — the only actual gap was the frontend never
rendering an editor for plain "text" kind content (it fell through to a
read-only <pre> block). This locks in the backend contract the new
SimpleTextEditor component relies on: GET returns the current text, PUT
with {content: ...} overwrites music_prompt.txt, and the change is
immediately visible on the next GET.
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


def _seed_run_with_music_prompt(tmp_path, user: str, domain: str, run_id: str, text: str) -> None:
    ws = tmp_path / "workspace" / user / domain / run_id
    ws.mkdir(parents=True)
    (ws / "pipeline_state.json").write_text(
        json.dumps({"completed": ["12"], "failed": [], "domain": domain, "voice_id": None})
    )
    (ws / "music_prompt.txt").write_text(text)


def test_step_12_content_kind_is_text_and_editable():
    cfg = tasks.STEP_CONTENT_CONFIG["12"]
    assert cfg == {"kind": "text", "file": "music_prompt.txt"}


def test_get_then_put_music_prompt_round_trips(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    user = _sign_in(client, monkeypatch, "user@gmail.com")
    original = "Dark orchestral BBC documentary score in a Hans Zimmer political thriller style."
    _seed_run_with_music_prompt(tmp_path, user["user_id"], "political", "run-1", original)

    get_resp = client.get("/tasks/runs/political/run-1/steps/12/content")
    assert get_resp.status_code == 200, get_resp.text
    assert get_resp.json() == {"kind": "text", "content": original}

    softened = "Tense orchestral documentary score, suspenseful strings and percussion, instrumental only."
    put_resp = client.put("/tasks/runs/political/run-1/steps/12/content", json={"content": softened})
    assert put_resp.status_code == 200, put_resp.text

    ws = tmp_path / "workspace" / user["user_id"] / "political" / "run-1"
    assert (ws / "music_prompt.txt").read_text() == softened

    get_again = client.get("/tasks/runs/political/run-1/steps/12/content")
    assert get_again.json() == {"kind": "text", "content": softened}


def test_put_music_prompt_rejects_missing_content_field(monkeypatch, tmp_path):
    client = _client(monkeypatch, tmp_path)
    user = _sign_in(client, monkeypatch, "user@gmail.com")
    _seed_run_with_music_prompt(tmp_path, user["user_id"], "political", "run-1", "original")

    resp = client.put("/tasks/runs/political/run-1/steps/12/content", json={})
    assert resp.status_code == 400
