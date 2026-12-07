"""Drawing layer: supersampled canvas, easing helpers, fonts and themes.

All coordinates are in output pixels (1080x1920). The canvas draws at SS x
resolution and downsamples, which gives anti-aliased shapes and text.
Every text draw records its bounding box so QA can detect clipping/overlap.
"""
from __future__ import annotations

import math
import os
from dataclasses import dataclass, field

from PIL import Image, ImageDraw, ImageFont

W, H, FPS = 1080, 1920, 30
SS = 2  # supersampling factor

FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts")

# Safe zones (output px). Shorts UI covers the bottom ~15% and a column on the right.
SAFE_TOP, SAFE_BOTTOM = 110, 1500
SAFE_LEFT, SAFE_RIGHT = 60, 1020
CAPTION_Y = 1540


# ---------------------------------------------------------------- easing
def clamp(x, a=0.0, b=1.0):
    return max(a, min(b, x))


def prog(t, a, b):
    if b <= a:
        return float(t >= a)
    return clamp((t - a) / (b - a))


def ease_out(x):
    return 1 - (1 - x) ** 3


def ease_in_out(x):
    return 4 * x ** 3 if x < 0.5 else 1 - (-2 * x + 2) ** 3 / 2


def back_out(x):
    c1 = 1.70158
    c3 = c1 + 1
    return 1 + c3 * (x - 1) ** 3 + c1 * (x - 1) ** 2


def lerp(a, b, x):
    return a + (b - a) * x


def mix(c1, c2, x):
    return tuple(int(round(lerp(a, b, x))) for a, b in zip(c1, c2))


def hexrgb(h):
    h = h.lstrip("#")
    return tuple(int(h[i:i + 2], 16) for i in (0, 2, 4))


# ---------------------------------------------------------------- themes
@dataclass
class Theme:
    name: str
    bg: tuple
    bg2: tuple
    floor: tuple
    card: tuple
    card_ink: tuple
    text: tuple
    muted: tuple
    accent: tuple
    good: tuple
    bad: tuple
    blue: tuple
    soft_good: tuple
    soft_bad: tuple
    soft_accent: tuple
    head_font: str = "Poppins-Bold.ttf"
    body_font: str = "Poppins-Medium.ttf"
    light_font: str = "Poppins-Regular.ttf"
    palette: list = field(default_factory=list)

    def tone(self, name):
        return {
            "accent": self.accent, "good": self.good, "bad": self.bad,
            "neutral": self.muted, "ink": self.card_ink, "text": self.text, "blue": self.blue,
        }.get(name or "accent", self.accent)

    def soft(self, name):
        return {"good": self.soft_good, "bad": self.soft_bad}.get(name, self.soft_accent)


def _t(name, bg, bg2, floor, card, card_ink, text, muted, accent, good, bad, blue,
       sg, sb, sa, head="Poppins-Bold.ttf", body="Poppins-Medium.ttf", light="Poppins-Regular.ttf"):
    return Theme(name, *(hexrgb(c) for c in (bg, bg2, floor, card, card_ink, text, muted, accent, good,
                                             bad, blue, sg, sb, sa)),
                 head_font=head, body_font=body, light_font=light,
                 palette=[hexrgb(c) for c in ("#E65840", "#40BA78", "#5A96F0", "#FABE46", "#AA6EDC", "#F082AA")])


THEMES = {
    # the original Wealth Code look
    "navy_gold": _t("navy_gold", "#141F48", "#1C2A5E", "#22326C", "#F8F4EA", "#181A28", "#FFFFFF",
                    "#969EB9", "#ECB84C", "#40BA78", "#E65840", "#5A96F0", "#E2F6EA", "#FFE8E4", "#F6ECD6"),
    # light paper look, dark ink
    "paper": _t("paper", "#F3EFE6", "#ECE6D9", "#E2DACB", "#FFFFFF", "#1B1B1F", "#1B1B1F",
                "#7A7468", "#D9480F", "#2F9E44", "#C92A2A", "#1971C2", "#E6F4EA", "#FDE7E7", "#FFE8D9",
                head="InterDisplay-Black.otf", body="InterDisplay-Bold.otf", light="Inter-Medium.otf"),
    # deep green money look
    "mint": _t("mint", "#0E2A24", "#123A31", "#17463B", "#F2FBF6", "#10201B", "#FFFFFF",
               "#8FB5A8", "#7CF2B0", "#7CF2B0", "#FF7A6B", "#6FB8FF", "#DDF7EA", "#FFE5E1", "#E3FBEF"),
    # dark charcoal with red accent (warnings / scams)
    "alert": _t("alert", "#16161C", "#202028", "#2A2A34", "#F5F5F7", "#16161C", "#FFFFFF",
                "#9A9AA8", "#FF5A4E", "#3DD68C", "#FF5A4E", "#62A8FF", "#E0F7EC", "#FFE3E0", "#FFE3E0",
                head="InterDisplay-Black.otf", body="InterDisplay-Bold.otf", light="Inter-Medium.otf"),
    # purple/blue evening
    "dusk": _t("dusk", "#1E1638", "#2A1F4D", "#33275C", "#FBF8FF", "#1A1430", "#FFFFFF",
               "#A79BC9", "#FFC857", "#5EE0A0", "#FF6B81", "#7AA8FF", "#E2F8EE", "#FFE5EA", "#FFF3D6"),
}


