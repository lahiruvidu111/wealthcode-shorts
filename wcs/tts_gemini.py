"""Gemini text-to-speech (expressive voice), used scene by scene through tts_google.google_tts(synth=...).

Same Gemini API key as the writer. The API returns raw 16-bit PCM; it is wrapped as WAV here so the rest of
the voice code (silence trimming, word alignment, joining) is shared with Google Cloud TTS. Anything odd
(an error, no audio, a clip far longer than the words need - e.g. the style note read out loud) raises
TTSError, and the caller falls back to Google Cloud TTS.
"""
from __future__ import annotations

import base64
import io
import re
import time
import wave

from .tts_google import TTSError, _post

URL = "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
MODEL = "gemini-3.8-flash-tts"
VOICE = "Charon"
STYLE = "Say in an upbeat, confident voice"  # short, like Google's examples ("Say cheerfully: ..."), so it isn't read out
MAX_SEC_PER_WORD = 0.75  # a normal read is ~0.3-0.45 s per word


def config(model=None, voice=None, style=None):
    return {"model": model or MODEL, "voice": voice or VOICE, "style": style or STYLE}


def _wav(pcm: bytes, rate: int) -> bytes:
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(pcm)
    return buf.getvalue()


def synthesize(text, api_key, cfg, _post=_post, retries=2, sleep=time.sleep):
    """One scene -> WAV bytes (16-bit mono). If the styled request comes back far too long (the style note was
    read out), it is asked once more with the plain words only."""
    try:
        return _synth(f"{cfg['style']}: {text}" if cfg.get("style") else text, text, api_key, cfg, _post, retries, sleep)
    except TTSError as e:
        if not cfg.get("style") or "read extra text" not in str(e):
            raise
        return _synth(text, text, api_key, cfg, _post, retries, sleep)


def _synth(prompt, text, api_key, cfg, _post, retries, sleep):
    body = {"contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": {"responseModalities": ["AUDIO"],
                                 "speechConfig": {"voiceConfig": {"prebuiltVoiceConfig": {"voiceName": cfg["voice"]}}}}}
    url = URL.format(model=cfg["model"])
    last = None
    for attempt in range(retries + 1):
        status, data = _post(url, {"Content-Type": "application/json", "x-goog-api-key": api_key}, body)
        if status == 200:
            break
        last = f"{status}: {str((data or {}).get('error', {}).get('message', data))[:200]}"
        if status not in (429, 500, 503) or attempt == retries:
            raise TTSError(f"Gemini TTS failed ({last})")
        sleep(3 * (attempt + 1))
    parts = (((data.get("candidates") or [{}])[0].get("content") or {}).get("parts")) or []
    inline = next((p.get("inlineData") or p.get("inline_data") for p in parts
                   if p.get("inlineData") or p.get("inline_data")), None)
    if not inline or not inline.get("data"):
        raise TTSError("Gemini TTS returned no audio")
    mime = inline.get("mimeType") or inline.get("mime_type") or ""
    m = re.search(r"rate=(\d+)", mime)
    rate = int(m.group(1)) if m else 24000
    pcm = base64.b64decode(inline["data"])
    seconds = len(pcm) / 2 / rate
    words = max(1, len(text.split()))
    if seconds > max(4.0, words * MAX_SEC_PER_WORD):
        raise TTSError(f"Gemini TTS clip is {seconds:.1f}s for {words} words - probably read extra text")
    return _wav(pcm, rate)
