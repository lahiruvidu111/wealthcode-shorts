"""Extra YouTube channels that reuse the Wealth Code pipeline with their own topic (data/channels.json).

Each channel has its own sign-in (secrets <PREFIX>YT_REFRESH_TOKEN and <PREFIX>YT_CHANNEL_ID; the Google app
YT_CLIENT_ID / YT_CLIENT_SECRET is shared), its own history file and its own series playlist. Nothing here
touches the main channel, Facebook or TikTok.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import random
from zoneinfo import ZoneInfo

from . import countries, daily, niches, writer, youtube

CHANNELS = os.path.join("data", "channels.json")


def load_channels(path=CHANNELS):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def get_channel(key, path=CHANNELS):
    for c in load_channels(path):
        if c.get("key") == key:
            return c
    raise KeyError(f"no channel '{key}' in {path}")


def channel_env(ch, env):
    """A copy of env where YT_REFRESH_TOKEN / YT_CHANNEL_ID are this channel's, so youtube.publish_dir and
    its safety stop (signed-in channel must match) work unchanged. Main-channel-only settings are removed."""
    pre = ch["env_prefix"]
    out = {k: v for k, v in env.items() if not k.startswith(("FB_", "TT_", "YT_REFRESH", "YT_CHANNEL"))}
    for k in ("YT_REFRESH_TOKEN", "YT_CHANNEL_ID"):
        if env.get(pre + k):
            out[k] = env[pre + k]
    return out


def history_path(ch):
    return os.path.join("data", f"history_{ch['key']}.json")


def next_topic(history, categories, rng):
    """The topic area used least recently (ties broken at random)."""
    last = {}
    for i, h in enumerate(history):
        if h.get("category"):
            last[h["category"]] = i
    oldest = min(last.get(c, -1) for c in categories)
    return rng.choice([c for c in categories if last.get(c, -1) == oldest])


def gather_with_fallback(history, topic, categories, _req, rng, log, **kw):
    """Facts for `topic`; if its numbers can't be had (World Bank down and nothing saved for it), use another
    topic area that already has saved numbers rather than skip the day. -> (facts, topic used)."""
    cache = countries.load_cache(kw.get("cache_path") or countries.CACHE)
    saved = lambda t: sum(ind in cache for ind in countries.TOPICS.get(t, []))  # noqa: E731
    # fallbacks with saved numbers first, so a dead API costs one topic's timeouts, not every topic's
    order = [topic] + sorted((c for c in categories if c != topic), key=saved, reverse=True)
    err = None
    for t in order:
        try:
            facts = countries.gather(history, t, _req, rng, log=log, **kw)
            if t != topic:
                log(f"'{topic}' has no usable numbers this run ({err}); using '{t}' instead")
            return facts, t
        except countries.FactsError as e:
            err = e
    raise countries.FactsError(f"no topic area has usable numbers this run: {err}")


def ensure_series_playlist(token, ch, _req):
    title = ch.get("playlist") or ch["name"]
    for t, pid in youtube.my_playlists(token, _req).items():
        if (t or "").strip().casefold() == title.casefold():
            return pid
    return youtube.create_playlist(token, title, ch.get("playlist_description", ""), _req)


def already_scheduled(cenv, day, tz, _req, log):
    """True if YouTube already holds a Short scheduled for `day` on this channel - whoever made it (this PC or GitHub),
    so two places running the same channel never post twice."""
    try:
        token = youtube.access_token(*("".join(cenv[x].split()) for x in
                                       ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")), _req)
        ids = [v for v, _ in youtube.recent_uploads(token, "".join(cenv["YT_CHANNEL_ID"].split()), _req)]
        return any(t.astimezone(ZoneInfo(tz)).date() == day for t in youtube.scheduled_times(token, ids, _req))
    except youtube.YouTubeError as e:  # the upload step checks the sign-in and the title again
        log(f"could not check what is already scheduled ({e}) - going on")
        return False


def run(gem, key, mode="scheduled", tz="Asia/Colombo", days_ahead=1, env=None, now=None, _req=None,
        render=daily.render_spec, upload=youtube.publish_dir, out_root="out", log=print, rng=None,
        hist_path=None, channels_path=CHANNELS):
    env = os.environ if env is None else env
    _req = _req or youtube._request
    now = now or dt.datetime.now(dt.timezone.utc)
    rng = rng or random.Random()
    ch = get_channel(key, channels_path)
    niche = niches.NICHES[ch["niche"]]
    cenv = channel_env(ch, env)
    local = mode == "local"  # write + render only: no sign-in needed, nothing uploaded or recorded
    missing = [] if local else [ch["env_prefix"] + k for k in ("YT_REFRESH_TOKEN", "YT_CHANNEL_ID") if not cenv.get(k)]
    missing += [] if local else [k for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET") if not cenv.get(k)]
    if missing and mode == "scheduled" and all(m.startswith(ch["env_prefix"]) for m in missing):
        log(f"{ch['name']} is not connected yet ({', '.join(missing)} missing) - run the sign-in; nothing to do")
        return [{"slot": "-", "status": "skipped", "reason": "channel not connected yet - run the sign-in"}]
    if missing:
        raise youtube.YouTubeError(f"missing secrets: {', '.join(missing)} (run the sign-in for {ch['name']} first)")
    main = "".join((env.get("YT_CHANNEL_ID") or "").split())
    if not local and main and "".join(cenv["YT_CHANNEL_ID"].split()) == main:
        raise youtube.YouTubeError(f"SAFETY STOP: {ch['env_prefix']}YT_CHANNEL_ID is the main channel")

    hpath = hist_path or history_path(ch)
    history = daily.load_history(hpath)
    day = now.astimezone(ZoneInfo(tz)).date() + dt.timedelta(days=days_ahead)
    results = []
    slots = ch.get("slots") or ["19:00"]
    if mode == "scheduled" and len(slots) == 1 and already_scheduled(cenv, day, tz, _req, log):
        log(f"{ch['name']}: YouTube already has a Short scheduled for {day} - nothing to do")
        return [{"slot": f"{day} {slots[0]} {tz}", "status": "skipped", "reason": "already scheduled"}]
    for k, slot in enumerate(slots if mode == "scheduled" else slots[:1]):
        res = {"slot": f"{day} {slot} {tz}"}
        say = lambda m, s=res["slot"]: log(f"[{ch['name']} {s}] {m}")  # noqa: E731
        if mode == "scheduled" and any(h.get("date") == day.isoformat() and h.get("slot") == slot for h in history):
            results.append(dict(res, status="skipped", reason="already scheduled"))
            continue
        spec_id = f"{ch['key']}_{day:%Y%m%d}_{slot.replace(':', '')}" + ("_test" if mode != "scheduled" else "")
        try:
            publish = {"date": day.isoformat(), "time": slot, "tz": tz} if mode == "scheduled" else {}
            facts = None
            if ch["niche"] == "country_vs":
                topic = next_topic(history, niche["categories"], rng)
                facts, topic = gather_with_fallback(history, topic, niche["categories"], _req, rng, say)
                say(f"{facts['pair'][0]} vs {facts['pair'][1]} on {topic}: {len(facts['facts'])} facts")
            raw, p = writer.write(gem, history, spec_id, publish, log=say, niche=niche,
                                  style=ch.get("style", "hybrid"), facts=facts)
            for i, sc in enumerate(raw["scenes"], 1):
                say(f"  {i}. [{sc['type']}] {sc['say']}")
            outdir = render(raw, out_root, log=say)
            if local:
                results.append(dict(res, status="ok", title=raw["meta"]["title"], url=None, outdir=outdir))
                continue
            up = upload(outdir, env=cenv, unscheduled=(mode != "scheduled"))
            say(f"uploaded {up.get('url')} publish_at={up.get('publish_at')}")
            playlist = None
            if mode == "scheduled" and up.get("video_id"):
                try:
                    token = youtube.access_token(*("".join(cenv[x].split()) for x in
                                                   ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")), _req)
                    playlist = ensure_series_playlist(token, ch, _req)
                    youtube.add_to_playlist(token, playlist, up["video_id"], _req)
                except youtube.YouTubeError as e:  # the upload is done; a playlist problem only gets reported
                    say(f"playlist skipped: {e}")
            if mode == "scheduled":
                history.append({"id": spec_id, "date": day.isoformat(), "slot": slot, "title": raw["meta"]["title"],
                                "topic": raw["meta"].get("topic", ""), "theme": p["theme"],
                                "category": p["category"], "hook": p["hook"],
                                "pair": raw["meta"].get("pair", ""),
                                "scene_types": [s["type"] for s in raw["scenes"]],
                                "video_id": up.get("video_id"), "publish_at": up.get("publish_at"),
                                "playlist_id": playlist})
                daily.save_history(history, hpath)
            results.append(dict(res, status="ok", title=raw["meta"]["title"], url=up.get("url"), outdir=outdir,
                                video_id=up.get("video_id"), publish_at=up.get("publish_at"), channel=up.get("channel")))
        except Exception as e:  # noqa: BLE001 - report the slot, keep going
            say(f"FAILED: {type(e).__name__}: {e}")
            results.append(dict(res, status="failed", reason=f"{type(e).__name__}: {e}"))
    u = gem.usage
    log(f"Gemini: {u['calls']} calls, {u['input']} input + {u['output']} output tokens ({gem.model_used})")
    return results
