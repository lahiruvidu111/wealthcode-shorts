"""Voiceover with Google Cloud Text-to-Speech (Chirp 3 HD voices).

Each scene is synthesized on its own, so scene boundaries in the timeline are
exact (no guessing from pauses). Inside a scene, word times come from the same
pause/punctuation alignment used for hand-made voices.

Spec:
  "voice": {"google": {"name": "en-US-Chirp3-HD-Charon",   # any Chirp 3 HD voice
                       "rate": 1.05,                        # optional speaking rate
                       "gap": 0.18}}                        # silence between scenes (s)

Needs an API key restricted to the Cloud Text-to-Speech API (GOOGLE_TTS_API_KEY).
Standard library only, plus ffmpeg/ffprobe for silence detection and mp3 encoding.
"""
from __future__ import annotations

import base64
import io
import json
import os
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
import wave

from . import timing

URL = "https://texttospeech.googleapis.com/v1/text:synthesize"
DEFAULT_VOICE = "en-US-Chirp3-HD-Charon"
SAMPLE_RATE = 24000


class TTSError(RuntimeError):
    pass


def _post(url, headers, body, timeout=120):
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read())
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"error": {"message": raw[:300].decode("utf-8", "replace")}}


def voice_config(spec):
    g = dict(spec.voice.get("google") or {})
    name = g.get("name") or DEFAULT_VOICE
    lang = g.get("language") or "-".join(name.split("-")[:2])
    pace = (spec.voice.get("pace") or g.get("pace") or "").strip().lower()
    return {"name": name, "language": lang, "rate": g.get("rate"), "gap": float(g.get("gap", 0.18)), "pace": pace}


# "fast" pace (spec voice.pace): the measured style of viral story Shorts - ~3.7 words/s, almost no pauses.
FAST_MAX_PAUSE = 0.12   # pauses inside a scene are cut to at most this
FAST_SCENE_GAP = 0.10   # gap between scenes
FAST_TARGET_WPS = 3.0   # then the whole voice is sped up (pitch kept) towards this many words per second
FAST_MAX_TEMPO = 1.35   # ...but never more than this, so it still sounds natural


def tighten(frames, bpf, rate, local, max_pause):
    """Cut every pause between speech intervals down to max_pause. Returns (frames, new intervals)."""
    out, new, t = [], [], 0.0
    prev_end = None
    for x, y in local:
        if prev_end is not None:
            gap = min(x - prev_end, max_pause)
            out.append(frames[int(prev_end * rate) * bpf:int((prev_end + gap) * rate) * bpf])
            t += gap
        seg = frames[int(x * rate) * bpf:int(y * rate) * bpf]
        out.append(seg)
        new.append((t, t + len(seg) / bpf / rate))
        t = new[-1][1]
        prev_end = y
    tail = frames[int(prev_end * rate) * bpf:] if prev_end is not None else b""  # the short trimmed tail
    out.append(tail[:int(0.08 * rate) * bpf])
    return b"".join(out), new


def tempo_for(words, seconds, target=FAST_TARGET_WPS, cap=FAST_MAX_TEMPO):
    if seconds <= 0 or words <= 0:
        return 1.0
    return round(max(1.0, min(cap, target / (words / seconds))), 3)


def synthesize(text, api_key, cfg, _post=_post, retries=3):
    """One request -> WAV bytes (16-bit mono)."""
    audio = {"audioEncoding": "LINEAR16", "sampleRateHertz": SAMPLE_RATE}
    if cfg.get("rate") and abs(float(cfg["rate"]) - 1.0) > 1e-6:
        audio["speakingRate"] = float(cfg["rate"])
    body = {"input": {"text": text}, "voice": {"languageCode": cfg["language"], "name": cfg["name"]},
            "audioConfig": audio}
    headers = {"X-Goog-Api-Key": api_key, "Content-Type": "application/json"}
    for attempt in range(retries + 1):
        status, data = _post(URL, headers, body)
        if status == 200 and data.get("audioContent"):
            return base64.b64decode(data["audioContent"])
        msg = (data.get("error") or {}).get("message", str(data))[:400]
        if status in (429, 500, 502, 503, 504) and attempt < retries:
            time.sleep(2 * (attempt + 1))
            continue
        hint = ""
        if status == 403 and "billing" in msg.lower():
            hint = " (billing must be enabled on the Google Cloud project)"
        elif status == 403:
            hint = " (check the Text-to-Speech API is enabled and the key is allowed to use it)"
        elif status in (400, 401) and "api key" in msg.lower():
            hint = " (the GOOGLE_TTS_API_KEY secret looks wrong)"
        raise TTSError(f"Google TTS failed ({status}): {msg}{hint}")
    raise TTSError("Google TTS failed after retries")


