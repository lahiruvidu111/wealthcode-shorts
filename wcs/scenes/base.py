"""Shared scene helpers: context, background, header, character, overlays."""
from __future__ import annotations

import math

from ..canvas import (H, W, back_out, clamp, ease_out, lerp, mix, prog)

REGISTRY = {}


def scene(name):
    def deco(fn):
        REGISTRY[name] = fn
        return fn
    return deco


class Ctx:
    """What a scene function gets besides the canvas and time."""

    def __init__(self, spec, idx, timeline, brand_text="THE WEALTH CODE"):
        self.spec = spec
        self.idx = idx
        self.scene = spec.scenes[idx]
        self.p = self.scene.params
        self.tl = timeline
        a, b = timeline.windows[idx]
        self.dur = b - a
        self.brand_text = spec.meta.get("brand", brand_text)

    def cue(self, token, default=0.0):
        return self.tl.cue(self.idx, token, default)

    def words(self):
        return self.tl.scene_rel_words(self.idx)

    def spread(self, n, start=None, end=None):
        """n evenly spaced times across the narration of this scene."""
        ws = self.words()
        a = ws[0][1] if start is None else start
        b = ws[-1][2] if end is None else end
        if n <= 1:
            return [a]
        return [a + (b - a) * i / (n - 1) for i in range(n)]


# ---------------------------------------------------------------- layout pieces
def background(c):
    th = c.theme
    bands = 24
    for i in range(bands):
        y = i * H / bands
        c.rect(0, y, W, H / bands + 1, mix(th.bg, th.bg2, i / (bands - 1)))


def floor(c, y=1440):
    c.rect(0, y, W, H - y, c.theme.floor)


def brand(c, ctx):
    c.owner = "brand"
    c.text(W / 2, 150, ctx.brand_text, 30, c.theme.accent, role="head")
    c.owner = "scene"


def header(c, t, tag=None, headline=None, y_tag=230, size=72, max_w=920):
    """Animated pill tag + headline. Returns the y where content can start."""
    th = c.theme
    c.owner = "header"
    a = ease_out(prog(t, 0, 0.35))
    dy = (1 - a) * 40
    y = y_tag
    if tag and a > 0.02:
        tw = c.text_width(tag, 34) + 56
        c.rect(W / 2 - tw / 2, y + dy, tw, 66, th.accent, r=33)
        c.text(W / 2, y + 33 + dy, tag, 34, (255, 255, 255) if _dark(th.accent) else th.card_ink)
        y += 100
    if headline and a > 0.02:
        lines = c.wrap(headline, size, max_w)
        if len(lines) > 2:
            size *= 0.82
            lines = c.wrap(headline, size, max_w)
        for i, ln in enumerate(lines):
            s = c.fit_size(ln, size, max_w)
            c.text(W / 2, y + 40 + dy + i * size * 1.22, ln, s, th.text, stroke=5 if _dark(th.bg) else 0)
        y += 40 + len(lines) * size * 1.22
    c.owner = "scene"
    return y + 30


def _dark(col):
    r, g, b = col
    return (0.299 * r + 0.587 * g + 0.114 * b) < 140


def text_stroke(th):
    return 5 if _dark(th.bg) else 0


def coin(c, x, y, r):
    if r <= 1:
        return
    gold, dark = (236, 184, 76), (190, 140, 40)
    c.circle(x, y, r, dark)
    c.circle(x, y, r * .82, gold)
    if r > 12:
        c.text(x, y + r * .05, "$", r * 1.1, dark, record=False)


def check(c, cx, cy, r, x, col=None, mark=(255, 255, 255)):
    col = col or c.theme.good
    c.circle(cx, cy, r, col)
    if x <= 0:
        return
    p1 = (cx - r * .45, cy + r * .02)
    p2 = (cx - r * .1, cy + r * .38)
    p3 = (cx + r * .5, cy - r * .35)
    if x < .5:
        q = x / .5
        c.line([p1, (lerp(p1[0], p2[0], q), lerp(p1[1], p2[1], q))], mark, r * .22)
    else:
        q = (x - .5) / .5
        c.line([p1, p2, (lerp(p2[0], p3[0], q), lerp(p2[1], p3[1], q))], mark, r * .22)


