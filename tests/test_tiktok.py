import json
import os
import urllib.parse

import pytest

from wcs import daily, tiktok
from tests.test_writer_daily import APPROVE, ENV, NOW, FakeGem, fake_youtube, good_draft

TT = {"TT_CLIENT_KEY": "ck", "TT_CLIENT_SECRET": "cs", "TT_REFRESH_TOKEN": "rt1"}


def test_auth_url_has_scopes_and_redirect():
    u = tiktok.auth_url("ck", state="s1")
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(u).query))
    assert u.startswith(tiktok.AUTH_URL)
    assert q == {"client_key": "ck", "response_type": "code", "scope": "user.info.basic,video.upload",
                 "redirect_uri": "https://lahiruvidu111.github.io/thewealthcode/callback/", "state": "s1"}


def test_exchange_url_decodes_the_code():
    sent = {}

    def req(method, url, headers=None, data=None, timeout=120):
        sent.update(dict(urllib.parse.parse_qsl(data.decode())))
        return 200, {}, b'{"access_token": "AT", "refresh_token": "RT", "scope": "user.info.basic,video.upload"}'

    tok = tiktok.exchange_pasted("ck ", " cs", "https://lahiruvidu111.github.io/thewealthcode/callback/?code=abc%2Adef%21&scopes=x&state=s", _req=req)
    assert tok["refresh_token"] == "RT"
    assert sent == {"client_key": "ck", "client_secret": "cs", "code": "abc*def!",
                    "grant_type": "authorization_code", "redirect_uri": "https://lahiruvidu111.github.io/thewealthcode/callback/"}
    with pytest.raises(tiktok.TikTokError, match="denied"):
        tiktok.exchange_pasted("ck", "cs", "https://lahiruvidu111.github.io/thewealthcode/callback/?error=access_denied&error_description=denied",
                               _req=req)


def test_chunk_plan():
    assert tiktok.chunk_plan(3_000_000) == (3_000_000, 1)
    assert tiktok.chunk_plan(40_000_000) == (40_000_000, 1)
    chunk, n = tiktok.chunk_plan(150 * 1024 * 1024 + 5)
    assert chunk == 10 * 1024 * 1024 and n == 15


def fake_tt(calls, new_rt="rt1", init_error=None):
    def req(method, url, headers=None, data=None, timeout=120):
        calls.append((method, url, headers, data))
        if url == tiktok.TOKEN_URL:
            q = dict(urllib.parse.parse_qsl(data.decode()))
            assert q["grant_type"] == "refresh_token" and q["client_key"] == "ck"
            return 200, {}, json.dumps({"access_token": "AT", "refresh_token": new_rt}).encode()
        if url.endswith("/post/publish/inbox/video/init/"):
            assert headers["Authorization"] == "Bearer AT"
            if init_error:
                return 403, {}, json.dumps({"error": {"code": init_error, "message": "nope"}}).encode()
            body = json.loads(data)["source_info"]
            assert body["source"] == "FILE_UPLOAD" and body["total_chunk_count"] == 1
            assert body["chunk_size"] == body["video_size"]
            return 200, {}, json.dumps({"data": {"publish_id": "p1", "upload_url": "https://up.tt/x?sig=1"},
                                        "error": {"code": "ok"}}).encode()
        if url == "https://up.tt/x?sig=1":
            assert headers["Content-Range"] == f"bytes 0-{len(data) - 1}/{len(data)}"
            return 201, {}, b""
        raise AssertionError(url)
    return req


def test_publish_sends_draft_and_caption(tmp_path):
    v = tmp_path / "video.mp4"
    v.write_bytes(b"x" * 1000)
    calls = []
    meta = {"title": "The True Cost of Your Phone", "tags": ["phone plans", "saving money", "budget"]}
    r = tiktok.publish(str(v), meta, TT, _req=fake_tt(calls))
    assert r["publish_id"] == "p1" and r["new_refresh_token"] is None
    assert r["caption"].startswith("The True Cost of Your Phone #phoneplans #savingmoney #budget #money")
    assert "Not financial advice." in r["caption"]
    assert [c[0] for c in calls] == ["POST", "POST", "PUT"]


def test_publish_reports_rotated_token_and_pending_limit(tmp_path):
    v = tmp_path / "video.mp4"
    v.write_bytes(b"x" * 10)
    assert tiktok.publish(str(v), {}, TT, _req=fake_tt([], new_rt="rt2"))["new_refresh_token"] == "rt2"
    with pytest.raises(tiktok.TikTokError, match="drafts are waiting"):
        tiktok.publish(str(v), {}, TT, _req=fake_tt([], init_error="spam_risk_too_many_pending_share"))


def test_daily_sends_tiktok_drafts_and_saves_new_token(tmp_path, monkeypatch):
    from wcs import ghadmin
    monkeypatch.chdir(tmp_path)
    saved = []
    monkeypatch.setattr(ghadmin, "save_secret", lambda repo, name, value, token, _req=None: saved.append((name, value)))
    summary = tmp_path / "summary.md"
    env = dict(ENV, **TT, TT_ENABLED="1", GITHUB_STEP_SUMMARY=str(summary))
    sent = []

    def fake_tt_publish(path, meta, tt_env, _req):
        sent.append(tt_env["TT_REFRESH_TOKEN"])
        return {"publish_id": f"p{len(sent)}", "caption": "cap", "new_refresh_token": "rt2" if len(sent) == 1 else None}

    def render(raw, out_root, log=print):
        d = tmp_path / raw["id"]
        d.mkdir()
        (d / "meta.json").write_text(json.dumps(raw["meta"]))
        return str(d)

    other = good_draft(title="A Totally Different Money Lesson", topic="something else")
    other["scenes"][4], other["scenes"][5] = other["scenes"][5], other["scenes"][4]
    res = daily.run(fetch_trends=False, gem=FakeGem([good_draft(), APPROVE, other, APPROVE]), env=env, now=NOW,
                    _req=fake_youtube(None), render=render,
                    upload=lambda outdir, env, unscheduled: {"video_id": "V" + outdir[-4:], "url": "u",
                                                             "publish_at": "2026-11-24T00:00:00Z"},
                    tt_publish=fake_tt_publish, log=lambda m: None)
    assert sent == ["rt1", "rt2"]  # the second slot already uses the new token
    assert [r["status"] for r in res] == ["ok", "ok"]
    assert res[0]["tt"] == "DRAFT in inbox" and res[0]["tt_caption"] == "cap"
    assert saved == [("TT_REFRESH_TOKEN", "rt2")]  # stored straight into the secret
    assert "rt2" not in json.dumps(res) and (not summary.exists() or "rt2" not in summary.read_text())
    h = json.load(open("data/history.json"))
    assert [x["tt_publish_id"] for x in h] == ["p1", "p2"]


def test_daily_without_tiktok_secrets_skips_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    called = []
    daily.run(fetch_trends=False, gem=FakeGem([good_draft(), APPROVE]), mode="test", env=ENV, now=NOW,
              _req=fake_youtube(None), render=lambda raw, out_root, log=print: "out/x",
              upload=lambda outdir, env, unscheduled: {"url": "u"},
              tt_publish=lambda *a: called.append(1), log=lambda m: None)
    assert called == []
