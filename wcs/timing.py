"""Word-level timing for a spec.

Three ways to get a timeline:
  * elevenlabs(spec, api_key, out_mp3)  - generates the voice and returns exact
    per-character times (production path).
  * from_audio(spec, mp3)               - aligns an existing voiceover file using
    silence detection + punctuation (for voices made by hand in ElevenLabs).
  * estimate(spec)                      - no audio; reading-speed estimate, for
    silent previews.

All three produce a Timeline: words with start/end seconds, scene windows, and
cue lookup ("show this when the word X is spoken").
"""
from __future__ import annotations

import base64
import json
import re
import subprocess
import urllib.request
from dataclasses import dataclass

WORD_RE = re.compile(r"\S+")
PUNCT_PAUSE = {".": 0.38, "?": 0.38, "!": 0.38, "…": 0.38, ":": 0.32, ";": 0.3, ",": 0.18}


def norm(word: str) -> str:
    return re.sub(r"[^\w$%\-']", "", word.lower()).strip("-'")


@dataclass
class Word:
    text: str
    norm: str
    start: float
    end: float
    char_start: int
    char_end: int


class Timeline:
    def __init__(self, spec, words, audio_duration, source):
        self.spec = spec
        self.words = words
        self.source = source
        last_end = words[-1].end if words else 0.0
        self.speech_end = max(audio_duration or 0.0, last_end)
        self.duration = self.speech_end + spec.tail
        self.scene_words = self._split_words()
        self.windows = self._windows()

    # ------------------------------------------------------------------
    def _split_words(self):
        ranges = self.spec.scene_char_ranges()
        out = [[] for _ in ranges]
        for w in self.words:
            for i, (a, b) in enumerate(ranges):
                if a <= w.char_start < b:
                    out[i].append(w)
                    break
        for i, ws in enumerate(out):
            if not ws:
                raise ValueError(f"scene {i} has no words in the timeline")
        return out

    def _windows(self):
        starts = [0.0]
        for i in range(1, len(self.scene_words)):
            prev_end = self.scene_words[i - 1][-1].end
            first = self.scene_words[i][0].start
            cut = (prev_end + first) / 2 if first > prev_end else first
            starts.append(min(cut, first - 0.05) if first - 0.05 > starts[-1] else first)
        ends = starts[1:] + [self.duration]
        return list(zip(starts, ends))

    # ------------------------------------------------------------------
    def cue(self, scene_idx: int, token, default: float = 0.0, occurrence: int = 1) -> float:
        """Seconds (relative to scene start) when `token` is spoken in this scene.

        token may be a number (returned as is), "@word", "word", "@word#2"
        (second occurrence), or "end" (last word end). Unknown -> default.
        """
        if token is None:
            return default
        if isinstance(token, (int, float)):
            return float(token)
        s = str(token).strip()
        if s.startswith("@"):
            s = s[1:]
        if "#" in s:
            s, occ = s.split("#", 1)
            occurrence = int(occ)
        start = self.windows[scene_idx][0]
        ws = self.scene_words[scene_idx]
        if s == "end":
            return ws[-1].end - start
        if s == "start":
            return ws[0].start - start
        target = norm(s)
        n = 0
        for w in ws:
            if w.norm == target or (len(target) >= 4 and w.norm.startswith(target)):
                n += 1
                if n == occurrence:
                    return w.start - start
        return default

    def scene_rel_words(self, scene_idx):
        start = self.windows[scene_idx][0]
        return [(w.text, w.start - start, w.end - start) for w in self.scene_words[scene_idx]]

    def to_json(self):
        return {
            "source": self.source, "duration": round(self.duration, 3),
            "windows": [[round(a, 3), round(b, 3)] for a, b in self.windows],
            "words": [[w.text, round(w.start, 3), round(w.end, 3)] for w in self.words],
        }


# ---------------------------------------------------------------- helpers
def _words_from_char_times(text, starts, ends):
    words = []
    for m in WORD_RE.finditer(text):
        cs, ce = m.start(), m.end()
        words.append(Word(m.group(), norm(m.group()), float(starts[cs]), float(ends[ce - 1]), cs, ce))
    return words