def cross(c, cx, cy, r, col=None):
    col = col or c.theme.bad
    c.circle(cx, cy, r, col)
    d = r * .4
    c.line([(cx - d, cy - d), (cx + d, cy + d)], (255, 255, 255), r * .2)
    c.line([(cx + d, cy - d), (cx - d, cy + d)], (255, 255, 255), r * .2)


def arrow_down(c, x, y, col, t):
    ay = y + abs(math.sin(t * 4)) * 30
    c.rect(x - 14, ay, 28, 60, col, r=8)
    c.poly([(x - 44, ay + 50), (x + 44, ay + 50), (x, ay + 100)], col)


# ---------------------------------------------------------------- character
SKIN = (244, 211, 176)
SHIRT = (250, 250, 252)
JEANS = (61, 111, 209)
INK = (24, 26, 40)


def character(c, cx, fy, k=1.0, mood="neutral", walk=0.0, larm=None, rarm=None):
    """Round-head cartoon. fy = feet y. arm = (angle_deg, bend) or ("to", x, y)."""
    c.owner = "character"
    hr = 46 * k
    hip_y = fy - 150 * k
    neck_y = fy - 300 * k
    sw = math.sin(walk) * 22 * k
    for side, off in ((-1, sw), (1, -sw)):
        c.line([(cx + side * 14 * k, hip_y), (cx + side * 14 * k + off, fy)], JEANS, 30 * k)
        c.rect(cx + side * 14 * k + off - 20 * k, fy - 6 * k, 40 * k, 16 * k, INK, r=8 * k)
    c.rect(cx - 50 * k, neck_y + 10 * k, 100 * k, 160 * k, SHIRT, r=34 * k)
    c.rect(cx - 50 * k, hip_y - 16 * k, 100 * k, 26 * k, JEANS, r=10 * k)
    sh = neck_y + 40 * k
    hands = {}
    for side, arm in ((-1, larm), (1, rarm)):
        sx = cx + side * 44 * k
        if arm is None:
            arm = (12, 10)
        if arm[0] == "to":
            hx, hy = arm[1], arm[2]
            ex, ey = (sx + hx) / 2 + side * 10 * k, (sh + hy) / 2 + 14 * k
        else:
            ang, bend = arm
            a1 = math.radians(ang) * side
            ex, ey = sx + math.sin(a1) * 70 * k, sh + math.cos(a1) * 70 * k
            a2 = a1 + math.radians(bend) * side
            hx, hy = ex + math.sin(a2) * 70 * k, ey + math.cos(a2) * 70 * k
        c.line([(sx, sh), (ex, ey), (hx, hy)], SHIRT, 24 * k)
        c.circle(hx, hy, 15 * k, SKIN)
        hands[side] = (hx, hy)
    hy = neck_y - hr + 6 * k
    c.circle(cx, hy, hr, SKIN)
    ex = 15 * k
    if mood == "shock":
        for s in (-1, 1):
            c.circle(cx + s * ex, hy - 6 * k, 8 * k, (255, 255, 255))
            c.circle(cx + s * ex, hy - 6 * k, 4.5 * k, INK)
        c.circle(cx, hy + 20 * k, 9 * k, INK)
    else:
        for s in (-1, 1):
            c.circle(cx + s * ex, hy - 6 * k, 5 * k, INK)
        if mood == "happy":
            c.arc(cx, hy + 6 * k, 16 * k, 20, 160, INK, 4 * k)
        elif mood == "sad":
            c.arc(cx, hy + 30 * k, 14 * k, 200, 340, INK, 4 * k)
        elif mood == "unsure":
            c.line([(cx - 10 * k, hy + 20 * k), (cx + 12 * k, hy + 15 * k)], INK, 4 * k)
        else:
            c.line([(cx - 9 * k, hy + 18 * k), (cx + 9 * k, hy + 18 * k)], INK, 4 * k)
    c.owner = "scene"
    return hands


