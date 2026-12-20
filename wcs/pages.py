"""Extra Facebook Pages: one Reel a day per Page, each Page with its own topic profile (wcs/niches.py).

data/pages.json lists the Pages:  [{"key": "ai-money", "name": "...", "niche": "ai_money", "page_id": "123...",
"time": "19:00"}]. A Page with an empty page_id is skipped, so Pages can be added one at a time. The same
FB_PAGE_TOKEN (a user/system token that can manage the Pages) is exchanged for each Page's own token.
Each Page has its own history file (data/history_<key>.json), so topics never repeat within a Page.
Reels are Facebook-only: nothing is uploaded to YouTube from here.
"""
from __future__ import annotations

import datetime as dt
import json
import os
from zoneinfo import ZoneInfo

from . import daily, facebook, niches, writer, youtube

PAGES = os.path.join("data", "pages.json")
DEFAULT_TIMES = ["17:00", "18:30", "20:00", "21:30"]


def load_pages(path=PAGES):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def history_path(key):
    return os.path.join("data", f"history_{key}.json")


def run(gem, pages=None, mode="scheduled", tz="Asia/Colombo", days_ahead=1, only=None, env=None, now=None,
        _req=None, render=daily.render_spec, fb_publish=facebook.publish_reel, out_root="out", log=print,
        hist_dir=None):
    env = os.environ if env is None else env
    _req = _req or youtube._request
    now = now or dt.datetime.now(dt.timezone.utc)
    pages = load_pages() if pages is None else pages
    day = now.astimezone(ZoneInfo(tz)).date() + dt.timedelta(days=days_ahead)
    ptok_root = "".join((env.get("FB_PAGE_TOKEN") or "").split())
    results = []
    if not facebook.switched_on(env):
        log("Facebook is switched off (set FB_ENABLED=1 to turn it back on) - no Reels made")
        return [{"page": pg.get("name") or pg.get("key") or f"page{k}", "key": pg.get("key") or f"page{k}",
                 "status": "skipped", "reason": "Facebook switched off (FB_ENABLED)"} for k, pg in enumerate(pages)]
    for k, pg in enumerate(pages):
        key = pg.get("key") or f"page{k}"
        if only and key != only:
            continue
        res = {"page": pg.get("name") or key, "key": key}
        niche = niches.NICHES.get(pg.get("niche"))
        pid = "".join(str(pg.get("page_id") or "").split())
        if not niche:
            results.append(dict(res, status="failed", reason=f"unknown niche '{pg.get('niche')}'"))
            continue
        if not pid:
            results.append(dict(res, status="skipped", reason="no page_id yet in data/pages.json"))
            continue
        if not ptok_root:
            results.append(dict(res, status="failed", reason="FB_PAGE_TOKEN is not set"))
            continue
        hpath = os.path.join(hist_dir, f"history_{key}.json") if hist_dir else history_path(key)
        history = daily.load_history(hpath)
        if mode == "scheduled" and any(h.get("date") == day.isoformat() for h in history):
            results.append(dict(res, status="skipped", reason=f"{day} already has a Reel"))
            continue
        time = pg.get("time") or DEFAULT_TIMES[k % len(DEFAULT_TIMES)]
        spec_id = f"{key}_{day:%Y%m%d}" + ("_test" if mode != "scheduled" else "")
        say = lambda m, n=res["page"]: log(f"[{n}] {m}")  # noqa: E731
        try:
            publish_at = None
            if mode == "scheduled":
                publish_at = youtube.publish_at_utc({"date": day.isoformat(), "time": time, "tz": tz}, now)
            raw, p = writer.write(gem, history, spec_id, {}, log=say, niche=niche, style="classic")
            outdir = render(raw, out_root, log=say)
            meta = dict(raw["meta"], fb_disclaimer=niche["disclaimer"])
            ptok = facebook.page_token(pid, ptok_root, _req)
            fb = fb_publish(os.path.join(outdir, "video.mp4"), meta, pid, ptok, publish_at=publish_at,
                            draft=(mode != "scheduled"))
            say(f"Facebook Reel {fb['video_id']}: {fb['state']}")
            if mode == "scheduled":
                history.append({"id": spec_id, "date": day.isoformat(), "slot": time, "title": raw["meta"]["title"],
                                "topic": raw["meta"].get("topic", ""), "theme": p["theme"], "category": p["category"],
                                "hook": p["hook"], "scene_types": [s["type"] for s in raw["scenes"]],
                                "fb_video_id": fb.get("video_id"), "publish_at": publish_at})
                daily.save_history(history, hpath)
            results.append(dict(res, status="ok", title=raw["meta"]["title"], fb=fb.get("state"), at=publish_at))
        except Exception as e:  # one Page failing must not stop the others
            say(f"FAILED: {type(e).__name__}: {e}")
            results.append(dict(res, status="failed", reason=f"{type(e).__name__}: {e}"))
    return results