def char_times_from_alignment(text, alignment):
    """Map ElevenLabs alignment onto our text. Handles small length mismatches
    by proportional index mapping."""
    chars = alignment["characters"]
    st = alignment["character_start_times_seconds"]
    en = alignment["character_end_times_seconds"]
    if len(chars) == len(text):
        return st, en
    n, m = len(text), len(chars)
    starts = [st[min(m - 1, int(i * m / n))] for i in range(n)]
    ends = [en[min(m - 1, int(i * m / n))] for i in range(n)]
    return starts, ends


# ---------------------------------------------------------------- estimate
def estimate(spec, cps: float = 15.0, lead: float = 0.15) -> Timeline:
    text = spec.full_script
    starts, ends, t = [], [], lead
    for ch in text:
        starts.append(t)
        t += 1.0 / cps
        ends.append(t)
        if ch in PUNCT_PAUSE:
            t += PUNCT_PAUSE[ch]
    return Timeline(spec, _words_from_char_times(text, starts, ends), None, "estimate")


# ---------------------------------------------------------------- elevenlabs
ELEVEN_URL = "https://api.elevenlabs.io/v1/text-to-speech/{voice_id}/with-timestamps?output_format=mp3_44100_128"


def elevenlabs(spec, api_key: str, out_mp3: str, voice_id: str | None = None, model_id: str | None = None,
               _post=None) -> Timeline:
    """Generate the voiceover with ElevenLabs and return an exact timeline.

    `_post` lets tests inject a fake HTTP call: _post(url, headers, body) -> dict.
    """
    voice_id = voice_id or spec.voice.get("voice_id")
    if not voice_id:
        raise ValueError("No ElevenLabs voice_id (set spec.voice.voice_id or pass voice_id)")
    text = spec.full_script
    body = {"text": text, "model_id": model_id or spec.voice.get("model_id", "eleven_multilingual_v2")}
    if spec.voice.get("voice_settings"):
        body["voice_settings"] = spec.voice["voice_settings"]
    url = ELEVEN_URL.format(voice_id=voice_id)
    headers = {"xi-api-key": api_key, "Content-Type": "application/json", "Accept": "application/json"}
    if _post is None:
        req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers, method="POST")
        with urllib.request.urlopen(req, timeout=180) as r:
            data = json.loads(r.read())
    else:
        data = _post(url, headers, body)
    with open(out_mp3, "wb") as f:
        f.write(base64.b64decode(data["audio_base64"]))
    starts, ends = char_times_from_alignment(text, data["alignment"])
    return Timeline(spec, _words_from_char_times(text, starts, ends), probe_duration(out_mp3), "elevenlabs")


# ---------------------------------------------------------------- existing audio
def probe_duration(path: str) -> float:
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True, check=True).stdout.strip()
    return float(out)


def speech_intervals(path: str, noise_db: int = -35, min_sil: float = 0.25):
    dur = probe_duration(path)
    err = subprocess.run(["ffmpeg", "-hide_banner", "-i", path, "-af", f"silencedetect=noise={noise_db}dB:d={min_sil}",
                          "-f", "null", "-"], capture_output=True, text=True).stderr
    sil = []
    cur = None
    for line in err.splitlines():
        m = re.search(r"silence_start: ([\d.]+)", line)
        if m:
            cur = float(m.group(1))
        m = re.search(r"silence_end: ([\d.]+)", line)
        if m and cur is not None:
            sil.append((cur, float(m.group(1))))
            cur = None
    if cur is not None:
        sil.append((cur, dur))
    return invert_silences(sil, dur), dur


def invert_silences(silences, dur):
    speech, t = [], 0.0
    for a, b in silences:
        if a - t > 0.05:
            speech.append((t, a))
        t = b
    if dur - t > 0.05:
        speech.append((t, dur))
    return speech