def _read_wav(data: bytes):
    with wave.open(io.BytesIO(data)) as w:
        if w.getsampwidth() != 2:
            raise TTSError("unexpected audio format from Google TTS")
        return w.getnchannels(), w.getframerate(), w.readframes(w.getnframes())


def _write_wav(path, ch, rate, frames):
    with wave.open(path, "wb") as w:
        w.setnchannels(ch)
        w.setsampwidth(2)
        w.setframerate(rate)
        w.writeframes(frames)


def google_tts(spec, api_key: str, out_mp3: str, _post=_post, _intervals=None, synth=None,
               source=None) -> timing.Timeline:
    """Generate the voice scene by scene, write out_mp3, return the timeline.

    `_intervals(path) -> (speech_intervals, duration)` can be injected by tests.
    """
    if not api_key and synth is None:
        raise TTSError("GOOGLE_TTS_API_KEY is not set")
    intervals_of = _intervals or timing.speech_intervals
    cfg = voice_config(spec)
    text = spec.full_script
    n = len(text)
    starts, ends = [0.0] * n, [0.0] * n
    pieces, fmt, t = [], None, 0.0
    pad_in, pad_out = 0.04, 0.10

    with tempfile.TemporaryDirectory() as tmp:
        for i, ((a, b), scene) in enumerate(zip(spec.scene_char_ranges(), spec.scenes)):
            say = scene.say.strip()
            wav = synth(say) if synth else synthesize(say, api_key, cfg, _post=_post)
            ch, rate, frames = _read_wav(wav)
            if fmt is None:
                fmt = (ch, rate)
            elif fmt != (ch, rate):
                raise TTSError("Google TTS returned clips in different formats")
            bpf = 2 * ch  # bytes per frame
            raw_path = os.path.join(tmp, f"s{i}.wav")
            _write_wav(raw_path, ch, rate, frames)
            ivs, dur = intervals_of(raw_path)
            if not ivs:
                raise TTSError(f"scene {i}: no speech in the generated audio")
            # trim the clip's own leading/trailing silence
            c0 = max(0.0, ivs[0][0] - pad_in)
            c1 = min(dur, ivs[-1][1] + pad_out)
            f0, f1 = int(c0 * rate), int(c1 * rate)
            clip = frames[f0 * bpf:f1 * bpf]
            fast = cfg.get("pace") == "fast"
            local = [(max(0.0, x - c0), min(c1, y) - c0) for x, y in ivs if y > c0 and x < c1]
            if fast:
                clip, local = tighten(clip, bpf, rate, local, FAST_MAX_PAUSE)
            if i > 0:
                gap = int((FAST_SCENE_GAP if fast else cfg["gap"]) * rate)
                pieces.append(b"\x00" * gap * bpf)
                t += gap / rate
            s_st, s_en = timing.align_to_intervals(say, local)
            for k in range(len(say)):
                starts[a + k] = t + s_st[k]
                ends[a + k] = t + s_en[k]
            if b < n:  # the joining space takes the scene's end time
                starts[b] = ends[b] = t + s_en[-1]
            pieces.append(clip)
            t += len(clip) / bpf / rate

        wav_path = os.path.join(tmp, "voice.wav")
        _write_wav(wav_path, fmt[0], fmt[1], b"".join(pieces))
        tempo = tempo_for(len(text.split()), t) if cfg.get("pace") == "fast" else 1.0
        if tempo > 1.0:  # speed up, keeping the pitch; every word time scales with it
            fast_path = os.path.join(tmp, "voice_fast.wav")
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav_path, "-af", f"atempo={tempo}",
                            "-ar", str(fmt[1]), "-ac", str(fmt[0]), fast_path], check=True)
            wav_path = fast_path
            starts = [x / tempo for x in starts]
            ends = [x / tempo for x in ends]
            t /= tempo
        if out_mp3.lower().endswith(".wav"):
            os.replace(wav_path, out_mp3)
        else:
            subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", wav_path, "-c:a", "libmp3lame",
                            "-b:a", "192k", out_mp3], check=True)

    words = timing._words_from_char_times(text, starts, ends)
    return timing.Timeline(spec, words, t, source or f"google-tts:{cfg['name']}")
