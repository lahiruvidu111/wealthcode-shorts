import copy
import datetime as dt
import json
import os
import random

import pytest

from wcs import daily, gemini, writer, youtube

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
D07 = json.load(open(os.path.join(ROOT, "specs", "d07_price_99.json"), encoding="utf-8"))


def good_draft(title="The Coffee Math Nobody Does", topic="daily coffee cost"):
    """A draft at today's length (6 scenes, ~78 words, 25-35 s) built from the Day 7 scenes."""
    d = {k: copy.deepcopy(D07["meta"][k]) for k in ("description", "tags", "fb_caption")}
    if "#shorts" not in title.lower():  # titles end with #shorts + a topic hashtag
        title = f"{title} #money #shorts"
    sc = copy.deepcopy(D07["scenes"])
    sc[0]["say"] = "Sam paid $9.99. His brain did not see ten dollars."  # The Wealth Code opens on a person and their number
    d["description"] = ("Why do prices end in .99 and how much does it quietly cost US shoppers every year? "
                        "This Short shows the nine-dollar illusion, the simple math behind it, and one habit that keeps "
                        "your grocery budget honest. Small pricing tricks add up to hundreds of dollars over a year, "
                        "so a ten second check before you buy can save real money. What price trick fooled you last? "
                        "#shorts #money #personalfinance #budgeting #savingmoney #pricing")
    d["tags"] = ["price psychology", "why prices end in 99", "how stores trick you", "grocery budget tips",
                 "personal finance", "money tips", "saving money", "budgeting", "consumer psychology", "usa",
                 "money habits", "shopping tricks"]
    d["fb_caption"] = ("Why prices end in .99: the nine-dollar illusion that quietly costs US shoppers hundreds a year. "
                       "Your brain reads the first digit and files $9.99 under nine dollars, so small tags add up over "
                       "weekly shopping. Say the real number out loud before you buy. Which price trick fooled you last? "
                       "#pricepsychology #savingmoney #personalfinance #reels Not financial advice.")
    d.update(title=title, topic=topic, emphasis=["nine"], hook_text="ONE CENT, HUGE TRICK",
             scenes=sc)
    return d


class FakeGem:
    """Returns queued answers; records prompts."""

    def __init__(self, answers):
        self.answers = list(answers)
        self.prompts = []
        self.usage = {"calls": 0, "input": 0, "output": 0}
        self.model_used = "fake"

    def ask(self, prompt):
        self.prompts.append(prompt)
        self.usage["calls"] += 1
        a = self.answers.pop(0)
        return a if isinstance(a, str) else json.dumps(a)


APPROVE = {"approve": True, "hook_score": 8, "issues": []}


# ---------------------------------------------------------------- writer
def test_plan_rotates_least_recently_used():
    hist = [{"theme": "paper", "category": writer.CATEGORIES[0], "hook": writer.HOOKS[0]}]
    for seed in range(20):
        p = writer.plan(hist, random.Random(seed))
        assert p["theme"] != "paper" and p["category"] != writer.CATEGORIES[0] and p["hook"] != writer.HOOKS[0]


def test_write_retries_with_feedback_then_passes():
    bad = good_draft()
    bad["scenes"] = bad["scenes"][:-1]  # no cta at the end
    gem = FakeGem([bad, "```json\n" + json.dumps(good_draft()) + "\n```", APPROVE])
    raw, p = writer.write(gem, [], "auto_x", {"date": "2026-11-26", "time": "05:30", "tz": "Asia/Colombo"},
                          rng=random.Random(0), log=lambda m: None)
    assert raw["meta"]["title"] == "The Coffee Math Nobody Does #money #shorts"
    assert raw["theme"] == p["theme"] and raw["publish"]["time"] == "05:30"
    assert "last scene must be type cta" in gem.prompts[1]  # problems were sent back
    assert gem.usage["calls"] == 3


def test_editor_rejection_forces_rewrite():
    gem = FakeGem([good_draft(), {"approve": False, "hook_score": 9, "issues": ["$32.96 total is wrong"]},
                   good_draft(), APPROVE])
    writer.write(gem, [], "auto_x", rng=random.Random(0), log=lambda m: None)
    assert "$32.96 total is wrong" in gem.prompts[2]


def test_weak_hook_is_rejected():
    issues = writer.review(FakeGem([{"approve": True, "hook_score": 5, "issues": []}]),
                           writer.to_spec(good_draft(), writer.plan([]), "x"))
    assert issues and "hook scored 5" in issues[-1]