def _match_boundaries(text, intervals, seg_lens, total, pause_in_phrase=3.0, strong_skip=2.0, weak_skip=0.3):
    """Match punctuation boundaries in `text` to pauses in the audio.

    Dynamic programming over monotonic matchings. A matching splits the text
    and the speech into aligned segments; its cost is
      sum(chars * log(segment_rate / overall_rate)^2)      (even speaking speed)
      + strong_skip per unmatched . ? ! : ;  boundary  (those usually pause)
      + weak_skip   per unmatched , boundary
      + pause_in_phrase per audio pause not matched to any boundary.
    Returns [(char_index, speech_pos)] including the (0,0) and (n,total) ends.
    """
    import math

    n = len(text)
    bounds = [(m.end(), m.group(0)[0]) for m in re.finditer(r"[.,?!:;…]\s+(?=\S)", text)]
    junction = []  # speech position where each interval after the first begins
    acc = 0.0
    for L in seg_lens[:-1]:
        acc += L
        junction.append(acc)
    R = n / total
    nodes_b = [(0, None)] + bounds + [(n, None)]
    nodes_j = [0.0] + junction + [total]
    B, J = len(nodes_b), len(nodes_j)
    skip_cost = [0.0] * B
    for i, (_, ch) in enumerate(nodes_b):
        if ch is not None:
            skip_cost[i] = weak_skip if ch == "," else strong_skip
    prefix = [0.0]
    for s in skip_cost:
        prefix.append(prefix[-1] + s)
    INF = float("inf")
    dp = [[INF] * J for _ in range(B)]
    back = [[None] * J for _ in range(B)]
    dp[0][0] = 0.0
    for bi in range(1, B):
        ci = nodes_b[bi][0]
        for ji in range(1, J):
            if (bi == B - 1) != (ji == J - 1):
                continue  # the end node only matches the end node
            si = nodes_j[ji]
            best, arg = INF, None
            for bk in range(bi):
                ck = nodes_b[bk][0]
                for jk in range(ji):
                    if dp[bk][jk] == INF:
                        continue
                    chars = ci - ck
                    sp = si - nodes_j[jk]
                    if chars <= 0 or sp <= 0:
                        continue
                    cost = (dp[bk][jk] + chars * math.log((chars / sp) / R) ** 2
                            + (prefix[bi] - prefix[bk + 1]) + pause_in_phrase * (ji - jk - 1))
                    if cost < best:
                        best, arg = cost, (bk, jk)
            dp[bi][ji], back[bi][ji] = best, arg
    out, node = [], (B - 1, J - 1)
    while node is not None:
        bi, ji = node
        out.append((nodes_b[bi][0], nodes_j[ji]))
        node = back[bi][ji]
    return sorted(out)


def align_to_intervals(text: str, intervals, snap: float = 0.6):
    """Char start/end times for `text` spread over speech intervals.

    1. Map characters proportionally onto *speech time* (silences skipped).
    2. Snap each phrase start (char after . , ? ! : ;) to the nearest interval
       start within `snap` seconds, then re-interpolate between anchors.
    """
    seg_lens = [b - a for a, b in intervals]
    total = sum(seg_lens)
    n = len(text)
    if total <= 0 or n == 0:
        raise ValueError("no speech found in audio")

    def speech_to_real(s, prefer_next=False):
        """prefer_next: at an exact interval junction return the next interval's
        start (right for a word start) instead of the previous one's end."""
        acc = 0.0
        for k, ((a, b), L) in enumerate(zip(intervals, seg_lens)):
            if s < acc + L - 1e-9 or (not prefer_next and s <= acc + L + 1e-9):
                return a + (s - acc)
            acc += L
        return intervals[-1][1]

    def real_to_speech(r):
        acc = 0.0
        for (a, b), L in zip(intervals, seg_lens):
            if r <= b:
                return acc + max(0.0, r - a)
            acc += L
        return total

    anchors = {k: v for k, v in _match_boundaries(text, intervals, seg_lens, total)}
    keys = sorted(anchors)
    # enforce monotonic anchors
    mono = [keys[0]]
    for k in keys[1:]:
        if anchors[k] > anchors[mono[-1]]:
            mono.append(k)
    pos = [0.0] * (n + 1)
    for k0, k1 in zip(mono, mono[1:]):
        s0, s1 = anchors[k0], anchors[k1]
        for i in range(k0, k1 + 1):
            pos[i] = s0 + (s1 - s0) * (i - k0) / (k1 - k0)
    starts = [speech_to_real(pos[i], prefer_next=True) for i in range(n)]
    ends = [speech_to_real(pos[i + 1]) for i in range(n)]
    return starts, ends


def from_audio(spec, mp3: str) -> Timeline:
    intervals, dur = speech_intervals(mp3)
    text = spec.full_script
    starts, ends = align_to_intervals(text, intervals)
    return Timeline(spec, _words_from_char_times(text, starts, ends), dur, "audio-align")
