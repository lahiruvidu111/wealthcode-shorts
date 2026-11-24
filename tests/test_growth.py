import datetime as dt
import json
import urllib.parse

import pytest

from wcs import growth, youtube

NOW = dt.datetime(2026, 11, 25, 9, 0, tzinfo=dt.timezone.utc)


class FakeYT:
    def __init__(self, existing_playlists=None):
        self.calls = []
        self.playlists = dict(existing_playlists or {})

    def __call__(self, method, url, headers=None, data=None, timeout=120):
        body = json.loads(data) if data else None
        self.calls.append((method, url.split("?")[0].rsplit("/", 1)[-1], body))
        assert headers["Authorization"] == "Bearer AT"
        if "/commentThreads" in url:
            return 200, {}, json.dumps({"id": "C" + body["snippet"]["videoId"]}).encode()
        if "/playlists" in url and method == "GET":
            items = [{"id": i, "snippet": {"title": t}} for t, i in self.playlists.items()]
            return 200, {}, json.dumps({"items": items}).encode()
        if "/playlists" in url and method == "POST":
            pid = f"PL{len(self.playlists) + 1}"
            self.playlists[body["snippet"]["title"]] = pid
            assert body["status"]["privacyStatus"] == "public"
            return 200, {}, json.dumps({"id": pid}).encode()
        if "/playlistItems" in url:
            return 200, {}, json.dumps({"id": "PI"}).encode()
        if "/channels" in url and method == "GET":
            return 200, {}, json.dumps({"items": [{"brandingSettings": {"channel": {"title": "The Wealth Code",
                                                                                     "country": "LK"}}}]}).encode()
        if "/channels" in url and method == "PUT":
            return 200, {}, data
        raise AssertionError(url)


SPEC = {"scenes": [{"type": "story_text", "say": "x"},
                   {"type": "cta", "say": "Have you ever been hit with a surprise bank fee? Comment below.",
                    "params": {"line1": "Surprise", "line2": "bank fee?"}}]}


def test_comment_uses_the_videos_closing_question():
    t = growth.comment_text(SPEC)
    assert t.startswith("Have you ever been hit with a surprise bank fee? 👇")
    assert growth.comment_text({}).startswith("What would you do?")


def test_comments_only_after_publish_and_once(tmp_path):
    (tmp_path / "a.json").write_text(json.dumps(SPEC))
    hist = [
        {"id": "a", "video_id": "V1", "publish_at": "2026-11-25T00:00:00Z"},          # public 9h ago -> comment
        {"id": "b", "video_id": "V2", "publish_at": "2026-11-25T17:00:00Z"},          # still scheduled -> wait
        {"id": "c", "video_id": "V3", "publish_at": "2026-11-01T00:00:00Z"},          # too old -> skip
        {"id": "d", "video_id": "V4", "publish_at": "2026-11-24T00:00:00Z", "comment_id": "X"},  # done
    ]
    yt = FakeYT()
    n = growth.post_due_comments("AT", hist, NOW, yt, specs_dir=str(tmp_path), log=lambda m: None)
    assert n == 1 and hist[0]["comment_id"] == "CV1" and "comment_id" not in hist[1]
    assert growth.post_due_comments("AT", hist, NOW, yt, specs_dir=str(tmp_path), log=lambda m: None) == 0


def test_topic_playlist_created_once_then_reused(tmp_path):
    cache = str(tmp_path / "pl.json")
    yt = FakeYT(existing_playlists={"Saving Habits That Work": "PLold"})
    e1 = {"video_id": "V1", "category": "debt and credit cards"}
    e2 = {"video_id": "V2", "category": "debt and credit cards"}
    e3 = {"video_id": "V3", "category": "saving habits"}
    for e in (e1, e2, e3):
        growth.add_to_topic_playlist("AT", e, yt, cache)
    creates = [c for c in yt.calls if c[0] == "POST" and c[1] == "playlists"]
    assert len(creates) == 1 and creates[0][2]["snippet"]["title"] == "Debt & Credit Cards Explained"
    assert e1["playlist_id"] == e2["playlist_id"] == "PL2" and e3["playlist_id"] == "PLold"
    assert growth.add_to_topic_playlist("AT", e1, yt, cache) is None  # already in a playlist


def test_branding_keeps_other_settings():
    yt = FakeYT()
    out = youtube.update_branding("AT", "UCok", growth.CHANNEL_DESCRIPTION, growth.KEYWORDS, yt)
    ch = out["brandingSettings"]["channel"]
    assert ch["country"] == "LK" and ch["title"] == "The Wealth Code"
    assert "not financial advice" in ch["description"] and "personal finance" in ch["keywords"]
    assert len(ch["description"]) <= 1000 and len(ch["keywords"]) <= 500


def test_scope_error_is_recognised():
    def req(*a, **k):
        return 403, {}, json.dumps({"error": {"errors": [{"reason": "insufficientPermissions"}],
                                              "message": "Request had insufficient authentication scopes."}}).encode()
    with pytest.raises(youtube.ScopeError):
        youtube.post_comment("AT", "V", "hi", req)


def test_signin_exchange_without_pkce():
    seen = {}

    def req(method, url, headers=None, data=None, timeout=120):
        seen.update(dict(urllib.parse.parse_qsl(data.decode())))
        return 200, {}, b'{"access_token": "AT", "refresh_token": "RT", "scope": "a b"}'

    tok = youtube.exchange_pasted("cid", "sec", "http://127.0.0.1:8765/?state=x&code=4/abc&scope=a", req)
    assert tok["refresh_token"] == "RT" and seen["code"] == "4/abc" and seen["redirect_uri"] == youtube.REDIRECT
    assert "code_verifier" not in seen
    with pytest.raises(youtube.YouTubeError, match="cancelled"):
        youtube.exchange_pasted("cid", "sec", "http://127.0.0.1:8765/?error=access_denied", req)
    assert youtube.FORCE_SSL in urllib.parse.unquote(youtube.auth_url("cid"))


def test_setup_skips_deleted_videos_and_keeps_going(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    yt = FakeYT()
    base = yt.__call__

    def req(method, url, headers=None, data=None, timeout=120):
        if "/playlistItems" in url and b'"GONE"' in data:
            return 404, {}, json.dumps({"error": {"message": "Video not found."}}).encode()
        return base(method, url, headers, data, timeout)

    hist = [{"video_id": "GONE", "category": "money myths"}, {"video_id": "V2", "category": "money myths"}]
    added, _ = growth.setup_channel("AT", "UCok", hist, NOW, req, log=lambda m: None)
    assert added == 1 and hist[0]["playlist_id"] == "skipped" and hist[1]["playlist_id"].startswith("PL")
