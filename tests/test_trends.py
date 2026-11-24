import random

from wcs import trends, writer

TRENDS_XML = b"""<?xml version="1.0"?><rss><channel>
<item><title>Black Friday deals 2026</title></item>
<item><title>Nvidia stock earnings</title></item>
<item><title>Lakers vs Celtics</title></item>
<item><title>Mortgage rates today</title></item>
</channel></rss>"""
NEWS_XML = b"""<?xml version="1.0"?><rss><channel>
<item><title>Holiday shopping: how to avoid credit card debt - Some Newspaper</title></item>
<item><title>Grocery prices climb again this winter - CNBC</title></item>
<item><title>Black Friday deals 2026</title></item>
</channel></rss>"""


def test_keeps_only_safe_money_topics_and_dedupes():
    def get(url, timeout=15):
        return TRENDS_XML if "trends.google" in url else NEWS_XML
    out = trends.current(_get=get, log=lambda m: None)
    assert out == ["Black Friday deals 2026", "Mortgage rates today",
                   "Holiday shopping: how to avoid credit card debt", "Grocery prices climb again this winter"]


def test_feed_failure_means_no_trends():
    def get(url, timeout=15):
        raise OSError("offline")
    assert trends.current(_get=get, log=lambda m: None) == []


def test_second_slot_gets_a_timely_prompt():
    p = writer.plan([], random.Random(0))
    p["trend_options"] = ["Black Friday deals 2026"]
    prompt = writer.build_prompt(p, [])
    assert "TIMELY" in prompt and "Black Friday deals 2026" in prompt and "Do NOT state specific news" in prompt
    p.pop("trend_options")
    assert "TIMELY" not in writer.build_prompt(p, [])


def test_category_from_the_draft_is_used_when_valid():
    p = writer.plan([], random.Random(0))
    raw = writer.to_spec({"category": "saving habits", "scenes": []}, p, "x")
    assert raw["meta"]["category"] == "saving habits"
    raw = writer.to_spec({"category": "made up", "scenes": []}, p, "x")
    assert raw["meta"]["category"] == p["category"]
