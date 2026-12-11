"""The reusable scene types. Each is fn(c, t, ctx, top) where `top` is the y
below the header. Times come from ctx.cue(...) so animations land on words.

Shared conventions for params:
  *_at   : cue -> number of seconds, "@word", "@word#2", "start", "end"
  tone   : accent | good | bad | neutral | blue
"""
from __future__ import annotations

import math

from ..canvas import W, back_out, clamp, ease_in_out, ease_out, lerp, mix, prog
from .base import (arrow_down, check, coin, cross, fmt_money, scene, text_stroke)
from . import icons


# ------------------------------------------------------------------ story_text
@scene("story_text")
def story_text(c, t, ctx, top):
    """Big lines that appear on cue. Great for hooks and story beats.
    params: lines: [{text, at, tone, size}], y (optional), align center."""
    th = c.theme
    lines = ctx.p.get("lines", [])
    y = ctx.p.get("y", max(top + 40, 520))
    times = ctx.spread(len(lines), start=0.0, end=max(0.0, ctx.words()[-1][1]))
    for i, ln in enumerate(lines):
        at = ctx.cue(ln.get("at"), times[i])
        a = ease_out(prog(t, at, at + 0.3))
        size = ln.get("size", 84)
        rows = c.wrap(ln["text"], size, 940)
        h = size * 1.2 * len(rows)
        if a > 0:
            col = th.tone(ln.get("tone", "text"))
            for j, r in enumerate(rows):
                s = c.fit_size(r, size, 940)
                c.text(W / 2, y + j * size * 1.2 + (1 - a) * 30, r, s, col, stroke=text_stroke(th))
        y += h + 40


# ------------------------------------------------------------------ big_number
@scene("big_number")
def big_number(c, t, ctx, top):
    """A number that counts up. params: value, from, prefix, suffix, decimals,
    count_at, count_dur, label_top, label_bottom, tone, size, y"""
    p, th = ctx.p, c.theme
    y = p.get("y", top + 220)
    at = ctx.cue(p.get("count_at"), 0.2)
    dur = p.get("count_dur", 1.4)
    k = ease_in_out(prog(t, at, at + dur))
    v = lerp(p.get("from", 0), p["value"], k)
    txt = fmt_money(v, p.get("prefix", ""), p.get("suffix", ""), p.get("decimals", 0))
    size = c.fit_size(fmt_money(p["value"], p.get("prefix", ""), p.get("suffix", ""), p.get("decimals", 0)),
                      p.get("size", 180), 940)
    done = k >= 1
    col = th.tone(p.get("tone", "accent")) if done else th.text
    pop = 1 + 0.08 * math.sin(prog(t, at + dur, at + dur + 0.25) * math.pi)
    if p.get("label_top"):
        c.text(W / 2, y - size * 0.75, p["label_top"], 46, th.muted if th.text != th.card_ink else th.muted,
               role="body")
    c.text(W / 2, y, txt, size * pop, col, stroke=text_stroke(th) + 1)
    if p.get("label_bottom"):
        lb_at = ctx.cue(p.get("label_bottom_at"), at + dur)
        if t >= lb_at:
            c.text(W / 2, y + size * 0.75, p["label_bottom"], 46, th.text, role="body")


