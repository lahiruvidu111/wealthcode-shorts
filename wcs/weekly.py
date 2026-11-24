"""Weekly long video: the week's best Shorts as one 16:9 video with chapters + thumbnail.

  python -m wcs weekly                 # build + schedule for today 18:30 Sri Lanka time
  python -m wcs weekly --mode test     # private, no publish time, no Facebook

Steps
  1. pick this week's published autopilot videos (best views first, up to 10)
  2. re-render each from its saved spec (same visuals, fresh voice) - no progress bar
  3. place each vertical video on a 1920x1080 canvas: blurred copy behind, lesson number + title on
     the left, channel + "subscribe" on the right
  4. intro card (all lesson titles) and outro card with music, chapters in the description
  5. generated 1280x720 thumbnail; upload to YouTube (+ thumbnail, + "Weekly Money Recaps" playlist)
     and to the Facebook Page as a normal video (counts toward in-stream ads; needs 1+ minute videos)
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import tempfile
from zoneinfo import ZoneInfo

from PIL import Image, ImageDraw, ImageFilter, ImageFont

from . import facebook, growth, youtube

W, H = 1920, 1080
FONT_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "fonts")
NAVY, NAVY2, GOLD, WHITE, MUTED = (12, 20, 38), (24, 38, 66), (242, 183, 5), (245, 245, 245), (160, 170, 190)
TITLES = ["{n} Money Lessons in {m} Minutes", "{n} Money Traps Most People Fall For (Weekly Recap)",
          "Everything We Learned About Money This Week ({n} Lessons)", "{n} Money Mistakes You Can Fix This Week"]
WEEKLY_JSON = os.path.join("data", "weekly.json")


def font(size, bold=True):
    return ImageFont.truetype(os.path.join(FONT_DIR, "Poppins-Bold.ttf" if bold else "Poppins-Medium.ttf"), size)


def wrap(draw, text, fnt, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=fnt) <= max_w or not cur:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines


def _clean(title):
    return " ".join(w for w in title.split() if w.isascii() or w.isalnum()).strip()


def select(history, videos, now, days=7, max_n=10, specs_dir=os.path.join("specs", "auto")):
    """This week's public autopilot videos that still exist, most-viewed first."""
    stats = {v["id"]: v for v in videos}
    picked = []
    for h in history:
        vid, pa = h.get("video_id"), h.get("publish_at")
        if not vid or not pa or vid not in stats or stats[vid].get("privacy") != "public":
            continue
        pub = dt.datetime.fromisoformat(pa.replace("Z", "+00:00"))
        if not (now - dt.timedelta(days=days) <= pub <= now):
            continue
        path = os.path.join(specs_dir, f"{h['id']}.json")
        if os.path.exists(path):
            picked.append((stats[vid].get("views", 0), h, path))
    picked.sort(key=lambda x: -x[0])
    return [(h, path) for _, h, path in picked[:max_n]]


# ---------------------------------------------------------------- graphics
def _bg():
    im = Image.new("RGB", (W, H), NAVY)
    d = ImageDraw.Draw(im)
    for y in range(H):
        k = y / H
        d.line([(0, y), (W, y)], fill=tuple(int(a + (b - a) * k) for a, b in zip(NAVY, NAVY2)))
    return im


def card(path, heading, lines, sub):
    im = _bg()
    d = ImageDraw.Draw(im)
    d.text((W / 2, 150), "THE WEALTH CODE", font=font(40), fill=GOLD, anchor="mm")
    d.text((W / 2, 260), heading, font=font(84), fill=WHITE, anchor="mm")
    f = font(40, bold=False)
    y = 380
    for i, ln in enumerate(lines[:10]):
        d.text((W / 2, y + i * 58), ln, font=f, fill=WHITE if i % 2 == 0 else (225, 228, 236), anchor="mm")
    d.text((W / 2, H - 110), sub, font=font(40), fill=GOLD, anchor="mm")
    im.save(path)
    return path


