"""SEO / discovery audit: why aren't the Shorts being found?

Pulls (YouTube Data + Analytics APIs, read-only): where views come from (Shorts feed, search, browse, ...),
what people searched to find us, and each upload's title / description / tags / language. Then compares the
old videos that got views (before the autopilot) with the autopilot ones, feature by feature.
The result is a markdown report saved to the PRIVATE reports repo (the run log stays quiet - repo is public).
"""
from __future__ import annotations

import datetime as dt
import re
import urllib.parse

from . import youtube
from .monetize import ANALYTICS, _get

SOURCES = {
    "SHORTS": "Shorts feed", "YT_SEARCH": "YouTube search", "BROWSE": "Home / browse", "RELATED_VIDEO": "Suggested",
    "EXT_URL": "External", "YT_CHANNEL": "Channel page", "NOTIFICATION": "Notifications", "NO_LINK_OTHER": "Other",
    "PLAYLIST": "Playlists", "SUBSCRIBER": "Subscriptions", "YT_OTHER_PAGE": "Other YouTube pages",
}
EMOJI = re.compile("[\U0001F300-\U0001FAFF☀-➿]")
HASHTAG = re.compile(r"#\w+")
AUTOPILOT_FROM = dt.date(2026, 11, 1)


def _rows(token, start, end, metrics, dimensions, _req, extra=None):
    q = {"ids": "channel==MINE", "startDate": start.isoformat(), "endDate": end.isoformat(),
         "metrics": metrics, "dimensions": dimensions}
    q.update(extra or {})
    status, data = _get(_req, f"{ANALYTICS}?{urllib.parse.urlencode(q)}", token)
    if status != 200:
        raise youtube.YouTubeError(f"{status}: {str(data)[:100]}")
    cols = [c["name"] for c in data.get("columnHeaders", [])]
    return [dict(zip(cols, r)) for r in data.get("rows") or []]


def video_details(token, ids, _req):
    out = {}
    for i in range(0, len(ids), 50):
        chunk = ",".join(ids[i:i + 50])
        status, data = _get(_req, f"{youtube.API}/videos?part=snippet,statistics,status&id={chunk}", token)
        for it in (data.get("items") or []) if status == 200 else []:
            sn, st = it.get("snippet", {}), it.get("statistics", {})
            out[it["id"]] = {"title": sn.get("title", ""), "description": sn.get("description", ""),
                             "tags": sn.get("tags") or [], "published": sn.get("publishedAt", "")[:10],
                             "language": sn.get("defaultLanguage") or sn.get("defaultAudioLanguage") or "",
                             "category": sn.get("categoryId", ""), "views": int(st.get("viewCount") or 0),
                             "privacy": (it.get("status") or {}).get("privacyStatus", "")}
    return out


def features(v):
    t, d = v["title"], v["description"]
    first = d.strip().splitlines()[0] if d.strip() else ""
    return {
        "title_len": len(t), "emoji": bool(EMOJI.search(t)), "title_hashtags": len(HASHTAG.findall(t)),
        "desc_len": len(d), "desc_hashtags": len(HASHTAG.findall(d)), "tags": len(v["tags"]),
        "language": bool(v["language"]), "numbers": bool(re.search(r"\d", t)),
        "generic": bool(re.match(r"(the hidden|the true|why you|the .* trick|what if)", t, re.I)),
        "first_line_len": len(first),
    }


def cohort(videos, split=AUTOPILOT_FROM):
    """Compare early (pre-autopilot) with autopilot uploads. Only public videos older than 7 days count."""
    cutoff = (dt.date.today() - dt.timedelta(days=7)).isoformat()
    old, new = [], []
    for v in videos.values():
        if v["privacy"] != "public" or not v["published"] or v["published"] > cutoff:
            continue
        (new if v["published"] >= split.isoformat() else old).append(v)
    return old, new


def _avg(xs):
    return sum(xs) / len(xs) if xs else 0.0


