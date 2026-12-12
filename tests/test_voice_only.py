import io
import json
import math
import struct
import wave

from wcs import cli, tts_gemini


def _tone_wav(words: int) -> bytes:
    rate, out = 24000, bytearray()
    out += b"\x00\x00" * int(0.2 * rate)
    for _ in range(words):
        for k in range(int(0.3 * rate)):
            out += struct.pack("<h", int(8000 * math.sin(2 * math.pi * 220 * k / rate)))
        out += b"\x00\x00" * int(0.12 * rate)
    out += b"\x00\x00" * int(0.2 * rate)
    buf = io.BytesIO()
    with wave.open(buf, "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(rate); w.writeframes(bytes(out))
    return buf.getvalue()


def test_voice_only_writes_wav_words_and_scenes(tmp_path, monkeypatch):
    spec = {"id": "t", "theme": "paper", "scenes": [
        {"type": "story_text", "say": "One two three."}, {"type": "story_text", "say": "Four five."}]}
    sp = tmp_path / "s.json"
    sp.write_text(json.dumps(spec))
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("VOICE_PAUSE", "0")
    monkeypatch.setattr(tts_gemini, "synthesize", lambda say, key, cfg: _tone_wav(len(say.split())))
    out = tmp_path / "v"
    assert cli.main(["voice", str(sp), "--out", str(out)]) == 0
    words = json.loads((out / "words.json").read_text())["words"]
    scenes = json.loads((out / "scenes.json").read_text())
    assert [w["w"] for w in words] == ["One", "two", "three.", "Four", "five."]
    assert [w["scene"] for w in words] == [0, 0, 0, 1, 1]
    assert all(b["start"] >= a["end"] - 1e-6 for a, b in zip(words, words[1:]))
    assert scenes[1]["start"] > scenes[0]["end"]
    with wave.open(str(out / "voice.wav")) as w:
        assert w.getnframes() / w.getframerate() >= scenes[-1]["end"]


def test_voice_only_waits_out_rate_limits(tmp_path, monkeypatch):
    from wcs import tts_google
    spec = {"id": "t", "theme": "paper", "scenes": [{"type": "story_text", "say": "One two."}]}
    sp = tmp_path / "s.json"
    sp.write_text(json.dumps(spec))
    monkeypatch.setenv("GEMINI_API_KEY", "k")
    monkeypatch.setenv("VOICE_PAUSE", "0")
    calls, waits = [], []
    monkeypatch.setattr(cli.time, "sleep", lambda s: waits.append(s))

    def flaky(say, key, cfg):
        calls.append(say)
        if len(calls) < 3:
            raise tts_google.TTSError("Gemini TTS failed (429: quota)")
        return _tone_wav(2)
    monkeypatch.setattr(tts_gemini, "synthesize", flaky)
    assert cli.main(["voice", str(sp), "--out", str(tmp_path / "v")]) == 0
    assert len(calls) == 3 and waits[:2] == [30, 45]
