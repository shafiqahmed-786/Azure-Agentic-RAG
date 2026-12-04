"""Azure Speech — optional STT / TTS via REST (no SDK required at runtime;
``azure-cognitiveservices-speech`` is listed as an optional dependency only).

- Disabled when AZURE_SPEECH_KEY / AZURE_SPEECH_REGION are unset:
  both functions raise ProviderNotConfigured.
- STT: single-shot recognition (WAV audio bytes -> text).
- TTS: text -> WAV audio bytes (SSML, en-US default voice).
"""
from __future__ import annotations

import time

import httpx

from app.config import get_settings
from app.services.providers import ProviderNotConfigured


def _check() -> tuple[str, str]:
    s = get_settings()
    if not s.AZURE_SPEECH_KEY or not s.AZURE_SPEECH_REGION:
        raise ProviderNotConfigured("Azure Speech not configured: set AZURE_SPEECH_KEY / AZURE_SPEECH_REGION")
    return s.AZURE_SPEECH_KEY, s.AZURE_SPEECH_REGION


def speech_to_text(audio_bytes: bytes, language: str = "en-US",
                   content_type: str = "audio/wav; codecs=audio/pcm; samplerate=16000") -> str:
    """Single-shot STT. Returns the recognised display text."""
    key, region = _check()
    s = get_settings()
    url = (f"https://{region}.stt.speech.microsoft.com/speech/recognition/"
           f"conversation/cognitiveservices/v1?language={language}")
    r = httpx.post(url, headers={"Ocp-Apim-Subscription-Key": key, "Content-Type": content_type},
                   content=audio_bytes, timeout=s.SPEECH_TIMEOUT_S)
    r.raise_for_status()
    body = r.json()
    if body.get("RecognitionStatus") not in (None, "Success"):
        raise ValueError(f"Speech recognition failed: {body.get('RecognitionStatus')}")
    return body.get("DisplayText", "")


def text_to_speech(text: str, voice: str = "en-US-AriaNeural", language: str = "en-US") -> bytes:
    """TTS. Returns WAV audio bytes."""
    key, region = _check()
    s = get_settings()
    url = f"https://{region}.tts.speech.microsoft.com/cognitiveservices/v1"
    ssml = (f"<speak version='1.0' xml:lang='{language}'>"
            f"<voice xml:lang='{language}' name='{voice}'>{text}</voice></speak>")
    r = httpx.post(url, headers={"Ocp-Apim-Subscription-Key": key,
                                 "Content-Type": "application/ssml+xml",
                                 "X-Microsoft-OutputFormat": "riff-16khz-16bit-mono-pcm"},
                   content=ssml.encode("utf-8"), timeout=s.SPEECH_TIMEOUT_S)
    r.raise_for_status()
    return r.content


def health_check() -> dict:
    s = get_settings()
    if not (s.AZURE_SPEECH_KEY and s.AZURE_SPEECH_REGION):
        return {"configured": False, "reachable": None, "latency_ms": None, "error": None}
    return {"configured": True, "reachable": None, "latency_ms": None,
            "error": None}  # no cheap probe endpoint; reachability on first call
