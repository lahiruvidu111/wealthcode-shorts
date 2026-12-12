import base64
import io
import json
import math
import os
import shutil
import struct
import wave

import pytest

from wcs import spec as specmod, tts_google

pytestmark = pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg needed")
RATE = 24000


def tone_wav(phrases, lead=0.25, tail=0.35, pause=0.3, cps=14.0):
    """Fake 'speech': one tone burst per phrase, sized by its characters."""
    frames = bytearray()

    def silence(sec):
        frames.extend(b"\x00\x00" * int(sec * RATE))

    silence(lead)
    for k, ph in enumerate(phrases):
        if k:
            silence(pause)
        for i in range(int(len(ph) / cps * RATE)):
            frames.extend(struct.pack("<h", int(8000 * math.sin(2 * math.pi * 220 * i / RATE))))
    silence(tail)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1), w.setsampwidth(2), w.setframerate(RATE), w.writeframes(bytes(frames))
    return buf.getvalue()


SPEC = {
    "id": "t", "theme": "paper",
    "voice": {"google": {"name": "en-US-Chirp3-HD-Kore", "rate": 1.1, "gap": 0.2}},
    "scenes": [
        {"type": "statement", "say": "Shampoo is cheap, snacks are cheap.", "params": {"rows": []}},
        {"type": "cta", "say": "But the total is not. Comment below.", "params": {"line1": "a", "line2": "b"}},
    ],
}


class FakeTTS:
    def __init__(self):
        self.bodies = []

    def __call__(self, url, headers, body):
        assert url == tts_google.URL and headers["X-Goog-Api-Key"] == "KEY"
        self.bodies.append(body)
        text = body["input"]["text"]
        phrases = [p.strip() for p in text.replace(",", ".").split(".") if p.strip()]
        return 200, {"audioContent": base64.b64encode(tone_wav(phrases)).decode()}


def test_scene_by_scene_voice_and_exact_scene_starts(tmp_path):
    sp = specmod.load(SPEC)
    fake = FakeTTS()
    out = str(tmp_path / "voice.mp3")
    tl = tts_google.google_tts(sp, "KEY", out, _post=fake)
    assert os.path.getsize(out) > 1000
    # one request per scene, with the voice and rate from the spec
    assert [b["input"]["text"] for b in fake.bodies] == [s.say for s in sp.scenes]
    assert fake.bodies[0]["voice"] == {"languageCode": "en-US", "name": "en-US-Chirp3-HD-Kore"}
    assert fake.bodies[0]["audioConfig"]["speakingRate"] == 1.1
    # scene 1 clip: lead trimmed to 0.04 s; speech ends, then pad 0.10 + gap 0.20
    s0 = "Shampoo is cheap, snacks are cheap."
    clip0 = 0.04 + len("Shampoo is cheap") / 14 + 0.3 + len("snacks are cheap") / 14 + 0.10
    second_start = clip0 + 0.2 + 0.04
    w = {x.text: x for x in tl.words}
    assert abs(tl.words[0].start - 0.04) < 0.06
    assert abs(w["But"].start - second_start) < 0.06
    assert abs(w["snacks"].start - (0.04 + len("Shampoo is cheap") / 14 + 0.3)) < 0.08
    assert abs(w["Comment"].start - (second_start + len("But the total is not") / 14 + 0.3)) < 0.08
    assert abs(tl.speech_end - (clip0 + 0.2 + 0.04 + (len("But the total is not") + len("Comment below")) / 14
                                + 0.3 + 0.10)) < 0.06
    assert tl.source == "google-tts:en-US-Chirp3-HD-Kore"


def test_default_voice_and_no_rate_when_unset(tmp_path):
    d = json.loads(json.dumps(SPEC))
    d["voice"] = {}
    fake = FakeTTS()
    tts_google.google_tts(specmod.load(d), "KEY", str(tmp_path / "v.mp3"), _post=fake)
    assert fake.bodies[0]["voice"]["name"] == tts_google.DEFAULT_VOICE
    assert "speakingRate" not in fake.bodies[0]["audioConfig"]


def test_billing_error_is_explained(tmp_path):
    def fail(url, headers, body):
        return 403, {"error": {"message": "This API method requires billing to be enabled."}}
    with pytest.raises(tts_google.TTSError, match="billing must be enabled"):
        tts_google.google_tts(specmod.load(SPEC), "KEY", str(tmp_path / "v.mp3"), _post=fail)


def test_missing_key():
    with pytest.raises(tts_google.TTSError):
        tts_google.google_tts(specmod.load(SPEC), "", "x.mp3")


def test_fast_pace_cuts_pauses_and_speeds_up(tmp_path):
    slow = {**SPEC, "voice": {"google": {"name": "en-US-Chirp3-HD-Kore", "gap": 0.25}}}
    fast = {**SPEC, "voice": {"pace": "fast", "google": {"name": "en-US-Chirp3-HD-Kore", "gap": 0.25}}}

    def synth(say):  # long pauses between phrases, slow speech
        phrases = [p.strip() for p in say.replace(",", ".").split(".") if p.strip()]
        return tone_wav(phrases, pause=0.7, cps=8.0)

    a = tts_google.google_tts(specmod.load(slow), "", str(tmp_path / "a.wav"), synth=synth)
    b = tts_google.google_tts(specmod.load(fast), "", str(tmp_path / "b.wav"), synth=synth)
    assert b.speech_end < a.speech_end * 0.75
    words = len(specmod.load(fast).full_script.split())
    assert words / b.speech_end > words / a.speech_end * 1.3
    starts = [w.start for w in b.words]
    assert starts == sorted(starts) and b.words[-1].end <= b.speech_end + 1e-6
    import subprocess
    dur = float(subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0",
                                str(tmp_path / "b.wav")], capture_output=True, text=True).stdout)
    assert abs(dur - b.speech_end) < 0.08  # the audio and the word times agree after the speed-up


def test_tempo_is_gentle():
    assert tts_google.tempo_for(75, 25) == 1.0          # already 3 words/s
    assert tts_google.tempo_for(75, 37) == 1.35         # capped
    assert 1.0 < tts_google.tempo_for(75, 28) < 1.35
