"""Monetization tracker: how far the channel is from getting paid, and when it gets there at today's pace.

YouTube Partner Program (ads revenue), per YouTube's help page and its Aug 2026 announcement:
  * until 31 Jan 2027: 1,000 subscribers + (10M Shorts views in 90 days OR 4,000 long-form watch hours in 12 months)
  * from 1 Feb 2027 (new applicants): 1,000 subscribers + (20M Shorts views in 90 days OR 8,000 watch hours in 365 days)
  * from 1 Feb 2027 Shorts ad revenue itself needs 10M Shorts views in 90 days (long-form keeps earning below that)
  * early tier (fan funding: memberships, Super Thanks): 500 subscribers, 3 uploads in 90 days,
    3M Shorts views in 90 days or 3,000 watch hours in 12 months
Facebook Content Monetization (third-party guides; Facebook decides): 10,000 followers + 600,000 minutes
viewed in 60 days, 5+ active videos.

The numbers here come from the YouTube Analytics API (Shorts vs long-form via creatorContentType). They're
close to, but not exactly, YouTube's "qualified" counts - YouTube Studio > Earn shows the official figures.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.parse

from . import youtube

ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
SNAPSHOTS = os.path.join("data", "monetization.json")
CHANGE = dt.date(2027, 2, 1)

YPP_NOW = {"subs": 1000, "shorts_90d": 10_000_000, "hours_365d": 4000}
YPP_2027 = {"subs": 1000, "shorts_90d": 20_000_000, "hours_365d": 8000}
FAN = {"subs": 500, "shorts_90d": 3_000_000, "hours_365d": 3000, "uploads_90d": 3}
FB = {"followers": 10_000, "minutes_60d": 600_000}


def _get(_req, url, token):
    status, _, body = _req("GET", url, {"Authorization": f"Bearer {token}"})
    return status, youtube._json(body)


def _analytics(token, start, end, metrics, _req, dimensions=None):
    q = {"ids": "channel==MINE", "startDate": start.isoformat(), "endDate": end.isoformat(), "metrics": metrics}
    if dimensions:
        q["dimensions"] = dimensions
    status, data = _get(_req, f"{ANALYTICS}?{urllib.parse.urlencode(q)}", token)
    if status != 200:
        raise youtube.YouTubeError(f"YouTube Analytics {status}: {str(data)[:120]}")
    cols = [c["name"] for c in data.get("columnHeaders", [])]
    return [dict(zip(cols, r)) for r in data.get("rows") or []]


def _by_type(rows):
    """-> (shorts_views, long_minutes, long_views) from rows split by creatorContentType."""
    sv = lm = lv = 0
    for r in rows:
        kind = str(r.get("creatorContentType") or "").upper()
        if kind == "SHORTS":
            sv += int(r.get("views") or 0)
        else:  # long-form, live, etc. count as watch hours
            lm += float(r.get("estimatedMinutesWatched") or 0)
            lv += int(r.get("views") or 0)
    return sv, lm, lv


def youtube_stats(token, channel_id, now, _req=youtube._request):
    """Current totals + 28-day pace. Missing pieces are left out and explained in 'notes'."""
    out, notes = {}, []
    today = now.date()
    try:
        status, data = _get(_req, f"{youtube.API}/channels?part=statistics&id={channel_id}", token)
        st = ((data.get("items") or [{}])[0]).get("statistics") or {}
        if status == 200 and "subscriberCount" in st:
            out["subs"] = int(st["subscriberCount"])
            out["total_views"] = int(st.get("viewCount") or 0)
            out["videos"] = int(st.get("videoCount") or 0)
    except Exception as e:  # noqa: BLE001 - a tracker must never break the report
        notes.append(f"subscriber count unavailable ({type(e).__name__})")
    end = today - dt.timedelta(days=1)  # analytics lag; yesterday is the newest full day
    try:
        m = "views,estimatedMinutesWatched"
        sv90, _, _ = _by_type(_analytics(token, end - dt.timedelta(days=89), end, m, _req, "creatorContentType"))
        _, lm365, _ = _by_type(_analytics(token, end - dt.timedelta(days=364), end, m, _req, "creatorContentType"))
        sv28, lm28, _ = _by_type(_analytics(token, end - dt.timedelta(days=27), end, m, _req, "creatorContentType"))
        out.update(shorts_90d=sv90, hours_365d=round(lm365 / 60, 1),
                   shorts_per_day=round(sv28 / 28, 1), hours_per_day=round(lm28 / 60 / 28, 2))
    except Exception as e:  # noqa: BLE001
        notes.append(f"views/watch hours unavailable ({type(e).__name__}: {str(e)[:80]})")
    try:
        rows = _analytics(token, end - dt.timedelta(days=27), end, "subscribersGained,subscribersLost", _req)
        if rows:
            r = rows[0]
            out["subs_per_day"] = round((int(r.get("subscribersGained") or 0)
                                         - int(r.get("subscribersLost") or 0)) / 28, 2)
    except Exception as e:  # noqa: BLE001
        notes.append(f"subscriber pace unavailable ({type(e).__name__})")
    return out, notes


def facebook_stats(env, now, _req=youtube._request):
    """Page followers and (if the token may read insights) video minutes viewed in the last 60 days."""
    from . import facebook
    if not facebook.enabled(env):
        return {}, []
    out, notes = {}, []
    try:
        pid, tok = facebook.env_creds(env)
        ptok = facebook.page_token(pid, tok, _req)
        base = f"{facebook.GRAPH}/{facebook.VERSION}/{pid}"
        q = urllib.parse.urlencode({"fields": "followers_count,fan_count", "access_token": ptok})
        status, _, body = _req("GET", f"{base}?{q}", {})
        data = youtube._json(body)
        if status == 200:
            out["followers"] = int(data.get("followers_count") or data.get("fan_count") or 0)
        else:
            notes.append("Facebook follower count unavailable")
        q = urllib.parse.urlencode({"metric": "page_video_view_time", "period": "day", "access_token": ptok,
                                    "since": int((now - dt.timedelta(days=60)).timestamp()),
                                    "until": int(now.timestamp())})
        status, _, body = _req("GET", f"{base}/insights?{q}", {})
        data = youtube._json(body)
        if status == 200 and data.get("data"):
            ms = sum(float(v.get("value") or 0) for v in data["data"][0].get("values") or [])
            out["minutes_60d"] = round(ms / 60000)
    except Exception as e:  # noqa: BLE001
        notes.append(f"Facebook numbers unavailable ({type(e).__name__})")
    return out, notes


def _eta(remaining, per_day, now):
    if remaining <= 0:
        return "reached"
    if not per_day or per_day <= 0:
        return "no growth yet"
    days = remaining / per_day
    if days > 3650:
        return "10+ years at this pace"
    return f"~{(now + dt.timedelta(days=days)).strftime('%b %Y')} at this pace"


def _bar(have, need, width=10):
    frac = max(0.0, min(1.0, (have or 0) / need))
    n = int(round(frac * width))
    return "█" * n + "░" * (width - n) + f" {frac * 100:.1f}%"


def _row(label, have, need, eta=None, fmt="{:,.0f}"):
    have_s = fmt.format(have) if have is not None else "?"
    bar = _bar(have, need) if have is not None else "?"
    return f"| {label} | {have_s} / {fmt.format(need)} | {bar} |" + (f" {eta} |" if eta is not None else "")


def _rolling_eta(per_day, window, need):
    """A rolling-window target (e.g. Shorts views in 90 days) is reached when the daily pace sustains it."""
    if per_day is None:
        return "?"
    projected = per_day * window
    if projected >= need:
        return "on pace"
    return f"needs ~{need / window:,.0f}/day (now {per_day:,.0f}/day)"


def section(yt, fb, now, previous=None, uploads_90d=None):
    """Markdown lines for the weekly report."""
    target = YPP_2027 if now.date() >= CHANGE else YPP_NOW
    later = now.date() < CHANGE
    subs, spd = yt.get("subs"), yt.get("subs_per_day")
    L = ["", "## Road to monetization", ""]
    if previous:
        bits = []
        for k, label in (("subs", "subscribers"), ("shorts_90d", "Shorts views (90 days)"),
                         ("hours_365d", "watch hours"), ("fb_followers", "Facebook followers")):
            if k in previous.get("values", {}) and k in _flat(yt, fb):
                d = _flat(yt, fb)[k] - previous["values"][k]
                bits.append(f"{'+' if d >= 0 else ''}{d:,.0f} {label}")
        if bits:
            L.append("**Since last week:** " + ", ".join(bits) + ".")
            L.append("")
    L += ["**YouTube Partner Program (ad revenue)** - needs subscribers AND one of the two view targets.", "",
          "| Target | Now | Progress | When |", "|---|---|---|---|",
          _row("Subscribers", subs, target["subs"], _eta(target["subs"] - (subs or 0), spd, now) if subs is not None else "?"),
          _row("Shorts views, last 90 days", yt.get("shorts_90d"), target["shorts_90d"],
               _rolling_eta(yt.get("shorts_per_day"), 90, target["shorts_90d"])),
          _row("Long-form watch hours, last 12 months", yt.get("hours_365d"), target["hours_365d"],
               _eta(target["hours_365d"] - (yt.get("hours_365d") or 0), yt.get("hours_per_day"), now)
               if yt.get("hours_365d") is not None else "?")]
    if later:
        L += ["", f"_From 1 Feb 2027 new applicants need {YPP_2027['shorts_90d'] / 1e6:.0f}M Shorts views in 90 days "
              f"or {YPP_2027['hours_365d']:,} watch hours (subscribers stay at 1,000), and Shorts ad revenue needs "
              f"10M Shorts views in 90 days. Joining before then keeps today's targets; otherwise the weekly "
              f"long videos (watch hours) become the easier route._"]
    early = subs is not None and subs >= FAN["subs"] and (
        (yt.get("shorts_90d") or 0) >= FAN["shorts_90d"] or (yt.get("hours_365d") or 0) >= FAN["hours_365d"])
    L += ["", f"**Early tier (memberships, Super Thanks):** 500 subscribers + 3M Shorts views in 90 days or 3,000 "
          f"watch hours - {'reached, check YouTube Studio > Earn' if early else 'not yet'}."]
    if fb:
        L += ["", "**Facebook Content Monetization** (Facebook decides; guide figures):", "",
              "| Target | Now | Progress |", "|---|---|---|",
              _row("Page followers", fb.get("followers"), FB["followers"]),
              _row("Minutes viewed, last 60 days", fb.get("minutes_60d"), FB["minutes_60d"])]
        if fb.get("minutes_60d") is None:
            L.append("\n_Minutes viewed isn't readable with the current token - see Professional dashboard > "
                     "Monetization on Facebook._")
    L += ["", "_Official figures: YouTube Studio > Earn, and Facebook Professional dashboard > Monetization._"]
    return L


def _flat(yt, fb):
    v = {k: yt[k] for k in ("subs", "shorts_90d", "hours_365d") if yt.get(k) is not None}
    if fb.get("followers") is not None:
        v["fb_followers"] = fb["followers"]
    if fb.get("minutes_60d") is not None:
        v["fb_minutes_60d"] = fb["minutes_60d"]
    return v


def load_snapshots(path=SNAPSHOTS):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (FileNotFoundError, ValueError):
        return []


def save_snapshot(snapshots, yt, fb, now, path=SNAPSHOTS, keep=104):
    snapshots = [s for s in snapshots if s.get("date") != now.date().isoformat()]
    snapshots.append({"date": now.date().isoformat(), "values": _flat(yt, fb),
                      "pace": {k: yt[k] for k in ("subs_per_day", "shorts_per_day", "hours_per_day") if k in yt}})
    snapshots = snapshots[-keep:]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(snapshots, f, indent=1)
    return snapshots
