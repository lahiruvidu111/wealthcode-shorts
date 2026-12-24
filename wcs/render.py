"""Frame composition and video encoding."""
from __future__ import annotations

import multiprocessing as mp
import os
import subprocess
import tempfile

from PIL import Image, ImageFilter

from .canvas import FPS, H, SS, THEMES, W, Canvas, back_out, prog
from .captions import Captions
from .scenes import REGISTRY
from .scenes.base import Ctx, background, brand, draw_character, draw_overlays, header

FADE_IN = 0.15
PUNCH = 0.045      # scene-start punch-in (zoom out from 104.5% to 100%) - pairs with the whoosh
DRIFT = 0.018      # slow camera drift (zoom in by 1.8% across a scene) - keeps the frame alive
LOOP = 0.25        # last 0.25 s cross-fades into the first frame so replays feel seamless
HOOK_PUNCH = 0.10  # scene 1 opens with a zoom-out from 110% -> 100% over 0.7 s: the very first frame moves
HOOK_BOTTOM = 440  # the scene-1 hook title (two lines from y=150) ends above this


def _over(dst, src, x, y):
    """alpha_composite src onto dst at (x, y), clipped at the edges (PIL refuses negative positions)."""
    sx, sy = max(0, -x), max(0, -y)
    dx, dy = max(0, x), max(0, y)
    w, h = min(src.width - sx, dst.width - dx), min(src.height - sy, dst.height - dy)
    if w > 0 and h > 0:
        dst.alpha_composite(src, (dx, dy), (sx, sy, sx + w, sy + h))


def overlay_bottom(c, ov):
    """Lowest y a stamp / badge / callout overlay reaches (same sizes as draw_overlays), so the hybrid emoji
    is placed below it instead of under it."""
    kind = ov.get("kind", "badge")
    size = ov.get("size", 64 if kind == "stamp" else 52)
    h = size * (1.9 if kind == "stamp" else 1.8 if kind == "callout" else (2.6 if ov.get("sub") else 1.8))
    return float(ov.get("y", 900)) + h / 2
PREROLL = 0.45     # scene 1 is drawn this far into its animations, so the very first frame is already complete
                   # (a frame that pops in from empty is what viewers swipe past)
KB_ZOOM = 0.10     # illustrated style: Ken Burns zoom across a scene (100% -> 110%)
KB_PAN = 0.035     # ... plus a slow sideways pan (fraction of the width), alternating direction
TITLE_Y = 150      # illustrated style: top of the big title block
# hybrid style motion (audit Dec 2026: during holds only ~3-6 % of the picture changed): the background stripes
# scroll, the glow breathes, soft particles drift up, the emoji sways and pulses on the key words, and scenes
# push in from below instead of fading from a flat colour.
STRIPE_SPEED = 46   # px per second (output pixels) the diagonal stripes scroll
GLOW_BREATH = 0.05  # glow grows/shrinks by 5 %
PARTICLES = 16      # soft light dots drifting up behind the content
PUSH = 0.22         # seconds of the push-in transition between scenes


