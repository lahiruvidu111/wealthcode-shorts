import json
import os
import urllib.parse

import pytest

from wcs import daily, facebook

META = {"title": "T", "fb_caption": "Caption #reels", "description": "d"}


class FakeFB:
    def __init__(self, fail_finish=0, start_status=200):
        self.calls = []
        self.fail_finish = fail_finish
        self.start_status = start_status

    def __call__(self, method, url, headers=None, data=None, timeout=120):
        self.calls.append((method, url, headers, data))
        if url.startswith(facebook.RUPLOAD):
            assert headers["Authorization"] == "OAuth TOK" and headers["offset"] == "0"
            assert headers["file_size"] == str(len(data))
            return 200, {}, b'{"success": true}'
        if url.endswith("/video_reels"):
            f = dict(urllib.parse.parse_qsl(data.decode()))
            assert f["access_token"] == "TOK" and "TOK" not in url  # token never in the URL
            if f["upload_phase"] == "start":
                if self.start_status != 200:
                    return self.start_status, {}, json.dumps({"error": {"message": "bad", "code": 190}}).encode()
                return 200, {}, b'{"video_id": "V9", "upload_url": "x"}'
            if self.fail_finish:
                self.fail_finish -= 1
                return 400, {}, b'{"error": {"message": "still processing", "code": 6000}}'
            self.finish = f
            return 200, {}, b'{"success": true}'
        raise AssertionError(url)


def _video(tmp_path):
    p = tmp_path / "video.mp4"
    p.write_bytes(b"\x00" * 2048)
    return str(p)


def test_schedules_reel_at_youtube_time(tmp_path):
    fb = FakeFB()
    res = facebook.publish_reel(_video(tmp_path), META, "123", "TOK", publish_at="2026-11-25T00:00:00Z",
                                _req=fb, sleep=lambda s: None)
    assert res == {"video_id": "V9", "state": "SCHEDULED", "publish_time": 1795564800}
    assert fb.finish["video_state"] == "SCHEDULED" and fb.finish["scheduled_publish_time"] == "1795564800"
    assert fb.finish["is_ai_generated"] == "true"
    assert "Not financial advice" in fb.finish["description"] and fb.finish["description"].startswith("Caption")


def test_draft_mode_and_finish_retry(tmp_path):
    fb = FakeFB(fail_finish=1)
    res = facebook.publish_reel(_video(tmp_path), META, "123", "TOK", draft=True, _req=fb, sleep=lambda s: None)
    assert res["state"] == "DRAFT" and "scheduled_publish_time" not in fb.finish


def test_bad_token_explains(tmp_path):
    with pytest.raises(facebook.FacebookError, match="FB_PAGE_TOKEN"):
        facebook.publish_reel(_video(tmp_path), META, "123", "TOK", _req=FakeFB(start_status=400))


def test_daily_posts_to_facebook_and_failure_does_not_undo_youtube(tmp_path, monkeypatch):
    from test_writer_daily import APPROVE, ENV, NOW, FakeGem, fake_youtube, good_draft
    monkeypatch.chdir(tmp_path)

    def render(raw, out_root, log=print):
        d = tmp_path / raw["id"]
        d.mkdir(exist_ok=True)
        (d / "meta.json").write_text(json.dumps(META))
        (d / "video.mp4").write_bytes(b"x")
        return str(d)

    posted = []

    def fb_publish(path, meta, pid, tok, publish_at=None, draft=False):
        posted.append((pid, tok, publish_at, draft))
        if len(posted) == 2:
            raise facebook.FacebookError("boom")
        return {"video_id": "FBV", "state": "SCHEDULED"}

    env = dict(ENV, FB_ENABLED="1", FB_PAGE_ID=" 123 ", FB_PAGE_TOKEN="TOK\n")
    second = good_draft("Another Title", "rent vs buy")
    second["scenes"][1], second["scenes"][2] = second["scenes"][2], second["scenes"][1]  # new scene order
    gem = FakeGem([good_draft(), APPROVE, second, APPROVE])
    up = {"video_id": "Y", "url": "u", "publish_at": "2026-11-24T00:00:00Z"}
    yt = fake_youtube(None)

    def req(method, url, headers=None, data=None, timeout=120):
        if url.startswith(facebook.GRAPH):  # system-user token -> Page token
            assert "/123?" in url and "access_token=TOK" in url
            return 200, {}, b'{"access_token": "PAGETOK", "id": "123"}'
        return yt(method, url, headers, data, timeout)

    res = daily.run(fetch_trends=False, gem=gem, env=env, now=NOW, _req=req, render=render,
                    upload=lambda outdir, env, unscheduled: up, fb_publish=fb_publish, log=lambda m: None)
    assert posted[0] == ("123", "PAGETOK", "2026-11-24T00:00:00Z", False)
    assert [r["status"] for r in res] == ["ok", "ok"]
    assert res[0]["fb"] == "SCHEDULED" and res[1]["fb_error"].endswith("boom")
    hist = json.load(open(tmp_path / "data" / "history.json"))
    assert hist[0]["fb_video_id"] == "FBV" and hist[1]["fb_video_id"] is None


def test_page_token_passthrough_and_error():
    ok_page = lambda *a, **k: (200, {}, b'{"id": "123"}')  # noqa: E731  a Page token: field not returned
    assert facebook.page_token("123", "PT", _req=ok_page) == "PT"
    bad = lambda *a, **k: (400, {}, b'{"error": {"message": "nope", "code": 190}}')  # noqa: E731
    with pytest.raises(facebook.FacebookError, match="FB_PAGE_TOKEN"):
        facebook.page_token("123", "X", _req=bad)
