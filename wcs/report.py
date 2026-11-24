"""Weekly report: YouTube numbers -> what works -> feed it back to the planner.

  python -m wcs report            # writes reports/<date>.md and data/performance.json

* Video stats (YouTube Data API) + retention (YouTube Analytics API: average % viewed).
* Groups the autopilot's own videos by theme / topic area / hook style and scores each group
  (average % viewed; views if retention isn't available yet). writer.plan() uses these scores
  to favour what holds viewers, while still rotating to test new ideas.
* Pipeline health: daily run results and how many videos are queued.
In GitHub Actions the report is also posted as an issue, so it arrives by email.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import urllib.parse

from . import monetize, youtube

ANALYTICS = "https://youtubeanalytics.googleapis.com/v2/reports"
PERF = os.path.join("data", "performance.json")
MIN_AGE = dt.timedelta(days=2)  # numbers settle after a couple of days


def _get(_req, url, token):
    status, _, body = _req("GET", url, {"Authorization": f"Bearer {token}"})
    return status, youtube._json(body)


def video_details(token, ids, _req):
    out = {}
    for i in range(0, len(ids), 50):
        chunk = ",".join(ids[i:i + 50])
        status, data = _get(_req, f"{youtube.API}/videos?part=snippet,statistics,status&id={chunk}", token)
        if status != 200:
            raise youtube.YouTubeError(f"videos.list failed ({status}): {data}")
        for it in data.get("items", []):
            st, sn, stt = it.get("statistics", {}), it.get("snippet", {}), it.get("status", {})
            out[it["id"]] = {
                "id": it["id"], "title": sn.get("title", ""), "published": sn.get("publishedAt"),
                "privacy": stt.get("privacyStatus"), "publish_at": stt.get("publishAt"),
                "views": int(st.get("viewCount", 0) or 0), "likes": int(st.get("likeCount", 0) or 0),
                "comments": int(st.get("commentCount", 0) or 0),
            }
    return out


def retention(token, start, end, _req):
    """{video_id: {avg_pct, avg_sec, subs}} from YouTube Analytics, or {} if unavailable."""
    q = urllib.parse.urlencode({
        "ids": "channel==MINE", "startDate": start.isoformat(), "endDate": end.isoformat(),
        "metrics": "views,averageViewPercentage,averageViewDuration,subscribersGained",
        "dimensions": "video", "sort": "-views", "maxResults": 200})
    status, data = _get(_req, f"{ANALYTICS}?{q}", token)
    if status != 200:
        return {}, f"YouTube Analytics unavailable ({status}): {str(data)[:160]}"
    cols = [c["name"] for c in data.get("columnHeaders", [])]
    out = {}
    for row in data.get("rows") or []:
        r = dict(zip(cols, row))
        out[r["video"]] = {"avg_pct": float(r.get("averageViewPercentage") or 0),
                           "avg_sec": float(r.get("averageViewDuration") or 0),
                           "subs": int(r.get("subscribersGained") or 0)}
    return out, None


def group_scores(videos, history, now):
    """Score theme/category/hook groups over our own published videos old enough to judge."""
    by_id = {h.get("video_id"): h for h in history if h.get("video_id")}
    acc = {"theme": {}, "category": {}, "hook": {}}
    for v in videos.values():
        h = by_id.get(v["id"])
        if not h or v.get("privacy") != "public" or not v.get("published"):
            continue
        pub = dt.datetime.fromisoformat(v["published"].replace("Z", "+00:00"))
        if now - pub < MIN_AGE:
            continue
        for key in acc:
            if h.get(key):
                acc[key].setdefault(h[key], []).append(v)
    out = {}
    for key, groups in acc.items():
        out[key] = {}
        for name, vs in groups.items():
            pcts = [v["avg_pct"] for v in vs if v.get("avg_pct")]
            views = sum(v["views"] for v in vs) / len(vs)
            out[key][name] = {"n": len(vs), "avg_views": round(views, 1),
                              "avg_pct": round(sum(pcts) / len(pcts), 1) if pcts else None,
                              "score": round(sum(pcts) / len(pcts), 2) if pcts else round(views, 2)}
    return out


def _runs(env, since, _req):
    repo, tok = env.get("GITHUB_REPOSITORY"), env.get("GITHUB_TOKEN")
    if not (repo and tok):
        return None
    url = (f"https://api.github.com/repos/{repo}/actions/workflows/daily.yml/runs"
           f"?per_page=50&created=%3E%3D{since.isoformat()}")
    status, _, body = _req("GET", url, {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json"})
    if status != 200:
        return None
    runs = youtube._json(body).get("workflow_runs", [])
    done = [r for r in runs if r.get("status") == "completed"]
    return {"ok": sum(r.get("conclusion") == "success" for r in done),
            "failed": sum(r.get("conclusion") == "failure" for r in done)}


def _fmt_pct(v):
    return f"{v['avg_pct']:.0f}%" if v.get("avg_pct") else "-"


def build(env=None, now=None, _req=None, history=None, snapshots=None):
    env = os.environ if env is None else env
    _req = _req or youtube._request
    now = now or dt.datetime.now(dt.timezone.utc)
    c = {k: "".join(env[k].split()) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN", "YT_CHANNEL_ID")}
    token = youtube.access_token(c["YT_CLIENT_ID"], c["YT_CLIENT_SECRET"], c["YT_REFRESH_TOKEN"], _req)
    cid, ctitle = youtube.my_channel(token, _req)
    if cid != c["YT_CHANNEL_ID"]:
        raise youtube.YouTubeError(f"SAFETY STOP: signed in to '{ctitle}' ({cid}), expected {c['YT_CHANNEL_ID']}")
    ids = [v for v, _ in youtube.recent_uploads(token, cid, _req) if v]
    videos = video_details(token, ids, _req)
    ret, note = retention(token, (now - dt.timedelta(days=90)).date(), now.date(), _req)
    for vid, r in ret.items():
        if vid in videos:
            videos[vid].update(r)
    history = history if history is not None else []
    groups = group_scores(videos, history, now)
    auto_ids = {h.get("video_id") for h in history}

    def published_within(v, days):
        if v.get("privacy") != "public" or not v.get("published"):
            return False
        return now - dt.datetime.fromisoformat(v["published"].replace("Z", "+00:00")) <= dt.timedelta(days=days)

    week = sorted([v for v in videos.values() if published_within(v, 7)], key=lambda v: v["published"])
    month = [v for v in videos.values() if published_within(v, 30)]
    queued = [v for v in videos.values() if v.get("publish_at")
              and dt.datetime.fromisoformat(v["publish_at"].replace("Z", "+00:00")) > now]
    runs = _runs(env, (now - dt.timedelta(days=7)).date(), _req)

    L = [f"# The Wealth Code - weekly report ({now.date()})", ""]
    tv = sum(v["views"] for v in week)
    pcts = [v["avg_pct"] for v in week if v.get("avg_pct")]
    L.append(f"**Last 7 days:** {len(week)} Shorts published, {tv:,} views"
             + (f", {sum(pcts) / len(pcts):.0f}% average viewed" if pcts else "") + ".")
    L.append(f"**Queued:** {len(queued)} scheduled." + (
        f"  **Autopilot runs:** {runs['ok']} succeeded, {runs['failed']} failed." if runs else ""))
    if note:
        L.append(f"\n_Note: {note}_")
    L += ["", "## This week", "", "| Published (UTC) | Title | Views | % viewed | Likes | Made by |",
          "|---|---|---|---|---|---|"]
    for v in week:
        L.append(f"| {v['published'][:16].replace('T', ' ')} | {v['title']} | {v['views']:,} | {_fmt_pct(v)} | "
                 f"{v['likes']} | {'autopilot' if v['id'] in auto_ids else 'manual'} |")
    if not week:
        L.append("| - | nothing published | | | | |")
    if any(v.get("avg_pct") for v in month):  # rank only videos that have retention data
        month = [v for v in month if v.get("avg_pct")]
        key = lambda v: v["avg_pct"]  # noqa: E731
    else:
        key = lambda v: v["views"]  # noqa: E731
    if month:
        ranked = sorted(month, key=key, reverse=True)
        L += ["", "## Best and worst (last 30 days)", ""]
        for tag, vs in (("Best", ranked[:3]), ("Weakest", ranked[-3:][::-1] if len(ranked) > 3 else [])):
            for v in vs:
                L.append(f"- {tag}: **{v['title']}** - {v['views']:,} views, {_fmt_pct(v)} viewed")
    yt_m, notes_m = monetize.youtube_stats(token, cid, now, _req)
    fb_m, fb_notes = monetize.facebook_stats(env, now, _req)
    prev = [s for s in (snapshots or []) if s.get("date") != now.date().isoformat()]
    L += monetize.section(yt_m, fb_m, now, prev[-1] if prev else None)
    if notes_m or fb_notes:
        L.append("_Tracker notes: " + "; ".join(notes_m + fb_notes) + "._")
    L += ["", "## What the autopilot is learning", ""]
    any_group = False
    for key, label in (("hook", "Hook style"), ("category", "Topic area"), ("theme", "Look")):
        proven = {k: g for k, g in groups.get(key, {}).items() if g["n"] >= 2}
        if proven:
            any_group = True
            best = max(proven.items(), key=lambda kv: kv[1]["score"])
            worst = min(proven.items(), key=lambda kv: kv[1]["score"])
            def d(g):
                return f"{g['avg_pct']:.0f}% viewed" if g.get("avg_pct") else f"{g['avg_views']:.0f} views"
            L.append(f"- {label}: best **{best[0]}** ({d(best[1])}, {best[1]['n']} videos)"
                     + (f"; weakest {worst[0]} ({d(worst[1])})" if worst[0] != best[0] else ""))
    if not any_group:
        L.append("- Not enough data yet (needs 2+ published autopilot videos per group, 2+ days old). "
                 "Until then it keeps rotating evenly.")
    L += ["", "## Your 5-minute checklist", "",
          "- [ ] Skim this week's videos in YouTube Studio - anything wrong or off-brand?",
          "- [ ] Reply to a few comments (it helps the channel).",
          "- [ ] Any 'Run failed' emails from GitHub? Ask Claude to look at them."]
    perf = {"updated": now.isoformat(), "groups": groups, "monetization": {"youtube": yt_m, "facebook": fb_m},
            "videos": sorted(videos.values(), key=lambda v: v.get("published") or "", reverse=True)}
    return "\n".join(L) + "\n", perf


def post_issue(markdown, env, _req=None):
    _req = _req or youtube._request
    repo, tok = env.get("GITHUB_REPOSITORY"), env.get("GITHUB_TOKEN")
    if not (repo and tok):
        return None
    owner = repo.split("/")[0]
    title = markdown.splitlines()[0].lstrip("# ").strip()
    body = json.dumps({"title": title, "body": markdown + f"\n\ncc @{owner}"}).encode()
    status, _, resp = _req("POST", f"https://api.github.com/repos/{repo}/issues",
                           {"Authorization": f"Bearer {tok}", "Accept": "application/vnd.github+json",
                            "Content-Type": "application/json"}, body)
    data = youtube._json(resp)
    return data.get("html_url") if status in (200, 201) else None
