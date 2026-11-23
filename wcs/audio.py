"""Background music + sound effects, synthesised in code (numpy).

Nothing is downloaded, so there are no licences, attribution or Content ID claims to worry about.

* music_bed(): a soft lo-fi loop (electric-piano chords, sub bass, light drums). Key, tempo,
  chord progression and drum pattern come from the spec id, so every video sounds a bit different.
* events(): sound-effect cues taken from the same cues that drive the animation
  (scene changes -> whoosh, stamps -> thud, checklist ticks -> ding, counters -> riser, ...).
* build_bed(): music ducked under the voice (using the word timings) + effects -> one stereo WAV
  that render_video() mixes under the voiceover.
"""
from __future__ import annotations

import hashlib
import random
import wave

import numpy as np

SR = 48000
MUSIC_GAP_DB = -25.0      # music level between phrases (dBFS RMS)
MUSIC_UNDER_DB = -33.0    # music level while someone is speaking
SFX_PEAK_DB = -11.0

PROGRESSIONS = [  # scale degrees (semitones from the key root) of 4 chords, minor-ish lo-fi
    [(0, 3, 7, 10), (-4, 0, 3, 7), (-7, -3, 0, 3), (-2, 2, 5, 9)],   # i7  VI  iv  VII
    [(0, 4, 7, 11), (-3, 0, 4, 7), (5, 9, 12, 16), (7, 11, 14, 17)],  # Imaj7 vi IV V
    [(2, 5, 9, 12), (7, 11, 14, 17), (0, 4, 7, 11), (0, 4, 7, 11)],   # ii V I I
    [(0, 3, 7, 10), (5, 8, 12, 15), (-2, 2, 5, 9), (-5, -1, 2, 5)],   # i iv VII v
]
KEYS = [48, 50, 51, 53, 55, 57]  # MIDI roots C3 D3 Eb3 F3 G3 A3


def db(x):
    return 10 ** (x / 20.0)


def midi_hz(m):
    return 440.0 * 2 ** ((m - 69) / 12.0)


def _rng(seed_text):
    return random.Random(int(hashlib.sha256(seed_text.encode()).hexdigest()[:12], 16))


def _env(n, attack=0.005, decay=0.4, sr=SR):
    t = np.arange(n) / sr
    a = np.clip(t / max(attack, 1e-4), 0, 1)
    return a * np.exp(-t / max(decay, 1e-4))


def _smooth(x, k):
    """Cheap low-pass: moving average of k samples."""
    if k <= 1:
        return x
    c = np.cumsum(np.concatenate([[0.0], x]))
    out = (c[k:] - c[:-k]) / k
    return np.concatenate([out, np.full(k - 1, out[-1] if len(out) else 0.0)])


# ---------------------------------------------------------------- instruments
def epiano(freq, dur, vel=1.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    tone = np.sin(2 * np.pi * freq * t) + 0.35 * np.sin(2 * np.pi * 2 * freq * t) * np.exp(-t / 0.25) \
        + 0.08 * np.sin(2 * np.pi * 3 * freq * t) * np.exp(-t / 0.1)
    trem = 1 + 0.06 * np.sin(2 * np.pi * 4.5 * t)
    return vel * tone * trem * _env(n, 0.008, dur * 0.55)


def bass(freq, dur, vel=1.0):
    n = int(dur * SR)
    t = np.arange(n) / SR
    return vel * (np.sin(2 * np.pi * freq * t) + 0.15 * np.sin(4 * np.pi * freq * t)) * _env(n, 0.01, dur * 0.6)


def kick(vel=1.0):
    n = int(0.35 * SR)
    t = np.arange(n) / SR
    f = 45 + 70 * np.exp(-t / 0.03)
    return vel * np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.12)


def hat(rng, vel=1.0):
    n = int(0.06 * SR)
    noise = _noise(rng, n)
    noise = noise - _smooth(noise, 6)  # crude high-pass
    return vel * noise * np.exp(-np.arange(n) / SR / 0.015)


def snare(rng, vel=1.0):
    n = int(0.2 * SR)
    t = np.arange(n) / SR
    noise = _noise(rng, n)
    body = noise - _smooth(noise, 3) + 0.4 * _smooth(noise, 8)
    return vel * (0.8 * body * np.exp(-t / 0.06) + 0.3 * np.sin(2 * np.pi * 190 * t) * np.exp(-t / 0.04))


def _noise(rng, n):
    return np.random.default_rng(rng.getrandbits(32)).uniform(-1, 1, n)


def _add(buf, sig, start):
    i = int(start * SR)
    if i >= len(buf) or i + len(sig) <= 0:
        return
    s0 = max(0, -i)
    j = min(len(buf), i + len(sig))
    buf[max(i, 0):j] += sig[s0:s0 + j - max(i, 0)]


