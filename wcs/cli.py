"""Command line.

  python -m wcs render specs/d07.json --estimate            # silent preview
  python -m wcs render specs/d07.json --audio voice.mp3     # your own voiceover
  python -m wcs render specs/d07.json --google-tts          # generate voice (needs GOOGLE_TTS_API_KEY)
  python -m wcs render specs/d07.json --elevenlabs          # generate voice (needs ELEVENLABS_API_KEY)
  python -m wcs check  specs/d07.json                       # validate + QA only, no video
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import sys
import time


DISCLAIMER = "Not financial advice. For educational purposes only."


def build_meta(sp):
    m = dict(sp.meta)
    desc = m.get("description", "")
    if DISCLAIMER.lower() not in desc.lower():
        desc = (desc.rstrip() + "\n\n" + DISCLAIMER).strip()
    m["description"] = desc
    tags = m.get("tags", [])
    m["tags"] = tags
    m["tags_chars"] = sum(len(t) for t in tags) + max(0, len(tags) - 1)
    if m["tags_chars"] > 480:
        print(f"WARNING: tags use {m['tags_chars']} chars (YouTube limit 500)", file=sys.stderr)
    if len(m.get("title", "")) > 100:
        print("WARNING: title longer than 100 chars", file=sys.stderr)
    m["publish"] = sp.publish
    return m


def get_timeline(sp, args, outdir):
    from . import timing
    if args.google_tts:
        from . import tts_google
        key = "".join(os.environ.get("GOOGLE_TTS_API_KEY", "").split())
        if not key:
            sys.exit("GOOGLE_TTS_API_KEY is not set")
        mp3 = os.path.join(outdir, "voice.mp3")
        return tts_google.google_tts(sp, key, mp3), mp3
    if getattr(args, "gemini_tts", False):
        from . import tts_gemini, tts_google
        key = "".join(os.environ.get("GEMINI_API_KEY", "").split())
        if not key:
            sys.exit("GEMINI_API_KEY is not set")
        cfg = tts_gemini.config(os.environ.get("GEMINI_TTS_MODEL"), os.environ.get("GEMINI_TTS_VOICE"))
        mp3 = os.path.join(outdir, "voice.mp3")
        tl = tts_google.google_tts(sp, "", mp3, synth=lambda say: tts_gemini.synthesize(say, key, cfg),
                                   source=f"gemini-tts:{cfg['model']}:{cfg['voice']}")
        print(f"voice: Gemini TTS {cfg['model']} ({cfg['voice']}), {tl.duration:.1f}s")
        return tl, mp3
    if args.elevenlabs:
        key = os.environ.get("ELEVENLABS_API_KEY")
        if not key:
            sys.exit("ELEVENLABS_API_KEY is not set")
        mp3 = os.path.join(outdir, "voice.mp3")
        return timing.elevenlabs(sp, key, mp3), mp3
    if args.audio:
        return timing.from_audio(sp, args.audio), args.audio
    return timing.estimate(sp), None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="wcs")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("render", "check"):
        p = sub.add_parser(name)
        p.add_argument("spec")
        g = p.add_mutually_exclusive_group()
        g.add_argument("--audio", help="existing voiceover mp3/wav")
        g.add_argument("--google-tts", action="store_true", help="generate voice via Google Cloud TTS")
        g.add_argument("--elevenlabs", action="store_true", help="generate voice via ElevenLabs API")
        g.add_argument("--gemini-tts", action="store_true", help="generate voice via Gemini TTS (GEMINI_API_KEY)")
        g.add_argument("--estimate", action="store_true", help="no audio, estimated timing (default)")
        p.add_argument("--out", default="out")
        p.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2)))
        p.add_argument("--strict", action="store_true", help="exit non-zero on QA warnings too")
        p.add_argument("--no-music", action="store_true", help="voice only: no background music / sound effects")
    pa = sub.add_parser("auth-youtube", help="one-time Google sign-in; prints the refresh token")
    pa.add_argument("client_json", nargs="?", default=None,
                    help="OAuth client JSON from Google Cloud (or set YT_CLIENT_ID / YT_CLIENT_SECRET)")
    pa.add_argument("--no-browser", action="store_true")
    pa.add_argument("--manual", action="store_true",
                    help="paste-the-address mode for cloud machines (auto in Codespaces)")
    pu = sub.add_parser("upload", help="upload out/<id>/video.mp4 to YouTube, scheduled from meta.json")
    pu.add_argument("outdir")
    pu.add_argument("--dry-run", action="store_true", help="show what would be sent, upload nothing")
    pu.add_argument("--unscheduled", action="store_true", help="upload as private with no publish time (tests)")
    pu.add_argument("--force", action="store_true", help="upload even if a video with the same title exists")
    pd = sub.add_parser("daily", help="AI writes, renders and schedules the next day's Shorts")
    pd.add_argument("--slots", default="05:30", help="local publish times, comma separated (one Short a day "
                    "while retention is rebuilt; was 05:30,22:30)")
    pd.add_argument("--tz", default="Asia/Colombo")
    pd.add_argument("--days-ahead", type=int, default=1)
    pd.add_argument("--mode", choices=["scheduled", "test"], default="scheduled",
                    help="test = one private video with no publish date, nothing recorded")
    pd.add_argument("--style", choices=["classic", "hybrid", "illustrated", "emoji"], default=os.environ.get("STYLE") or "classic",
                    help="classic = drawn infographics; illustrated = an AI picture per scene + big title")
    pd.add_argument("--model", default=os.environ.get("GEMINI_MODEL", ""),
                    help="Gemini model id(s), comma separated (default gemini-3.8-flash, then 3.6-flash, then 3.5-flash-lite)")
    pp = sub.add_parser("pages-daily", help="one Reel per extra Facebook Page (data/pages.json), Facebook only")
    pp.add_argument("--mode", choices=["test", "scheduled"], default="scheduled")
    pp.add_argument("--only", default="", help="only this page key")
    pp.add_argument("--model", default="")
    px = sub.add_parser("experiments-daily", help="title A/B tests on live Shorts (data/experiments.json)")
    px.add_argument("--mode", choices=["test", "live"], default="live",
                    help="test = show what would happen; no title changes, nothing saved")
    sub.add_parser("seo-audit", help="why aren't the Shorts found? traffic sources, search terms, metadata -> private repo")
    sub.add_parser("keywords-refresh", help="weekly: YouTube autocomplete + our search terms -> data/keywords.json; "
                   "Fed dates -> data/events.json")
    sub.add_parser("report", help="weekly YouTube numbers -> reports/ + data/performance.json (+ issue in CI)")
    pf = sub.add_parser("signin-finish", help="(GitHub Actions) exchange the pasted sign-in address, set up channel")
    pf.add_argument("--no-setup", action="store_true")
    pf.add_argument("--channel", default="", help="key in data/channels.json: sign in an extra channel instead")
    pc = sub.add_parser("channel-daily", help="write, render and schedule Shorts for an extra channel (data/channels.json)")
    pc.add_argument("channel", help="channel key, e.g. clash")
    pc.add_argument("--mode", choices=["scheduled", "test", "local"], default="scheduled",
                    help="test = one private, unscheduled upload, nothing recorded; local = make the video only, no upload")
    pc.add_argument("--result", help="also write the result list to this JSON file (used by the PC studio)")
    pc.add_argument("--model", default=os.environ.get("GEMINI_MODEL", ""))
    pl = sub.add_parser("signin-link", help="print the Google consent link for the YouTube sign-in")
    pl.add_argument("client_id")
    sub.add_parser("tiktok-signin", help="(GitHub Actions) exchange the pasted TikTok sign-in address")
    pts = sub.add_parser("tiktok-send", help="send out/<id>/video.mp4 to the TikTok inbox as a draft")
    pts.add_argument("outdir")
    pw = sub.add_parser("weekly", help="build + upload the weekly long video from this week's Shorts")
    pw.add_argument("--mode", choices=["scheduled", "test"], default="scheduled")
    pw.add_argument("--time", default="18:30", help="publish time (Sri Lanka) for scheduled mode")
    pv = sub.add_parser("voice", help="voice only (for the 3D shorts): spec -> <out>/voice.wav + words.json")
    pv.add_argument("spec")
    pv.add_argument("--out", required=True)
    pv.add_argument("--engine", choices=["gemini", "google"], default="gemini")
    args = ap.parse_args(argv)

    if args.cmd == "voice":
        return _voice_only(args)

    if args.cmd == "weekly":
        from . import weekly
        res = weekly.run(mode=args.mode, publish_time=args.time)
        print(json.dumps(res, indent=1, ensure_ascii=False))
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write("### Weekly video\n\n" + "\n".join(f"- **{k}**: {v}" for k, v in res.items()) + "\n")
        return 1 if res.get("fb_error") else 0

    if args.cmd == "tiktok-signin":
        from . import tiktok, youtube
        env = os.environ
        tok = tiktok.exchange_pasted(env["TT_CLIENT_KEY"], env["TT_CLIENT_SECRET"], env.get("REDIRECT_URL", ""))
        name = "?"
        try:
            st, _, body = youtube._request("GET", f"{tiktok.API}/user/info/?fields=display_name",
                                           {"Authorization": f"Bearer {tok['access_token']}"})
            name = ((youtube._json(body).get("data") or {}).get("user") or {}).get("display_name") or "?"
        except Exception:  # noqa: BLE001 - only for the confirmation line
            pass
        granted = set((tok.get("scope") or "").split(","))
        missing = [s_ for s_ in tiktok.SCOPES.split(",") if s_ not in granted]
        from . import ghadmin
        ghadmin.save_secret(env.get("GITHUB_REPOSITORY", ""), "TT_REFRESH_TOKEN", tok["refresh_token"],
                            env.get("GH_ADMIN_TOKEN"))
        lines = [f"Signed in to TikTok as **{name}**. The new token was saved to the TT_REFRESH_TOKEN secret "
                 "(it is never shown)."]
        if missing:
            lines += ["", "WARNING - these permissions were not granted: " + ", ".join(missing)]
        summary = env.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        print(f"Signed in to TikTok as {name}. Token saved to the TT_REFRESH_TOKEN secret.")
        return 1 if missing else 0

    if args.cmd == "tiktok-send":
        from . import tiktok
        env = os.environ
        if not tiktok.enabled(env):
            sys.exit("TT_CLIENT_KEY / TT_CLIENT_SECRET / TT_REFRESH_TOKEN are not set")
        with open(os.path.join(args.outdir, "meta.json"), encoding="utf-8") as f:
            meta = json.load(f)
        r = tiktok.publish(os.path.join(args.outdir, "video.mp4"), meta, env)
        lines = ["### TikTok draft sent - open TikTok, tap the inbox notification, paste the caption, Post", "",
                 "```", r["caption"], "```", ""]
        if r.get("new_refresh_token"):
            from . import ghadmin
            ghadmin.save_secret(env.get("GITHUB_REPOSITORY", ""), "TT_REFRESH_TOKEN", r["new_refresh_token"],
                                env.get("GH_ADMIN_TOKEN"))
            lines += ["TikTok issued a new sign-in token; it was saved to the TT_REFRESH_TOKEN secret.", ""]
        summary = env.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        print(f"TikTok draft sent (publish_id {r['publish_id']})")
        try:
            import time as _t
            _t.sleep(20)
            tok = tiktok.refresh(env["TT_CLIENT_KEY"], env["TT_CLIENT_SECRET"],
                                 r.get("new_refresh_token") or env["TT_REFRESH_TOKEN"])
            print("TikTok status:", json.dumps(tiktok.status(r["publish_id"], tok["access_token"])))
        except Exception as e:  # noqa: BLE001 - status is informational
            print(f"status check skipped: {e}")
        return 0

    if args.cmd == "signin-link":
        from . import youtube
        print(youtube.auth_url(args.client_id))
        return 0
    if args.cmd == "signin-finish" and args.channel:
        return _signin_extra(args.channel)
    if args.cmd == "signin-finish":
        from . import growth, youtube
        env = os.environ
        cid_, sec_ = ("".join(env[k].split()) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET"))
        tok = youtube.exchange_pasted(cid_, sec_, env.get("REDIRECT_URL", ""))
        granted = set(tok.get("scope", "").split())
        missing = [s_ for s_ in youtube.SCOPES if s_ not in granted]
        ch_id, ch_title = youtube.my_channel(tok["access_token"])
        want = "".join(env.get("YT_CHANNEL_ID", "").split())
        if want and ch_id != want:
            sys.exit(f"SAFETY STOP: you signed in as '{ch_title}' ({ch_id}), not The Wealth Code. Run it again "
                     "and pick The Wealth Code. Nothing was changed.")
        summary = env.get("GITHUB_STEP_SUMMARY")

        def out(lines):
            if summary:
                with open(summary, "a", encoding="utf-8") as f:
                    f.write("\n".join(lines) + "\n")

        # save the token FIRST, so a later setup problem can never lose it (never printed: the repo is public)
        from . import ghadmin
        ghadmin.save_secret(env.get("GITHUB_REPOSITORY", ""), "YT_REFRESH_TOKEN", tok["refresh_token"],
                            env.get("GH_ADMIN_TOKEN"))
        out([f"Signed in as **{ch_title}** ({ch_id}). The new token was saved to the YT_REFRESH_TOKEN secret.", ""])
        if missing:
            out(["WARNING - these permissions were not ticked: " + ", ".join(missing)])
        elif not args.no_setup:
            hist_path = os.path.join("data", "history.json")
            try:
                with open(hist_path, encoding="utf-8") as f:
                    history = json.load(f)
            except FileNotFoundError:
                history = []
            try:
                growth.setup_channel(tok["access_token"], ch_id, history, dt.datetime.now(dt.timezone.utc))
                out(["Channel description, keywords, playlists and comments are set up."])
            except Exception as e:  # report, but the sign-in itself succeeded
                out([f"Channel setup problem (the daily run will retry the parts it can): {e}"])
            with open(hist_path, "w", encoding="utf-8") as f:
                json.dump(history, f, indent=1, ensure_ascii=False)
        print(f"Signed in as {ch_title}. Token saved to the YT_REFRESH_TOKEN secret.")
        return 0

    if args.cmd == "channel-daily":
        from . import channels, gemini
        key = "".join((os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_TTS_API_KEY") or "").split())
        models = [m.strip() for m in args.model.split(",") if m.strip()] or None
        res = channels.run(gemini.Gemini(key, models), args.channel, mode=args.mode)
        print(json.dumps(res, indent=1, ensure_ascii=False))
        if args.result:
            with open(args.result, "w", encoding="utf-8") as f:
                json.dump(res, f, ensure_ascii=False)
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write(f"### {args.channel} ({args.mode})\n\n| slot | status | title / reason |\n|---|---|---|\n")
                for r in res:
                    f.write(f"| {r['slot']} | {r['status']} | {r.get('title') or r.get('reason', '')} {r.get('url') or ''} |\n")
        return 1 if any(r["status"] == "failed" for r in res) else 0

    if args.cmd == "pages-daily":
        from . import gemini, pages
        key = "".join((os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_TTS_API_KEY") or "").split())
        models = [m.strip() for m in args.model.split(",") if m.strip()] or None
        res = pages.run(gemini.Gemini(key, models), mode=args.mode, only=args.only or None)
        print(json.dumps(res, indent=1, ensure_ascii=False))
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write("| page | status | title / reason |\n|---|---|---|\n")
                for r in res:
                    f.write(f"| {r['page']} | {r['status']} | {r.get('title') or r.get('reason', '')} {r.get('fb', '')} |\n")
        return 1 if any(r["status"] == "failed" for r in res) else 0

    if args.cmd == "experiments-daily":
        from . import experiments, gemini
        key = "".join((os.environ.get("GEMINI_API_KEY") or "").split())
        res = experiments.run(gemini.Gemini(key), live=(args.mode == "live"))
        print(json.dumps(res, indent=1, ensure_ascii=False))
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write(f"### Title experiments ({args.mode})\n\n| video | original (A) | new (B) | result |\n|---|---|---|---|\n")
                for r in res:
                    f.write(f"| {r['video_id']} | {r['title']} | {r['challenger']} | {r['note']} |\n")
                if not res:
                    f.write("| - | - | - | nothing to do |\n")
        return 0

    if args.cmd == "seo-audit":
        from . import ghadmin, seo, youtube
        env = os.environ
        token = youtube.access_token(env["YT_CLIENT_ID"], env["YT_CLIENT_SECRET"], env["YT_REFRESH_TOKEN"])
        now = dt.datetime.now(dt.timezone.utc)
        md = seo.report(seo.collect(token, env["YT_CHANNEL_ID"], now), now)
        url = ghadmin.save_report(md, f"seo/{now.date().isoformat()}.md", env)
        if not env.get("GITHUB_ACTIONS"):
            print(md)
        print(f"SEO audit saved privately: {url}" if url else "SEO audit built (not saved: GH_ADMIN_TOKEN missing).")
        return 0 if url or not env.get("GITHUB_ACTIONS") else 1

    if args.cmd == "keywords-refresh":
        from . import events as evmod, keywords, seo, youtube
        env = os.environ
        now = dt.datetime.now(dt.timezone.utc)
        bank = keywords.load()
        added = keywords.refresh_autocomplete(bank)
        bank["last_added"] = added
        print(f"autocomplete: {added} new search phrases")
        try:
            token = youtube.access_token(env["YT_CLIENT_ID"], env["YT_CLIENT_SECRET"], env["YT_REFRESH_TOKEN"])
            rows = seo.collect(token, env["YT_CHANNEL_ID"], now).get("search") or []
            learned = keywords.learn_weekly(bank, rows if isinstance(rows, list) else [])
            print(f"search terms credited: {len(learned)}")
        except Exception as e:  # noqa: BLE001 - autocomplete alone is still useful
            print(f"search terms skipped: {type(e).__name__}: {e}")
        bank["updated"] = now.date().isoformat()
        keywords.save(bank)
        ev = evmod.load()
        evmod.refresh_fomc(ev, now.date(), max_age_days=0)
        evmod.save(ev)
        print(f"Fed meetings known: {len((ev.get('fomc') or {}).get('dates', []))}")
        return 0

    if args.cmd == "report":
        from . import report  # standard library only - no Pillow/ffmpeg needed
        try:
            with open(os.path.join("data", "history.json"), encoding="utf-8") as f:
                history = json.load(f)
        except FileNotFoundError:
            history = []
        from . import monetize
        snaps = monetize.load_snapshots()
        md, perf = report.build(history=history, snapshots=snaps)
        try:
            from . import events as evmod, keywords, seofresh
            md += seofresh.report_section(keywords.load(), evmod.load(), dt.date.today())
        except Exception as e:  # noqa: BLE001
            md += f"\n(SEO section skipped: {e})\n"
        m = perf.get("monetization") or {}
        monetize.save_snapshot(snaps, m.get("youtube") or {}, m.get("facebook") or {},
                               dt.datetime.fromisoformat(perf["updated"]))
        os.makedirs("data", exist_ok=True)
        with open(report.PERF, "w", encoding="utf-8") as f:
            json.dump(perf, f, indent=1, ensure_ascii=False)
        from . import ghadmin
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if os.environ.get("GITHUB_ACTIONS") and not os.environ.get("GH_ADMIN_TOKEN"):
            note = "Report not saved: GH_ADMIN_TOKEN is missing (reports go to the private reports repo)."
            url = None
        else:
            url = ghadmin.save_report(md, f"reports/{perf['updated'][:10]}.md", os.environ)
            note = f"Weekly report saved privately: {url}" if url else "Report built (not running in GitHub)."
        if not os.environ.get("GITHUB_ACTIONS"):
            print(md)  # local runs: show it; in GitHub the log is public, so only the link
        print(note)
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write(note + "\n")
        return 0 if url or not os.environ.get("GITHUB_ACTIONS") else 1

    if args.cmd == "daily":
        from . import daily, gemini
        key = "".join((os.environ.get("GEMINI_API_KEY") or os.environ.get("GOOGLE_TTS_API_KEY") or "").split())
        models = [m.strip() for m in args.model.split(",") if m.strip()] or None
        gem = gemini.Gemini(key, models)
        res = daily.run(gem, slots=[s.strip() for s in args.slots.split(",") if s.strip()], tz=args.tz,
                        days_ahead=args.days_ahead, mode=args.mode, style=args.style)
        print(json.dumps(res, indent=1, ensure_ascii=False))
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write("| slot | status | title / reason |\n|---|---|---|\n")
                for r in res:
                    fbs = f" - Facebook: {r['fb']}" if r.get("fb") else ""
                    fbs += f" - Facebook FAILED: {r['fb_error']}" if r.get("fb_error") else ""
                    fbs += f" - TikTok: {r['tt']}" if r.get("tt") else ""
                    fbs += f" - TikTok FAILED: {r['tt_error']}" if r.get("tt_error") else ""
                    f.write(f"| {r['slot']} | {r['status']} | {r.get('title') or r.get('reason', '')} "
                            f"{r.get('url', '')}{fbs} |\n")
                caps = [r for r in res if r.get("tt_caption")]
                if caps:
                    f.write("\n### TikTok captions (tap the inbox notification in TikTok, paste, Post)\n\n")
                    for r in caps:
                        f.write(f"**{r['slot']}**\n\n```\n{r['tt_caption']}\n```\n\n")
        return 1 if any(r["status"] in ("failed", "action needed") or r.get("fb_error") for r in res) else 0

    if args.cmd == "auth-youtube":
        from . import youtube
        if args.client_json:
            cid, secret = youtube.load_client(args.client_json)
        else:
            cid, secret = os.environ.get("YT_CLIENT_ID"), os.environ.get("YT_CLIENT_SECRET")
            if not (cid and secret):
                import getpass
                print("Paste the values from Google Cloud > Google Auth Platform > Clients > wealthcode-pipeline")
                cid = cid or input("Client ID: ").strip()
                secret = secret or getpass.getpass("Client secret (hidden while you paste): ").strip()
                if not (cid and secret):
                    sys.exit("Client ID and secret are required")
        cid, secret = cid.strip().strip('"'), secret.strip().strip('"')
        if not cid.endswith(".apps.googleusercontent.com"):
            sys.exit("That Client ID doesn't look right - it should end with .apps.googleusercontent.com")
        if not secret.startswith("GOCSPX-"):
            sys.exit("That client secret doesn't look right - it should start with GOCSPX- "
                     "(did the Client ID get pasted into the secret prompt?)")
        print(f"Using client ID ...{cid[-40:]}")
        print(f"Using secret    {secret[:7]}...{secret[-4:]}  ({len(secret)} characters)")
        print("If a secret was created in the last few minutes, Google may need ~5 minutes to activate it.")
        cloud = bool(os.environ.get("CODESPACES") or os.environ.get("CLOUD_SHELL"))
        if args.manual or cloud:
            tok = youtube.manual_auth(cid, secret)
        else:
            tok = youtube.interactive_auth(cid, secret, open_browser=not args.no_browser)
        ch_id, ch_title = youtube.my_channel(tok["access_token"])
        print("\n" + "=" * 70)
        print(f"Signed in for channel: {ch_title}   (id {ch_id})")
        if ch_id != "UCSGhES16XB6TXuM0KfzjU1Q":
            print("WARNING: this is NOT The Wealth Code. Run this again and pick The Wealth Code.")
        print("\nAdd these as GitHub repository secrets (Settings > Secrets and variables > Actions):")
        print(f"  YT_CLIENT_ID      = {cid}")
        print("  YT_CLIENT_SECRET  = (the client secret you pasted above)")
        print(f"  YT_REFRESH_TOKEN  = {tok['refresh_token']}")
        print(f"  YT_CHANNEL_ID     = {ch_id}")
        print("=" * 70)
        return 0
    if args.cmd == "upload":
        from . import youtube
        res = youtube.publish_dir(args.outdir, dry_run=args.dry_run, unscheduled=args.unscheduled,
                                 force=args.force)
        print(json.dumps(res, indent=1, ensure_ascii=False))
        return 0

    from . import qa, spec as specmod, timing  # heavy imports only for render/check
    from .render import Composer, render_video

    sp = specmod.load(args.spec)
    outdir = os.path.join(args.out, sp.id)
    os.makedirs(outdir, exist_ok=True)
    t0 = time.time()
    tl, audio = get_timeline(sp, args, outdir)
    with open(os.path.join(outdir, "timeline.json"), "w") as f:
        json.dump(tl.to_json(), f, indent=1)
    comp = Composer(sp, tl)

    issues = qa.check(comp)
    with open(os.path.join(outdir, "qa.json"), "w") as f:
        json.dump(issues, f, indent=1)
    qa.contact_sheet(comp, os.path.join(outdir, "sheet.jpg"))
    with open(os.path.join(outdir, "meta.json"), "w") as f:
        json.dump(build_meta(sp), f, indent=1, ensure_ascii=False)

    errs = [i for i in issues if i["level"] == "error"]
    warns = [i for i in issues if i["level"] == "warning"]
    print(f"timing: {tl.source}, duration {tl.duration:.2f}s, scenes {len(sp.scenes)}")
    print(f"QA: {len(errs)} errors, {len(warns)} warnings")
    for i in issues[:20]:
        print(f"  [{i['level']}] scene {i['scene']} t={i['t']}s {i['issue']}: {i['text']}")

    if args.cmd == "render":
        if errs:
            sys.exit("QA errors found - fix the spec before rendering (see qa.json / sheet.jpg)")
        if args.strict and warns:
            sys.exit("QA warnings found and --strict is set")
        bed = None
        if not args.no_music and audio:
            from . import audio as audiomod
            bed = audiomod.build_bed(sp, tl, os.path.join(outdir, "bed.wav"))
        out = render_video(sp, tl, os.path.join(outdir, "video.mp4"), audio=audio, workers=args.workers, bed=bed)
        print(f"rendered {out} in {time.time() - t0:.0f}s")
    return 0


def _signin_extra(key):
    """Sign in an extra channel: save ITS token (and channel ID) as <PREFIX>YT_* secrets, then set its
    description and keywords from data/channels.json. Refuses the main channel."""
    from . import ghadmin, youtube  # light imports only: the sign-in job installs just PyNaCl
    env = os.environ
    with open(os.path.join("data", "channels.json"), encoding="utf-8") as f:
        ch = next((c for c in json.load(f) if c.get("key") == key), None)
    if not ch:
        sys.exit(f"no channel '{key}' in data/channels.json")
    pre = ch["env_prefix"]
    cid_, sec_ = ("".join(env[k].split()) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET"))
    tok = youtube.exchange_pasted(cid_, sec_, env.get("REDIRECT_URL", ""))
    ch_id, ch_title = youtube.my_channel(tok["access_token"])
    main = "".join(env.get("YT_CHANNEL_ID", "").split())
    if main and ch_id == main:
        sys.exit(f"SAFETY STOP: you signed in as the main channel '{ch_title}'. Run it again and pick the channel "
                 f"for {ch['name']}. Nothing was changed.")
    want = "".join(env.get(pre + "YT_CHANNEL_ID", "").split())
    if want and ch_id != want:
        sys.exit(f"SAFETY STOP: you signed in as '{ch_title}' ({ch_id}), but {pre}YT_CHANNEL_ID is {want}. "
                 "Nothing was changed.")
    repo, admin = env.get("GITHUB_REPOSITORY", ""), env.get("GH_ADMIN_TOKEN")
    ghadmin.save_secret(repo, pre + "YT_REFRESH_TOKEN", tok["refresh_token"], admin)
    if not want:
        ghadmin.save_secret(repo, pre + "YT_CHANNEL_ID", ch_id, admin)
    lines = [f"Signed in as **{ch_title}** ({ch_id}). Saved {pre}YT_REFRESH_TOKEN"
             + ("" if want else f" and {pre}YT_CHANNEL_ID") + "."]
    granted = set(tok.get("scope", "").split())
    missing = [s_ for s_ in youtube.SCOPES if s_ not in granted]
    if missing:
        lines.append("WARNING - these permissions were not ticked: " + ", ".join(missing))
    else:
        try:
            youtube.update_branding(tok["access_token"], ch_id, ch.get("description", ""), ch.get("keywords", ""))
            lines.append("Channel description and keywords set.")
        except Exception as e:  # noqa: BLE001 - the sign-in itself succeeded
            lines.append(f"Channel description not set: {e}")
    summary = env.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    print(f"Signed in as {ch_title}. Secrets saved.")
    return 0


def _voice_only(args):
    """Narration for a short rendered elsewhere (the 3D cartoon shorts): voice.wav + words.json (word, start, end,
    scene) + scenes.json (each line's start/end), using the same scene-by-scene voice code as the daily Shorts."""
    from . import spec as specmod, tts_google
    sp = specmod.load(args.spec)
    os.makedirs(args.out, exist_ok=True)
    wav = os.path.join(args.out, "voice.wav")
    if args.engine == "gemini":
        from . import tts_gemini
        key = "".join(os.environ.get("GEMINI_API_KEY", "").split())
        if not key:
            sys.exit("GEMINI_API_KEY is not set")
        cfg = tts_gemini.config(os.environ.get("GEMINI_TTS_MODEL"), os.environ.get("GEMINI_TTS_VOICE"))
        pause = float(os.environ.get("VOICE_PAUSE", "8"))  # free tier allows only a few voice requests a minute

        def patient(say, waits=(30, 45, 60, 60, 90)):
            # no hurry here (nothing is scheduled): sit out per-minute limits instead of failing
            for w in (*waits, None):
                try:
                    out = tts_gemini.synthesize(say, key, cfg)
                    time.sleep(pause)
                    return out
                except tts_google.TTSError as e:
                    if w is None or "429" not in str(e):
                        raise
                    print(f"  voice limit reached, waiting {w}s...", flush=True)
                    time.sleep(w)

        tl = tts_google.google_tts(sp, "", wav, synth=patient, source=f"gemini-tts:{cfg['model']}:{cfg['voice']}")
    else:
        key = "".join(os.environ.get("GOOGLE_TTS_API_KEY", "").split())
        if not key:
            sys.exit("GOOGLE_TTS_API_KEY is not set")
        tl = tts_google.google_tts(sp, key, wav)
    words = [{"w": w.text, "start": round(w.start, 3), "end": round(w.end, 3), "scene": i}
             for i, ws in enumerate(tl.scene_words) for w in ws]
    scenes = [{"say": sc.say, "start": round(ws[0].start, 3), "end": round(ws[-1].end, 3)}
              for sc, ws in zip(sp.scenes, tl.scene_words)]
    with open(os.path.join(args.out, "words.json"), "w", encoding="utf-8") as f:
        json.dump({"source": tl.source, "speech_end": round(tl.speech_end, 3), "words": words}, f, indent=1)
    with open(os.path.join(args.out, "scenes.json"), "w", encoding="utf-8") as f:
        json.dump(scenes, f, indent=1)
    print(f"voice: {tl.source}, {tl.speech_end:.1f}s, {len(words)} words -> {args.out}")
    for i, sc in enumerate(scenes):
        print(f"  {i + 1:2d}. {sc['start']:6.2f}-{sc['end']:6.2f}  {sc['say']}")
    return 0
