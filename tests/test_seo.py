import datetime as dt
import json

from wcs import seo

NOW = dt.datetime(2026, 11, 28, 9, tzinfo=dt.timezone.utc)


def fake(method, url, headers=None, data=None, timeout=120):
    if "youtubeanalytics" in url:
        if "insightTrafficSourceDetail" in url:
            cols, rows = ["insightTrafficSourceDetail", "views"], [["supermarket psychology", 12]]
        else:
            cols, rows = ["insightTrafficSourceType", "views", "estimatedMinutesWatched"], [["SHORTS", 90, 5.0], ["YT_SEARCH", 10, 1.0]]
        return 200, {}, json.dumps({"columnHeaders": [{"name": c} for c in cols], "rows": rows}).encode()
    if "playlistItems" in url:
        return 200, {}, json.dumps({"items": [{"snippet": {"resourceId": {"videoId": i}, "title": i}} for i in ("a", "b")]}).encode()
    if "/videos?" in url:
        items = [{"id": "a", "snippet": {"title": "Why Banks Win #shorts #money", "description": "x " * 100, "tags": ["a"] * 8,
                                         "publishedAt": "2026-05-03T00:00:00Z"}, "statistics": {"viewCount": "900"}, "status": {"privacyStatus": "public"}},
                 {"id": "b", "snippet": {"title": "The Hidden Cost of X \U0001F6E1️", "description": "short", "tags": [],
                                         "publishedAt": "2026-11-10T00:00:00Z", "defaultLanguage": "en"}, "statistics": {"viewCount": "3"}, "status": {"privacyStatus": "public"}}]
        return 200, {}, json.dumps({"items": items}).encode()
    raise AssertionError(url)


def test_collect_and_report():
    d = seo.collect("T", "UCx", NOW, fake)
    old, new = seo.cohort(d["videos"])
    assert len(old) == 1 and len(new) == 1
    md = seo.report(d, NOW)
    assert "Shorts feed | 90 | 90%" in md and "supermarket psychology" in md
    assert "| Average views | 900 | 3 |" in md and "Titles with hashtags | 100% | 0%" in md


def test_missing_analytics_is_reported_not_fatal():
    def req(method, url, headers=None, data=None, timeout=120):
        return (403, {}, b"{}") if "youtubeanalytics" in url else fake(method, url)
    d = seo.collect("T", "UCx", NOW, req)
    assert d["notes"] and "No traffic data." in seo.report(d, NOW)