def test_gives_up_and_publishes_nothing():
    gem = FakeGem(["not json"] * 3)
    with pytest.raises(writer.WriterError):
        writer.write(gem, [], "auto_x", attempts=3, log=lambda m: None)


def test_checks_catch_repeats_banned_words_and_bad_cues():
    p = writer.plan([])
    raw = writer.to_spec(good_draft(), p, "x")
    assert writer.check(raw, []) == []
    assert any("too similar" in i for i in writer.check(raw, [{"title": "the coffee math nobody does!"}]))
    d = good_draft()
    d["scenes"][1]["say"] += " This is guaranteed."
    assert any("guaranteed" in i for i in writer.check(writer.to_spec(d, p, "x"), [], layout=False))
    d = good_draft()
    d["scenes"][2]["params"]["highlight_at"] = "@banana"
    assert any("@banana" in i for i in writer.check(writer.to_spec(d, p, "x"), [], layout=False))


def test_layout_problems_are_reported():
    d = good_draft()
    d["scenes"][1]["params"]["lines"][0]["text"] = "W" * 60
    d["scenes"][1]["params"]["lines"][0]["size"] = 120
    issues = writer.check(writer.to_spec(d, writer.plan([]), "x"), [])
    assert any(i.startswith("layout:") for i in issues)


# ---------------------------------------------------------------- gemini client
def test_gemini_falls_back_to_next_model_and_skips_thoughts():
    calls = []

    def post(url, headers, body):
        calls.append(url)
        assert headers["x-goog-api-key"] == "K"
        if "model-a" in url:
            return 404, {"error": {"message": "not found"}}
        return 200, {"candidates": [{"content": {"parts": [{"text": "thinking...", "thought": True},
                                                           {"text": '{"ok": 1}'}]}}],
                     "usageMetadata": {"promptTokenCount": 10, "candidatesTokenCount": 5, "thoughtsTokenCount": 7}}

    g = gemini.Gemini("K", ["model-a", "model-b"], _post=post, sleep=lambda s: None)
    assert g.ask("hi") == '{"ok": 1}'
    assert g.model_used == "model-b" and g.usage == {"input": 10, "output": 12, "calls": 1}


def test_gemini_permission_error_has_hint():
    g = gemini.Gemini("K", ["m"], _post=lambda *a: (403, {"error": {"message": "denied"}}), sleep=lambda s: None)
    with pytest.raises(gemini.GeminiError, match="Generative Language API"):
        g.ask("hi")


# ---------------------------------------------------------------- daily run
NOW = dt.datetime(2026, 11, 23, 13, 0, tzinfo=dt.timezone.utc)  # 18:30 in Colombo
ENV = {"YT_CLIENT_ID": "c", "YT_CLIENT_SECRET": "s", "YT_REFRESH_TOKEN": "r", "YT_CHANNEL_ID": "UCok"}


def fake_youtube(scheduled):
    def req(method, url, headers=None, data=None, timeout=120):
        if url == youtube.TOKEN_URL:
            return 200, {}, b'{"access_token": "AT"}'
        if "/channels" in url:
            return 200, {}, json.dumps({"items": [{"id": "UCok", "snippet": {"title": "The Wealth Code"}}]}).encode()
        if "/playlistItems" in url:
            return 200, {}, json.dumps({"items": [{"snippet": {"title": "Why Prices End in .99",
                                                               "resourceId": {"videoId": "V1"}}}]}).encode()
        if "/playlists" in url or "/playlistItems" in url or "/commentThreads" in url:  # old sign-in: no scope
            return 403, {}, json.dumps({"error": {"errors": [{"reason": "insufficientPermissions"}]}}).encode()
        if "/videos?part=status" in url:
            return 200, {}, json.dumps({"items": [{"id": "V1", "status": {"publishAt": scheduled}}]}).encode()
        raise AssertionError(url)
    return req


