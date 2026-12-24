"""Daily autopilot: write -> voice -> render -> schedule, for each time slot.

  python -m wcs daily                       # tomorrow 05:30 and 22:30 Sri Lanka time
  python -m wcs daily --mode test           # one video, private, no publish date

For each slot it first checks the channel: if a video is already scheduled
within 90 minutes of that slot (e.g. one you made by hand), the slot is
skipped. Published scripts are saved to specs/auto/ and data/history.json so
future scripts don't repeat topics.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import shutil
import time
from zoneinfo import ZoneInfo

from . import facebook, growth, tiktok, writer, youtube

HISTORY = os.path.join("data", "history.json")
GAP = dt.timedelta(minutes=90)
MAX_SECONDS = 58.5  # Shorts: stay under a minute including the closing hold
CREDS = ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN", "YT_CHANNEL_ID")


def load_history(path=HISTORY):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return []


def load_performance(path=os.path.join("data", "performance.json")):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f).get("groups") or {}
    except (FileNotFoundError, ValueError):
        return {}


def find_sequel(token, history, now, _req, log=print, perf_path=os.path.join("data", "performance.json")):
    """Fresh view counts for our recent videos -> a winner worth a Part 2 (or None). Never raises."""
    try:
        from . import report, sequel
        recent = [h for h in history if h.get("video_id") and h.get("publish_at")][-90:]
        if not recent:
            return None
        stats = report.video_details(token, [h["video_id"] for h in recent], _req)
        try:
            with open(perf_path, encoding="utf-8") as f:
                for v in json.load(f).get("videos") or []:
                    if v.get("id") in stats and v.get("avg_pct"):
                        stats[v["id"]]["avg_pct"] = v["avg_pct"]
        except (FileNotFoundError, ValueError):
            pass
        winner, info = sequel.pick(history, stats, now)
        if not winner:
            log(f"sequel: none today ({info})")
            return None
        raw = {}
        try:
            with open(os.path.join("specs", "auto", f"{winner.get('id')}.json"), encoding="utf-8") as f:
                raw = json.load(f)
        except (FileNotFoundError, ValueError):
            pass
        b = sequel.brief(winner, raw)
        log(f"sequel: '{winner.get('title')}' has {info['views']:,} views ({info['ratio']}x the usual "
            f"{info['median']:,.0f}) -> writing Part {b['part']}")
        return b
    except Exception as e:  # noqa: BLE001 - a sequel is a bonus, never a reason to fail
        log(f"sequel check skipped: {type(e).__name__}: {e}")
        return None


def save_history(history, path=HISTORY):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(history, f, indent=1, ensure_ascii=False)


def local_voice(speed=1.0):
    """say(text) -> WAV bytes from an offline voice program, or None. WCS_SAY_CMD is a JSON list (program + arguments);
    the text comes on stdin, the last two arguments added here are the speed and the .wav file to write."""
    cmd = os.environ.get("WCS_SAY_CMD")
    if not cmd:
        return None
    base = json.loads(cmd)

    def say(text):
        import subprocess
        import tempfile
        with tempfile.TemporaryDirectory() as tmp:
            wav = os.path.join(tmp, "say.wav")
            r = subprocess.run(base + [str(speed), wav], input=text.encode("utf-8"), stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT)
            if r.returncode != 0 or not os.path.exists(wav):
                raise RuntimeError(f"offline voice failed: {r.stdout.decode('utf-8', 'replace')[-300:]}")
            with open(wav, "rb") as f:
                return f.read()
    return say


def render_spec(raw, out_root="out", workers=4, log=print):
    """Google voice + render + QA. Returns the output folder."""
    from . import qa, spec as specmod, tts_google
    from .cli import build_meta
    from .render import Composer, render_video

    from . import images
    key = "".join(os.environ.get("GOOGLE_TTS_API_KEY", "").split())
    images.ensure(raw, os.path.join(out_root, raw["id"], "pictures"), log=log)
    sp = specmod.load(raw)
    outdir = os.path.join(out_root, sp.id)
    os.makedirs(outdir, exist_ok=True)
    with open(os.path.join(outdir, "spec.json"), "w", encoding="utf-8") as f:
        json.dump(raw, f, indent=1, ensure_ascii=False)
    mp3 = os.path.join(outdir, "voice.mp3")
    tl = None
    if (os.environ.get("VOICE_ENGINE") or "").strip().lower() == "gemini":  # expressive Gemini voice, if it works
        from . import tts_gemini
        gkey = "".join((os.environ.get("GEMINI_API_KEY") or "").split())
        cfg = tts_gemini.config(os.environ.get("GEMINI_TTS_MODEL"), os.environ.get("GEMINI_TTS_VOICE"))
        try:
            tl = tts_google.google_tts(sp, key, mp3, synth=lambda say: tts_gemini.synthesize(say, gkey, cfg),
                                       source=f"gemini-tts:{cfg['model']}:{cfg['voice']}")
            if tl.duration > MAX_SECONDS:
                log(f"Gemini voice too long ({tl.duration:.1f}s) - using Google voice")
                tl = None
            else:
                log(f"voice: Gemini TTS {cfg['model']} ({cfg['voice']})")
        except Exception as e:  # noqa: BLE001 - never lose the video over the voice: fall back
            log(f"Gemini voice failed ({e}) - using Google voice")
            tl = None
    say_local = local_voice()
    if tl is None and key and (os.environ.get("VOICE_ENGINE") or "").strip().lower() != "local":
        try:
            tl = tts_google.google_tts(sp, key, mp3)
        except tts_google.TTSError as e:
            if not say_local:
                raise
            log(f"Google voice failed ({e}) - using the offline voice")
    if tl is None and say_local:
        log("voice: offline (Kokoro)")
        tl = tts_google.google_tts(sp, "", mp3, synth=say_local, source="local")
        key = ""  # a re-voicing below must stay on this voice
    if tl is None:
        tl = tts_google.google_tts(sp, key, mp3)
    if tl.duration > MAX_SECONDS:  # a bit long: speak slightly faster instead of failing the slot
        g = sp.voice.setdefault("google", {})
        rate = round(min(1.2, float(g.get("rate") or 1.0) * tl.duration / (MAX_SECONDS - 2)), 2)
        log(f"{sp.id}: {tl.duration:.1f}s is over {MAX_SECONDS}s - re-voicing at speed {rate}")
        g["rate"] = rate
        raw.setdefault("voice", {}).setdefault("google", {})["rate"] = rate
        if tl.source == "local":
            tl = tts_google.google_tts(sp, "", mp3, synth=local_voice(rate), source="local")
        else:
            tl = tts_google.google_tts(sp, key, mp3)
    with open(os.path.join(outdir, "timeline.json"), "w") as f:
        json.dump(tl.to_json(), f, indent=1)
    comp = Composer(sp, tl)
    issues = qa.check(comp)
    with open(os.path.join(outdir, "qa.json"), "w") as f:
        json.dump(issues, f, indent=1)
    qa.contact_sheet(comp, os.path.join(outdir, "sheet.jpg"))
    with open(os.path.join(outdir, "meta.json"), "w", encoding="utf-8") as f:
        json.dump(build_meta(sp), f, indent=1, ensure_ascii=False)
    errs = [i for i in issues if i["level"] == "error"]
    if errs:
        raise RuntimeError(f"layout errors with the real voice timing: {errs[:3]}")
    if not 20 <= tl.duration <= MAX_SECONDS + 0.5:
        raise RuntimeError(f"video would be {tl.duration:.1f}s long; expected 35-{MAX_SECONDS}s")
    bed = None
    if raw.get("music", True) is not False:
        from . import audio as audiomod
        bed = audiomod.build_bed(sp, tl, os.path.join(outdir, "bed.wav"))
    render_video(sp, tl, os.path.join(outdir, "video.mp4"), audio=mp3, workers=workers, bed=bed)
    try:
        comp.thumbnail(os.path.join(outdir, "thumb.jpg"))
    except Exception as e:  # noqa: BLE001 - a missing cover never costs the video
        log(f"thumbnail not made: {e}")
    log(f"rendered {sp.id}: {tl.duration:.1f}s, QA warnings {len(issues)}")
    return outdir


THUMBS = os.path.join("data", "thumbs")


def keep_thumbnail(outdir, video_id, folder=THUMBS):
    """Park the cover until YouTube has finished processing the upload (thumbnails can only be set then)."""
    src = os.path.join(outdir, "thumb.jpg")
    if not (video_id and os.path.exists(src)):
        return None
    os.makedirs(folder, exist_ok=True)
    dst = os.path.join(folder, f"{video_id}.jpg")
    shutil.copyfile(src, dst)
    return dst


def apply_thumbnails(token, _req, log=print, folder=THUMBS, wait=0, sleep=time.sleep, keep=8):
    """Set every parked cover whose video has finished processing; leftovers wait for the next run.
    A channel that is not phone-verified gets 403: say so once and keep only the newest few covers."""
    if not os.path.isdir(folder):
        return 0
    done, waited = 0, 0
    while True:
        files = sorted(f for f in os.listdir(folder) if f.endswith(".jpg"))
        if not files:
            return done
        ids = [f[:-4] for f in files]
        try:
            st = youtube.processing_status(token, ids, _req)
        except youtube.YouTubeError as e:
            log(f"thumbnails: status check failed ({e}) - will retry next run")
            return done
        pending = []
        for vid in ids:
            path = os.path.join(folder, f"{vid}.jpg")
            s = st.get(vid)
            if s is None or s in ("failed", "terminated", "rejected"):
                os.remove(path)  # the video is gone or broken: nothing to put a cover on
            elif s == "succeeded":
                try:
                    youtube.set_thumbnail(token, vid, path, _req)
                    os.remove(path)
                    done += 1
                    log(f"thumbnail set for {vid}")
                except youtube.ThumbnailForbidden as e:
                    log(f"thumbnails skipped: {e} - verify the channel at youtube.com/verify to enable them")
                    for old in sorted(files, key=lambda f: os.path.getmtime(os.path.join(folder, f)))[:-keep]:
                        os.remove(os.path.join(folder, old))
                    return done
                except youtube.YouTubeError as e:
                    log(f"thumbnail for {vid} failed: {e} - will retry next run")
            else:
                pending.append(vid)
        if not pending or waited >= wait:
            if pending:
                log(f"thumbnails: {len(pending)} still processing - will set them next run")
            return done
        sleep(30)
        waited += 30


def run(gem, slots=("05:30", "22:30"), tz="Asia/Colombo", days_ahead=1, mode="scheduled",
        history_path=HISTORY, out_root="out", env=None, now=None, _req=None,
        render=render_spec, upload=youtube.publish_dir, fb_publish=facebook.publish_reel, log=print,
        fetch_trends=True, tt_publish=tiktok.publish, style="classic", thumb_wait=240):
    env = os.environ if env is None else env
    _req = _req or youtube._request
    now = now or dt.datetime.now(dt.timezone.utc)
    missing = [k for k in CREDS if not env.get(k)]
    if missing:
        raise youtube.YouTubeError(f"missing environment variables: {', '.join(missing)}")
    c = {k: "".join(env[k].split()) for k in CREDS}
    token = youtube.access_token(c["YT_CLIENT_ID"], c["YT_CLIENT_SECRET"], c["YT_REFRESH_TOKEN"], _req)
    cid, ctitle = youtube.my_channel(token, _req)
    if cid != c["YT_CHANNEL_ID"]:
        raise youtube.YouTubeError(f"SAFETY STOP: signed in to '{ctitle}' ({cid}), expected {c['YT_CHANNEL_ID']}")
    uploads = youtube.recent_uploads(token, cid, _req)
    taken = youtube.scheduled_times(token, [v for v, _ in uploads], _req)

    history = load_history(history_path)
    performance = load_performance()
    growth_ok = True
    if mode == "scheduled":
        try:
            if growth.post_due_comments(token, history, now, _req, log=log):
                save_history(history, history_path)
        except youtube.ScopeError as e:
            growth_ok = False
            log(f"comments/playlists skipped: {e}")
    known = {(h.get("title") or "").casefold() for h in history}
    channel_titles = [{"title": t} for _, t in uploads if t and t.casefold() not in known]

    try:
        from . import trends as trendmod
        hot = trendmod.current(log=log) if fetch_trends else []
    except Exception as e:  # never let trends stop a run
        hot = []
        log(f"trends skipped: {e}")
    if hot:
        log("trending money topics: " + " | ".join(hot[:5]))
    seq = find_sequel(token, history, now, _req, log)
    day = now.astimezone(ZoneInfo(tz)).date() + dt.timedelta(days=days_ahead)
    from . import events as evmod, keywords, seofresh
    bank, ev_data, live = keywords.load(), evmod.load(), []
    try:
        if fetch_trends and evmod.refresh_fomc(ev_data, now.date(), log=log):
            evmod.save(ev_data)
        live = evmod.active(day, ev_data)
        if live:
            log("money events on " + day.isoformat() + ": " + ", ".join(f"{e['label']} ({e['date']})" for e in live))
    except Exception as e:  # noqa: BLE001 - events are a bonus
        log(f"events skipped: {type(e).__name__}: {e}")
    results = []
    tt_env = {k: env.get(k) for k in ("TT_CLIENT_KEY", "TT_CLIENT_SECRET", "TT_REFRESH_TOKEN")}
    tt_token_changed = []
    for k, slot in enumerate(slots if mode == "scheduled" else slots[:1]):
        publish = {"date": day.isoformat(), "time": slot, "tz": tz}
        spec_id = f"auto_{day:%Y%m%d}_{slot.replace(':', '')}" + ("_test" if mode != "scheduled" else "")
        res = {"slot": f"{day} {slot} {tz}", "id": spec_id}
        if mode == "scheduled":
            try:
                pub = dt.datetime.fromisoformat(youtube.publish_at_utc(publish, now).replace("Z", "+00:00"))
            except youtube.YouTubeError as e:
                log(f"[{res['slot']}] skipped: {e}")
                results.append(dict(res, status="skipped", reason=str(e)))
                continue
            clash = [t for t in taken if abs(t - pub) < GAP]
            if clash:
                log(f"[{res['slot']}] skipped: a video is already scheduled at {clash[0].isoformat()}")
                results.append(dict(res, status="skipped", reason="slot already has a scheduled video"))
                continue
        try:
            raw, p = writer.write(gem, channel_titles + history, spec_id,
                                  publish if mode == "scheduled" else {}, slot_index=k,
                                  log=lambda m, s=res["slot"]: log(f"[{s}] {m}"), performance=performance,
                                  trends=hot, sequel=seq if k == 0 else None, style=style, events=live)
            if bank.get("areas"):  # put the best search phrase for this topic + day on it before upload
                meta, phrase = seofresh.optimize_new(raw["meta"], bank, p["category"], day, ev_data)
                if phrase:
                    raw["meta"].update(meta, search_phrase=phrase)
                    log(f"[{res['slot']}] search phrase: '{phrase}' -> {meta['title']}")
            log(f"[{res['slot']}] script ({p['theme']}):")
            for i, sc in enumerate(raw["scenes"], 1):
                log(f"    {i}. [{sc['type']}] {sc['say']}")
            outdir = render(raw, out_root, log=log)
            up = upload(outdir, env=env, unscheduled=(mode != "scheduled"))
            log(f"[{res['slot']}] uploaded {up.get('url')} publish_at={up.get('publish_at')}")
            keep_thumbnail(outdir, up.get("video_id"), os.path.join(THUMBS, cid))
            fb, fb_error = None, None
            if facebook.enabled(env):
                try:
                    pid, ptok = facebook.env_creds(env)
                    ptok = facebook.page_token(pid, ptok, _req)
                    with open(os.path.join(outdir, "meta.json"), encoding="utf-8") as f:
                        meta = json.load(f)
                    fb_draft = mode != "scheduled" or env.get("FB_DRAFT") == "1"  # FB_DRAFT=1: you publish by hand
                    fb = fb_publish(os.path.join(outdir, "video.mp4"), meta, pid, ptok,
                                    publish_at=up.get("publish_at") if not fb_draft else None, draft=fb_draft)
                    log(f"[{res['slot']}] Facebook Reel {fb['video_id']}: {fb['state']}")
                except Exception as e:  # YouTube is already done; report and carry on
                    fb_error = f"{type(e).__name__}: {e}"
                    log(f"[{res['slot']}] Facebook FAILED: {fb_error}")
            tt, tt_error = None, None
            if env.get("TT_ENABLED") == "1" and tiktok.enabled(tt_env):
                try:
                    with open(os.path.join(outdir, "meta.json"), encoding="utf-8") as f:
                        meta = json.load(f)
                    tt = tt_publish(os.path.join(outdir, "video.mp4"), meta, tt_env, _req)
                    log(f"[{res['slot']}] TikTok draft sent to your inbox ({tt['publish_id']})")
                    if tt.get("new_refresh_token"):
                        tt_env["TT_REFRESH_TOKEN"] = tt["new_refresh_token"]
                        tt_token_changed.append(tt["new_refresh_token"])
                except Exception as e:  # noqa: BLE001 - YouTube/Facebook are done; report and carry on
                    tt_error = f"{type(e).__name__}: {e}"
                    log(f"[{res['slot']}] TikTok FAILED: {tt_error}")
            if mode == "scheduled":
                os.makedirs(os.path.join("specs", "auto"), exist_ok=True)
                with open(os.path.join("specs", "auto", f"{spec_id}.json"), "w", encoding="utf-8") as f:
                    json.dump(raw, f, indent=1, ensure_ascii=False)
                history.append({
                    "id": spec_id, "date": day.isoformat(), "slot": slot, "title": raw["meta"]["title"],
                    "topic": raw["meta"].get("topic", ""), "theme": p["theme"], "category": p["category"], "trend": raw["meta"].get("trend", ""),
                    "hook": p["hook"], "scene_types": [s["type"] for s in raw["scenes"]],
                    "video_id": up.get("video_id"), "publish_at": up.get("publish_at"),
                    "fb_video_id": (fb or {}).get("video_id"), "fb_state": (fb or {}).get("state"),
                    "tt_publish_id": (tt or {}).get("publish_id"),
                    **({"sequel_of": raw["meta"]["sequel_of"]} if raw["meta"].get("sequel_of") else {}),
                })
                if growth_ok:
                    try:
                        growth.add_to_topic_playlist(token, history[-1], _req)
                        log(f"[{res['slot']}] added to playlist '{growth.playlist_title(p['category'])}'")
                    except youtube.ScopeError as e:
                        growth_ok = False
                        log(f"playlists skipped: {e}")
                    except youtube.YouTubeError as e:
                        history[-1]["playlist_id"] = "skipped"
                        log(f"[{res['slot']}] playlist add failed: {e}")
                save_history(history, history_path)
                taken.append(pub)
            results.append(dict(res, status="ok", title=raw["meta"]["title"], url=up.get("url"),
                                fb=(fb or {}).get("state"), fb_error=fb_error,
                                tt="DRAFT in inbox" if tt else None, tt_caption=(tt or {}).get("caption"),
                                tt_error=tt_error))
        except Exception as e:  # one bad slot must not stop the other
            log(f"[{res['slot']}] FAILED: {type(e).__name__}: {e}")
            results.append(dict(res, status="failed", reason=f"{type(e).__name__}: {e}"))
    if tt_token_changed:  # TikTok rotated the refresh token: store it (never printed - the repo is public)
        from . import ghadmin
        try:
            ghadmin.save_secret(env.get("GITHUB_REPOSITORY", ""), "TT_REFRESH_TOKEN", tt_token_changed[-1],
                                env.get("GH_ADMIN_TOKEN"), _req)
            log("TikTok issued a new refresh token - saved to the TT_REFRESH_TOKEN secret")
        except Exception as e:  # noqa: BLE001
            log(f"TikTok issued a new refresh token but saving it failed: {e}")
            results.append({"slot": "-", "status": "action needed",
                            "reason": "TikTok token could not be saved - run the TikTok sign-in again"})
    if mode == "scheduled" and facebook.enabled(env):
        try:  # did yesterday's scheduled Reels really go live? (Facebook can fail them silently)
            pid, ptok = facebook.env_creds(env)
            bad = facebook.check_published(history, facebook.page_token(pid, ptok, _req), now, _req, log=log)
            save_history(history, history_path)
            for h in bad:
                results.append({"slot": h.get("slot", "-"), "status": "action needed",
                                "reason": f"Facebook Reel {h['fb_video_id']} failed to publish: {h.get('title', '')}"})
        except Exception as e:  # noqa: BLE001 - YouTube is done; this is only a report
            log(f"Facebook publish check skipped: {type(e).__name__}: {e}")
    if mode == "scheduled" and bank.get("areas"):
        try:  # re-point every still-scheduled Short at today's best search phrase
            seofresh.refresh(token, cid, history, bank, ev_data, now, _req, log=log, tz=tz)
        except Exception as e:  # noqa: BLE001 - SEO is a bonus; never fail the run over it
            log(f"SEO refresh skipped: {type(e).__name__}: {e}")
    try:
        apply_thumbnails(token, _req, log=log, folder=os.path.join(THUMBS, cid), wait=thumb_wait)
    except Exception as e:  # noqa: BLE001 - covers are a bonus; never fail the run over them
        log(f"thumbnails: {type(e).__name__}: {e}")
    u = gem.usage
    log(f"Gemini: {u['calls']} calls, {u['input']} input + {u['output']} output tokens ({gem.model_used})")
    return results
