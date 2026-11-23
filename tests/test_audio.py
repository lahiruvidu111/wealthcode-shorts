import os
import wave

import numpy as np

from wcs import audio, spec as specmod, timing

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SPEC = os.path.join(ROOT, "specs", "d07_price_99.json")


def _read(path):
    with wave.open(path) as w:
        assert (w.getnchannels(), w.getframerate(), w.getsampwidth()) == (2, 48000, 2)
        return np.frombuffer(w.readframes(w.getnframes()), dtype="<i2").reshape(-1, 2) / 32768


def test_events_follow_the_animation_cues():
    sp = specmod.load(SPEC)
    tl = timing.estimate(sp)
    ev = audio.events(sp, tl)
    kinds = [k for _, k, _ in ev]
    assert kinds.count("whoosh") == len(sp.scenes) - 1  # one per scene change
    assert "thud" in kinds and "cash" in kinds and any(k.startswith("ding") for k in kinds)
    times = [t for t, _, _ in ev]
    assert times == sorted(times) and all(b - a >= 0.15 for a, b in zip(times, times[1:]))
    # the NOT $9 stamp lands exactly when "not" is spoken
    assert abs(ev[0][0] - (tl.windows[0][0] + tl.cue(0, "@not"))) < 1e-6


def test_bed_levels_ducking_and_length(tmp_path):
    sp = specmod.load(SPEC)
    tl = timing.estimate(sp)
    x = _read(audio.build_bed(sp, tl, str(tmp_path / "bed.wav"), effects=False))[:, 0]
    assert abs(len(x) / 48000 - tl.duration) < 0.01
    assert np.abs(x).max() < 0.9  # never clips



def test_duck_curve_dips_under_words():
    class W:
        def __init__(self, a, b):
            self.start, self.end = a, b

    class TL:
        words = [W(0.5, 1.5), W(4.0, 5.0)]

    g = audio.duck_curve(TL, 6 * 48000)
    under = 20 * np.log10(g[int(1.0 * 48000)])
    gap = 20 * np.log10(g[int(3.0 * 48000)])
    assert abs(under - audio.MUSIC_UNDER_DB) < 1 and abs(gap - audio.MUSIC_GAP_DB) < 1


def test_music_is_deterministic_per_video_but_varies_between_videos():
    a, b = audio.music_bed(4, "auto_1"), audio.music_bed(4, "auto_1")
    c = audio.music_bed(4, "auto_2")
    assert np.array_equal(a, b)
    assert not np.allclose(a[:len(c)], c[:len(a)])


def test_every_effect_renders():
    import random
    for k in ("whoosh", "pop", "ding0", "ding3", "thud", "riser", "cash", "coin"):
        s = audio.sfx(k, random.Random(1), 1.0)
        assert len(s) > 1000 and np.isfinite(s).all() and np.abs(s).max() > 0
