import base64
import io
import shutil
import wave

import pytest

from tests.test_tts_google import RATE, SPEC, tone_wav
from wcs import spec as specmod, tts_gemini, tts_google


def pcm_of(wav_bytes):
    with wave.open(io.BytesIO(wav_bytes)) as w:
        return w.readframes(w.getnframes())


class FakeGeminiTTS:
    def __init__(self, extra_seconds=0.0, status=200):
        self.bodies, self.extra, self.status = [], extra_seconds, status

    def __call__(self, url, headers, body):
        assert url == tts_gemini.URL.format(model=tts_gemini.MODEL) and headers["x-goog-api-key"] == "GKEY"
        self.bodies.append(body)
        if self.status != 200:
            return self.status, {"error": {"message": "busy"}}
        text = body["contents"][0]["parts"][0]["text"].split(":\n", 1)[1]
        phrases = [p.strip() for p in text.replace(",", ".").split(".") if p.strip()]
        pcm = pcm_of(tone_wav(phrases)) + b"\x00\x00" * int(self.extra * RATE)
        return 200, {"candidates": [{"content": {"parts": [{"inlineData": {
            "mimeType": f"audio/L16;codec=pcm;rate={RATE}", "data": base64.b64encode(pcm).decode()}}]}}]}


def test_request_asks_for_audio_with_the_voice_and_a_style_note():
    fake = FakeGeminiTTS()
    wav = tts_gemini.synthesize("Shampoo is cheap.", "GKEY", tts_gemini.config(), _post=fake)
    body = fake.bodies[0]
    assert body["generationConfig"]["responseModalities"] == ["AUDIO"]
    assert body["generationConfig"]["speechConfig"]["voiceConfig"]["prebuiltVoiceConfig"]["voiceName"] == "Charon"
    assert body["contents"][0]["parts"][0]["text"].endswith(":\nShampoo is cheap.")
    with wave.open(io.BytesIO(wav)) as w:
        assert (w.getnchannels(), w.getsampwidth(), w.getframerate()) == (1, 2, RATE)


def test_clip_far_too_long_for_its_words_is_rejected():
    with pytest.raises(tts_google.TTSError, match="read extra text"):
        tts_gemini.synthesize("Shampoo is cheap.", "GKEY", tts_gemini.config(), _post=FakeGeminiTTS(extra_seconds=8))


def test_busy_api_is_retried_then_reported():
    fake = FakeGeminiTTS(status=503)
    with pytest.raises(tts_google.TTSError, match="503"):
        tts_gemini.synthesize("Hi there.", "GKEY", tts_gemini.config(), _post=fake, sleep=lambda s: None)
    assert len(fake.bodies) == 3


@pytest.mark.skipif(not shutil.which("ffmpeg"), reason="ffmpeg needed")
def test_gemini_voice_goes_through_the_shared_alignment(tmp_path):
    sp = specmod.load(SPEC)
    fake = FakeGeminiTTS()
    cfg = tts_gemini.config()
    tl = tts_google.google_tts(sp, "", str(tmp_path / "v.wav"),
                               synth=lambda say: tts_gemini.synthesize(say, "GKEY", cfg, _post=fake),
                               source="gemini-tts:test")
    assert tl.source == "gemini-tts:test" and len(fake.bodies) == 2
    assert tl.windows[1][0] > 0 and tl.words[-1].end <= tl.speech_end + 1e-6
