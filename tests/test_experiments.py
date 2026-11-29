import datetime as dt
import json

import pytest

from wcs import experiments, youtube

ENV = {"YT_CLIENT_ID": "c", "YT_CLIENT_SECRET": "s", "YT_REFRESH_TOKEN": "r", "YT_CHANNEL_ID": "UCme"}
T0 = dt.datetime(2026, 12, 1, 3, 17, tzinfo=dt.timezone.utc)
DAY = dt.timedelta(days=1)


class FakeYT:
    """Just enough of the YouTube API: token, channel, uploads list, videos.list and videos.update."""

    def __init__(self, videos, channel="UCme"):
        self.videos = videos  # id -> dict(title, views, published, privacy, description, tags)
        self.channel = channel
        self.updates = []

    def __call__(self, method, url, headers=None, data=None, timeout=120):
        if "oauth2" in url:
            return 200, {}, json.dumps({"access_token": "T"}).encode()
        if "/channels?" in url:
            return 200, {}, json.dumps({"items": [{"id": self.channel, "snippet": {"title": "The Wealth Code"}}]}).encode()
        if "/playlistItems?" in url:
            items = [{"snippet": {"resourceId": {"videoId": k}, "title": v["title"]}} for k, v in self.videos.items()]
            return 200, {}, json.dumps({"items": items}).encode()
        if method == "GET" and "/videos?" in url:
            ids = url.split("id=")[1].split("&")[0].split(",")
            items = [{"id": k, "snippet": {"title": v["title"], "description": v.get("description", "about money"),
                                           "tags": v.get("tags", ["money"]), "categoryId": "27",
                                           "defaultLanguage": "en", "publishedAt": v["published"]},
                      "statistics": {"viewCount": str(v["views"])}, "status": {"privacyStatus": v.get("privacy", "public")}}
                     for k, v in self.videos.items() if k in ids]
            return 200, {}, json.dumps({"items": items}).encode()
        if method == "PUT" and "/videos?" in url:
            body = json.loads(data)
            self.updates.append(body)
            self.videos[body["id"]]["title"] = body["snippet"]["title"]
            return 200, {}, json.dumps(body).encode()
        raise AssertionError(f"unexpected call {method} {url}")


class FakeGem:
    def __init__(self, answers):
        self.answers = list(answers)
        self.prompts = []

    def ask(self, prompt):
        self.prompts.append(prompt)
        return self.answers.pop(0)


def vid(title, views, days_old, **kw):
    return dict(title=title, views=views, published=(T0 - days_old * DAY).strftime("%Y-%m-%dT%H:%M:%SZ"), **kw)


def test_p_value_is_an_exact_two_sided_binomial():
    assert experiments.p_value(0, 0) == 1.0
    assert experiments.p_value(50, 50) == 1.0
    assert experiments.p_value(3, 0) == pytest.approx(0.25)       # 2 * (1/8)
    assert experiments.p_value(30, 60) < 0.01 and experiments.p_value(45, 55) > 0.3
    assert experiments.p_value(4000, 4400) < 0.01                 # big numbers don't overflow


def test_title_rules():
    assert experiments.title_ok("Credit card minimum payment trap #debt #shorts", "Old title")
    assert not experiments.title_ok("Credit card minimum payment trap", "Old")            # no hashtags
    assert not experiments.title_ok("Credit card trap #shorts", "Old")                    # no topic hashtag
    assert not experiments.title_ok("Same Title #debt #shorts", "same title #debt #shorts")
    assert not experiments.title_ok("x" * 60 + " #debt #shorts", "Old")                   # too long


def test_full_experiment_new_title_wins(tmp_path):
    state = tmp_path / "exp.json"
    yt = FakeYT({"old1": vid("Why Banks Love Your Minimum Payment 💳", 300, 10),
                 "new1": vid("Brand new short #money #shorts", 900, 2),          # too young
                 "tiny": vid("Few views", 5, 12)})                                 # too few views
    gem = FakeGem(['{"title": "Credit card minimum payment trap #debt #shorts"}'])
    r = experiments.run(gem, ENV, now=T0, _req=yt, path=str(state), log=lambda *a: None)
    assert [x["video_id"] for x in r] == ["old1"] and "started" in r[0]["note"]
    assert yt.updates == []                                     # block 1 shows the original title: nothing to change
    exp = json.loads(state.read_text())[0]
    assert exp["status"] == "running" and exp["challenger"].endswith("#debt #shorts")

    gains = [10, 40, 45, 12]                                    # views gained in blocks A, B, B, A
    for day, g in enumerate(gains, start=1):
        yt.videos["old1"]["views"] += g
        r = experiments.run(FakeGem([]), ENV, now=T0 + day * DAY, _req=yt, path=str(state), log=lambda *a: None)
    exp = json.loads(state.read_text())[0]
    assert exp["views"] == {"A": 22, "B": 85} and exp["status"] == "won"
    titles = [u["snippet"]["title"] for u in yt.updates]
    assert titles == [exp["challenger"], exp["control"], exp["challenger"]]   # B on, back to A, winner B
    assert yt.videos["old1"]["title"] == exp["challenger"]
    # only the title changed: description, tags, category and language were sent back as they were
    assert all(u["snippet"]["description"] == "about money" and u["snippet"]["tags"] == ["money"]
               and u["snippet"]["categoryId"] == "27" for u in yt.updates)


