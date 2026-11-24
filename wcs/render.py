"""Frame composition and video encoding."""
from __future__ import annotations

import multiprocessing as mp
import os
import subprocess
import tempfile

from PIL import Image

from .canvas import FPS, H, THEMES, W, Canvas
from .captions import Captions
from .scenes import REGISTRY
from .scenes.base import Ctx, background, brand, draw_character, draw_overlays, header

FADE_IN = 0.15
PUNCH = 0.045      # scene-start punch-in (zoom out from 104.5% to 100%) - pairs with the whoosh
DRIFT = 0.018      # slow camera drift (zoom in by 1.8% across a scene) - keeps the frame alive
LOOP = 0.25        # last 0.25 s cross-fades into the first frame so replays feel seamless


class Composer:
    def __init__(self, spec, timeline):
        self.spec = spec
        self.tl = timeline
        self.theme = THEMES[spec.theme]
        self.captions = Captions(timeline, spec.emphasis)
        self.ctxs = [Ctx(spec, i, timeline) for i in range(len(spec.scenes))]

    def scene_at(self, T):
        for i, (a, b) in enumerate(self.tl.windows):
            if a <= T < b:
                return i
        return len(self.tl.windows) - 1

    def canvas_at(self, T, idx=None):
        idx = self.scene_at(T) if idx is None else idx
        sc = self.spec.scenes[idx]
        ctx = self.ctxs[idx]
        rel = T - self.tl.windows[idx][0]
        c = Canvas(self.theme)
        background(c)
        if sc.brand:
            brand(c, ctx)
        top = header(c, rel, sc.tag, sc.headline) if (sc.tag or sc.headline) else 300
        c.owner = f"scene:{sc.type}"
        REGISTRY[sc.type](c, rel, ctx, top)
        c.owner = "scene"
        draw_character(c, rel, ctx, sc.character)
        draw_overlays(c, rel, ctx, sc.overlays)
        if idx == 0:
            self._hook_banner(c, rel)
        self.captions.draw(c, T)
        if not self.spec.meta.get("no_progress"):
            self._progress(c, T)
        return c, idx, rel

    def _hook_banner(self, c, rel):
        """Scroll-stopper text at the top of the first scene, visible from the very first frame."""
        txt = (self.spec.meta.get("hook_text") or "").strip().upper()
        if not txt:
            return
        th = self.theme
        c.owner = "hook"
        size = c.fit_size(txt, 50, 860)
        w = c.text_width(txt, size) + 70
        pulse = 1 + 0.03 * max(0.0, 1 - rel / 0.4)
        h = 84 * pulse
        c.rect(W / 2 - w * pulse / 2, 122, w * pulse, h, th.accent, r=22)
        ink = (255, 255, 255) if sum(th.accent) / 3 < 140 else (16, 18, 28)
        c.text(W / 2, 122 + h / 2, txt, size * pulse, ink)
        c.owner = "scene"

    def _progress(self, c, T):
        """Thin progress bar along the top edge."""
        th = self.theme
        k = max(0.0, min(1.0, T / max(self.tl.duration, 0.01)))
        c.rect(0, 0, W, 9, th.soft_accent)
        c.rect(0, 0, W * k, 9, th.accent)

    def frame(self, T, idx=None, motion=True):
        c, idx, rel = self.canvas_at(T, idx)
        im = c.output()
        if motion:
            a, b = self.tl.windows[idx]
            k = max(0.0, min(1.0, rel / max(b - a, 0.01)))
            z = 1 + DRIFT * k
            if idx > 0:
                p = max(0.0, 1 - rel / 0.28)
                z += PUNCH * p * p
            if z > 1.0005:
                cw, ch = W / z, H / z
                x0, y0 = (W - cw) / 2, (H - ch) / 2
                im = im.resize((W, H), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch))
        if idx > 0 and rel < FADE_IN:
            im = Image.blend(Image.new("RGB", im.size, self.theme.bg), im, rel / FADE_IN)
        tail = self.tl.duration - T
        if motion and tail < LOOP:
            if not hasattr(self, "_first"):
                self._first = self.frame(0.0, 0, motion=True)
            im = Image.blend(im, self._first, max(0.0, min(1.0, 1 - tail / LOOP)) ** 2)
        return im

    def frame_ranges(self):
        """[(scene_idx, first_frame, last_frame_exclusive)] on a shared frame grid."""
        out = []
        for i, (a, b) in enumerate(self.tl.windows):
            out.append((i, int(round(a * FPS)), int(round(b * FPS))))
        return out


