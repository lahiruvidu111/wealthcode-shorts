"""Automatic layout checks + contact sheet.

Samples frames, inspects every recorded text box, and reports:
  error   : text outside the frame
  warning : text under the Shorts UI (bottom band / right button column),
            or two texts overlapping
"""
from __future__ import annotations

from PIL import Image, ImageDraw

from .canvas import FPS, H, SAFE_BOTTOM, W

EDGE = 16


def _overlap(a, b):
    x0, y0 = max(a[0], b[0]), max(a[1], b[1])
    x1, y1 = min(a[2], b[2]), min(a[3], b[3])
    if x1 <= x0 or y1 <= y0:
        return 0.0
    inter = (x1 - x0) * (y1 - y0)
    small = min((a[2] - a[0]) * (a[3] - a[1]), (b[2] - b[0]) * (b[3] - b[1]))
    return inter / small if small > 0 else 0.0


def sample_times(comp, step=0.5):
    times = []
    for i, (a, b) in enumerate(comp.tl.windows):
        t = a + 0.2
        while t < b - 0.05:
            times.append(t)
            t += step
        times.append(max(a, b - 2 / FPS))
    return times


def check(comp, step=0.5):
    issues = {}
    for T in sample_times(comp, step):
        c, idx, rel = comp.canvas_at(T)
        boxes = c.text_boxes
        for bx in boxes:
            x0, y0, x1, y1, txt, owner = bx
            if x0 < EDGE or x1 > W - EDGE or y0 < 0 or y1 > H:
                issues.setdefault(("error", idx, "off-canvas", txt), round(T, 2))
            if owner != "caption":
                if y1 > SAFE_BOTTOM:
                    issues.setdefault(("warning", idx, "under bottom UI band", txt), round(T, 2))
                if x1 > 1000 and 1000 < y1 and y0 < SAFE_BOTTOM:
                    issues.setdefault(("warning", idx, "under right-side buttons", txt), round(T, 2))
        for i in range(len(boxes)):
            for j in range(i + 1, len(boxes)):
                a, b = boxes[i], boxes[j]
                if "overlay" in (a[5], b[5]):
                    continue  # stamps/badges are meant to sit on top
                if a[5] == "caption" and b[5] == "caption":
                    continue
                if _overlap(a, b) > 0.2:
                    key = ("warning", idx, "text overlap", f"'{a[4]}' x '{b[4]}'")
                    issues.setdefault(key, round(T, 2))
    out = [{"level": k[0], "scene": k[1], "issue": k[2], "text": k[3], "t": v} for k, v in issues.items()]
    out.sort(key=lambda r: (r["level"] != "error", r["scene"], r["t"]))
    return out


def contact_sheet(comp, path, per_scene=2, thumb_w=270):
    thumbs = []
    for i, (a, b) in enumerate(comp.tl.windows):
        for k in range(per_scene):
            T = a + (b - a) * (k + 1) / (per_scene + 0.3)
            thumbs.append((i, T, comp.frame(T)))
    th_h = int(thumb_w * H / W)
    cols = min(8, len(thumbs))
    rows = (len(thumbs) + cols - 1) // cols
    sheet = Image.new("RGB", (cols * thumb_w, rows * (th_h + 26)), (0, 0, 0))
    d = ImageDraw.Draw(sheet)
    for n, (i, T, im) in enumerate(thumbs):
        x, y = (n % cols) * thumb_w, (n // cols) * (th_h + 26)
        sheet.paste(im.resize((thumb_w, th_h)), (x, y + 26))
        d.text((x + 6, y + 6), f"scene {i}  t={T:.1f}s", fill=(255, 255, 255))
    sheet.save(path, quality=85)
    return path
