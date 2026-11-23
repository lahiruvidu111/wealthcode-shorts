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
        self.captions.draw(c, T)
        return c, idx, rel

    def frame(self, T, idx=None):
        c, idx, rel = self.canvas_at(T, idx)
        im = c.output()
        if idx > 0 and rel < FADE_IN:
            im = Image.blend(Image.new("RGB", im.size, self.theme.bg), im, rel / FADE_IN)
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
