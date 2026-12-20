import json

from wcs import facebook, niches, pages, writer
from tests.test_writer_daily import APPROVE, NOW, FakeGem, good_draft

PAGES = [
    {"key": "ai-money", "name": "AI Money Lab", "niche": "ai_money", "page_id": "111", "time": "19:00"},
    {"key": "what-if", "name": "What If Facts", "niche": "what_if", "page_id": "", "time": "20:00"},
    {"key": "bad", "name": "Bad", "niche": "nope", "page_id": "9"},
]
ENV = {"FB_ENABLED": "1", "FB_PAGE_TOKEN": "SYS"}


def fb_req(method, url, headers=None, data=None, timeout=120):
    return 200, {}, b'{"access_token": "PAGETOK", "id": "111"}'


def render(raw, out_root, log=print):
    import os
    d = os.path.join(out_root, raw["id"])
    os.makedirs(d, exist_ok=True)
    open(os.path.join(d, "video.mp4"), "wb").write(b"x")
    return d


def test_niche_prompts_use_their_own_voice_and_rules():
    for key, n in niches.NICHES.items():
        p = writer.plan([], categories=n["categories"])
        assert p["category"] in n["categories"]
        p["niche"] = n
        text = writer.build_prompt(p, [])
        assert n["intro"].splitlines()[0] in text and n["arc"] in text and n["safety"] in text
        assert "The Wealth Code" not in text and "personal-finance education channel" not in text
        assert " | ".join(n["categories"]) in text
        assert ("end with \"" + n["disclaimer"] + "\"" in text) == bool(n["disclaimer"])
    assert "personal-finance education channel" in writer.build_prompt(writer.plan([]), [])  # main channel unchanged


def test_run_posts_one_reel_per_page_and_keeps_separate_history(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    sent = []

    def fb_publish(path, meta, pid, tok, publish_at=None, draft=False):
        sent.append((pid, tok, meta, publish_at, draft))
        return {"video_id": "R1", "state": "SCHEDULED"}

    gem = FakeGem([good_draft(title="AI side hustle ideas for beginners", topic="ai chatbots"), APPROVE])
    res = pages.run(gem, PAGES, env=ENV, now=NOW, _req=fb_req, render=render, fb_publish=fb_publish, log=lambda m: None)
    assert [r["status"] for r in res] == ["ok", "skipped", "failed"]
    assert "unknown niche" in res[2]["reason"] and "page_id" in res[1]["reason"]
    pid, tok, meta, at, draft = sent[0]
    assert (pid, tok, draft) == ("111", "PAGETOK", False) and at == "2026-11-24T13:30:00Z"  # 19:00 Colombo
    assert meta["fb_disclaimer"] == niches.NICHES["ai_money"]["disclaimer"]
    assert "AI tools and honest ways to earn online" in gem.prompts[0].replace("\n", " ") or "practical AI tools" in gem.prompts[0]
    h = json.load(open("data/history_ai-money.json"))
    assert h[0]["fb_video_id"] == "R1" and h[0]["date"] == "2026-11-24"
    # same day again: nothing new is made
    gem2 = FakeGem([])
    res2 = pages.run(gem2, PAGES[:1], env=ENV, now=NOW, _req=fb_req, render=render, fb_publish=fb_publish, log=lambda m: None)
    assert res2[0]["status"] == "skipped" and gem2.prompts == []


def test_test_mode_makes_a_draft_and_records_nothing(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    got = []
    gem = FakeGem([good_draft(title="Fintech card tap explained", topic="card tap"), APPROVE])
    res = pages.run(gem, PAGES[:1], mode="test", env=ENV, now=NOW, _req=fb_req, render=render,
                    fb_publish=lambda *a, **k: got.append(k) or {"video_id": "D", "state": "DRAFT"}, log=lambda m: None)
    assert res[0]["status"] == "ok" and got[0]["draft"] is True and got[0]["publish_at"] is None
    assert not (tmp_path / "data" / "history_ai-money.json").exists()


def test_facebook_caption_disclaimer_per_page():
    assert facebook.caption({"fb_caption": "Hi"}).endswith(facebook.DISCLAIMER)
    assert facebook.caption({"fb_caption": "Hi", "fb_disclaimer": ""}) == "Hi"
    assert facebook.caption({"fb_caption": "Hi", "fb_disclaimer": "Results vary."}).endswith("Results vary.")


def test_missing_token_is_reported(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    res = pages.run(FakeGem([]), PAGES[:1], env={"FB_ENABLED": "1"}, now=NOW, _req=fb_req, render=render, log=lambda m: None)
    assert res[0]["status"] == "failed" and "FB_PAGE_TOKEN" in res[0]["reason"]



def test_what_if_titles_may_start_with_what_if():
    from tests.test_writer_daily import good_draft
    n = niches.NICHES["what_if"]
    p = {"theme": "navy_gold", "category": n["categories"][0], "hook": writer.HOOKS[0], "slot_index": 0,
         "style": "classic", "niche": n}
    d = good_draft(title="What If the Moon Vanished Tonight", topic="moon")
    d["fb_caption"] = "What if the Moon disappeared? " + d["fb_caption"]
    raw = writer.to_spec(d, p, "t")
    issues = writer.check(raw, [], layout=False)
    assert not [i for i in issues if "lead with" in i or "opener" in i], issues
    d2 = dict(d, title="What If the Moon Vanished Tonight")
    p2 = dict(p, niche=None)
    raw2 = writer.to_spec(d2, p2, "t2")
    assert any("lead with" in i for i in writer.check(raw2, [], layout=False))


def test_switched_off_by_default_makes_nothing():
    from wcs import facebook
    assert not facebook.enabled({"FB_PAGE_ID": "1", "FB_PAGE_TOKEN": "T"})
    res = pages.run(FakeGem([]), PAGES, env={"FB_PAGE_TOKEN": "SYS"}, now=NOW, log=lambda m: None)
    assert res and all(r["status"] == "skipped" for r in res)
