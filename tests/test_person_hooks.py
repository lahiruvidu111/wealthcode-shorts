import copy
import random

from wcs import writer
from test_writer_daily import good_draft


def test_checks_need_a_person_and_a_number_first_and_few_title_hashtags():
    p = writer.plan([])
    assert writer.check(writer.to_spec(good_draft(), p, "x"), [], layout=False) == []
    d = good_draft()
    d["scenes"][0]["say"] = "Charm pricing is not what it seems at all."
    d["scenes"][0].pop("overlays", None)
    assert any("PERSON" in i for i in writer.check(writer.to_spec(d, p, "x"), [], layout=False))
    many = good_draft(title="Sam Paid $9.99 #money #prices #shorts")
    assert any("at most 1 other hashtag" in i for i in writer.check(writer.to_spec(many, p, "x"), [], layout=False))


def test_person_detection():
    assert writer.has_person("Sam got a $5,000 raise and lost money.")
    assert writer.has_person("You paid $40 for nothing.")
    assert not writer.has_person("Credit card rates are rising to 30 percent.")
    assert not writer.has_person("Nine ninety-nine is not nine dollars.")


def test_main_channel_plans_person_hooks_other_pages_keep_theirs():
    p = writer.plan([], random.Random(1), hooks=writer.PERSON_HOOKS)
    assert p["hook"] in writer.PERSON_HOOKS
    assert writer.plan([], random.Random(1))["hook"] in writer.HOOKS


def test_prompt_asks_for_story_first_titles_only_on_the_main_channel():
    p = writer.plan([], random.Random(2), hooks=writer.PERSON_HOOKS)
    assert "STORY-FIRST" in writer.build_prompt(p, [])
    p2 = dict(p, niche={"intro": "i", "arc": "a", "safety": "s", "categories": ["c"], "desc_tags": "#t", "ex_title": "e",
                        "ex_fb": "f", "disclaimer": ""})
    assert "SEARCH-FIRST" in writer.build_prompt(p2, [])