def test_no_real_difference_keeps_original(tmp_path):
    state = tmp_path / "exp.json"
    yt = FakeYT({"v": vid("Old Title 🏦", 100, 20)})
    experiments.run(FakeGem(['{"title": "Bank fees explained simply #banking #shorts"}']), ENV, now=T0,
                    _req=yt, path=str(state), log=lambda *a: None)
    for day, g in enumerate([20, 22, 19, 21], start=1):
        yt.videos["v"]["views"] += g
        experiments.run(FakeGem([]), ENV, now=T0 + day * DAY, _req=yt, path=str(state), log=lambda *a: None)
    exp = json.loads(state.read_text())[0]
    assert exp["status"] == "lost" and yt.videos["v"]["title"] == "Old Title 🏦"


def test_too_few_views_is_inconclusive_and_original_stays(tmp_path):
    state = tmp_path / "exp.json"
    yt = FakeYT({"v": vid("Old Title", 25, 9)})
    experiments.run(FakeGem(['{"title": "Saving money tips that work #saving #shorts"}']), ENV, now=T0,
                    _req=yt, path=str(state), log=lambda *a: None)
    for day, g in enumerate([1, 6, 5, 0], start=1):
        yt.videos["v"]["views"] += g
        experiments.run(FakeGem([]), ENV, now=T0 + day * DAY, _req=yt, path=str(state), log=lambda *a: None)
    exp = json.loads(state.read_text())[0]
    assert exp["status"] == "inconclusive" and yt.videos["v"]["title"] == "Old Title"


def test_hand_edited_title_stops_the_experiment_untouched(tmp_path):
    state = tmp_path / "exp.json"
    yt = FakeYT({"v": vid("Old Title", 200, 15)})
    experiments.run(FakeGem(['{"title": "Budgeting for beginners made easy #budget #shorts"}']), ENV, now=T0,
                    _req=yt, path=str(state), log=lambda *a: None)
    yt.videos["v"]["title"] = "My own better title"
    r = experiments.run(FakeGem([]), ENV, now=T0 + DAY, _req=yt, path=str(state), log=lambda *a: None)
    assert "aborted" in r[0]["note"] and yt.updates == [] and yt.videos["v"]["title"] == "My own better title"


def test_same_day_rerun_does_not_end_a_block_early(tmp_path):
    state = tmp_path / "exp.json"
    yt = FakeYT({"v": vid("Old Title", 200, 15)})
    experiments.run(FakeGem(['{"title": "Emergency fund basics explained #savings #shorts"}']), ENV, now=T0,
                    _req=yt, path=str(state), log=lambda *a: None)
    r = experiments.run(FakeGem([]), ENV, now=T0 + dt.timedelta(hours=5), _req=yt, path=str(state), log=lambda *a: None)
    assert "still running" in r[0]["note"] and json.loads(state.read_text())[0]["block"] == 0


def test_test_mode_changes_nothing(tmp_path):
    state = tmp_path / "exp.json"
    yt = FakeYT({"v": vid("Old Title", 200, 15)})
    r = experiments.run(FakeGem(['{"title": "Debt payoff plan that works #debt #shorts"}']), ENV, now=T0,
                        live=False, _req=yt, path=str(state), log=lambda *a: None)
    assert r and not state.exists() and yt.updates == []


def test_bad_gemini_titles_are_skipped(tmp_path):
    state = tmp_path / "exp.json"
    yt = FakeYT({"v": vid("Old Title", 200, 15)})
    gem = FakeGem(["not json", '{"title": "No hashtags here"}', '{"title": "Old Title"}'])
    r = experiments.run(gem, ENV, now=T0, _req=yt, path=str(state), log=lambda *a: None)
    assert r == [] and json.loads(state.read_text()) == []


def test_wrong_channel_stops_everything(tmp_path):
    yt = FakeYT({"v": vid("Old Title", 200, 15)}, channel="UCother")
    with pytest.raises(youtube.YouTubeError, match="SAFETY STOP"):
        experiments.run(FakeGem([]), ENV, now=T0, _req=yt, path=str(tmp_path / "e.json"), log=lambda *a: None)
    assert yt.updates == []


def test_clean_tags_matches_youtube_rules():
    tags = ["#Personal Finance", "personal finance", 'say "hi"', "a<b>", "money\ttips", ""] + [f"tag{i:03d}" for i in range(100)]
    out = youtube.clean_tags(tags)
    assert out[:4] == ["Personal Finance", "say hi", "ab", "money tips"]
    assert len(out) <= youtube.MAX_TAGS
    cost = sum(len(t) + (2 if " " in t else 0) for t in out) + len(out) - 1
    assert cost <= youtube.TAGS_LIMIT
    assert youtube.build_body({"title": "T", "tags": ["#a", "A"]}, None)["snippet"]["tags"] == ["a"]