def panel(path, n, total, title):
    """Transparent 1920x1080 overlay with the side texts for one lesson."""
    im = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    left_w = (W - 608) / 2 - 80
    d.rounded_rectangle([60, 300, 60 + left_w, 360], 30, fill=GOLD + (255,))
    d.text((60 + left_w / 2, 330), f"LESSON {n} OF {total}", font=font(32), fill=NAVY, anchor="mm")
    f = font(52)
    for i, ln in enumerate(wrap(d, _clean(title), f, left_w)[:5]):
        d.text((60, 410 + i * 70), ln, font=f, fill=WHITE + (255,), stroke_width=3, stroke_fill=NAVY + (255,))
    x = W - 60 - left_w
    d.text((x + left_w / 2, 420), "THE WEALTH CODE", font=font(40), fill=GOLD + (255,), anchor="mm",
           stroke_width=3, stroke_fill=NAVY + (255,))
    for i, ln in enumerate(["A new money lesson", "every day.", "", "Subscribe so you", "don't miss one."]):
        d.text((x + left_w / 2, 500 + i * 56), ln, font=font(38, bold=False), fill=WHITE + (255,), anchor="mm",
               stroke_width=3, stroke_fill=NAVY + (255,))
    im.save(path)
    return path


def thumbnail(path, n, minutes, frames):
    im = _bg()
    d = ImageDraw.Draw(im)
    # three tilted video frames on the right
    for i, fp in enumerate(frames[:3]):
        fr = Image.open(fp).convert("RGBA").resize((300, 533))
        fr = fr.rotate([-8, 4, -2][i], expand=True, resample=Image.BICUBIC)
        im.paste(fr, (1060 + i * 260, 230 + [40, 0, 70][i]), fr)
    d.text((90, 210), f"{n}", font=font(330), fill=GOLD)
    d.text((90, 560), "MONEY", font=font(150), fill=WHITE, stroke_width=6, stroke_fill=NAVY)
    d.text((90, 720), "LESSONS", font=font(150), fill=WHITE, stroke_width=6, stroke_fill=NAVY)
    d.rounded_rectangle([90, 920, 600, 1010], 26, fill=GOLD)
    d.text((345, 965), f"IN {minutes} MINUTES", font=font(52), fill=NAVY, anchor="mm")
    out = im.resize((1280, 720), Image.LANCZOS)
    out.save(path, "JPEG", quality=88)
    return path


# ---------------------------------------------------------------- video
def _ff(*args):
    subprocess.run(["ffmpeg", "-y", "-loglevel", "error", *args], check=True)


def _probe(path):
    out = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", path],
                         capture_output=True, text=True, check=True).stdout
    return float(out.strip())


ENC = ["-c:v", "libx264", "-preset", "veryfast", "-crf", "22", "-pix_fmt", "yuv420p", "-r", "30",
       "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-ac", "2"]


def still_clip(img, wav, out, dur):
    _ff("-loop", "1", "-t", f"{dur:.2f}", "-i", img, "-i", wav, "-t", f"{dur:.2f}",
        "-vf", "format=yuv420p,fade=t=in:st=0:d=0.4", *ENC, "-shortest", out)
    return out


def lesson_clip(vertical_mp4, overlay_png, out):
    fc = ("[0:v]split[a][b];"
          "[a]scale=480:854,crop=480:270,boxblur=8:2,eq=brightness=-0.28,scale=1920:1080[bg];"
          "[b]scale=608:1080[fg];[bg][fg]overlay=(W-w)/2:0[v1];[v1][1:v]overlay=0:0,format=yuv420p[v]")
    _ff("-i", vertical_mp4, "-i", overlay_png, "-filter_complex", fc, "-map", "[v]", "-map", "0:a", *ENC, out)
    return out


