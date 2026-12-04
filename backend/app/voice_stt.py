"""Speech-to-text for voice mode: Groq Whisper, with the same GROQ_API_KEY as the chat models.

The browser's own speech recognition only works in some browsers, and fails silently in the rest, so the
site records each utterance and sends it here. Nothing is stored: the audio goes to Groq and is dropped.
"""
from __future__ import annotations

import os

import httpx
from dotenv import dotenv_values

from app.config import REPO_ROOT, Settings
from app.text.spoken import tidy_spoken

URL = "https://api.groq.com/openai/v1/audio/transcriptions"
MAX_AUDIO_BYTES = 1_000_000            # about 30 s of 16 kHz mono WAV
VOCABULARY = "NimbusDesk support call. Pro plan, Enterprise plan, invoice INV-10001, refund."


class SttUnavailable(Exception):
    """No key, rate limited or the provider failed: the browser falls back to its own recognition."""


def _speech_only(body: dict) -> str:
    """Whisper invents words on silence or noise; drop segments it is itself unsure contain speech."""
    segments = body.get("segments")
    if segments is None:
        return str(body.get("text", ""))
    kept = [s["text"] for s in segments
            if not (s.get("no_speech_prob", 0) > 0.6 and s.get("avg_logprob", 0) < -0.7)]
    return "".join(kept)


class Transcriber:
    def __init__(self, settings: Settings, client: httpx.AsyncClient | None = None,
                 api_key: str | None = None) -> None:
        key = api_key or os.environ.get("GROQ_API_KEY") or dotenv_values(REPO_ROOT / ".env").get("GROQ_API_KEY")
        self._key = key if settings.llm_mode == "live" else None
        self._model = settings.stt_model
        self._client = client

    @property
    def available(self) -> bool:
        return bool(self._key)

    async def transcribe(self, wav: bytes) -> str:
        if not self._key:
            raise SttUnavailable("not_configured")
        client = self._client or httpx.AsyncClient(timeout=10.0)
        try:
            res = await client.post(
                URL, headers={"Authorization": f"Bearer {self._key}"},
                files={"file": ("speech.wav", wav, "audio/wav")},
                data={"model": self._model, "response_format": "verbose_json", "language": "en",
                      "temperature": "0", "prompt": VOCABULARY})
            if res.status_code != 200:
                raise SttUnavailable(f"http_{res.status_code}")
            return tidy_spoken(_speech_only(res.json()))
        except (httpx.HTTPError, ValueError) as exc:
            raise SttUnavailable(type(exc).__name__) from exc
        finally:
            if self._client is None:
                await client.aclose()
