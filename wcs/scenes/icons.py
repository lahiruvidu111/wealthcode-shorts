"""Small vector icons used by scenes (all drawn, no image files)."""
from __future__ import annotations

from ..canvas import mix

PHONE = (18, 20, 34)
SCREEN = (245, 246, 250)


def phone(c, cx, cy, w=420, h=760):
    c.rect(cx - w / 2, cy - h / 2, w, h, PHONE, r=56)
    c.rect(cx - w / 2 + 18, cy - h / 2 + 18, w - 36, h - 36, SCREEN, r=42)
    c.rect(cx - 50, cy - h / 2 + 30, 100, 16, PHONE, r=8)
    return cx - w / 2 + 18, cy - h / 2 + 18, w - 36, h - 36


def sneaker(c, x, y, s, col):
    c.rect(x - 70 * s, y - 20 * s, 140 * s, 45 * s, col, r=20 * s)
    c.rect(x - 70 * s, y - 55 * s, 70 * s, 50 * s, col, r=18 * s)
    c.rect(x - 75 * s, y + 18 * s, 150 * s, 16 * s, (255, 255, 255), r=8 * s)


def post(c, x, y, w, h, kind, col):
    c.rect(x, y, w, h, (255, 255, 255), r=16)
    img_h = max(20, h - 60)
    c.rect(x + 12, y + 10, w - 24, img_h - 10, mix(col, (255, 255, 255), .75), r=12)
    cy = y + img_h / 2 + 5
    s = min(1.0, img_h / 140)
    if kind == "shoe":
        sneaker(c, x + w / 2, cy + 10 * s, s, col)
    elif kind == "bag":
        c.rect(x + w / 2 - 45 * s, cy - 35 * s, 90 * s, 80 * s, col, r=10)
        c.arc(x + w / 2, cy - 35 * s, 28 * s, 180, 360, mix(col, (0, 0, 0), .3), 7 * s)
    else:
        c.circle(x + w / 2, cy, 36 * s, col)
    c.rect(x + 16, y + h - 38, w * .5, 12, (210, 214, 225), r=6)
    c.rect(x + w - 112, y + h - 46, 96, 30, (60, 120, 230), r=15)
    c.text(x + w - 64, y + h - 31, "Shop", 17, (255, 255, 255), record=False)


def eye(c, x, y, r=26):
    c.ellipse(x, y, r * 1.5, r, (255, 255, 255))
    c.circle(x, y, r * .6, (24, 26, 40))


def bank(c, cx, cy, s=1.0):
    w = 300 * s
    base = cy + 120 * s
    top = cy - 140 * s
    light, mid = (232, 236, 246), (210, 216, 232)
    c.rect(cx - w / 2 - 20 * s, base - 26 * s, w + 40 * s, 26 * s, mid, r=4)
    c.poly([(cx - w / 2 - 26 * s, top + 70 * s), (cx, top), (cx + w / 2 + 26 * s, top + 70 * s)], light)
    c.rect(cx - w / 2 - 8 * s, top + 70 * s, w + 16 * s, 28 * s, mid)
    for i in range(5):
        x = cx - w / 2 + 18 * s + i * (w - 36 * s) / 4
        c.rect(x - 13 * s, top + 98 * s, 26 * s, base - 26 * s - top - 98 * s, light)
    c.text(cx, top + 84 * s, "BANK", 20 * s, (24, 26, 40), record=False)


def wallet(c, cx, cy, s=1.0):
    c.rect(cx - 120 * s, cy - 80 * s, 240 * s, 160 * s, (122, 82, 52), r=22 * s)
    c.rect(cx - 120 * s, cy - 80 * s, 240 * s, 40 * s, (100, 66, 42), r=22 * s)
    c.rect(cx + 50 * s, cy - 20 * s, 90 * s, 60 * s, (100, 66, 42), r=14 * s)
    c.circle(cx + 85 * s, cy + 10 * s, 10 * s, (236, 184, 76))


def card(c, cx, cy, s=1.0, col=(40, 60, 130)):
    c.rect(cx - 150 * s, cy - 95 * s, 300 * s, 190 * s, col, r=20 * s)
    c.rect(cx - 115 * s, cy - 45 * s, 50 * s, 38 * s, (236, 184, 76), r=6 * s)
    c.rect(cx - 115 * s, cy + 35 * s, 200 * s, 14 * s, (210, 214, 235), r=7 * s)


def person(c, cx, cy, s=1.0, col=(120, 130, 170)):
    c.circle(cx, cy - 80 * s, 46 * s, col)
    c.rect(cx - 60 * s, cy - 25 * s, 120 * s, 150 * s, col, r=40 * s)


def store(c, cx, cy, s=1.0):
    c.rect(cx - 140 * s, cy - 60 * s, 280 * s, 180 * s, (232, 236, 246), r=10)
    for i in range(5):
        col = (230, 88, 64) if i % 2 == 0 else (255, 255, 255)
        c.rect(cx - 150 * s + i * 60 * s, cy - 110 * s, 60 * s, 60 * s, col)
    c.rect(cx - 40 * s, cy + 20 * s, 80 * s, 100 * s, (90, 150, 240), r=6)


def piggy(c, cx, cy, s=1.0):
    pink = (240, 150, 175)
    c.ellipse(cx, cy, 130 * s, 100 * s, pink)
    c.circle(cx + 120 * s, cy - 10 * s, 36 * s, (230, 130, 160))
    c.poly([(cx - 40 * s, cy - 90 * s), (cx - 10 * s, cy - 140 * s), (cx + 10 * s, cy - 85 * s)], pink)
    for dx in (-70, 50):
        c.rect(cx + dx * s, cy + 70 * s, 30 * s, 50 * s, pink, r=8)
    c.rect(cx - 30 * s, cy - 104 * s, 60 * s, 12 * s, (90, 60, 70), r=6)
    c.circle(cx + 60 * s, cy - 30 * s, 8 * s, (40, 30, 40))


ICONS = {"bank": bank, "wallet": wallet, "card": card, "person": person, "store": store, "piggy": piggy}


def draw(c, name, cx, cy, s=1.0):
    fn = ICONS.get(name)
    if fn is None:
        raise ValueError(f"unknown icon '{name}', choose from {sorted(ICONS)}")
    fn(c, cx, cy, s)
