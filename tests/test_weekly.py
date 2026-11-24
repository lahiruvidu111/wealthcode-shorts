import datetime as dt
import json
import os

from PIL import Image

from wcs import weekly

NOW = dt.datetime(2026, 11, 29, 4, 0, tzinfo=dt.timezone.utc)


def test_select_picks_this_weeks_public_videos_best_first(tmp_path):
    for i in range(5):
        (tmp_path / f"s{i}.json").write_text("{}")
    hist = [
        {"id": "s0", "video_id": "A", "publish_at": "2026-11-24T00:00:00Z"},
        {"id": "s1", "video_id": "B", "publish_at": "2026-11-25T17:00:00Z"},
        {"id": "s2", "video_id": "C", "publish_at": "2026-11-10T00:00:00Z"},   # too old
        {"id": "s3", "video_id": "D", "publish_at": "2026-11-26T00:00:00Z"},   # deleted / not listed
        {"id": "s4", "video_id": "E", "publish_at": "2026-11-27T00:00:00Z"},   # still private
        {"id": "s9", "video_id": "F", "publish_at": "2026-11-27T00:00:00Z"},   # spec missing
    ]
    videos = [{"id": "A", "views": 10, "privacy": "public"}, {"id": "B", "views": 50, "privacy": "public"},
              {"id": "C", "views": 99, "privacy": "public"}, {"id": "E", "views": 0, "privacy": "private"},
              {"id": "F", "views": 5, "privacy": "public"}]
    picks = weekly.select(hist, videos, NOW, specs_dir=str(tmp_path))
    assert [h["video_id"] for h, _ in picks] == ["B", "A"]


def test_chapters_format_and_title_cleaning():
    txt = weekly.chapters([("Why Prices End in .99 🧠", 0), ("Bank Fees 🏦", 65.4), ("Phones", 3725)])
    assert txt.splitlines() == ["0:00 Why Prices End in .99", "1:05 Bank Fees", "62:05 Phones"]


def test_graphics_render(tmp_path):
    fr = tmp_path / "f.jpg"
    Image.new("RGB", (1080, 1920), (240, 230, 220)).save(fr)
    th = weekly.thumbnail(str(tmp_path / "t.jpg"), 7, 6, [str(fr)] * 3)
    pn = weekly.panel(str(tmp_path / "p.png"), 2, 7, "The True Cost of Your New Phone 📱")
    cd = weekly.card(str(tmp_path / "c.png"), "THIS WEEK'S MONEY LESSONS", ["1. A", "2. B"], "Let's go")
    assert Image.open(th).size == (1280, 720) and os.path.getsize(th) < 2_000_000  # YouTube limit 2 MB
    assert Image.open(pn).mode == "RGBA" and Image.open(cd).size == (1920, 1080)


def test_skips_when_fewer_than_three_videos(monkeypatch):
    from wcs import report, youtube

    def req(method, url, headers=None, data=None, timeout=120):
        if url == youtube.TOKEN_URL:
            return 200, {}, b'{"access_token": "AT"}'
        if "/channels" in url:
            return 200, {}, json.dumps({"items": [{"id": "UCok", "snippet": {"title": "T"}}]}).encode()
        if "/playlistItems" in url:
            return 200, {}, b'{"items": []}'
        raise AssertionError(url)

    env = {"YT_CLIENT_ID": "c", "YT_CLIENT_SECRET": "s", "YT_REFRESH_TOKEN": "r", "YT_CHANNEL_ID": "UCok"}
    monkeypatch.setattr(report, "video_details", lambda token, ids, _req: {})
    res = weekly.run(env=env, now=NOW, history=[], _req=req, log=lambda m: None)
    assert res["status"] == "skipped"