def test_daily_skips_taken_slot_and_records_history(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    uploads = []

    def fake_render(raw, out_root, log=print):
        return str(tmp_path / raw["id"])

    def fake_upload(outdir, env, unscheduled):
        uploads.append((outdir, unscheduled))
        return {"video_id": "NEW", "url": "https://youtube.com/shorts/NEW", "publish_at": "2026-11-24T17:00:00Z"}

    gem = FakeGem([good_draft(), APPROVE])
    # 05:30 Colombo on Nov 24 = 00:00Z: already taken by a hand-made video
    res = daily.run(fetch_trends=False, gem=gem, env=ENV, now=NOW, _req=fake_youtube("2026-11-24T00:00:00Z"),
                    render=fake_render, upload=fake_upload, log=lambda m: None)
    assert [r["status"] for r in res] == ["skipped", "ok"]
    assert uploads == [(str(tmp_path / "auto_20261124_2230"), False)]
    hist = json.load(open(tmp_path / "data" / "history.json"))
    assert hist[0]["title"] == "The Coffee Math Nobody Does #money #shorts" and hist[0]["video_id"] == "NEW"
    assert os.path.exists(tmp_path / "specs" / "auto" / "auto_20261124_2230.json")
    # the channel's existing titles were given to the writer to avoid repeats
    assert "Why Prices End in .99" in gem.prompts[0]


def test_daily_test_mode_is_private_and_records_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    ups = []
    gem = FakeGem([good_draft(), APPROVE])
    res = daily.run(fetch_trends=False, gem=gem, mode="test", env=ENV, now=NOW, _req=fake_youtube(None),
                    render=lambda raw, out_root, log=print: "out/x",
                    upload=lambda outdir, env, unscheduled: ups.append(unscheduled) or {"url": "u"},
                    log=lambda m: None)
    assert [r["status"] for r in res] == ["ok"] and ups == [True]
    assert not os.path.exists(tmp_path / "data" / "history.json")


def test_daily_one_failure_does_not_stop_the_other_slot(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    gem = FakeGem(["junk"] * 4 + [good_draft(), APPROVE])
    res = daily.run(fetch_trends=False, gem=gem, env=ENV, now=NOW, _req=fake_youtube(None),
                    render=lambda raw, out_root, log=print: "out/x",
                    upload=lambda outdir, env, unscheduled: {"url": "u", "video_id": "N", "publish_at": "p"},
                    log=lambda m: None)
    assert [r["status"] for r in res] == ["failed", "ok"]


def test_daily_safety_stop_on_wrong_channel(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    with pytest.raises(youtube.YouTubeError, match="SAFETY STOP"):
        daily.run(fetch_trends=False, gem=FakeGem([]), env=dict(ENV, YT_CHANNEL_ID="UCother"), now=NOW, _req=fake_youtube(None))


def test_gemini_402_tries_next_model_then_explains():
    seen = []

    def post(url, headers, body):
        seen.append(url.split("/models/")[1].split(":")[0])
        return 402, {"error": {"message": "Your prepayment credits are depleted."}}

    g = gemini.Gemini("K", ["a", "b"], _post=post, sleep=lambda s: None)
    with pytest.raises(gemini.GeminiError, match="free tier"):
        g.ask("hi")
    assert seen == ["a", "b"]


def test_gemini_timeout_retries_once_then_next_model():
    seen = []

    def post(url, headers, body):
        m = url.split("/models/")[1].split(":")[0]
        seen.append(m)
        if m == "slow":
            return gemini.NETWORK, {"error": {"message": "network error: TimeoutError"}}
        return 200, {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

    g = gemini.Gemini("K", ["slow", "fast"], _post=post, sleep=lambda s: None, log=lambda m: None)
    assert g.ask("hi") == "ok" and seen == ["slow", "slow", "fast"]


def test_gemini_drops_thinking_field_if_rejected():
    bodies = []

    def post(url, headers, body):
        bodies.append(body)
        if "generationConfig" in body:
            return 400, {"error": {"message": 'Invalid JSON payload received. Unknown name "thinkingLevel"'}}
        return 200, {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

    g = gemini.Gemini("K", ["m"], _post=post, sleep=lambda s: None, log=lambda m: None)
    assert g.ask("a") == "ok" and g.ask("b") == "ok"
    assert len(bodies) == 3 and "generationConfig" not in bodies[2]


def test_real_post_turns_timeouts_into_network_status(monkeypatch):
    def boom(*a, **k):
        raise TimeoutError("The read operation timed out")
    monkeypatch.setattr(gemini.urllib.request, "urlopen", boom)
    status, data = gemini._post("https://x", {}, {})
    assert status == gemini.NETWORK and "timed out" in data["error"]["message"]


def test_gemini_remembers_the_model_that_worked():
    seen = []

    def post(url, headers, body):
        m = url.split("/models/")[1].split(":")[0]
        seen.append(m)
        if m == "busy":
            return 503, {"error": {"message": "high demand"}}
        return 200, {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

    g = gemini.Gemini("K", ["busy", "ok"], _post=post, sleep=lambda s: None, log=lambda m: None)
    g.ask("1")
    seen.clear()
    g.ask("2")
    assert seen == ["ok"]


def test_plan_ignores_plain_channel_titles_when_rotating():
    ours = [{"title": "x", "theme": "paper", "category": writer.CATEGORIES[0], "hook": writer.HOOKS[0]}]
    many_titles = [{"title": f"old video {i}"} for i in range(60)]
    for seed in range(10):
        p = writer.plan(ours + many_titles, random.Random(seed))
        assert p["hook"] != writer.HOOKS[0] and p["theme"] != "paper"


def test_gemini_waits_and_retries_when_all_models_busy():
    calls, sleeps = [], []

    def post(url, headers, body):
        calls.append(1)
        if len(calls) <= 8:  # 2 models x 4 tries busy in round 1
            return 503, {"error": {"message": "high demand"}}
        return 200, {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

    g = gemini.Gemini("K", ["a", "b"], _post=post, sleep=sleeps.append, log=lambda m: None)
    assert g.ask("x") == "ok"
    assert 90 in sleeps  # waited between rounds


def test_gemini_does_not_wait_when_failure_is_permanent():
    sleeps = []
    g = gemini.Gemini("K", ["a"], _post=lambda *a: (404, {"error": {"message": "nope"}}),
                      sleep=sleeps.append, log=lambda m: None)
    with pytest.raises(gemini.GeminiError):
        g.ask("x")
    assert sleeps == []


def test_render_revoices_faster_when_over_a_minute(tmp_path, monkeypatch):
    from wcs import render, timing, tts_google
    raw = writer.to_spec(good_draft(), writer.plan([]), "long")
    rates = []

    def fake_tts(sp, key, mp3):
        rates.append(sp.voice["google"].get("rate"))
        tl = timing.estimate(sp)
        if len(rates) == 1:  # first voice is too long
            tl.duration = 63.0
        return tl

    monkeypatch.setattr(tts_google, "google_tts", fake_tts)
    monkeypatch.setattr(render, "render_video", lambda *a, **k: None)
    monkeypatch.setattr(daily, "MAX_SECONDS", 58.5)
    import wcs.qa as qa
    monkeypatch.setattr(qa, "contact_sheet", lambda *a, **k: None)
    daily.render_spec(raw, str(tmp_path), log=lambda m: None)
    assert rates[0] is None and 1.05 < rates[1] <= 1.2
    assert raw["voice"]["google"]["rate"] == rates[1]


def test_bad_cues_are_auto_fixed_not_rewritten():
    d = good_draft()
    d["scenes"][2]["params"]["highlight_at"] = "@banana"
    d["scenes"][0]["overlays"][0]["until"] = "@nowhere"
    raw = writer.to_spec(d, writer.plan([]), "x")
    assert writer.fix_cues(raw) == 2
    assert "highlight_at" not in raw["scenes"][2]["params"] and "until" not in raw["scenes"][0]["overlays"][0]
    assert raw["scenes"][0]["overlays"][0]["at"] == "@not"  # valid cues untouched
    assert writer.check(raw, []) == []


def test_gemini_quota_429_skips_model_without_waiting():
    seen, sleeps = [], []

    def post(url, headers, body):
        m = url.split("/models/")[1].split(":")[0]
        seen.append(m)
        if m == "a":
            return 429, {"error": {"message": "You exceeded your current quota"}}
        return 200, {"candidates": [{"content": {"parts": [{"text": "ok"}]}}]}

    g = gemini.Gemini("K", ["a", "b"], _post=post, sleep=sleeps.append, log=lambda m: None)
    assert g.ask("x") == "ok" and seen == ["a", "b"] and sleeps == []


def test_hook_rules_short_visual_first_scene():
    d = good_draft()
    raw = writer.to_spec(d, {"theme": "paper", "category": "money myths", "hook": "h"}, "x")
    assert writer.check(raw, [], layout=False) == []
    talk_first = copy.deepcopy(raw)
    talk_first["scenes"][0] = {"type": "talk", "say": talk_first["scenes"][0]["say"], "params": {"mood": "shock"}}
    assert any("scene 1 must show the hook" in i for i in writer.check(talk_first, [], layout=False))
    head_first = copy.deepcopy(raw)
    head_first["scenes"][0]["headline"] = "Look at this"
    assert any("remove headline" in i for i in writer.check(head_first, [], layout=False))
    echo = copy.deepcopy(raw)
    echo["meta"]["hook_text"] = "NINE NINETY-NINE DOLLARS"
    echo["scenes"][0]["say"] = "Nine ninety-nine dollars is not nine dollars."
    assert any("repeats the spoken hook" in i for i in writer.check(echo, [], layout=False))
    long = copy.deepcopy(raw)
    long["scenes"][2]["say"] += " " + " ".join(["really"] * 40)
    assert any("must be 65-90" in i for i in writer.check(long, [], layout=False))


def test_first_frame_is_complete_and_moving():
    from wcs import render, spec as specmod, timing
    raw = copy.deepcopy(D07)
    raw["meta"]["hook_text"] = "NOT NINE DOLLARS"
    sp = specmod.load(raw)
    comp = render.Composer(sp, timing.estimate(sp))
    c, idx, _ = comp.canvas_at(0.0)
    owners = {b[-1] for b in c.text_boxes}
    f0, f1 = comp.frame(0.0), comp.frame(0.4)
    assert idx == 0 and f0.getbbox() is not None
    # the opening punch-in means frame 0 and frame 0.4 differ even before the first cue
    from PIL import ImageChops
    assert ImageChops.difference(f0, f1).getbbox() is not None
    assert {"hook", "caption"} <= owners  # hook title and first caption are on screen at 0.0 s


def test_emoji_style_checks_and_pictures(tmp_path):
    from wcs import images
    if not images.emoji_available():
        pytest.skip("no emoji renderer on this machine")
    assert images.is_emoji("💳") and images.is_emoji("🏦")
    assert not images.is_emoji("A") and not images.is_emoji("") and not images.is_emoji("card")
    d = good_draft()
    d["title_text"] = "WHY $9.99 TRICKS YOUR BRAIN"
    for s, e in zip(d["scenes"], ["🧠", "👀", "⚖️", "🛒", "💡", "💬"]):
        s["emoji"] = e
    raw = writer.to_spec(d, {"theme": "paper", "category": "money myths", "hook": "h", "style": "emoji"}, "e1")
    raw["style"] = "emoji"
    assert raw["theme"] == "navy_gold"
    assert writer.check(raw, [], layout=False) == []
    bad = copy.deepcopy(raw)
    bad["scenes"][1]["emoji"] = "🧠"  # same as the scene before
    bad["scenes"][2]["emoji"] = "scales"
    issues = writer.check(bad, [], layout=False)
    assert any("same emoji" in i for i in issues) and any("exactly one standard emoji" in i for i in issues)
    assert images.generate_all(raw, str(tmp_path)) == 6
    pic = images.emoji_picture("💳", 3)
    assert pic.size == images.EMOJI_SIZE and len(set(pic.resize((40, 70)).getdata())) > 50


def test_hybrid_style_checks_and_render():
    from wcs import images, render, spec as specmod, timing
    if not images.emoji_available():
        pytest.skip("no emoji renderer on this machine")
    d = good_draft()
    for s, e in zip(d["scenes"], ["🧠", "👀", "⚖️", "🛒", "💡", "💬"]):
        s["emoji"] = e
        s.pop("character", None)
    raw = writer.to_spec(d, {"theme": "paper", "category": "money myths", "hook": "h", "style": "hybrid"}, "h1")
    raw["style"] = "hybrid"
    assert raw["theme"] == "navy_gold"
    assert writer.check(raw, [], layout=False) == []
    bad = copy.deepcopy(raw)
    bad["scenes"][2]["type"] = "talk"
    bad["scenes"][3]["emoji"] = ""
    issues = writer.check(bad, [], layout=False)
    assert any("no talk scenes" in i for i in issues) and any("exactly one standard emoji" in i for i in issues)
    sp = specmod.load(raw)
    comp = render.Composer(sp, timing.estimate(sp))
    a, b = comp.tl.windows[3]
    f = comp.frame((a + b) / 2)
    # the backdrop is bright colour, not the flat navy theme, and the emoji sits below the drawn content
    assert len(set(f.resize((54, 96)).getdata())) > 200
    assert comp._content_bottom(3) < 1470


def test_missing_emoji_are_filled_from_the_narration():
    from wcs import images
    if not images.emoji_available():
        pytest.skip("no emoji renderer on this machine")
    d = good_draft()
    for s in d["scenes"]:
        s.pop("character", None)
    gem = FakeGem([d, APPROVE])  # the model forgot every emoji
    raw, _ = writer.write(gem, [], "x1", log=lambda m: None, style="hybrid", rng=random.Random(1))
    es = [s["emoji"] for s in raw["scenes"]]
    assert all(images.is_emoji(e) for e in es)
    assert all(a != b for a, b in zip(es, es[1:]))