def music_bed(duration, seed="wealth"):
    """Mono float array, peak ~1, a looping lo-fi groove of `duration` seconds."""
    rng = _rng(seed)
    bpm = rng.choice([78, 82, 86, 90, 94])
    beat = 60.0 / bpm
    bar = 4 * beat
    root = rng.choice(KEYS)
    prog = rng.choice(PROGRESSIONS)
    swing = rng.choice([0.0, 0.06, 0.1])
    hat_pattern = rng.choice(["8ths", "offbeat", "16th-light"])
    n = int((duration + 1) * SR)
    keys_buf, bass_buf, drum_buf = np.zeros(n), np.zeros(n), np.zeros(n)
    drng = random.Random(rng.random())
    t, b = 0.0, 0
    while t < duration + 1:
        chord = prog[b % len(prog)]
        # electric piano: chord on beat 1, softer re-hit on the "and" of 3
        for k, iv in enumerate(chord):
            f = midi_hz(root + 12 + iv)
            _add(keys_buf, epiano(f, bar * 0.95, 0.5), t + k * 0.012)
            _add(keys_buf, epiano(f, bar * 0.4, 0.22), t + 2.5 * beat + k * 0.01)
        # bass on 1 and 3 (root, then fifth sometimes)
        _add(bass_buf, bass(midi_hz(root - 12 + chord[0]), beat * 1.8, 0.9), t)
        third = chord[0] + (7 if drng.random() < 0.4 else 0)
        _add(bass_buf, bass(midi_hz(root - 12 + third), beat * 1.6, 0.75), t + 2 * beat)
        # drums
        _add(drum_buf, kick(1.0), t)
        _add(drum_buf, kick(0.7), t + 2.5 * beat if drng.random() < 0.5 else t + 2 * beat)
        _add(drum_buf, snare(drng, 0.5), t + beat)
        _add(drum_buf, snare(drng, 0.5), t + 3 * beat)
        for e in range(8):
            if hat_pattern == "offbeat" and e % 2 == 0:
                continue
            off = (swing * beat) if e % 2 else 0.0
            _add(drum_buf, hat(drng, 0.22 if e % 2 else 0.3), t + e * beat / 2 + off)
            if hat_pattern == "16th-light" and e % 2:
                _add(drum_buf, hat(drng, 0.1), t + e * beat / 2 + beat / 4)
        t += bar
        b += 1
    mix = 0.55 * _smooth(keys_buf, 3) + 0.6 * bass_buf + 0.45 * drum_buf
    mix = mix[:int(duration * SR)]
    peak = np.max(np.abs(mix)) or 1.0
    return mix / peak


# ---------------------------------------------------------------- sound effects
def sfx(kind, rng, length=None):
    if kind == "whoosh":
        n = int(0.45 * SR)
        noise = _noise(rng, n)
        t = np.arange(n) / SR
        dark, bright = _smooth(noise, 12), _smooth(noise, 3)  # filter opens up as it goes
        x = t / t[-1]
        out = dark * (1 - x) + bright * x
        return out * np.sin(np.pi * t / t[-1]) ** 2 * 1.6
    if kind == "pop":
        n = int(0.09 * SR)
        t = np.arange(n) / SR
        f = 900 * np.exp(-t / 0.03) + 380
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.03)
    if kind.startswith("ding"):
        step = int(kind[4:] or 0)
        f0 = 1046.5 * 2 ** ((step * 2) / 12)  # C6, rising a tone per tick
        n = int(0.6 * SR)
        t = np.arange(n) / SR
        return (np.sin(2 * np.pi * f0 * t) + 0.4 * np.sin(2 * np.pi * 2.76 * f0 * t) * np.exp(-t / 0.08)) \
            * np.exp(-t / 0.22) * 0.8
    if kind == "thud":
        n = int(0.3 * SR)
        t = np.arange(n) / SR
        noise = _noise(rng, n)
        return 1.2 * np.sin(2 * np.pi * (60 + 80 * np.exp(-t / 0.02)) * t) * np.exp(-t / 0.08) \
            + 0.5 * _smooth(noise, 10) * np.exp(-t / 0.03)
    if kind == "riser":
        d = max(0.4, min(2.5, length or 1.2))
        n = int(d * SR)
        t = np.arange(n) / SR
        f = 300 + 900 * (t / d) ** 2
        tone = np.sin(2 * np.pi * np.cumsum(f) / SR)
        noise = _noise(rng, n)
        return (0.35 * tone + 0.5 * (noise - _smooth(noise, 4))) * (t / d) ** 1.5 * 0.8
    if kind == "cash":
        out = np.zeros(int(0.5 * SR))
        for i, f in enumerate((2093, 2637, 3136)):
            n = int(0.35 * SR)
            t = np.arange(n) / SR
            _add(out, np.sin(2 * np.pi * f * t) * np.exp(-t / 0.08) * 0.6, i * 0.05)
        return out
    if kind == "coin":
        n = int(0.18 * SR)
        t = np.arange(n) / SR
        f = np.where(t < 0.05, 1975, 2637)
        return np.sin(2 * np.pi * np.cumsum(f) / SR) * np.exp(-t / 0.07) * 0.6
    raise ValueError(kind)