# ------------------------------------------------------------------ versus
@scene("versus")
def versus(c, t, ctx, top):
    """Two cards side by side. params: left/right {label, value, sub, tone},
    left_at, right_at, highlight ('left'|'right'), highlight_at,
    verdict {text, tone, at}"""
    p, th = ctx.p, c.theme
    y = p.get("y", top + 20)
    cw, ch = 430, 380
    sides = [("left", 90), ("right", 560)]
    for name, x in sides:
        d = p.get(name, {})
        at = ctx.cue(p.get(f"{name}_at"), 0.3 if name == "left" else 0.9)
        a = ease_out(prog(t, at, at + 0.35))
        if a <= 0:
            continue
        yy = y + (1 - a) * 50
        c.rect(x, yy, cw, ch, th.card, r=26)
        c.text(x + cw / 2, yy + 60, d.get("label", ""), c.fit_size(d.get("label", ""), 36, cw - 40, "body"),
               th.card_ink, role="body")
        val = str(d.get("value", ""))
        c.text(x + cw / 2, yy + 190, val, c.fit_size(val, 110, cw - 100),  # clear of the VS badge
               th.tone(d.get("tone", "ink")))
        if d.get("sub"):
            c.text(x + cw / 2, yy + 310, d["sub"], c.fit_size(d["sub"], 30, cw - 40, "light"), th.muted,
                   role="light")
    if t >= ctx.cue(p.get("right_at"), 0.9):
        c.circle(W / 2, y + ch / 2, 46, th.accent)
        c.text(W / 2, y + ch / 2 - 2, "vs", 34, (255, 255, 255) if sum(th.accent) < 500 else th.card_ink)
    hl = p.get("highlight")
    if hl:
        at = ctx.cue(p.get("highlight_at"), ctx.dur * 0.6)
        if t >= at:
            x = 90 if hl == "left" else 560
            col = th.tone(p.get(hl, {}).get("tone", "good"))
            c.rect(x - 6, y - 6, cw + 12, ch + 12, None, r=30, outline=col, width=10)
    v = p.get("verdict")
    if v:
        at = ctx.cue(v.get("at"), ctx.dur * 0.7)
        s = back_out(prog(t, at, at + 0.35))
        if s > 0.05:
            vy = y + ch + 50
            col = th.tone(v.get("tone", "good"))
            c.rect(90, vy, 900 * s, 110 * s, col, r=30)
            if s > .9:
                c.text(W / 2, vy + 55, v["text"], c.fit_size(v["text"], 46, 840), (255, 255, 255))


# ------------------------------------------------------------------ checklist
@scene("checklist")
def checklist(c, t, ctx, top):
    """params: items [{text, at}], style 'check'|'cross'"""
    p, th = ctx.p, c.theme
    items = p.get("items", [])
    y = p.get("y", top + 10)
    times = ctx.spread(len(items), start=ctx.words()[0][1] + 0.4)
    row = 140
    ats = [ctx.cue(it.get("at"), times[i]) for i, it in enumerate(items)]
    first = min(ats) if ats else 0
    if t < first - 0.25:
        return
    visible = max(1, sum(1 for a in ats if t >= a))
    grow = ease_out(prog(t, first - 0.25, first + 0.1))
    c.rect(90, y, 900, (60 + row * visible) * grow if visible == 1 else 60 + row * visible, th.card, r=28)
    for i, it in enumerate(items):
        at = ats[i]
        a = ease_out(prog(t, at, at + 0.4))
        yy = y + 30 + row / 2 + i * row
        if a <= 0:
            continue
        if p.get("style") == "cross":
            cross(c, 170, yy, 40)
        else:
            check(c, 170, yy, 40, prog(t, at + 0.1, at + 0.5))
        s = c.fit_size(it["text"], 46, 700, "body")
        c.text(240 + (1 - a) * 30, yy, it["text"], s, th.card_ink, anchor="lm", role="body")


# ------------------------------------------------------------------ line_chart
def _fv(months, m, r):
    i = r / 12
    return m * months if i == 0 else m * ((1 + i) ** months - 1) / i


def series_value(sr, months):
    kind = sr.get("kind", "linear")
    if kind == "linear":
        return sr.get("monthly", 0) * months + sr.get("start", 0)
    if kind == "compound":
        return _fv(months, sr.get("monthly", 0), sr.get("rate", 0.08)) + \
            sr.get("start", 0) * (1 + sr.get("rate", 0.08) / 12) ** months
    pts = sr["points"]  # [[year, value], ...]
    yr = months / 12
    for (x0, y0), (x1, y1) in zip(pts, pts[1:]):
        if x0 <= yr <= x1:
            return lerp(y0, y1, (yr - x0) / (x1 - x0) if x1 > x0 else 0)
    return pts[-1][1]


