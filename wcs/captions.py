"""Word-by-word captions: 1-3 words at a time, the spoken word highlighted."""
from __future__ import annotations

from .canvas import CAPTION_Y, W, back_out, prog

BREAK_CHARS = ",.:;?!…"
CAP_FONT = "Poppins-Bold.ttf"  # captions keep one readable font across themes


def build_chunks(words, max_words=3, hold=0.6):
    """words: list of timing.Word -> list of (start, end, [Word...])."""
    chunks, cur = [], []
    for w in words:
        cur.append(w)
        if len(cur) >= max_words or w.text[-1] in BREAK_CHARS:
            chunks.append(cur)
            cur = []
    if cur:
        chunks.append(cur)
    out = []
    for i, ch in enumerate(chunks):
        start = ch[0].start
        nxt = chunks[i + 1][0].start if i + 1 < len(chunks) else ch[-1].end + hold
        out.append((start, min(nxt, ch[-1].end + hold), ch))
    return out


class Captions:
    def __init__(self, timeline, emphasis=(), size=66, y=CAPTION_Y, max_words=3):
        self.chunks = build_chunks(timeline.words, max_words=max_words)
        self.emphasis = {e.lower() for e in emphasis}
        self.size = size
        self.y = y

    def draw(self, c, T):
        th = c.theme
        for k, (start, end, ch) in enumerate(self.chunks):
            if k == 0 and T < start:
                start = 0.0  # the first words are on screen from the very first frame
            if not (start <= T < end):
                continue
            pop = back_out(prog(T, start, start + 0.12))
            size = self.size * (0.85 + 0.15 * pop)
            parts = []
            for j, w in enumerate(ch):
                nxt = ch[j + 1].start if j + 1 < len(ch) else end
                speaking = w.start <= T < nxt
                emph = w.norm in self.emphasis
                col = th.accent if (speaking or emph) else (255, 255, 255)
                parts.append((w.text.upper(), col))
            sp = c.text_width(" ", size, CAP_FONT) * 1.15
            total = sum(c.text_width(p, size, CAP_FONT) for p, _ in parts) + sp * (len(parts) - 1)
            if total > 960:
                size *= 960 / total
                sp = c.text_width(" ", size, CAP_FONT) * 1.15
                total = sum(c.text_width(p, size, CAP_FONT) for p, _ in parts) + sp * (len(parts) - 1)
            x = W / 2 - total / 2
            c.owner = "caption"
            for p, col in parts:
                c.text(x, self.y, p, size, col, anchor="lm", role=CAP_FONT, stroke=6, stroke_fill=(12, 14, 24))
                x += c.text_width(p, size, CAP_FONT) + sp
            c.owner = "scene"
            return
