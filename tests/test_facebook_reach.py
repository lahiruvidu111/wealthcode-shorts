"""Facebook: clean Reel titles (no YouTube hashtags) and the check that scheduled Reels really went live."""
import datetime as dt
import json

from wcs import facebook


def test_fb_title_drops_hashtags():
    assert facebook.fb_title({"title": "Paper statement fee: why mail costs $36 #bankfees #shorts"}) == \
        "Paper statement fee: why mail costs $36"
    assert facebook.fb_title({"title": "#shorts Bracket Creep 💸 #inflation"}) == "Bracket Creep 💸"
    assert facebook.fb_title({"title": "x", "fb_title": "Own FB title #reels"}) == "Own FB title"
    assert len(facebook.fb_title({"title": "a" * 400})) == 255


def _req_for(statuses, calls):
    def _req(method, url, headers=None, data=None, timeout=120):
        calls.append(url)
        vid = url.split("/")[-1].split("?")[0]
        return 200, {}, json.dumps({"status": statuses[vid]}).encode()
    return _req


def test_check_published_marks_and_reports():
    now = dt.datetime(2026, 12, 15, 12, 0, tzinfo=dt.timezone.utc)
    hist = [
        {"fb_video_id": "ok", "publish_at": "2026-12-15T00:00:00Z", "title": "A"},
        {"fb_video_id": "bad", "publish_at": "2026-12-14T17:00:00Z", "title": "B"},
        {"fb_video_id": "future", "publish_at": "2026-12-16T00:00:00Z", "title": "C"},
        {"fb_video_id": "old", "publish_at": "2026-12-01T00:00:00Z", "title": "D"},
        {"fb_video_id": "done", "publish_at": "2026-12-15T00:00:00Z", "fb_status": "published"},
        {"title": "no fb"},
    ]
    calls = []
    st = {"ok": {"video_status": "ready", "publishing_phase": {"status": "complete"}},
          "bad": {"video_status": "error", "publishing_phase": {"status": "error"}}}
    logs = []
    failed = facebook.check_published(hist, "tok", now, _req_for(st, calls), log=logs.append)
    assert [h["fb_video_id"] for h in failed] == ["bad"]
    assert hist[0]["fb_status"] == "published" and hist[1]["fb_status"] == "failed"
    assert "fb_status" not in hist[2] and "fb_status" not in hist[3]
    assert len(calls) == 2  # future, too old and already-checked Reels are not looked up
    assert any("FAILED" in m for m in logs)


def test_check_published_survives_api_errors():
    now = dt.datetime(2026, 12, 15, 12, 0, tzinfo=dt.timezone.utc)
    hist = [{"fb_video_id": "x", "publish_at": "2026-12-15T00:00:00Z"}]

    def boom(*a, **k):
        raise OSError("network down")
    assert facebook.check_published(hist, "tok", now, boom, log=lambda m: None) == []
    assert "fb_status" not in hist[0]  # will be checked again next run
