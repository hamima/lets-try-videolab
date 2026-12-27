"""
backend/tests/test_open_router_music_errors.py — Regression test for
open_router/music.py silently turning a real API error into a useless
"list index out of range" IndexError.

OpenRouter's audio-modality chat-completions endpoint returns an error
(e.g. Gemini's content filter rejecting the prompt) as a 200 OK SSE chunk
with "choices": [] and the actual reason under "error" — not as an HTTP
error status. generate_music() used to do
`event.get("choices", [{}])[0]...`, where the [{}] default only applies
when the "choices" key is *missing*, not when it's present-but-empty —
so an error chunk's empty list indexed straight into an IndexError that
hid the real message (seen in production as a Step 13 failure logged only
as "list index out of range", with the actual
"Gemini blocked the request: PROHIBITED_CONTENT" buried in an earlier log
line instead of the exception itself).
"""

import pytest

from open_router import music as or_music


class _FakeStreamResponse:
    """Minimal stand-in for requests.Response in streaming mode."""

    def __init__(self, lines: list[bytes]):
        self._lines = lines

    def iter_lines(self):
        return iter(self._lines)


def _sse(*events) -> list[bytes]:
    import json
    lines = [b"data: " + json.dumps(e).encode() for e in events]
    lines.append(b"data: [DONE]")
    return lines


def test_error_chunk_raises_with_the_real_message_not_indexerror(monkeypatch):
    # Shape actually observed from OpenRouter when Gemini's content filter
    # rejects the prompt: 200 OK, empty choices, reason under "error".
    error_event = {
        "id": "gen-1",
        "choices": [],
        "error": {
            "code": 403,
            "message": "Gemini blocked the request: PROHIBITED_CONTENT",
            "metadata": {"error_type": "content_policy_violation", "provider_code": "PROHIBITED_CONTENT"},
        },
    }
    monkeypatch.setattr(
        or_music.client, "post",
        lambda path, api_key, **kwargs: _FakeStreamResponse(_sse(error_event)),
    )

    with pytest.raises(RuntimeError, match="Gemini blocked the request: PROHIBITED_CONTENT"):
        or_music.generate_music("a blocked prompt", api_key="key")


def test_error_as_plain_string_is_also_surfaced(monkeypatch):
    error_event = {"choices": [], "error": "something went wrong"}
    monkeypatch.setattr(
        or_music.client, "post",
        lambda path, api_key, **kwargs: _FakeStreamResponse(_sse(error_event)),
    )

    with pytest.raises(RuntimeError, match="something went wrong"):
        or_music.generate_music("a prompt", api_key="key")


def test_successful_stream_still_decodes_audio(monkeypatch):
    import base64
    audio_b64 = base64.b64encode(b"fake mp3 bytes").decode()
    chunk_event = {"choices": [{"delta": {"audio": {"data": audio_b64}}}]}
    monkeypatch.setattr(
        or_music.client, "post",
        lambda path, api_key, **kwargs: _FakeStreamResponse(_sse(chunk_event)),
    )

    result = or_music.generate_music("a prompt", api_key="key")
    assert result == b"fake mp3 bytes"


def test_empty_choices_without_error_is_skipped_not_crashed(monkeypatch):
    # A keep-alive / metadata-only chunk with no choices and no error
    # shouldn't crash either — only real audio chunks should be consumed.
    no_op_event = {"choices": []}
    import base64
    audio_b64 = base64.b64encode(b"fake mp3 bytes").decode()
    audio_event = {"choices": [{"delta": {"audio": {"data": audio_b64}}}]}
    monkeypatch.setattr(
        or_music.client, "post",
        lambda path, api_key, **kwargs: _FakeStreamResponse(_sse(no_op_event, audio_event)),
    )

    result = or_music.generate_music("a prompt", api_key="key")
    assert result == b"fake mp3 bytes"


def test_no_audio_at_all_raises_no_audio_data_error(monkeypatch):
    monkeypatch.setattr(
        or_music.client, "post",
        lambda path, api_key, **kwargs: _FakeStreamResponse(_sse({"choices": [{"delta": {}}]})),
    )

    with pytest.raises(RuntimeError, match="returned no audio data"):
        or_music.generate_music("a prompt", api_key="key")