def music_wav(path, dur, seed):
    import wave

    import numpy as np

    from . import audio
    m = audio.music_bed(dur, seed)
    m = m / (abs(m).max() or 1) * 0.35
    fade = np.minimum(1, np.minimum(np.arange(len(m)) / (0.5 * audio.SR), (len(m) - np.arange(len(m))) / audio.SR))
    pcm = (np.stack([m * fade, m * fade], 1) * 32767).astype("<i2")
    with wave.open(path, "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(audio.SR)
        w.writeframes(pcm.tobytes())
    return path


def chapters(items):
    """[(title, seconds_start)] -> 'M:SS Title' lines."""
    return "\n".join(f"{int(t // 60)}:{int(t % 60):02d} {_clean(title)}" for title, t in items)


def build(picks, workdir, render, log=print):
    """picks: [(history_entry, spec_path)]. Returns (mp4, thumbnail_jpg, meta)."""
    os.makedirs(workdir, exist_ok=True)
    n = len(picks)
    segs, chap, t = [], [], 0.0
    frames = []
    seed = os.path.basename(workdir)
    titles = [_clean(h.get("title") or "") for h, _ in picks]
    intro = card(os.path.join(workdir, "intro.png"), "THIS WEEK'S MONEY LESSONS",
                 [f"{i + 1}. {tt}" for i, tt in enumerate(titles)], "Let's go")
    segs.append(still_clip(intro, music_wav(os.path.join(workdir, "intro.wav"), 5, seed + "i"),
                           os.path.join(workdir, "s00.mp4"), 5.0))
    t = 5.0  # the intro is part of the first chapter (YouTube chapters must be 10 s or longer)
    for i, (h, spec_path) in enumerate(picks, 1):
        with open(spec_path, encoding="utf-8") as f:
            raw = json.load(f)
        raw = dict(raw, id=f"wk_{raw['id']}")
        raw["meta"] = dict(raw.get("meta") or {}, no_progress=True)
        outdir = render(raw, os.path.join(workdir, "clips"), log=log)
        vert = os.path.join(outdir, "video.mp4")
        fr = os.path.join(workdir, f"frame{i}.jpg")
        _ff("-ss", f"{min(4.0, _probe(vert) * 0.3):.2f}", "-i", vert, "-frames:v", "1", fr)
        frames.append(fr)
        seg = lesson_clip(vert, panel(os.path.join(workdir, f"panel{i}.png"), i, n, titles[i - 1]),
                          os.path.join(workdir, f"s{i:02d}.mp4"))
        segs.append(seg)
        chap.append((titles[i - 1], 0.0 if i == 1 else t))
        t += _probe(seg)
        log(f"weekly: lesson {i}/{n} ready ({titles[i - 1]})")
    outro = card(os.path.join(workdir, "outro.png"), "THANKS FOR WATCHING",
                 ["A new money lesson every day on The Wealth Code.", "", "Subscribe so you don't miss one,",
                  "and tell me in the comments which lesson hit hardest."], "Educational only - not financial advice")
    segs.append(still_clip(outro, music_wav(os.path.join(workdir, "outro.wav"), 7, seed + "o"),
                           os.path.join(workdir, f"s{n + 1:02d}.mp4"), 7.0))
    t += 7.0  # the outro belongs to the last chapter
    lst = os.path.join(workdir, "list.txt")
    with open(lst, "w") as f:
        for s in segs:
            f.write(f"file '{os.path.abspath(s)}'\n")
    final = os.path.join(workdir, "weekly.mp4")
    _ff("-f", "concat", "-safe", "0", "-i", lst, "-c", "copy", "-movflags", "+faststart", final)
    minutes = max(1, round(t / 60))
    thumb = thumbnail(os.path.join(workdir, "thumb.jpg"), n, minutes, frames)
    week_no = int(seed.split("_")[-1]) if seed.split("_")[-1].isdigit() else 0
    title = TITLES[week_no % len(TITLES)].format(n=n, m=minutes)
    desc = (f"This week's {n} money lessons from The Wealth Code in one place - each one explained in under a "
            f"minute with clear numbers.\n\nChapters\n{chapters(chap)}\n\n"
            "Which lesson surprised you most? Tell me in the comments.\nSubscribe for a new money lesson every day."
            "\n\n#personalfinance #moneytips #financialliteracy")
    meta = {"title": title, "description": desc + "\n\nNot financial advice. For educational purposes only.",
            "tags": ["personal finance", "money tips", "financial literacy", "saving money", "budgeting",
                     "money lessons", "weekly recap", "the wealth code"],
            "duration": round(t, 1), "lessons": titles}
    return final, thumb, meta


def run(env=None, now=None, mode="scheduled", publish_time="18:30", tz="Asia/Colombo", history=None,
        render=None, _req=None, workroot="out", log=print):
    from . import daily, report
    env = os.environ if env is None else env
    _req = _req or youtube._request
    render = render or daily.render_spec
    now = now or dt.datetime.now(dt.timezone.utc)
    c = {k: "".join(env[k].split()) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN", "YT_CHANNEL_ID")}
    token = youtube.access_token(c["YT_CLIENT_ID"], c["YT_CLIENT_SECRET"], c["YT_REFRESH_TOKEN"], _req)
    cid, ctitle = youtube.my_channel(token, _req)
    if cid != c["YT_CHANNEL_ID"]:
        raise youtube.YouTubeError(f"SAFETY STOP: signed in to '{ctitle}' ({cid})")
    history = daily.load_history() if history is None else history
    ids = [v for v, _ in youtube.recent_uploads(token, cid, _req) if v]
    videos = list(report.video_details(token, ids, _req).values())
    picks = select(history, videos, now)
    if len(picks) < 3:
        log(f"weekly: only {len(picks)} public autopilot video(s) this week - need 3+, skipping")
        return {"status": "skipped", "reason": "fewer than 3 videos this week"}
    local = now.astimezone(ZoneInfo(tz))
    week = f"week_{local:%G}_{local:%V}"
    mp4, thumb, meta = build(picks, os.path.join(workroot, week), render, log=log)
    publish = None
    if mode == "scheduled":
        publish = youtube.publish_at_utc({"date": local.date().isoformat(), "time": publish_time, "tz": tz}, now)
    for _, title in youtube.recent_uploads(token, cid, _req):
        if mode == "scheduled" and youtube._same_title(title, meta["title"]):
            meta["title"] = meta["title"] + f" ({local:%b %d})"
            break
    res = youtube.upload(mp4, youtube.build_body(meta, publish), token, _req)
    vid = res.get("id")
    out = {"status": "ok", "video_id": vid, "url": f"https://youtu.be/{vid}", "publish_at": publish,
           "title": meta["title"], "minutes": round(meta["duration"] / 60, 1), "lessons": len(picks)}
    log(f"weekly: uploaded {out['url']} ({out['minutes']} min, {len(picks)} lessons) publish_at={publish}")
    try:
        youtube.set_thumbnail(token, vid, thumb, _req)
        out["thumbnail"] = "set"
    except youtube.YouTubeError as e:
        out["thumbnail"] = f"not set: {e}"
        log(f"weekly: {out['thumbnail']} (custom thumbnails need a phone-verified channel)")
    try:
        pid = growth.ensure_playlist(token, "weekly recap", _req)
        youtube.add_to_playlist(token, pid, vid, _req)
    except youtube.YouTubeError as e:
        log(f"weekly: playlist skipped: {e}")
    if mode == "scheduled" and facebook.enabled(env):
        try:
            pg, ptok = facebook.env_creds(env)
            ptok = facebook.page_token(pg, ptok, _req)
            out["fb_video_id"] = facebook.publish_video(mp4, meta["title"], meta["description"], pg, ptok, publish,
                                                        _req)
            log(f"weekly: Facebook video {out['fb_video_id']} scheduled")
        except Exception as e:
            out["fb_error"] = f"{type(e).__name__}: {e}"
            log(f"weekly: Facebook FAILED: {out['fb_error']}")
    if mode == "scheduled":
        rec = {}
        try:
            with open(WEEKLY_JSON, encoding="utf-8") as f:
                rec = json.load(f)
        except (FileNotFoundError, ValueError):
            pass
        rec[week] = out
        os.makedirs("data", exist_ok=True)
        with open(WEEKLY_JSON, "w", encoding="utf-8") as f:
            json.dump(rec, f, indent=1, ensure_ascii=False)
    return out
