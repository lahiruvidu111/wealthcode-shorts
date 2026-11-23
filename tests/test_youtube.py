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
    def __init__(self, channel_id="UCgood", existing=()):
        self.calls = []
        self.channel_id = channel_id
        self.existing = existing

    def __call__(self, method, url, headers=None, data=None, timeout=120):
        self.calls.append((method, url, headers, data))
        if url == youtube.TOKEN_URL:
            return 200, {}, json.dumps({"access_token": "AT"}).encode()
        if "/channels" in url:
            assert headers["Authorization"] == "Bearer AT"
            return 200, {}, json.dumps({"items": [{"id": self.channel_id, "snippet": {"title": "The Wealth Code"}}]}).encode()
        if "/playlistItems" in url:
            assert "playlistId=UUgood" in url
            items = [{"snippet": {"title": t, "resourceId": {"videoId": "OLD1"}}} for t in self.existing]
            return 200, {}, json.dumps({"items": items}).encode()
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


def test_manual_auth_paste_flow():
    import urllib.parse
    seen = {}

    def fake_input(prompt):
        # pretend the user approved: build the address the browser would show
        url = seen["url"]
        q = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(url).query))
        return f"{q['redirect_uri']}/?state={q['state']}&code=CODE123&scope=x"

    def fake_req(method, url, headers=None, data=None, timeout=120):
        f = dict(urllib.parse.parse_qsl(data.decode()))
        assert f["code"] == "CODE123" and f["redirect_uri"] == "http://127.0.0.1:8765" and f["code_verifier"]
        return 200, {}, json.dumps({"access_token": "AT", "refresh_token": "RT"}).encode()

    import builtins
    real_print = builtins.print

    def capture_print(*a, **k):
        for x in a:
            if isinstance(x, str) and "accounts.google.com" in x:
                seen["url"] = x.strip().splitlines()[-1]
    builtins.print = capture_print
    try:
        tok = youtube.manual_auth("cid", "sec", _input=fake_input, _req=fake_req)
    finally:
        builtins.print = real_print
    assert tok["refresh_token"] == "RT"


def test_manual_auth_rejects_wrong_state():
    with pytest.raises(youtube.YouTubeError):
        youtube.manual_auth("cid", "sec", _input=lambda p: "http://127.0.0.1:8765/?state=bad&code=X",
                            _req=lambda *a, **k: (200, {}, b"{}"))


def test_secrets_with_line_breaks_are_cleaned(tmp_path):
    fake = FakeGoogle()
    env = dict(ENV, YT_REFRESH_TOKEN="1//0abc\ndef  \n", YT_CHANNEL_ID=" UCgood\n")
    res = youtube.publish_dir(_outdir(tmp_path), env=env, _req=fake, now=NOW)
    sent = [c for c in fake.calls if c[1] == youtube.TOKEN_URL][0][3].decode()
    assert "refresh_token=1%2F%2F0abcdef" in sent and res["video_id"] == "VID123"


def test_duplicate_title_is_not_uploaded_twice(tmp_path):
    fake = FakeGoogle(existing=["Old video", "why prices end in  .99"])
    with pytest.raises(youtube.YouTubeError, match="DUPLICATE"):
        youtube.publish_dir(_outdir(tmp_path), env=ENV, _req=fake, now=NOW)
    assert not any(c[1] == youtube.UPLOAD_URL for c in fake.calls)


def test_force_skips_duplicate_check(tmp_path):
    fake = FakeGoogle(existing=["Why Prices End in .99"])
    res = youtube.publish_dir(_outdir(tmp_path), env=ENV, _req=fake, now=NOW, force=True)
    assert res["video_id"] == "VID123"
