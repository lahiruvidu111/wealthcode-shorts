"""Scene pictures for the illustrated style, made for free on the runner's CPU.

Model: Stability AI's open SDXL-Turbo (Stability AI Community License: free incl. commercial use under
$1M yearly revenue), run with Hugging Face diffusers on CPU, 2 steps - about 1.5 minutes per 576x1024
picture on a public repo's GitHub runner (4 CPUs, 16 GB). The writer gives every scene a short, single-subject `image_prompt`; a fixed style suffix
keeps the whole video in one look. If generation fails, the video falls back to the classic style.
"""
from __future__ import annotations

import math
import os
import time
import zlib

MODEL = os.environ.get("IMG_MODEL", "stabilityai/sdxl-turbo")
STEPS = int(os.environ.get("IMG_STEPS", "2"))
SIZE = (576, 1024)  # 9:16, upscaled to 1080x1920 by the renderer
STYLE = ("flat 2D cartoon illustration, medium shot, subject in the lower two thirds of the frame with plain "
         "empty space at the top, whole head visible, bold clean outlines, expressive character, vibrant colors, "
         "simple background, high contrast, editorial explainer style, no text")
_PIPE = {}


def _sd_turbo(prompt, seed, size=SIZE, steps=None):
    import torch
    from diffusers import AutoPipelineForText2Image
    if "p" not in _PIPE:
        torch.set_num_threads(os.cpu_count() or 2)
        kw = {"variant": "fp16"} if "sdxl" in MODEL else {}  # fp16 files (smaller download), run in fp32
        pipe = AutoPipelineForText2Image.from_pretrained(MODEL, torch_dtype=torch.float32, **kw)
        pipe.set_progress_bar_config(disable=True)
        _PIPE["p"] = pipe
    return _PIPE["p"](prompt=prompt, num_inference_steps=steps or STEPS, guidance_scale=0.0, width=size[0],
                      height=size[1], generator=torch.Generator().manual_seed(seed)).images[0]


def full_prompt(p):
    p = " ".join((p or "").split()).rstrip(". ")
    return f"{p}, {STYLE}"


# ---------------------------------------------------------------- emoji style (free, offline, original)
# Every scene is a full-screen colour gradient with one huge emoji as the hero, a soft glow behind it and a few
# small copies floating around it. The emoji are Microsoft's Fluent Emoji SVGs (MIT, fonts/emoji_fluent.json.gz,
# drawn with cairosvg); the system's Noto Color Emoji bitmap font is the fallback when those are unavailable.
EMOJI_FONT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts", "NotoColorEmoji.ttf")
EMOJI_FONT_SYS = "/usr/share/fonts/truetype/noto/NotoColorEmoji.ttf"
EMOJI_SIZE = (1242, 2208)  # a little larger than 1080x1920, so the renderer can zoom and pan inside it
PALETTES = [  # (top, bottom) - saturated, high contrast for white captions
    ((255, 94, 58), (150, 18, 60)), ((46, 72, 190), (12, 16, 66)), ((26, 168, 112), (6, 64, 58)),
    ((150, 64, 220), (46, 14, 96)), ((18, 140, 200), (10, 36, 92)),
    ((230, 40, 110), (90, 10, 70)), ((40, 40, 52), (10, 10, 16)),
]


VECTOR_EMOJI = os.path.join(os.path.dirname(EMOJI_FONT), "emoji_fluent.json.gz")  # Fluent Emoji SVGs (MIT)
FLAGS_DIR = os.path.join(os.path.dirname(EMOJI_FONT), "flags")  # flag-icons 4x3 SVGs (MIT), Fluent has no flags


def flag_code(ch):
    """'us' for the US flag emoji (two regional-indicator letters), else None."""
    ch = (ch or "").replace("\ufe0f", "").strip()
    if len(ch) == 2 and all(0x1F1E6 <= ord(c) <= 0x1F1FF for c in ch):
        return "".join(chr(ord(c) - 0x1F1E6 + ord("a")) for c in ch)
    return None


