import datetime as dt
import json
import random
import urllib.parse

from wcs import report, writer, youtube

NOW = dt.datetime(2026, 12, 1, 9, 0, tzinfo=dt.timezone.utc)
ENV = {"YT_CLIENT_ID": "c", "YT_CLIENT_SECRET": "s", "YT_REFRESH_TOKEN": "r", "YT_CHANNEL_ID": "UCok",
       "GITHUB_REPOSITORY": "lahiru/wealthcode-shorts", "GITHUB_TOKEN": "gh"}
HIST = [
    {"video_id": "A", "title": "A", "theme": "paper", "category": "debt and credit cards", "hook": "h1"},
    {"video_id": "B", "title": "B", "theme": "mint", "category": "debt and credit cards", "hook": "h1"},
    {"video_id": "C", "title": "C", "theme": "paper", "category": "saving habits", "hook": "h2"},
    {"video_id": "D", "title": "D", "theme": "mint", "category": "saving habits", "hook": "h2"},
]
VIDEOS = {  # id: (published, views, privacy, avg_pct, publish_at)
    "A": ("2026-11-26T00:00:00Z", 900, "public", 80.0, None),
    "B": ("2026-11-27T00:00:00Z", 700, "public", 70.0, None),
    "C": ("2026-11-27T17:00:00Z", 300, "public", 40.0, None),
    "D": ("2026-11-28T00:00:00Z", 200, "public", 30.0, None),
    "E": ("2026-11-30T23:00:00Z", 50, "public", None, None),  # too new to judge, manual
    "F": ("2026-12-01T08:00:00Z", 0, "private", None, "2026-12-02T00:00:00Z"),  # queued
}


def fake_req(posted):
    def req(method, url, headers=None, data=None, timeout=120):
        if url == youtube.TOKEN_URL:
            return 200, {}, b'{"access_token": "AT"}'
        if "/channels" in url:
            return 200, {}, json.dumps({"items": [{"id": "UCok", "snippet": {"title": "The Wealth Code"}}]}).encode()
        if "/playlistItems" in url:
            items = [{"snippet": {"title": k, "resourceId": {"videoId": k}}} for k in VIDEOS]
            return 200, {}, json.dumps({"items": items}).encode()
        if "/videos?part=snippet,statistics,status" in url:
            ids = urllib.parse.unquote(url.split("id=")[1]).split(",")
            items = [{"id": i, "snippet": {"title": f"Video {i}", "publishedAt": VIDEOS[i][0]},
                      "statistics": {"viewCount": str(VIDEOS[i][1]), "likeCount": "3"},
                      "status": {"privacyStatus": VIDEOS[i][2], **({"publishAt": VIDEOS[i][4]} if VIDEOS[i][4] else {})}}
                     for i in ids]
            return 200, {}, json.dumps({"items": items}).encode()
        if url.startswith(report.ANALYTICS):
            assert "channel%3D%3DMINE" in url and "averageViewPercentage" in url
            rows = [[k, v[1], v[3], 20.0, 1] for k, v in VIDEOS.items() if v[3]]
            cols = [{"name": n} for n in ("video", "views", "averageViewPercentage", "averageViewDuration",
                                          "subscribersGained")]
            return 200, {}, json.dumps({"columnHeaders": cols, "rows": rows}).encode()
        if "/actions/workflows/daily.yml/runs" in url:
            runs = [{"status": "completed", "conclusion": "success"}] * 12 + [{"status": "completed",
                                                                                "conclusion": "failure"}]
            return 200, {}, json.dumps({"workflow_runs": runs}).encode()
        if url.endswith("/issues") and method == "POST":
            posted.append(json.loads(data))
            return 201, {}, b'{"html_url": "https://github.com/x/issues/1"}'
        raise AssertionError(url)
    return req


def test_report_scores_groups_and_writes_summary():
    md, perf = report.build(env=ENV, now=NOW, _req=fake_req([]), history=HIST)
    g = perf["groups"]
    assert g["hook"]["h1"] == {"n": 2, "avg_views": 800.0, "avg_pct": 75.0, "score": 75.0}
    assert g["hook"]["h2"]["avg_pct"] == 35.0
    assert g["theme"]["paper"]["n"] == 2
    assert "5 Shorts published" in md  # A-E are within 7 days and public
    assert "1 scheduled" in md and "12 succeeded, 1 failed" in md
    assert "Hook style: best **h1** (75% viewed, 2 videos); weakest h2 (35% viewed)" in md
    assert "| manual |" in md and "| autopilot |" in md


def test_report_survives_missing_analytics():
    base = fake_req([])

    def req(method, url, headers=None, data=None, timeout=120):
        if url.startswith(report.ANALYTICS):
            return 403, {}, b'{"error": "forbidden"}'
        return base(method, url, headers, data, timeout)

    md, perf = report.build(env=ENV, now=NOW, _req=req, history=HIST)
    assert "YouTube Analytics unavailable (403)" in md
    assert perf["groups"]["hook"]["h1"]["score"] == 800.0  # falls back to views


def test_issue_is_posted_and_mentions_owner():
    posted = []
    md, _ = report.build(env=ENV, now=NOW, _req=fake_req(posted), history=HIST)
    url = report.post_issue(md, ENV, _req=fake_req(posted))
    assert url and posted[0]["title"].startswith("The Wealth Code - weekly report")
    assert "@lahiru" in posted[0]["body"]


def test_planner_favours_what_works_but_keeps_testing():
    perf = {"hook": {writer.HOOKS[0]: {"n": 3, "score": 80.0}, writer.HOOKS[1]: {"n": 3, "score": 20.0}}}
    picks = [writer.plan([], random.Random(s), performance=perf)["hook"] for s in range(200)]
    best = picks.count(writer.HOOKS[0])
    assert 0.55 < best / 200 < 0.8  # exploited most of the time ...
    assert len(set(picks)) > 3  # ... but other hooks still get tried
    # a top performer used in the last video is still rested (rotation wins)
    hist = [{"theme": "paper", "category": writer.CATEGORIES[0], "hook": writer.HOOKS[0]}]
    assert all(writer.plan(hist, random.Random(s), performance=perf)["hook"] != writer.HOOKS[0] for s in range(50))