# ---------------------------------------------------------------- encoding
_G = {}


def _init_worker(spec, timeline):
    _G["comp"] = Composer(spec, timeline)


def _render_range(args):
    idx, f0, f1, path = args
    comp = _G["comp"]
    tmp = path + ".tmp.mp4"
    p = subprocess.Popen(["ffmpeg", "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "rgb24",
                          "-s", f"{W}x{H}", "-r", str(FPS), "-i", "-", "-c:v", "libx264", "-preset", "veryfast",
                          "-crf", "18", "-g", "60", "-keyint_min", "60", "-sc_threshold", "0", "-pix_fmt", "yuv420p", "-r", str(FPS), tmp], stdin=subprocess.PIPE)
    try:
        for f in range(f0, f1):
            p.stdin.write(comp.frame(f / FPS, idx).tobytes())
    finally:
        p.stdin.close()
    if p.wait() != 0:
        raise RuntimeError(f"ffmpeg failed for scene {idx}")
    os.replace(tmp, path)
    return path


def render_video(spec, timeline, out_mp4, audio=None, workers=2, loudness=-14, bed=None):
    comp = Composer(spec, timeline)
    work = tempfile.mkdtemp(prefix="wcs_")
    jobs = [(i, f0, f1, os.path.join(work, f"s{i:02d}.mp4")) for i, f0, f1 in comp.frame_ranges() if f1 > f0]
    ctx = mp.get_context("fork")
    with ctx.Pool(workers, initializer=_init_worker, initargs=(spec, timeline)) as pool:
        parts = pool.map(_render_range, jobs)
    lst = os.path.join(work, "list.txt")
    with open(lst, "w") as f:
        for pth in parts:
            f.write(f"file '{pth}'\n")
    joined = os.path.join(work, "joined.mp4")
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-c", "copy",
                    joined], check=True)
    dur = timeline.duration
    tmp_out = out_mp4 + ".tmp.mp4"
    tail = (f"apad=whole_dur={dur:.3f},afade=t=out:st={max(0, dur - 0.4):.3f}:d=0.4,"
            f"aresample=48000,aformat=channel_layouts=stereo")
    voice = f"highpass=f=70,loudnorm=I={loudness}:TP=-1.5:LRA=11,{tail}"
    base = ["ffmpeg", "-y", "-loglevel", "error", "-i", joined]
    if audio and bed:  # voice + music/effects bed (already ducked under the words)
        af = (f"[1:a]{voice}[v];[2:a]aresample=48000,aformat=channel_layouts=stereo,apad=whole_dur={dur:.3f}[b];"
              f"[v][b]amix=inputs=2:duration=first:normalize=0,alimiter=limit=0.95:level=disabled[a]")
        cmd = base + ["-i", audio, "-i", bed, "-filter_complex", af, "-map", "0:v", "-map", "[a]"]
    elif audio:
        cmd = base + ["-i", audio, "-filter_complex", f"[1:a]{voice}[a]", "-map", "0:v", "-map", "[a]"]
    elif bed:
        cmd = base + ["-i", bed, "-filter_complex", f"[1:a]{tail}[a]", "-map", "0:v", "-map", "[a]"]
    else:
        cmd = base + ["-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo", "-map", "0:v", "-map", "1:a"]
    cmd += ["-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2", "-t", f"{dur:.3f}",
            "-movflags", "+faststart", tmp_out]
    subprocess.run(cmd, check=True)
    os.replace(tmp_out, out_mp4)
    return out_mp4