POSES = {
    "idle": dict(larm=(12, 10), rarm=(12, 10)),
    "wave": dict(larm=(10, 8), rarm=(150, 20)),
    "shrug": dict(larm=(70, -90), rarm=(70, -90)),
    "point": dict(larm=(12, 10), rarm=(95, 0)),
    "hold": dict(larm=(35, 55), rarm=(35, 55)),
}


def draw_character(c, t, ctx, spec_char):
    """Character block from the scene spec: {"x":820,"y":1450,"scale":1,"mood":"happy",
    "pose":"wave","mood_at":"@word","mood_after":"shock","floor":true}"""
    if not spec_char:
        return
    x = spec_char.get("x", 820)
    y = spec_char.get("y", 1450)
    k = spec_char.get("scale", 1.0)
    mood = spec_char.get("mood", "neutral")
    if "mood_after" in spec_char and t >= ctx.cue(spec_char.get("mood_at"), 1e9):
        mood = spec_char["mood_after"]
    pose = POSES.get(spec_char.get("pose", "idle"), POSES["idle"])
    if spec_char.get("floor", True):
        floor(c, y - 10)
    character(c, x, y, k, mood, **pose)


# ---------------------------------------------------------------- overlays
def draw_overlays(c, t, ctx, overlays):
    """Generic pop-ups usable on any scene.

    {"kind":"stamp","text":"PAID","tone":"good","at":"@paid","x":540,"y":800}
    {"kind":"badge","text":"20%+","sub":"interest","tone":"bad","at":2.0,"x":540,"y":900}
    {"kind":"callout","text":"Not on your list","tone":"bad","at":"@list","x":540,"y":1300}
    """
    th = c.theme
    c.owner = "overlay"
    for ov in overlays or []:
        at = ctx.cue(ov.get("at"), 0.0)
        until = ctx.cue(ov.get("until"), 1e9)
        if t < at or t > until:
            continue
        s = back_out(prog(t, at, at + 0.35))
        if s <= 0.05:
            continue
        kind = ov.get("kind", "badge")
        col = th.tone(ov.get("tone", "accent"))
        x, y = ov.get("x", W / 2), ov.get("y", 900)
        txt = ov.get("text", "")
        size = ov.get("size", 64 if kind == "stamp" else 52)
        tw = c.text_width(txt, size) + 80
        if kind == "stamp":
            h = size * 1.9
            c.rect(x - tw / 2 * s, y - h / 2 * s, tw * s, h * s, None, r=16, outline=col, width=10)
            if s > .9:
                c.text(x, y, txt, size, col)
        elif kind == "callout":
            h = size * 1.8
            c.rect(x - tw / 2 * s, y - h / 2 * s, tw * s, h * s, th.soft(ov.get("tone")), r=h / 2)
            if s > .9:
                c.text(x, y, txt, size, col)
        else:  # badge
            sub = ov.get("sub")
            h = size * (2.6 if sub else 1.8)
            w = max(tw, c.text_width(sub or "", size * .55, "body") + 80)
            c.rect(x - w / 2 * s, y - h / 2 * s, w * s, h * s, th.soft(ov.get("tone")), r=24)
            if s > .9:
                if sub:
                    c.text(x, y - size * .5, sub, size * .55, col, role="body")
                    c.text(x, y + size * .35, txt, size, col)
                else:
                    c.text(x, y, txt, size, col)
    c.owner = "scene"


def fmt_money(v, prefix="$", suffix="", decimals=0):
    if decimals:
        s = f"{v:,.{decimals}f}"
    else:
        s = f"{int(round(v)):,}"
    neg = s.startswith("-")
    s = s.lstrip("-")
    return f"{'-' if neg else ''}{prefix}{s}{suffix}"