class Composer:
    def __init__(self, spec, timeline):
        self.spec = spec
        self.tl = timeline
        self.theme = THEMES[spec.theme]
        pictured = spec.style in ("illustrated", "emoji")
        self.captions = Captions(timeline, spec.emphasis, size=88 if pictured else 80,
                                 max_words=3 if spec.style == "illustrated" else 2)
        self.ctxs = [Ctx(spec, i, timeline) for i in range(len(spec.scenes))]
        if spec.scenes and spec.scenes[0].type == "big_number":
            p = self.ctxs[0].p  # the very first frame (and the feed preview) shows the number, never "$0"
            v = p.get("value")
            if isinstance(v, (int, float)) and v > 0 and float(p.get("from", 0) or 0) < v * 0.7:
                p["from"] = round(v * 0.7, int(p.get("decimals", 0) or 0))
                p["count_at"], p["count_dur"] = 0.0, min(float(p.get("count_dur", 0.6)), 0.6)

    def scene_at(self, T):
        for i, (a, b) in enumerate(self.tl.windows):
            if a <= T < b:
                return i
        return len(self.tl.windows) - 1

    def canvas_at(self, T, idx=None, captions=True):
        idx = self.scene_at(T) if idx is None else idx
        sc = self.spec.scenes[idx]
        ctx = self.ctxs[idx]
        rel = T - self.tl.windows[idx][0]
        c = Canvas(self.theme)
        if self.spec.style in ("illustrated", "emoji"):
            self._illustrated(c, T, idx, rel)
            if captions:
                self.captions.draw(c, T)
            if not self.spec.meta.get("no_progress") and captions:
                self._progress(c, T)
            return c, idx, rel
        if self.spec.style == "hybrid":
            self._moving_backdrop(c, T, idx)  # bright per-scene colour, always moving
        else:
            background(c)
        r = rel + PREROLL if idx == 0 else rel  # scene 1: start mid-animation, never from an empty frame
        if sc.brand:
            brand(c, ctx)
        top = header(c, r, sc.tag, sc.headline) if (sc.tag or sc.headline) else 300
        if idx == 0 and (self.spec.meta.get("hook_text") or "").strip():
            top = max(top, HOOK_BOTTOM)  # scene 1's drawing starts below the big hook title
        c.owner = f"scene:{sc.type}"
        REGISTRY[sc.type](c, r, ctx, top)
        c.owner = "scene"
        if self.spec.style == "hybrid":
            self._emoji_hero(c, r, idx)  # a big emoji instead of the stick figure
        else:
            draw_character(c, r, ctx, sc.character)
        draw_overlays(c, r, ctx, sc.overlays)
        if idx == 0:
            self._hook_title(c, rel)
        if captions:
            self.captions.draw(c, T)
        if not self.spec.meta.get("no_progress") and captions:
            self._progress(c, T)
        return c, idx, rel

    def thumbnail(self, path, brand_text="THE WEALTH CODE"):
        """Custom thumbnail (1080x1920 JPEG): scene 1 once its number has landed - hook title, emoji, number -
        without captions or the progress bar, plus a small brand tag."""
        a, b = self.tl.windows[0]
        T = a + max(0.0, min(b - a - 0.05, 1.6))
        c, _, _ = self.canvas_at(T, 0, captions=False)
        if brand_text:
            th = self.theme
            c.owner = "brand"
            w = c.text_width(brand_text, 40) + 64
            c.rect(W / 2 - w / 2, H - 250, w, 68, th.accent, r=34)
            c.text(W / 2, H - 216, brand_text, 40, (255, 255, 255) if sum(th.accent) / 3 < 170 else (10, 12, 20),
                   record=False)
        im = c.output().convert("RGB")
        im.save(path, "JPEG", quality=90, optimize=True)
        return path

    # ------------------------------------------------------------ illustrated style
    def _picture(self, idx):
        """Scene picture cover-fitted to a slightly larger-than-frame canvas (room for zoom/pan), cached."""
        cache = self.__dict__.setdefault("_pics", {})
        if idx in cache:
            return cache[idx]
        path = self.spec.scenes[idx].image
        pic = None
        if path and os.path.exists(path):
            im = Image.open(path).convert("RGB")
            tw, th = int(W * SS * (1 + KB_ZOOM + KB_PAN * 2)), int(H * SS * (1 + KB_ZOOM + KB_PAN * 2))
            k = max(tw / im.width, th / im.height)
            im = im.resize((max(tw, int(im.width * k + 1)), max(th, int(im.height * k + 1))), Image.LANCZOS)
            im = im.filter(ImageFilter.UnsharpMask(radius=2, percent=60, threshold=2))
            x0, y0 = (im.width - tw) // 2, (im.height - th) // 2
            pic = im.crop((x0, y0, x0 + tw, y0 + th))
        cache[idx] = pic
        return pic

    def _shade(self):
        """Dark gradients behind the title (top) and captions (bottom), cached as a paste mask."""
        if getattr(self, "_shade_mask", None) is None:
            col = Image.new("L", (1, H * SS))
            for y in range(H * SS):
                yy = y / SS
                top = max(0.0, 1 - yy / 620) ** 1.4 * 0.78
                bot = max(0.0, (yy - 1180) / 740) ** 1.3 * 0.82
                col.putpixel((0, y), int(255 * max(top, bot)))
            self._shade_mask = col.resize((W * SS, H * SS))
            self._shade_black = Image.new("RGB", (W * SS, H * SS), (6, 8, 16))
        return self._shade_black, self._shade_mask

    def _illustrated(self, c, T, idx, rel):
        a, b = self.tl.windows[idx]
        k = max(0.0, min(1.0, rel / max(b - a, 0.01)))
        pic = self._picture(idx)
        if pic is None:
            background(c)
        else:
            z = 1 + KB_ZOOM * k
            if idx > 0:
                p = max(0.0, 1 - rel / 0.28)
                z += PUNCH * p * p
            cw, ch = W * SS / z, H * SS / z  # the picture is oversized, so z=1 already crops a little
            pan = KB_PAN * W * SS * (1 if idx % 2 == 0 else -1) * (k - 0.5) * 2
            x0 = (pic.width - cw) / 2 + pan
            y0 = (pic.height - ch) / 2
            x0 = max(0.0, min(pic.width - cw, x0))
            frame = pic.resize((W * SS, H * SS), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch))
            c.im.paste(frame, (0, 0))
        black, mask = self._shade()
        c.im.paste(black, (0, 0), mask)
        self._title_block(c, T)
        sc = self.spec.scenes[idx]
        if sc.headline:
            self._pill(c, sc.headline, rel)

    def _title_block(self, c, T):
        """The video's big title, on screen the whole time (also what the Shorts grid shows)."""
        txt = (self.spec.meta.get("title_text") or self.spec.meta.get("hook_text") or "").strip().upper()
        if not txt:
            return
        th = self.theme
        c.owner = "title"
        pop = back_out(prog(T, 0.0, 0.35))
        size = 112
        lines = c.wrap(txt, size, 940)
        while len(lines) > 2 and size > 64:
            size -= 6
            lines = c.wrap(txt, size, 940)
        lines = lines[:3]
        size *= 0.9 + 0.1 * pop
        y = TITLE_Y + size * 0.6
        for i, ln in enumerate(lines):
            col = (255, 255, 255) if i < len(lines) - 1 or len(lines) == 1 else th.accent
            s2 = c.fit_size(ln, size, 980)
            c.text(W / 2, y, ln, s2, col, stroke=9, stroke_fill=(8, 10, 18))
            y += size * 1.08
        c.owner = "scene"

    def _pill(self, c, text, rel):
        th = self.theme
        c.owner = "headline"
        pop = back_out(prog(rel, 0.05, 0.3))
        if pop <= 0:
            c.owner = "scene"
            return
        size = c.fit_size(text.upper(), 62, 900) * (0.8 + 0.2 * pop)
        w = c.text_width(text.upper(), size) + 64
        h = size * 1.55
        y = 1390
        c.rect(W / 2 - w / 2, y - h / 2, w, h, th.accent, r=h / 2)
        ink = (255, 255, 255) if sum(th.accent) / 3 < 140 else (16, 18, 28)
        c.text(W / 2, y, text.upper(), size, ink)
        c.owner = "scene"

    # ------------------------------------------------------------ hybrid style (drawn scenes + emoji)
    def _backdrop(self, idx):
        cache = self.__dict__.setdefault("_backdrops", {})
        if idx not in cache:
            from . import images
            import zlib
            seed = zlib.crc32(str(self.spec.id).encode()) % 10_000 + idx
            cache[idx] = images.backdrop(seed, (W * SS, H * SS), glow_y=0.6).convert("RGB")
        return cache[idx]

    def _moving_backdrop(self, c, T, idx):
        cache = self.__dict__.setdefault("_layers", {})
        if idx not in cache:
            from . import images
            import zlib
            seed = zlib.crc32(str(self.spec.id).encode()) % 10_000 + idx
            cache[idx] = images.backdrop_layers(seed, (W * SS, H * SS), glow_y=0.6)
        base, mask, step, glow = cache[idx]
        im = base.copy()
        off = int((T * STRIPE_SPEED * SS) % step)
        im.paste((255, 255, 255), (0, 0), mask.crop((off, 0, off + W * SS, H * SS)))
        import math
        g = 1 + GLOW_BREATH * math.sin(T * 1.7)
        gw, gh = int(glow.width * g), int(glow.height * g)
        gi = glow.resize((gw, gh), Image.BILINEAR)
        im = im.convert("RGBA")
        _over(im, gi, int(W * SS / 2 - 0.5 * gw), int(0.6 * H * SS - 0.6 * gh))  # breathe around the glow centre
        self._particles(im, T, idx)
        c.im.paste(im.convert("RGB"), (0, 0))

    def _particles(self, im, T, idx):
        """Soft light dots drifting slowly upward (deterministic per video), behind everything."""
        import random as _r
        sprites = self.__dict__.setdefault("_dots", {})
        if not sprites:
            for r in (10, 16, 24):
                d = Image.new("RGBA", (r * 4 * SS, r * 4 * SS), (0, 0, 0, 0))
                from PIL import ImageDraw
                ImageDraw.Draw(d).ellipse((r * SS, r * SS, 3 * r * SS, 3 * r * SS), fill=(255, 255, 255, 120))
                sprites[r] = d.filter(ImageFilter.GaussianBlur(r * SS * 0.45))
        rng = _r.Random(hash(self.spec.id) & 0xFFFF)
        import math
        for k in range(PARTICLES):
            r = (10, 16, 24)[k % 3]
            x0, sp, ph, sw = rng.uniform(0.05, 0.95), rng.uniform(28, 70), rng.uniform(0, H), rng.uniform(10, 40)
            y = (ph - T * sp) % (H + 200) - 100
            x = x0 * W + math.sin(T * 0.9 + k) * sw
            s = sprites[r]
            _over(im, s, int(x * SS - s.width / 2), int(y * SS - s.height / 2))

    def _content_bottom(self, idx):
        """Lowest point of the scene's drawn content once everything has appeared (so the emoji keeps one
        size and place for the whole scene). Measured once on a throwaway canvas."""
        cache = self.__dict__.setdefault("_bottoms", {})
        if idx not in cache:
            sc = self.spec.scenes[idx]
            a, b = self.tl.windows[idx]
            end = (b - a) + (PREROLL if idx == 0 else 0)
            t = Canvas(self.theme)
            top = header(t, end, sc.tag, sc.headline) if (sc.tag or sc.headline) else 300
            if idx == 0 and (self.spec.meta.get("hook_text") or "").strip():
                top = max(top, HOOK_BOTTOM)
            t.owner = f"scene:{sc.type}"
            REGISTRY[sc.type](t, end, self.ctxs[idx], top)
            used = [bx[3] for bx in t.text_boxes] + [t.low_y] + [overlay_bottom(t, ov) for ov in sc.overlays or []]
            cache[idx] = max(used) if max(used) > 0 else 650
        return cache[idx]

    def _emoji_hero(self, c, rel, idx):
        """The scene's emoji, as big as the free space below the drawn content allows, popping in and floating."""
        sc = self.spec.scenes[idx]
        ch = (getattr(sc, "emoji", None) or "").strip()
        if not ch or sc.type == "talk":
            return
        top = self._content_bottom(idx) + 50
        bottom = 1470  # captions start below this
        space = bottom - top
        if space < 200:
            return
        size = min(560, space)
        cache = self.__dict__.setdefault("_glyphs", {})
        key = (ch, int(size))
        if key not in cache:
            from . import images
            try:
                g = images.emoji_glyph(ch, int(size * SS))
            except Exception:  # noqa: BLE001 - no emoji renderer: the drawn scene still works on its own
                g = None
            cache[key] = g
        g = cache[key]
        if g is None:
            return
        from .canvas import back_out, prog
        import math
        pop = back_out(prog(rel, 0.05, 0.45))
        if pop <= 0.01:
            return
        beat = self._beat(idx, rel)
        k = (0.6 + 0.4 * pop) * (1 + 0.1 * beat) * (1 + 0.025 * math.sin(rel * 3.1))
        bob = math.sin(rel * 2.2) * 16 * SS
        gi = g if abs(k - 1) < 0.01 else g.resize((max(1, int(g.width * k)), max(1, int(g.height * k))),
                                                   Image.BILINEAR)
        ang = 5 * math.sin(rel * 1.6) + 8 * beat * math.sin(rel * 30)
        if abs(ang) > 0.3:
            gi = gi.rotate(ang, resample=Image.BICUBIC, expand=True)
        cx, cy = W * SS / 2, (top + bottom) / 2 * SS
        c.im.paste(gi, (int(cx - gi.width / 2), int(cy - gi.height / 2 + bob)), gi)

    def _beat(self, idx, rel):
        """0..1 kick that decays over ~0.25 s after each emphasised word (or each sentence start) of the scene."""
        cache = self.__dict__.setdefault("_beats", {})
        if idx not in cache:
            a = self.tl.windows[idx][0]
            words = self.tl.scene_words[idx]
            emph = {e.lower() for e in self.spec.emphasis}
            hits = [w.start - a for w in words if w.norm in emph]
            if not hits:
                hits = [w.start - a for i, w in enumerate(words) if i == 0 or words[i - 1].text[-1:] in ".!?"]
            cache[idx] = hits
        k = 0.0
        for h in cache[idx]:
            d = rel - h
            if 0 <= d < 0.3:
                k = max(k, (1 - d / 0.3) ** 2)
        return k

    def _hook_title(self, c, rel):
        """Scene 1: the hook in big words at the top, complete from the first frame (works like a thumbnail)."""
        txt = (self.spec.meta.get("hook_text") or "").strip().upper()
        if not txt:
            return
        th = self.theme
        c.owner = "hook"
        size = 104
        lines = c.wrap(txt, size, 940)
        while len(lines) > 2 and size > 64:
            size -= 6
            lines = c.wrap(txt, size, 940)
        size *= 1 + 0.04 * max(0.0, 1 - rel / 0.5)  # a small settle as the punch-in lands
        y = 150 + size * 0.6
        dark = sum(th.bg) / 3 < 128
        for i, ln in enumerate(lines[:2]):
            col = th.accent if i == len(lines[:2]) - 1 and len(lines) > 1 else (th.text if not dark else (255, 255, 255))
            c.text(W / 2, y, ln, c.fit_size(ln, size, 980), col, stroke=8,
                   stroke_fill=(255, 255, 255) if not dark else (8, 10, 18))
            y += size * 1.08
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
        if motion and self.spec.style not in ("illustrated", "emoji"):  # pictured scenes move inside the picture
            a, b = self.tl.windows[idx]
            k = max(0.0, min(1.0, rel / max(b - a, 0.01)))
            z = 1 + DRIFT * k
            if idx > 0:
                p = max(0.0, 1 - rel / 0.28)
                z += PUNCH * p * p
            else:
                p = max(0.0, 1 - rel / 0.7)
                z += HOOK_PUNCH * p * p
            if z > 1.0005:
                cw, ch = W / z, H / z
                x0, y0 = (W - cw) / 2, (H - ch) / 2
                im = im.resize((W, H), Image.BICUBIC, box=(x0, y0, x0 + cw, y0 + ch))
        if idx > 0 and self.spec.style == "hybrid" and motion and rel < PUSH:
            u = rel / PUSH
            e = 1 - (1 - u) ** 3  # ease out
            prev = self.frame(self.tl.windows[idx][0] - 1e-3, idx - 1, motion=True)
            dy = int(H * (1 - e))
            canvas = Image.new("RGB", (W, H))
            canvas.paste(prev, (0, -int(H * 0.35 * e)))
            if dy < H:
                canvas.paste(im.crop((0, 0, W, H - dy)), (0, dy))
            im = canvas
        elif idx > 0 and rel < FADE_IN:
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
    # Linux: fork (fast start); Windows has no fork -> spawn (each worker rebuilds the Composer from spec + timeline)
    ctx = mp.get_context("fork" if "fork" in mp.get_all_start_methods() else "spawn")
    with ctx.Pool(workers, initializer=_init_worker, initargs=(spec, timeline)) as pool:
        parts = pool.map(_render_range, jobs)
    lst = os.path.join(work, "list.txt")
    with open(lst, "w", encoding="utf-8") as f:
        for pth in parts:
            f.write(f"file '{pth.replace(os.sep, '/')}'\n")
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