@scene("line_chart")
def line_chart(c, t, ctx, top):
    """params: years, series [{label, tone, kind linear|compound|points, monthly,
    rate, start, points}], draw_at, draw_dur, prefix, note"""
    p, th = ctx.p, c.theme
    years = p.get("years", 30)
    series = p["series"]
    months_total = years * 12
    finals = [series_value(s, months_total) for s in series]
    vmax = p.get("y_max") or _nice_max(max(finals))
    x0, y0, w, h = 170, top + 60, 790, 600
    grid = (mix(th.bg, th.text, .14))
    for k in range(5):
        v = vmax * k / 4
        yy = y0 + h - h * k / 4
        c.line([(x0, yy), (x0 + w, yy)], grid, 2, cap=False)
        c.text(x0 - 16, yy, _short_money(v, p.get("prefix", "$")), 26, th.muted, anchor="rm", role="body")
    for k in range(4):
        yr = round(years * k / 3)
        c.text(x0 + w * k / 3, y0 + h + 36, f"Yr {yr}", 26, th.muted, role="body")
    at = ctx.cue(p.get("draw_at"), 0.4)
    dur = p.get("draw_dur", max(2.0, ctx.dur - at - 1.0))
    k = ease_in_out(prog(t, at, at + dur))
    n = max(2, int(months_total * k))
    for s in series:
        col = th.tone(s.get("tone", "accent"))
        pts = []
        for m in range(0, n + 1, max(1, months_total // 120)):
            pts.append((x0 + w * m / months_total, y0 + h - h * series_value(s, m) / vmax))
        if len(pts) > 1:
            c.line(pts, col, s.get("width", 9))
            c.circle(*pts[-1], 13, col)
    if k >= 1:
        for i, (s, f) in enumerate(zip(series, finals)):
            col = th.tone(s.get("tone", "accent"))
            by = y0 + 10 + i * 118
            c.rect(x0 + 40, by, 330, 104, th.soft(s.get("tone")), r=18)
            c.text(x0 + 205, by + 32, s.get("label", ""), 28, col, role="body")
            c.text(x0 + 205, by + 72, fmt_money(f, p.get("prefix", "$")), 44, col)
    if p.get("note"):
        c.text(W / 2, y0 + h + 100, p["note"], 28, th.muted, role="light")


def _nice_max(v):
    if v <= 0:
        return 1
    mag = 10 ** int(math.floor(math.log10(v)))
    for m in (1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10):
        if v * 1.05 <= m * mag:
            return m * mag
    return 10 * mag


def _short_money(v, prefix="$"):
    if v >= 1_000_000:
        return f"{prefix}{v / 1_000_000:.1f}M".replace(".0M", "M")
    if v >= 1000:
        return f"{prefix}{v / 1000:.0f}k"
    return f"{prefix}{v:.0f}"


# ------------------------------------------------------------------ bar_chart
@scene("bar_chart")
def bar_chart(c, t, ctx, top):
    """params: title, bars [{label, value}], highlight (index), prefix, suffix,
    show_values, grow_at, threshold {value, label, at}, note"""
    p, th = ctx.p, c.theme
    bars = p["bars"]
    x0, y0, w, h = 120, top + 60, 840, 560
    if p.get("title"):
        c.text(x0, y0 - 20, p["title"], 32, th.text, anchor="lm", role="body")
    vmax = max(max(b["value"] for b in bars), (p.get("threshold") or {}).get("value", 0)) * 1.15
    bw = w / len(bars)
    base = y0 + h
    g = ease_out(prog(t, ctx.cue(p.get("grow_at"), 0.3), ctx.cue(p.get("grow_at"), 0.3) + 1.2))
    hl = p.get("highlight")
    for i, b in enumerate(bars):
        bh = (h - 60) * b["value"] / vmax * g
        col = th.accent if i == hl else th.blue
        c.rect(x0 + i * bw + 10, base - bh, bw - 20, bh, col, r=10)
        lab = b.get("label", "")
        c.text(x0 + i * bw + bw / 2, base + 34, lab, c.fit_size(lab, 28, bw - 6, "body"), th.text, role="body",
               stroke=3)
        if p.get("show_values") and g >= 1:
            val = fmt_money(b["value"], p.get("prefix", ""), p.get("suffix", ""))
            vy = base - bh - 28
            thv = (p.get("threshold") or {}).get("value")
            if thv is not None and abs(vy - (base - (h - 60) * thv / vmax)) < 26:  # don't sit on the dashed line
                vy = base - (h - 60) * thv / vmax - 30
            c.text(x0 + i * bw + bw / 2, vy, val, c.fit_size(val, 30, bw - 6), th.text, stroke=3)
    thr = p.get("threshold")
    if thr:
        at = ctx.cue(thr.get("at"), 1.5)
        q = ease_out(prog(t, at, at + 0.5))
        if q > 0:
            ly = base - (h - 60) * thr["value"] / vmax
            c.dashed((x0, ly), (lerp(x0, x0 + w, q), ly), th.accent, 7)
            if q >= 1 and thr.get("label"):  # a legend in the title row: never on top of the bars' values
                lab = thr["label"]
                lw = c.text_width(lab, 28, "body")
                tw = c.text_width(p.get("title") or "", 32, "body")
                ry = y0 - 20 if tw + lw + 110 < w else y0 + 22  # its own row when the title is long
                c.dashed((x0 + w - lw - 80, ry), (x0 + w - lw - 24, ry), th.accent, 6)
                c.text(x0 + w, ry, lab, 28, th.text, anchor="rm", role="body", stroke=3)
    if p.get("note"):
        c.text(W / 2, base + 100, p["note"], 30, th.text, role="body", stroke=3)


# ------------------------------------------------------------------ statement
@scene("statement")
def statement(c, t, ctx, top):
    """Bank statement / receipt. params: title, rows [{name, amount}], highlight
    (index), highlight_at, total {label, amount, at}"""
    p, th = ctx.p, c.theme
    rows = p.get("rows", [])
    y = p.get("y", top + 10)
    rh = 96
    tot = p.get("total")
    hgt = 120 + rh * len(rows) + (110 if tot else 20)
    c.rect(110, y, 860, hgt, th.card, r=28)
    c.text(160, y + 62, p.get("title", "Bank statement"), 38, th.card_ink, anchor="lm")
    times = ctx.spread(len(rows), start=0.2, end=min(ctx.dur * 0.5, 2.5))
    hl = p.get("highlight")
    hl_at = ctx.cue(p.get("highlight_at"), ctx.dur * 0.4)
    for i, r in enumerate(rows):
        at = times[i]
        if t < at:
            continue
        yy = y + 150 + i * rh
        on = i == hl and t >= hl_at
        if on:
            pulse = .5 + .5 * math.sin((t - hl_at) * 6)
            c.rect(130, yy - 40, 820, 80, mix(th.soft_bad, th.bad, .15 * pulse), r=16)
        col = th.bad if on else th.card_ink
        c.text(160, yy, r["name"], c.fit_size(r["name"], 36, 520, "body"), col, anchor="lm",
               role="head" if on else "body")
        c.text(920, yy, r["amount"], 36, col, anchor="rm", role="head" if on else "body")
    if tot:
        at = ctx.cue(tot.get("at"), ctx.dur * 0.7)
        if t >= at:
            yy = y + 150 + len(rows) * rh + 10
            c.rect(150, yy - 50, 780, 4, th.muted)
            c.text(160, yy, tot.get("label", "Total"), 40, th.card_ink, anchor="lm")
            c.text(920, yy, tot["amount"], 44, th.tone(tot.get("tone", "bad")), anchor="rm")


# ------------------------------------------------------------------ tile_grid
@scene("tile_grid")
def tile_grid(c, t, ctx, top):
    """Tiles that light up one by one (months, years, days).
    params: count, cols, labels (list) or label_fmt '{i}', tile_text, tone,
    fill_at, fill_dur, per_tile (value), counter {label, prefix, suffix}, total {text, at}"""
    p, th = ctx.p, c.theme
    n = p.get("count", 12)
    cols = p.get("cols", 4)
    rows = math.ceil(n / cols)
    gap = 18
    tw = (900 - gap * (cols - 1)) / cols
    th_ = min(tw * 0.8, (620 - gap * (rows - 1)) / rows)
    y0 = p.get("y", top + 10)
    at = ctx.cue(p.get("fill_at"), 0.4)
    dur = p.get("fill_dur", max(1.0, min(3.5, ctx.dur - at - 1.2)))
    lit = int(prog(t, at, at + dur) * n + 1e-6)
    col = th.tone(p.get("tone", "bad"))
    labels = p.get("labels")
    for i in range(n):
        r_, c_ = divmod(i, cols)
        x = 90 + c_ * (tw + gap)
        y = y0 + r_ * (th_ + gap)
        on = i < lit
        c.rect(x, y, tw, th_, col if on else mix(th.bg, th.text, .12), r=14)
        lab = labels[i] if labels else p.get("label_fmt", "{i}").format(i=i + 1)
        txtc = (255, 255, 255) if on else th.muted
        sub = p.get("tile_text")
        if sub and th_ > 110:
            c.text(x + tw / 2, y + th_ * .33, lab, c.fit_size(lab, th_ * .26, tw - 10), txtc)
            c.text(x + tw / 2, y + th_ * .68, sub if on else "", c.fit_size(sub, th_ * .28, tw - 10), txtc)
        else:
            c.text(x + tw / 2, y + th_ / 2, lab, c.fit_size(lab, th_ * .38, tw - 10), txtc)
    yb = y0 + rows * (th_ + gap) + 40
    cnt = p.get("counter")
    if cnt:
        v = p.get("per_tile", 0) * min(lit, n)
        c.text(W / 2, yb + 30, cnt.get("label", ""), 44, th.text, role="body")
        c.text(W / 2, yb + 130, fmt_money(v, cnt.get("prefix", "$"), cnt.get("suffix", "")), 100, col,
               stroke=text_stroke(th))
    tot = p.get("total")
    if tot and t >= ctx.cue(tot.get("at"), at + dur):
        s = back_out(prog(t, ctx.cue(tot.get("at"), at + dur), ctx.cue(tot.get("at"), at + dur) + .35))
        c.text(W / 2, yb + (240 if cnt else 60), tot["text"], 78 * (.6 + .4 * s), th.accent,
               stroke=text_stroke(th))


# ------------------------------------------------------------------ progress
@scene("progress")
def progress(c, t, ctx, top):
    """Cart / goal progress bar. params: title, from, to, target, prefix,
    change_at, need_fmt 'Add {need} more for FREE shipping', done_text"""
    p, th = ctx.p, c.theme
    x0, y0, w = 140, p.get("y", top + 20), 800
    c.rect(x0, y0, w, 560, th.card, r=28)
    c.text(x0 + 50, y0 + 70, p.get("title", "My Cart"), 42, th.card_ink, anchor="lm")
    at = ctx.cue(p.get("change_at"), ctx.dur * 0.5)
    k = ease_in_out(prog(t, at, at + 0.8))
    val = lerp(p["from"], p.get("to", p["from"]), k)
    target = p["target"]
    pre = p.get("prefix", "$")
    c.text(x0 + 50, y0 + 150, "Total", 30, th.muted, anchor="lm", role="light")
    c.text(x0 + 50, y0 + 225, fmt_money(val, pre, decimals=2), 84, th.card_ink, anchor="lm")
    by = y0 + 330
    done = val >= target
    c.rect(x0 + 50, by, w - 100, 36, mix(th.card, th.card_ink, .12), r=18)
    c.rect(x0 + 50, by, (w - 100) * clamp(val / target), 36, th.good if done else th.accent, r=18)
    c.text(x0 + w - 50, by - 30, fmt_money(target, pre), 30, th.card_ink, anchor="rm")
    if done:
        msg = p.get("done_text", "Goal reached!")
        c.text(x0 + w / 2, by + 110, msg, c.fit_size(msg, 44, w - 80), th.good)
    else:
        msg = p.get("need_fmt", "Add {need} more").format(need=fmt_money(target - val, pre))
        c.text(x0 + w / 2, by + 110, msg, c.fit_size(msg, 38, w - 80, "body"), th.card_ink, role="body")


# ------------------------------------------------------------------ flow
@scene("flow")
def flow(c, t, ctx, top):
    """Coins moving from one thing to another.
    params: from {label, icon}, to {label, icon}, coins, start_at, end_at,
    counter {from, to, prefix, label, tone}"""
    p, th = ctx.p, c.theme
    y = p.get("y", top + 260)
    a, b = p.get("from", {}), p.get("to", {})
    ax, bx = 250, 830
    for d, x in ((a, ax), (b, bx)):
        icons.draw(c, d.get("icon", "wallet"), x, y, 1.0)
        c.text(x, y + 170, d.get("label", ""), c.fit_size(d.get("label", ""), 40, 400, "body"), th.text,
               role="body")
    st = ctx.cue(p.get("start_at"), 0.5)
    en = ctx.cue(p.get("end_at"), max(st + 1.5, ctx.dur - 1.0))
    n = p.get("coins", 8)
    for i in range(n):
        s0 = lerp(st, en - 0.9, i / max(1, n - 1))
        q = prog(t, s0, s0 + 0.9)
        if 0 < q < 1:
            coin(c, lerp(ax, bx, q), y - math.sin(q * math.pi) * 200, 30)
    cnt = p.get("counter")
    if cnt:
        k = ease_in_out(prog(t, st, en))
        v = lerp(cnt.get("from", 0), cnt["to"], k)
        c.text(W / 2, y + 330, cnt.get("label", ""), 40, th.text, role="body", stroke=3)
        c.text(W / 2, y + 430, fmt_money(v, cnt.get("prefix", "$")), 96, th.tone(cnt.get("tone", "bad")),
               stroke=text_stroke(th))


# ------------------------------------------------------------------ phone_feed
@scene("phone_feed")
def phone_feed(c, t, ctx, top):
    """Phone with posts appearing. params: posts (int), kind shoe|bag|dot,
    tone, fill_at, fill_dur, counter_fmt 'x{n}', side_text"""
    p, th = ctx.p, c.theme
    cx, cy = 360, max(top + 420, 960)
    sx, sy, sw, sh = icons.phone(c, cx, cy, 440, 780)
    n = p.get("posts", 4)
    at = ctx.cue(p.get("fill_at"), 0.3)
    dur = p.get("fill_dur", 2.0)
    k = min(n, int(prog(t, at, at + dur) * n + 1e-6) + 1)
    ph = (sh - 80) / n
    for i in range(k):
        icons.post(c, sx + 20, sy + 60 + i * ph, sw - 40, ph - 14, p.get("kind", "shoe"),
                   th.tone(p.get("tone", "bad")))
    fmt = p.get("counter_fmt")
    if fmt:
        icons.eye(c, 780, cy - 200, 30)
        c.text(860, cy - 200, fmt.format(n=k), 64, th.accent, anchor="lm", stroke=text_stroke(th))
    st = p.get("side_text")
    if st:
        sat = ctx.cue(st.get("at"), at + dur)
        if t >= sat:
            for j, ln in enumerate(c.wrap(st["text"], 44, 360)):
                c.text(800, cy + j * 56, ln, 44, th.tone(st.get("tone", "text")), role="head")


# ------------------------------------------------------------------ talk
@scene("talk")
def talk(c, t, ctx, top):
    """Big character with a speech/thought bubble.
    params: mood, mood_after, mood_at, bubble, bubble_at, pose, thought (bool)"""
    from .base import POSES, character, floor
    p, th = ctx.p, c.theme
    mood = p.get("mood", "neutral")
    if p.get("mood_after") and t >= ctx.cue(p.get("mood_at"), 1e9):
        mood = p["mood_after"]
    floor(c, 1440)
    character(c, 380, 1450, 1.5, mood, **POSES.get(p.get("pose", "idle"), POSES["idle"]))
    b = p.get("bubble")
    if b:
        at = ctx.cue(p.get("bubble_at"), 0.4)
        s = back_out(prog(t, at, at + 0.35))
        if s > 0.05:
            lines = c.wrap(b, 46, 440)
            bw, bh = 520, 70 + 58 * len(lines)
            bx, by = 500, max(top + 20, 780 - bh)
            c.rect(bx, by, bw * s, bh * s, th.card, r=36)
            if not p.get("thought"):
                c.poly([(bx + 40, by + bh * s - 4), (bx + 110, by + bh * s - 4), (bx - 10, by + bh * s + 70)], th.card)
            else:
                c.circle(bx + 20, by + bh * s + 30, 22, th.card)
                c.circle(bx - 20, by + bh * s + 80, 14, th.card)
            if s > .9:
                for j, ln in enumerate(lines):
                    c.text(bx + bw / 2, by + 60 + j * 58, ln, 46, th.card_ink, role="body")


# ------------------------------------------------------------------ cta
@scene("cta")
def cta(c, t, ctx, top):
    """Closing question. params: line1, line2, sub ('Comment below'), sub_at"""
    p, th = ctx.p, c.theme
    a = back_out(prog(t, 0, 0.4))
    if a > 0.08:
        for i, (key, col) in enumerate((("line1", th.text), ("line2", th.accent))):
            txt = p.get(key, "")
            if txt:
                s = c.fit_size(txt, 96, 960) * a
                c.text(W / 2, 560 + i * 120, txt, s, col, stroke=text_stroke(th) + 1)
    sat = ctx.cue(p.get("sub_at"), min(1.5, ctx.dur * 0.5))
    if t >= sat:
        c.text(W / 2, 820, p.get("sub", "Comment below"), 54, th.text, role="body")
        arrow_down(c, W / 2, 900, th.accent, t - sat)