def summarize(group):
    fs = [features(v) for v in group]
    n = len(group) or 1
    return {"n": len(group), "avg_views": _avg([v["views"] for v in group]),
            "median_views": sorted(v["views"] for v in group)[len(group) // 2] if group else 0,
            "emoji": sum(f["emoji"] for f in fs) / n, "title_hashtags": sum(f["title_hashtags"] > 0 for f in fs) / n,
            "numbers": sum(f["numbers"] for f in fs) / n, "generic": sum(f["generic"] for f in fs) / n,
            "title_len": _avg([f["title_len"] for f in fs]), "desc_len": _avg([f["desc_len"] for f in fs]),
            "desc_hashtags": _avg([f["desc_hashtags"] for f in fs]), "tags": _avg([f["tags"] for f in fs]),
            "language": sum(f["language"] for f in fs) / n}


def collect(token, channel_id, now, _req=youtube._request, limit=50):
    end = now.date() - dt.timedelta(days=1)
    notes, res = [], {"sources": [], "search": []}
    for days, key in ((28, "sources"), (90, "sources90")):
        try:
            res[key] = _rows(token, end - dt.timedelta(days=days - 1), end, "views,estimatedMinutesWatched",
                             "insightTrafficSourceType", _req, {"sort": "-views"})
        except Exception as e:  # noqa: BLE001
            notes.append(f"traffic sources ({days}d) unavailable: {e}")
    try:
        res["search"] = _rows(token, end - dt.timedelta(days=89), end, "views", "insightTrafficSourceDetail", _req,
                              {"filters": "insightTrafficSourceType==YT_SEARCH", "sort": "-views", "maxResults": "15"})
    except Exception as e:  # noqa: BLE001
        notes.append(f"search terms unavailable: {e}")
    ids = [vid for vid, _ in youtube.recent_uploads(token, channel_id, _req, limit) if vid]
    res["videos"] = video_details(token, ids, _req)
    res["notes"] = notes
    return res


def _pct(x):
    return f"{x * 100:.0f}%"


def report(data, now):
    L = [f"# SEO audit - {now.date().isoformat()}", ""]
    for key, label in (("sources", "last 28 days"), ("sources90", "last 90 days")):
        rows = data.get(key) or []
        total = sum(int(r.get("views") or 0) for r in rows)
        L += [f"## Where views come from ({label})", ""]
        if not rows:
            L += ["No traffic data.", ""]
            continue
        L += ["| Source | Views | Share |", "|---|---:|---:|"]
        for r in rows:
            v = int(r.get("views") or 0)
            L.append(f"| {SOURCES.get(r['insightTrafficSourceType'], r['insightTrafficSourceType'])} | {v:,} | "
                     f"{(v / total if total else 0):.0%} |")
        L.append("")
    L += ["## What people searched before watching (90 days)", ""]
    s = data.get("search") or []
    L += [f"- \"{r['insightTrafficSourceDetail']}\" - {int(r['views']):,} views" for r in s] or ["None yet - nobody has found a video through search."]
    L.append("")
    old, new = cohort(data.get("videos") or {})
    so, sn = summarize(old), summarize(new)
    L += ["## Early uploads (before Nov 2026) vs autopilot uploads", "",
          "| | Early | Autopilot |", "|---|---:|---:|",
          f"| Videos | {so['n']} | {sn['n']} |",
          f"| Average views | {so['avg_views']:.0f} | {sn['avg_views']:.0f} |",
          f"| Median views | {so['median_views']} | {sn['median_views']} |",
          f"| Title length (chars) | {so['title_len']:.0f} | {sn['title_len']:.0f} |",
          f"| Titles with an emoji | {_pct(so['emoji'])} | {_pct(sn['emoji'])} |",
          f"| Titles with hashtags | {_pct(so['title_hashtags'])} | {_pct(sn['title_hashtags'])} |",
          f"| Titles with a number | {_pct(so['numbers'])} | {_pct(sn['numbers'])} |",
          f"| Generic openers (The Hidden..., Why You..., What If...) | {_pct(so['generic'])} | {_pct(sn['generic'])} |",
          f"| Description length | {so['desc_len']:.0f} | {sn['desc_len']:.0f} |",
          f"| Hashtags in description | {so['desc_hashtags']:.1f} | {sn['desc_hashtags']:.1f} |",
          f"| Tags per video | {so['tags']:.1f} | {sn['tags']:.1f} |",
          f"| Language set | {_pct(so['language'])} | {_pct(sn['language'])} |", ""]
    vids = sorted((data.get("videos") or {}).items(), key=lambda kv: -kv[1]["views"])
    L += ["## Every upload: title, views, metadata", "", "| Views | Date | Title | Desc chars | Tags | Lang |", "|---:|---|---|---:|---:|---|"]
    for _, v in vids:
        L.append(f"| {v['views']} | {v['published']} | {v['title'][:70]} | {len(v['description'])} | {len(v['tags'])} | "
                 f"{v['language'] or '-'} |")
    if data.get("notes"):
        L += ["", "## Notes", ""] + [f"- {n}" for n in data["notes"]]
    return "\n".join(L) + "\n"