def events(spec, timeline):
    """[(time_s, kind, length)] derived from the spec's scenes and the narration timing."""
    from .scenes.base import Ctx

    out = []
    for i, sc in enumerate(spec.scenes):
        start = timeline.windows[i][0]
        ctx = Ctx(spec, i, timeline)
        p = sc.params or {}

        def at(token, default=None):
            if token is None and default is None:
                return None
            v = ctx.cue(token, default if default is not None else -1)
            return None if v is None or v < 0 else start + v

        if i > 0:
            out.append((max(0.0, start - 0.18), "whoosh", None))
        for ov in sc.overlays or []:
            t = at(ov.get("at"), 0.0)
            if t is not None:
                out.append((t, "thud" if ov.get("kind") == "stamp" else "pop", None))
        if sc.type == "checklist":
            for k, it in enumerate(p.get("items") or []):
                t = at(it.get("at"))
                if t is not None:
                    out.append((t, f"ding{k}", None))
        elif sc.type == "big_number":
            t = at(p.get("count_at"), 0.2)
            d = float(p.get("count_dur", 1.4))
            if p.get("from", 0) != p.get("value"):
                out.append((t, "riser", d))
                out.append((t + d, "pop", None))
        elif sc.type == "versus":
            for key, dflt in (("left_at", 0.3), ("right_at", 0.9)):
                t = at(p.get(key), dflt)
                if t is not None:
                    out.append((t, "pop", None))
            if p.get("highlight"):
                t = at(p.get("highlight_at"), ctx.dur * 0.6)
                if t is not None:
                    out.append((t, "ding1", None))
        elif sc.type == "statement":
            tot = p.get("total") or {}
            if tot:
                t = at(tot.get("at"), ctx.dur * 0.8)
                if t is not None:
                    out.append((t, "cash", None))
        elif sc.type == "story_text":
            for ln in (p.get("lines") or [])[1:]:
                t = at(ln.get("at"))
                if t is not None:
                    out.append((t, "pop", None))
        elif sc.type in ("line_chart", "bar_chart"):
            t = at(p.get("draw_at") or p.get("grow_at"), 0.4)
            out.append((t, "riser", 1.2 if sc.type == "bar_chart" else min(2.5, float(p.get("draw_dur", 2.0)))))
        elif sc.type == "flow":
            t0 = at(p.get("start_at"), 0.5)
            for k in range(4):
                out.append((t0 + k * 0.25, "coin", None))
        elif sc.type == "talk" and p.get("bubble"):
            t = at(p.get("bubble_at"), 0.4)
            if t is not None:
                out.append((t, "pop", None))
        elif sc.type == "cta":
            t = at(p.get("sub_at"), min(1.5, ctx.dur * 0.5))
            if t is not None:
                out.append((t, "pop", None))
    out.sort(key=lambda e: e[0])
    kept, last = [], -1.0
    for e in out:  # never two effects on top of each other
        if e[0] - last >= 0.15:
            kept.append(e)
            last = e[0]
    return [e for e in kept if e[0] < timeline.duration - 0.1]


def duck_curve(timeline, n, sr=SR, attack=0.12, release=0.35):
    """Gain per sample: MUSIC_UNDER_DB while words are spoken, MUSIC_GAP_DB in pauses."""
    speaking = np.zeros(n, dtype=bool)
    for w in timeline.words:
        a, b = int(max(0, w.start - 0.05) * sr), int(min(n / sr, w.end + 0.1) * sr)
        speaking[a:b] = True
    target = np.where(speaking, db(MUSIC_UNDER_DB), db(MUSIC_GAP_DB))
    # smooth transitions (attack/release) with a moving average
    return _smooth(_smooth(target, int(attack * sr)), int(release * sr * 0.5))


def build_bed(spec, timeline, out_wav, music=True, effects=True):
    """Write the music+effects bed (stereo 48 kHz 16-bit) and return its path."""
    dur = timeline.duration
    n = int(dur * SR)
    rng = _rng(spec.id + "-sfx")
    left = np.zeros(n)
    right = np.zeros(n)
    if music:
        m = music_bed(dur, spec.id)
        rms = np.sqrt(np.mean(m ** 2)) or 1.0
        m = m / rms  # unit RMS, then the duck curve sets the level in dB
        g = duck_curve(timeline, n)
        fade = np.ones(n)
        fi, fo = int(0.6 * SR), int(1.2 * SR)
        fade[:fi] = np.linspace(0, 1, fi)
        fade[-fo:] = np.linspace(1, 0, fo)
        m = m[:n] * g[:n] * fade
        left += m
        right += np.concatenate([np.zeros(int(0.012 * SR)), m])[:n]  # tiny delay -> width
    if effects:
        for t, kind, length in events(spec, timeline):
            s = sfx(kind, rng, length)
            s = s / (np.max(np.abs(s)) or 1.0) * db(SFX_PEAK_DB)
            pan = 0.5 + rng.uniform(-0.15, 0.15)
            _add(left, s * (1 - pan) * 1.4, t)
            _add(right, s * pan * 1.4, t)
    stereo = np.stack([left, right], axis=1)
    peak = np.max(np.abs(stereo))
    if peak > 0.89:
        stereo *= 0.89 / peak
    pcm = (stereo * 32767).astype("<i2")
    with wave.open(out_wav, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(SR)
        w.writeframes(pcm.tobytes())
    return out_wav
