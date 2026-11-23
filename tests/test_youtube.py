import datetime as dt
import json
import os

import pytest

from wcs import youtube

NOW = dt.datetime(2026, 11, 23, 12, 0, tzinfo=dt.timezone.utc)
ENV = {"YT_CLIENT_ID": "cid", "YT_CLIENT_SECRET": "sec", "YT_REFRESH_TOKEN": "ref", "YT_CHANNEL_ID": "UCgood"}


def test_publish_time_converts_colombo_to_utc():
    assert youtube.publish_at_utc({"date": "2026-11-25", "time": "05:30", "tz": "Asia/Colombo"}, NOW) == \
        "2026-11-25T00:00:00Z"


def test_publish_time_in_past_rejected():
    with pytest.raises(youtube.YouTubeError):
        youtube.publish_at_utc({"date": "2026-11-20", "time": "05:30", "tz": "Asia/Colombo"}, NOW)


def test_body_scheduled_is_private_with_publish_at():
    b = youtube.build_body({"title": "T", "description": "D", "tags": ["a"]}, "2026-11-25T00:00:00Z")
    assert b["status"]["privacyStatus"] == "private"
    assert b["status"]["publishAt"] == "2026-11-25T00:00:00Z"
    assert b["status"]["selfDeclaredMadeForKids"] is False
    assert b["snippet"]["categoryId"] == "27"


def test_title_too_long_rejected():
    with pytest.raises(youtube.YouTubeError):
        youtube.build_body({"title": "x" * 101}, None)


class FakeGoogle:
    def __init__(self, channel_id="UCgood"):
        self.calls = []
        self.channel_id = channel_id

    def __call__(self, method, url, headers=None, data=None, timeout=120):
        self.calls.append((method, url, headers, data))
        if url == youtube.TOKEN_URL:
            return 200, {}, json.dumps({"access_token": "AT"}).encode()
        if "/channels" in url:
            assert headers["Authorization"] == "Bearer AT"
            return 200, {}, json.dumps({"items": [{"id": self.channel_id, "snippet": {"title": "The Wealth Code"}}]}).encode()
        if url == youtube.UPLOAD_URL:
            body = json.loads(data)
            assert body["status"]["publishAt"] == "2026-11-25T00:00:00Z"
            return 200, {"Location": "https://upload.example/session1"}, b""
        if url == "https://upload.example/session1":
            assert method == "PUT" and headers["Content-Type"] == "video/mp4"
            return 200, {}, json.dumps({"id": "VID123"}).encode()
        raise AssertionError(url)


def _outdir(tmp_path):
    (tmp_path / "video.mp4").write_bytes(b"\x00" * 1024)
    meta = {"title": "Why Prices End in .99", "description": "d", "tags": ["x"],
            "publish": {"date": "2026-11-25", "time": "05:30", "tz": "Asia/Colombo"}}
    (tmp_path / "meta.json").write_text(json.dumps(meta))
    return str(tmp_path)


def test_publish_dir_happy_path(tmp_path):
    fake = FakeGoogle()
    res = youtube.publish_dir(_outdir(tmp_path), env=ENV, _req=fake, now=NOW)
    assert res["video_id"] == "VID123"
    assert res["publish_at"] == "2026-11-25T00:00:00Z"
    assert os.path.exists(tmp_path / "youtube.json")


def test_wrong_channel_is_a_safety_stop(tmp_path):
    fake = FakeGoogle(channel_id="UCother")
    with pytest.raises(youtube.YouTubeError, match="SAFETY STOP"):
        youtube.publish_dir(_outdir(tmp_path), env=ENV, _req=fake, now=NOW)
    assert not any(c[1] == youtube.UPLOAD_URL for c in fake.calls), "must not start an upload"


def test_missing_secrets(tmp_path):
    with pytest.raises(youtube.YouTubeError, match="missing"):
        youtube.publish_dir(_outdir(tmp_path), env={}, _req=FakeGoogle(), now=NOW)


def test_dry_run_sends_nothing(tmp_path):
    fake = FakeGoogle()
    res = youtube.publish_dir(_outdir(tmp_path), env={}, _req=fake, now=NOW, dry_run=True)
    assert res["dry_run"] and fake.calls == []
