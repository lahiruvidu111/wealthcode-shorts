import datetime as dt
import json
import os

from wcs import daily, sequel, writer
from tests.test_writer_daily import APPROVE, ENV, FakeGem, NOW as DNOW, fake_youtube, good_draft

NOW = dt.datetime(2026, 12, 20, 9, 0, tzinfo=dt.timezone.utc)


def hist_and_stats(views, pcts=None, ages=None):
    hist, stats = [], {}
    for i, v in enumerate(views):
        vid = f"V{i}"
        age = (ages or {}).get(i, 3 + i)
        pub = (NOW - dt.timedelta(days=age)).strftime("%Y-%m-%dT%H:%M:%SZ")
        hist.append({"id": f"auto_{i}", "video_id": vid, "publish_at": pub, "title": f"Title {i}",
                     "topic": f"topic {i}", "category": writer.CATEGORIES[i % 5], "hook": writer.HOOKS[0],
                     "theme": "paper"})
        stats[vid] = {"views": v, "privacy": "public", "avg_pct": (pcts or {}).get(i)}
    return hist, stats


def test_picks_the_clear_winner():
    hist, stats = hist_and_stats([200, 250, 1800, 300, 220, 260])
    w, info = sequel.pick(hist, stats, NOW)
    assert w["video_id"] == "V2" and info["ratio"] == 7.1 and info["median"] == 255


def test_needs_enough_videos_and_a_real_gap():
    hist, stats = hist_and_stats([200, 900, 300])
    assert sequel.pick(hist, stats, NOW)[0] is None  # too few to compare
    hist, stats = hist_and_stats([200, 380, 300, 250, 220, 260])
    w, why = sequel.pick(hist, stats, NOW)
    assert w is None and "no clear winner" in why  # 380 < 2x median and < MIN_VIEWS


def test_skips_too_new_too_old_done_and_swiped_away():
    hist, stats = hist_and_stats([200, 250, 1800, 300, 220, 260], ages={2: 1})
    assert sequel.pick(hist, stats, NOW)[0] is None  # winner only 1 day old
    hist, stats = hist_and_stats([200, 250, 1800, 300, 220, 260], ages={2: 25})
    assert sequel.pick(hist, stats, NOW)[0] is None  # past the 21-day window
    hist, stats = hist_and_stats([200, 250, 1800, 300, 220, 260])
    hist.append({"video_id": "S", "sequel_of": "V2", "publish_at": "2026-12-10T00:00:00Z"})
    assert sequel.pick(hist, stats, NOW)[0] is None  # already has a Part 2
    hist, stats = hist_and_stats([200, 250, 1800, 300, 220, 260], pcts={0: 60, 1: 62, 2: 30, 3: 58, 4: 61, 5: 59})
    assert sequel.pick(hist, stats, NOW)[0] is None  # lots of views but people swiped away


def test_spacing_between_sequels():
    hist, stats = hist_and_stats([200, 250, 1800, 300, 220, 260, 2000])
    hist[6]["sequel_of"] = "OLD"
    hist[6]["publish_at"] = (NOW - dt.timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    w, why = sequel.pick(hist, stats, NOW)
    assert w is None and "recently" in why


def test_brief_counts_parts():
    b = sequel.brief({"video_id": "X", "title": "Card Fees (Part 2)", "category": "c"},
                     {"scenes": [{"say": "One."}, {"say": "Two."}]})
    assert b["part"] == 3 and b["narration"] == "One. Two."
    assert sequel.link_line("X", 3) == "Watch part 2: https://youtube.com/shorts/X"


def test_writer_makes_part_two_with_link_and_allows_similar_title():
    parent = {"title": "The Coffee Math Nobody Does", "topic": "daily coffee cost", "video_id": "W1",
              "category": writer.CATEGORIES[2], "hook": writer.HOOKS[1]}
    b = sequel.brief(parent, {"scenes": [{"say": "Coffee costs more than you think."}]})
    gem = FakeGem([good_draft(), good_draft(title="The Coffee Math Nobody Does (Part 2)"), APPROVE])
    raw, p = writer.write(gem, [parent], "x", slot_index=0, sequel=b, log=lambda m: None)
    assert "PART 2 of our video" in gem.prompts[0] and "Coffee costs more" in gem.prompts[0]
    assert "must contain 'Part 2'" in gem.prompts[1]  # first draft had no "Part 2"
    assert raw["meta"]["sequel_of"] == "W1"
    assert raw["meta"]["description"].startswith("Watch part 1: https://youtube.com/shorts/W1\n\n")
    assert p["hook"] == writer.HOOKS[1]


def test_sequel_only_in_first_slot():
    b = {"video_id": "W", "title": "T", "topic": "", "category": None, "hook": None, "part": 2, "narration": ""}
    gem = FakeGem([good_draft(), APPROVE])
    raw, p = writer.write(gem, [], "x", slot_index=1, sequel=b, log=lambda m: None)
    assert "sequel" not in p and "sequel_of" not in raw["meta"]


def test_daily_writes_part_two_and_records_it(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    base = fake_youtube(None)
    old = [(200, 3), (250, 4), (1800, 5), (300, 6), (220, 7), (260, 8)]
    hist = []
    for i, (v, age) in enumerate(old):
        pub = (DNOW - dt.timedelta(days=age)).strftime("%Y-%m-%dT%H:%M:%SZ")
        hist.append({"id": f"a{i}", "video_id": f"V{i}", "publish_at": pub, "title": f"Old video number {i}",
                     "topic": f"old topic {i}", "theme": "paper", "hook": writer.HOOKS[0],
                     "category": writer.CATEGORIES[0], "comment_id": "c", "playlist_id": "p"})
    os.makedirs("data")
    json.dump(hist, open("data/history.json", "w"))

    def req(method, url, headers=None, data=None, timeout=120):
        if "/videos?part=snippet,statistics,status" in url:
            items = [{"id": f"V{i}", "snippet": {"title": "t", "publishedAt": "x"},
                      "statistics": {"viewCount": str(v)}, "status": {"privacyStatus": "public"}}
                     for i, (v, _) in enumerate(old)]
            return 200, {}, json.dumps({"items": items}).encode()
        return base(method, url, headers, data, timeout)

    other = good_draft(title="A Totally Different Money Lesson", topic="something else")
    other["scenes"][1], other["scenes"][2] = other["scenes"][2], other["scenes"][1]  # not the same sequence
    gem = FakeGem([good_draft(title="The Coffee Math Nobody Does (Part 2)"), APPROVE, other, APPROVE])
    logs = []
    res = daily.run(fetch_trends=False, gem=gem, env=ENV, now=DNOW, _req=req,
                    render=lambda raw, out_root, log=print: str(tmp_path / raw["id"]),
                    upload=lambda outdir, env, unscheduled: {"video_id": "N" + outdir[-4:], "url": "u",
                                                             "publish_at": "2026-11-25T00:00:00Z"},
                    log=logs.append)
    assert [r["status"] for r in res] == ["ok", "ok"], [m for m in logs if "FAILED" in m or "problem" in m]
    assert any("writing Part 2" in m for m in logs)
    assert "PART 2 of our video \"Old video number 2\"" in gem.prompts[0]
    assert "PART 2" not in gem.prompts[2]
    h = json.load(open("data/history.json"))
    assert h[-2]["sequel_of"] == "V2" and "sequel_of" not in h[-1]
