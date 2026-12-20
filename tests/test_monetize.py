import datetime as dt
import json
import urllib.parse

from wcs import facebook, monetize

NOW = dt.datetime(2026, 12, 1, 9, 0, tzinfo=dt.timezone.utc)


def yt_req(fail_analytics=False):
    def req(method, url, headers=None, data=None, timeout=120):
        if "/channels?part=statistics" in url:
            return 200, {}, json.dumps({"items": [{"statistics": {
                "subscriberCount": "250", "viewCount": "400000", "videoCount": "30"}}]}).encode()
        if url.startswith(monetize.ANALYTICS):
            if fail_analytics:
                return 403, {}, b'{"error": "no"}'
            q = dict(urllib.parse.parse_qsl(url.split("?", 1)[1]))
            days = (dt.date.fromisoformat(q["endDate"]) - dt.date.fromisoformat(q["startDate"])).days + 1
            if q.get("dimensions") == "creatorContentType":
                cols = [{"name": n} for n in ("creatorContentType", "views", "estimatedMinutesWatched")]
                rows = [["SHORTS", 20000 * days, 9000.0 * days], ["VIDEO_ON_DEMAND", 50 * days, 120.0 * days]]
                return 200, {}, json.dumps({"columnHeaders": cols, "rows": rows}).encode()
            cols = [{"name": "subscribersGained"}, {"name": "subscribersLost"}]
            return 200, {}, json.dumps({"columnHeaders": cols, "rows": [[70, 14]]}).encode()
        raise AssertionError(url)
    return req


def test_youtube_stats_splits_shorts_and_long_form():
    yt, notes = monetize.youtube_stats("AT", "UCok", NOW, yt_req())
    assert notes == []
    assert yt["subs"] == 250
    assert yt["shorts_90d"] == 20000 * 90
    assert yt["hours_365d"] == 120 * 365 / 60  # long-form minutes only
    assert yt["shorts_per_day"] == 20000 and yt["hours_per_day"] == 2.0
    assert yt["subs_per_day"] == 2.0  # (70 - 14) / 28


def test_section_shows_progress_eta_and_2027_change():
    yt, _ = monetize.youtube_stats("AT", "UCok", NOW, yt_req())
    L = "\n".join(monetize.section(yt, {"followers": 1200}, NOW,
                                   previous={"values": {"subs": 230, "fb_followers": 1000}}))
    assert "+20 subscribers" in L and "+200 Facebook followers" in L
    assert "| Subscribers | 250 / 1,000 |" in L
    assert "~Dec 2027 at this pace" in L  # 750 left at 2/day = 375 days
    assert "needs ~111,111/day (now 20,000/day)" in L
    assert "From 1 Feb 2027" in L
    assert "| Page followers | 1,200 / 10,000 |" in L


def test_section_after_change_uses_new_targets():
    later = dt.datetime(2027, 3, 1, tzinfo=dt.timezone.utc)
    L = "\n".join(monetize.section({"subs": 1500, "shorts_90d": 12_000_000, "shorts_per_day": 300_000}, {}, later))
    assert "12,000,000 / 20,000,000" in L and "on pace" in L
    assert "From 1 Feb 2027" not in L


def test_tracker_survives_missing_analytics():
    yt, notes = monetize.youtube_stats("AT", "UCok", NOW, yt_req(fail_analytics=True))
    assert yt["subs"] == 250 and "shorts_90d" not in yt and notes
    L = "\n".join(monetize.section(yt, {}, NOW))
    assert "| Shorts views, last 90 days | ? / 10,000,000 | ? | ? |" in L


def test_facebook_stats_followers_and_minutes():
    env = {"FB_ENABLED": "1", "FB_PAGE_ID": "123", "FB_PAGE_TOKEN": "SYS"}

    def req(method, url, headers=None, data=None, timeout=120):
        if "fields=access_token" in url:
            return 200, {}, b'{"access_token": "PAGE", "id": "123"}'
        if "fields=followers_count" in url:
            assert "access_token=PAGE" in url
            return 200, {}, b'{"followers_count": 1500, "id": "123"}'
        if "/insights?" in url:
            vals = [{"value": 60000 * 100}] * 60  # 100 minutes a day
            return 200, {}, json.dumps({"data": [{"values": vals}]}).encode()
        raise AssertionError(url)

    fb, notes = monetize.facebook_stats(env, NOW, req)
    assert fb == {"followers": 1500, "minutes_60d": 6000} and notes == []
    assert monetize.facebook_stats({}, NOW, req) == ({}, [])


def test_snapshots_keep_one_per_day(tmp_path):
    p = tmp_path / "m.json"
    s = monetize.save_snapshot([], {"subs": 10}, {}, NOW, path=str(p))
    s = monetize.save_snapshot(s, {"subs": 12}, {"followers": 5}, NOW, path=str(p))
    assert len(s) == 1 and s[0]["values"] == {"subs": 12, "fb_followers": 5}
    assert monetize.load_snapshots(str(p)) == s


def test_report_command_saves_tracker_snapshot(tmp_path, monkeypatch):
    from tests.test_report import ENV, fake_req
    from wcs import cli, youtube
    monkeypatch.chdir(tmp_path)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)  # don't print a fake report into a real CI run
    for k, v in ENV.items():
        monkeypatch.setenv(k, v)
    monkeypatch.setattr(youtube, "_request", fake_req([]))
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    from wcs import ghadmin
    got = []
    monkeypatch.setattr(ghadmin, "save_report", lambda md, path, env, _req=None: got.append((md, path)) or "u")
    assert cli.main(["report"]) == 0
    snaps = monetize.load_snapshots(str(tmp_path / "data" / "monetization.json"))
    assert len(snaps) == 1 and "Road to monetization" in got[0][0] and got[0][1].startswith("reports/")
    assert not (tmp_path / "reports").exists()  # reports never land in the (public) repo