# ---------------------------------------------------------------- canvas
class Canvas:
    def __init__(self, theme: Theme):
        self.theme = theme
        self.im = Image.new("RGB", (W * SS, H * SS), theme.bg)
        self.d = ImageDraw.Draw(self.im)
        self.text_boxes = []  # (x0, y0, x1, y1, text, owner)
        self.low_y = 0.0  # lowest point of any scene shape drawn so far (hybrid style places its emoji below it)
        self.owner = "scene"
        self._fonts = {}

    # fonts ------------------------------------------------------------
    def font(self, size, role="head"):
        fname = {"head": self.theme.head_font, "body": self.theme.body_font,
                 "light": self.theme.light_font}.get(role, role)
        size = max(1, int(round(size * SS)))
        key = (fname, size)
        if key not in self._fonts:
            self._fonts[key] = ImageFont.truetype(os.path.join(FONT_DIR, fname), size)
        return self._fonts[key]

    # primitives ---------------------------------------------------------
    def _mark(self, y1):
        if self.owner.startswith("scene:") or self.owner == "header":
            self.low_y = max(self.low_y, y1)

    def rect(self, x, y, w, h, fill, r=0, outline=None, width=0):
        if w <= 0 or h <= 0:
            return
        if w < W * 0.98:  # full-width bands are backgrounds, not content
            self._mark(y + h)
        box = [x * SS, y * SS, (x + w) * SS, (y + h) * SS]
        r = min(r, w / 2, h / 2)
        if r > 0:
            self.d.rounded_rectangle(box, r * SS, fill=fill, outline=outline, width=int(width * SS))
        else:
            self.d.rectangle(box, fill=fill, outline=outline, width=int(width * SS))

    def circle(self, cx, cy, r, fill, outline=None, width=0):
        if r <= 0:
            return
        self._mark(cy + r)
        self.d.ellipse([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS], fill=fill,
                       outline=outline, width=int(width * SS))

    def ellipse(self, cx, cy, rx, ry, fill):
        self._mark(cy + ry)
        self.d.ellipse([(cx - rx) * SS, (cy - ry) * SS, (cx + rx) * SS, (cy + ry) * SS], fill=fill)

    def line(self, pts, fill, width, cap=True):
        if len(pts) < 2:
            return
        self.d.line([(x * SS, y * SS) for x, y in pts], fill=fill, width=max(1, int(width * SS)), joint="curve")
        if cap:
            for x, y in (pts[0], pts[-1]):
                self.circle(x, y, width / 2, fill)

    def poly(self, pts, fill):
        self._mark(max(y for _, y in pts))
        self.d.polygon([(x * SS, y * SS) for x, y in pts], fill=fill)

    def arc(self, cx, cy, r, a0, a1, fill, width):
        self.d.arc([(cx - r) * SS, (cy - r) * SS, (cx + r) * SS, (cy + r) * SS], a0, a1, fill=fill,
                   width=max(1, int(width * SS)))

    def dashed(self, p0, p1, fill, width, dash=18, gap=14):
        (x0, y0), (x1, y1) = p0, p1
        L = math.hypot(x1 - x0, y1 - y0)
        if L == 0:
            return
        ux, uy = (x1 - x0) / L, (y1 - y0) / L
        s = 0.0
        while s < L:
            b = min(s + dash, L)
            self.d.line([((x0 + ux * s) * SS, (y0 + uy * s) * SS), ((x0 + ux * b) * SS, (y0 + uy * b) * SS)],
                        fill=fill, width=max(1, int(width * SS)))
            s += dash + gap

    # text ---------------------------------------------------------------
    def text_width(self, s, size, role="head"):
        return self.d.textlength(s, font=self.font(size, role)) / SS

    def text(self, x, y, s, size, fill, anchor="mm", role="head", stroke=0, stroke_fill=None, record=True):
        if not s or size < 2:
            return
        f = self.font(size, role)
        sf = stroke_fill if stroke_fill is not None else (12, 14, 24)
        self.d.text((x * SS, y * SS), s, font=f, fill=fill, anchor=anchor, stroke_width=int(stroke * SS),
                    stroke_fill=sf)
        if record:
            bb = self.d.textbbox((x * SS, y * SS), s, font=f, anchor=anchor, stroke_width=int(stroke * SS))
            self.text_boxes.append((bb[0] / SS, bb[1] / SS, bb[2] / SS, bb[3] / SS, s, self.owner))

    def fit_size(self, s, size, max_w, role="head", min_size=20):
        """Largest size <= size so that s fits in max_w."""
        w = self.text_width(s, size, role)
        if w <= max_w:
            return size
        return max(min_size, size * max_w / w)

    def wrap(self, s, size, max_w, role="head"):
        words, lines, cur = s.split(), [], ""
        for w_ in words:
            test = (cur + " " + w_).strip()
            if self.text_width(test, size, role) <= max_w or not cur:
                cur = test
            else:
                lines.append(cur)
                cur = w_
        if cur:
            lines.append(cur)
        return lines

    def output(self):
        return self.im.reduce(SS)