def _flag_glyph(ch, size):
    """A crisp flag with rounded corners and a thin light edge, `size` px wide (None if we have no file)."""
    cc = flag_code(ch)
    path = os.path.join(FLAGS_DIR, f"{cc}.svg") if cc else None
    if not path or not os.path.exists(path):
        return None
    import io
    import cairosvg
    from PIL import Image, ImageDraw
    w, h = int(size), int(size * 3 / 4)
    im = Image.open(io.BytesIO(cairosvg.svg2png(url=path, output_width=w, output_height=h))).convert("RGBA")
    r = max(2, w // 14)
    mask = Image.new("L", (w, h), 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, w - 1, h - 1), r, fill=255)
    im.putalpha(mask)
    edge = ImageDraw.Draw(im)
    edge.rounded_rectangle((0, 0, w - 1, h - 1), r, outline=(255, 255, 255, 200), width=max(1, w // 90))
    return im
_VEC = {}


def _vector_map():
    """{emoji char without U+FE0F: {"b": svg body, "w": width, "h": height}} - {} if unavailable."""
    if "m" not in _VEC:
        try:
            import gzip
            import json
            with gzip.open(VECTOR_EMOJI, "rt", encoding="utf-8") as f:
                _VEC["m"] = json.load(f)
            import cairosvg  # noqa: F401 - the renderer must be importable too
        except Exception:  # noqa: BLE001 - no vector set -> the bitmap font is used instead
            _VEC["m"] = {}
    return _VEC["m"]


def _vector_glyph(ch, size):
    if flag_code(ch):
        return _flag_glyph(ch, size)
    ic = _vector_map().get((ch or "").replace("\ufe0f", ""))
    if not ic:
        return None
    import io
    import cairosvg
    from PIL import Image
    w, h = ic["w"], ic["h"]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" '
           f'viewBox="0 0 {w} {h}">{ic["b"]}</svg>')
    k = size / max(w, h)
    im = Image.open(io.BytesIO(cairosvg.svg2png(bytestring=svg.encode(), output_width=int(w * k),
                                                output_height=int(h * k)))).convert("RGBA")
    box = im.getbbox()
    return im.crop(box) if box else None


def _emoji_font_path():
    for p in (EMOJI_FONT, EMOJI_FONT_SYS):
        if os.path.exists(p):
            return p
    raise RuntimeError("Noto Color Emoji font not found")


def emoji_glyph(ch, size):
    """The emoji as an RGBA image `size` px on its longest side (None if there is no picture for it).
    Crisp vector art (Fluent Emoji) when available; the bitmap font (blurry when enlarged) otherwise."""
    if _vector_map():
        g = _vector_glyph(ch, size)
        if g is not None:
            k = size / max(g.size)
            if abs(k - 1) > 0.02:
                from PIL import Image
                g = g.resize((max(1, int(g.width * k)), max(1, int(g.height * k))), Image.LANCZOS)
            return g
    from PIL import Image, ImageDraw, ImageFilter, ImageFont
    f = ImageFont.truetype(_emoji_font_path(), 109)  # the only size this bitmap font offers
    im = Image.new("RGBA", (180, 180), (0, 0, 0, 0))
    ImageDraw.Draw(im).text((90, 90), ch, font=f, embedded_color=True, anchor="mm")
    box = im.getbbox()
    if not box:
        return None
    im = im.crop(box)
    if im.getchannel("A").getextrema()[1] < 10 or len(set(im.convert("RGB").getdata())) < 4:
        return None  # an empty or single-colour box = no real emoji picture
    k = size / max(im.size)
    im = im.resize((max(1, int(im.width * k)), max(1, int(im.height * k))), Image.LANCZOS)
    return im.filter(ImageFilter.UnsharpMask(radius=3, percent=70, threshold=2))


def emoji_available():
    """True if this machine can draw emoji at all (vector set + cairosvg, or the bitmap font)."""
    if _vector_map():
        return True
    try:
        _emoji_font_path()
        return True
    except Exception:  # noqa: BLE001
        return False


def is_emoji(ch):
    """True if we can draw this emoji. With the vector set loaded, only emoji in it count (so every
    picture is crisp)."""
    ch = (ch or "").strip()
    if not ch or len(ch) > 8 or any(c.isalnum() and ord(c) < 128 for c in ch):
        return False
    if flag_code(ch):
        return os.path.exists(os.path.join(FLAGS_DIR, f"{flag_code(ch)}.svg"))
    if _vector_map():
        return ch.replace("\ufe0f", "") in _vector_map()
    try:
        return emoji_glyph(ch, 64) is not None
    except Exception:  # noqa: BLE001 - no font -> not usable
        return False


def backdrop(seed, size=EMOJI_SIZE, glow_y=0.47):
    """Bright scene background: palette gradient + soft diagonal stripes + a glow. RGBA, no text."""
    from PIL import Image, ImageDraw, ImageFilter
    W_, H_ = size
    top, bot = PALETTES[seed % len(PALETTES)]
    col = Image.new("RGB", (1, H_))
    for y in range(H_):
        t = y / (H_ - 1)
        col.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    im = col.resize((W_, H_)).convert("RGBA")
    tex = Image.new("RGBA", size, (0, 0, 0, 0))
    td = ImageDraw.Draw(tex)
    step = max(40, W_ // 14)
    for x in range(-H_, W_, step):
        td.line([(x, 0), (x + H_, H_)], fill=(255, 255, 255, 14), width=max(8, step // 3))
    im.alpha_composite(tex)
    cx, cy = W_ // 2, int(H_ * glow_y)
    glow = Image.new("RGBA", size, (0, 0, 0, 0))
    r = int(W_ * 0.42)
    ImageDraw.Draw(glow).ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, 70))
    im.alpha_composite(glow.filter(ImageFilter.GaussianBlur(max(20, W_ // 18))))
    return im


def backdrop_layers(seed, size=EMOJI_SIZE, glow_y=0.47):
    """The backdrop in moving parts (hybrid style): (gradient RGB, stripe mask L one period wider than the frame,
    stripe period, glow RGBA). render.py scrolls the stripes and lets the glow breathe, so the background is never
    a still picture."""
    from PIL import Image, ImageDraw, ImageFilter
    W_, H_ = size
    top, bot = PALETTES[seed % len(PALETTES)]
    col = Image.new("RGB", (1, H_))
    for y in range(H_):
        t = y / (H_ - 1)
        col.putpixel((0, y), tuple(int(top[i] + (bot[i] - top[i]) * t) for i in range(3)))
    base = col.resize((W_, H_))
    step = max(40, W_ // 14)
    mask = Image.new("L", (W_ + 2 * step, H_), 0)
    md = ImageDraw.Draw(mask)
    for x in range(-H_, W_ + 2 * step, step):
        md.line([(x, 0), (x + H_, H_)], fill=16, width=max(8, step // 3))
    cx, cy = W_ // 2, int(H_ * glow_y)
    glow = Image.new("RGBA", size, (0, 0, 0, 0))
    r = int(W_ * 0.42)
    ImageDraw.Draw(glow).ellipse((cx - r, cy - r, cx + r, cy + r), fill=(255, 255, 255, 70))
    return base, mask, step, glow.filter(ImageFilter.GaussianBlur(max(20, W_ // 18)))


def emoji_picture(ch, seed, size=EMOJI_SIZE):
    """One scene picture: gradient + glow + hero emoji + a few small floating copies. No text."""
    import random as _r
    from PIL import Image, ImageFilter
    rng = _r.Random(seed)
    W_, H_ = size
    im = backdrop(seed, size)
    cx, cy = W_ // 2, int(H_ * 0.47)
    small = emoji_glyph(ch, 150)
    if small is not None:
        for _ in range(5):  # small copies around the edges, faded, never over the centre
            ang = rng.uniform(0, 6.283)
            rad = rng.uniform(0.36, 0.46) * W_
            x = int(cx + rad * math.cos(ang)) - small.width // 2
            y = int(cy + rad * 1.25 * math.sin(ang)) - small.height // 2
            s = small.rotate(rng.uniform(-25, 25), expand=True, resample=Image.BICUBIC)
            a = s.getchannel("A").point(lambda v: v * 0.45)
            s.putalpha(a)
            im.alpha_composite(s, (max(0, min(W_ - s.width, x)), max(0, min(H_ - s.height, y))))
    hero = emoji_glyph(ch, int(W_ * 0.6))
    if hero is None:
        raise RuntimeError(f"no emoji picture for {ch!r}")
    shadow = Image.new("RGBA", size, (0, 0, 0, 0))
    sh = hero.getchannel("A").point(lambda v: v * 0.35)
    shadow.paste((0, 0, 0, 255), (cx - hero.width // 2 + 18, cy - hero.height // 2 + 30), sh)
    im.alpha_composite(shadow.filter(ImageFilter.GaussianBlur(24)))
    im.alpha_composite(hero.rotate(rng.uniform(-6, 6), expand=False, resample=Image.BICUBIC),
                       (cx - hero.width // 2, cy - hero.height // 2))
    return im.convert("RGB")


def generate_all(raw, outdir, gen=None, log=print):
    """Make a picture for every scene that has an image_prompt (or an emoji, in the emoji style);
    sets scene['image']. Returns count."""
    gen = gen or _sd_turbo
    os.makedirs(outdir, exist_ok=True)
    n = 0
    base = zlib.crc32(str(raw.get("id", "")).encode()) % 10_000
    emoji_style = raw.get("style") == "emoji"
    for i, sc in enumerate(raw.get("scenes") or []):
        prompt = sc.get("emoji") if emoji_style else sc.get("image_prompt")
        if not prompt:
            continue
        path = os.path.join(outdir, f"img_{i:02d}.jpg")
        t = time.time()
        img = emoji_picture(prompt.strip(), base + i) if emoji_style else gen(full_prompt(prompt), base + i)
        img.convert("RGB").save(path, quality=92)
        sc["image"] = path
        n += 1
        log(f"picture {i + 1}: {time.time() - t:.0f}s - {prompt[:70]}")
    return n


def ensure(raw, outdir, gen=None, log=print):
    """Pictures for an illustrated or emoji spec; on any failure switch the spec to the classic style."""
    if raw.get("style") not in ("illustrated", "emoji"):
        return raw
    try:
        if generate_all(raw, outdir, gen, log) == 0:
            raise RuntimeError("no image prompts / emoji in the script")
    except Exception as e:  # noqa: BLE001 - a video in the old style beats no video
        log(f"pictures failed ({type(e).__name__}: {e}) - using the classic style for this video")
        raw["style"] = "classic"
        for sc in raw.get("scenes") or []:
            sc.pop("image", None)
    return raw
