import copy
import json

import pytest

from wcs import channels, countries, images, niches, writer
from tests.test_writer_daily import FakeGem

US, CA = "🇺🇸", "🇨🇦"

FACTS = {"pair": ["USA", "CAN"], "topic": "health and lifespan", "facts": [
    {"id": "SP.DYN.LE00.IN", "label": "life expectancy at birth (years)", "kind": "years",
     "values": {"USA": (78.4, "2023"), "CAN": (81.7, "2022")}},
    {"id": "SH.XPD.CHEX.PC.CD", "label": "health spending per person per year (US dollars)", "kind": "money",
     "values": {"USA": (12555.0, "2022"), "CAN": (6319.0, "2022")}},
]}


def clash_draft():
    say = [
        "The USA spends double on health, yet Canada lives longer.",
        "Americans spend about $12,500 per person on health every single year.",
        "Canadians spend about $6,300, roughly half of the American bill.",
        "Yet a baby born in Canada can expect about 82 years of life.",
        "In the USA, life expectancy is about 78 years, over 3 years shorter.",
        "Which two countries should clash next? Tell me in the comments.",
    ]
    scenes = [
        {"type": "versus", "emoji": US, "say": say[0], "params": {
            "left": {"label": "USA", "value": "$12,555", "sub": "health/person", "tone": "bad"},
            "right": {"label": "Canada", "value": "$6,319", "sub": "health/person", "tone": "good"},
            "left_at": 0, "right_at": 0, "highlight": "right", "highlight_at": "@longer"}},
        {"type": "big_number", "emoji": "💵", "say": say[1], "params": {
            "value": 12555, "from": 0, "prefix": "$", "count_at": "@spend", "count_dur": 1.5,
            "label_top": "USA health spending", "label_bottom": "per person, per year", "tone": "bad"}},
        {"type": "story_text", "emoji": CA, "say": say[2], "params": {"lines": [
            {"text": "Canada: about $6,300", "size": 80}, {"text": "roughly half", "tone": "good", "size": 85,
                                                          "at": "@half"}]}},
        {"type": "big_number", "emoji": "👶", "say": say[3], "params": {
            "value": 82, "from": 0, "suffix": " yrs", "count_at": "@82", "count_dur": 1.2,
            "label_top": "Canada life expectancy", "tone": "good"}},
        {"type": "versus", "emoji": "⏳", "say": say[4], "params": {
            "left": {"label": "USA", "value": "78 yrs", "tone": "bad"},
            "right": {"label": "Canada", "value": "82 yrs", "tone": "good"},
            "left_at": "@USA", "right_at": "@years", "highlight": "right", "highlight_at": "@shorter"}},
        {"type": "cta", "emoji": "🌍", "say": say[5], "params": {"line1": "Who's next?", "line2": "Pick two countries",
                                                                "sub_at": "@comments"}},
    ]
    return {
        "topic": "USA vs Canada: health spending and lifespan", "category": "health and lifespan",
        "trend": "", "hook_text": "DOUBLE THE COST",
        "title": "USA vs Canada life expectancy: pay more, live less #countries #shorts",
        "description": ("USA vs Canada life expectancy and health spending compared with World Bank data, for "
                        "viewers worldwide. The United States spends about twice as much per person on health as "
                        "Canada, yet Canadians live about three years longer. We compare the two numbers side by "
                        "side and explain what each one measures. Which two countries should we compare next? "
                        "#shorts #countrycomparison #countries #worldfacts #usa #canada"),
        "tags": ["usa vs canada", "life expectancy usa vs canada", "which country lives longer",
                 "health spending by country", "country comparison", "country vs country", "world facts",
                 "usa", "canada", "world bank data", "countries compared", "health care costs"],
        "fb_caption": ("USA vs Canada life expectancy: the country that spends double on health lives shorter. "
                       "Real World Bank numbers, side by side: the USA spends about $12,555 per person on health and Canada "
                       "about $6,319, yet Canadians live about 82 years and Americans about 78. "
                       "Which two countries next? #usavscanada #countries #reels"),
        "emphasis": ["double", "longer", "half"],
        "scenes": scenes,
    }


def raw_for(draft, style="hybrid"):
    p = {"theme": "navy_gold", "category": "health and lifespan", "hook": "versus", "style": style,
         "niche": niches.NICHES["country_vs"], "facts": FACTS}
    return writer.to_spec(draft, p, "clash_test")


# ---------------------------------------------------------------- facts module
def test_flags_are_crisp_vector_pictures():
    for c in countries.COUNTRIES:
        ch = countries.flag(c[1])
        assert images.flag_code(ch) == c[1]
        assert images.is_emoji(ch), c
        g = images.emoji_glyph(ch, 240)
        assert g is not None and g.width == 240


def test_short_names_fit_a_versus_card():
    assert all(len(c[2]) <= 12 for c in countries.COUNTRIES)
    assert len({c[0] for c in countries.COUNTRIES}) == len(countries.COUNTRIES)
    for a, b in countries.RIVALS:
        assert a in countries.BY_ISO3 and b in countries.BY_ISO3


def test_pick_pair_skips_recent_pairs_and_resting_countries():
    import random
    hist = [{"pair": "CAN-USA"}, {"pair": "FRA-GBR"}]
    for seed in range(200):
        a, b = countries.pick_pair(hist, random.Random(seed))
        assert a != b
        assert countries.pair_key(a, b) not in ("CAN-USA", "FRA-GBR")
        assert not {a, b} & {"CAN", "USA", "FRA", "GBR"}


def wb_answer(ind, rows):
    body = [{"page": 1, "pages": 1, "per_page": 2000, "total": len(rows)},
            [{"indicator": {"id": ind, "value": "x"}, "country": {"id": iso[:2], "value": iso},
              "countryiso3code": iso, "date": year, "value": v, "unit": "", "obs_status": "", "decimal": 1}
             for iso, v, year in rows]]
    return 200, {}, json.dumps(body).encode()


HEALTH = {
    "SP.DYN.LE00.IN": [("USA", 78.0, "2021"), ("USA", 78.4, "2023"), ("USA", None, "2024"),
                       ("CAN", 81.7, "2022"), ("CAN", 81.0, "2019")],
    "SH.XPD.CHEX.PC.CD": [("USA", 12555.0, "2022"), ("CAN", 6319.0, "2022")],
    "SP.POP.65UP.TO.ZS": [("USA", 17.9, "2023"), ("CAN", None, "2023")],  # CAN missing
}


def health_req(calls):
    def req(method, url, headers=None, data=None, timeout=None):
        calls.append((url, headers, timeout))
        for ind, rows in HEALTH.items():
            if f"/indicator/{ind}?" in url:
                return wb_answer(ind, rows)
        return 200, {}, json.dumps([{"message": [{"id": "120", "value": "Invalid value"}]}]).encode()
    return req


def test_refresh_fetches_all_countries_once_with_timeout_and_user_agent(tmp_path):
    import datetime as dt
    calls = []
    cache = {}
    api = countries._Api(health_req(calls))
    assert countries.refresh(countries.TOPICS["health and lifespan"], api, cache, dt.date(2026, 12, 11), log=lambda m: None)
    url, headers, timeout = calls[0]
    assert "country/USA;CAN;GBR" in url and "format=json" in url and "date=2012:2030" in url
    assert "Mozilla" in headers["User-Agent"] and timeout == countries.TIMEOUT
    assert cache["SP.DYN.LE00.IN"]["USA"] == [78.4, "2023"]  # newest non-empty value
    assert cache["SP.DYN.LE00.IN"]["CAN"] == [81.7, "2022"]
    # fresh cache: no more calls
    n = len(calls)
    assert not countries.refresh(countries.TOPICS["health and lifespan"][:2], api, cache, dt.date(2026, 12, 20),
                                 log=lambda m: None)
    assert len(calls) == n
    f = countries.fetch(("USA", "CAN"), "health and lifespan", cache)
    assert [x["id"] for x in f["facts"]] == ["SP.DYN.LE00.IN", "SH.XPD.CHEX.PC.CD"]
    block = countries.facts_block(f)
    assert "USA 78.4 years (2023) vs Canada 81.7 years (2022)" in block
    assert "USA $12,555 (2022) vs Canada $6,319 (2022) (about 2.0x)" in block
    assert US in block and CA in block


def test_api_timeouts_give_up_fast_and_the_saved_copy_is_used(tmp_path):
    import datetime as dt
    calls = []

    def slow(method, url, headers=None, data=None, timeout=None):
        calls.append(url)
        raise TimeoutError("The read operation timed out")

    path = tmp_path / "wb.json"
    old = {ind: {"USA": [v[0][1], "2020"], "CAN": [v[0][1] + 1, "2020"], "_fetched": "2026-01-01"}
           for ind, v in [(k, [(None, 70.0)]) for k in countries.TOPICS["health and lifespan"]]}
    countries.save_cache(old, str(path))
    logs = []
    f = countries.gather([], "health and lifespan", slow, cache_path=str(path), today=dt.date(2026, 12, 11),
                         log=logs.append)
    assert len(calls) == 3  # three failures in a row -> stop calling for the rest of the run
    assert f["facts"] and any("saved copy" in m for m in logs)


def test_values_from_far_apart_years_are_not_compared():
    cache = {"SP.DYN.LE00.IN": {"USA": [78.4, "2023"], "CAN": [81.7, "2018"]},
             "SH.XPD.CHEX.PC.CD": {"USA": [12555.0, "2022"], "CAN": [6319.0, "2022"]},
             "SP.POP.65UP.TO.ZS": {"USA": [17.9, "2023"], "CAN": [19.5, "2022"]}}
    f = countries.fetch(("USA", "CAN"), "health and lifespan", cache)
    assert [x["id"] for x in f["facts"]] == ["SH.XPD.CHEX.PC.CD", "SP.POP.65UP.TO.ZS"]


def test_no_data_at_all_is_a_clear_error(tmp_path):
    import datetime as dt

    def down(method, url, headers=None, data=None, timeout=None):
        raise OSError("network unreachable")

    with pytest.raises(countries.FactsError):
        countries.gather([], "health and lifespan", down, cache_path=str(tmp_path / "wb.json"),
                         today=dt.date(2026, 12, 11), log=lambda m: None)


def test_human_formats():
    assert countries.human(2.7e13, "money") == "$27.00 trillion"
    assert countries.human(333287557, "count") == "333.3 million"
    assert countries.human(9984670, "km2") == "10.0 million km²"
    assert countries.human(4.25, "pct") == "4.2%" or countries.human(4.25, "pct") == "4.3%"


def test_number_check_accepts_sheet_figures_ratios_and_rounding():
    raw = raw_for(clash_draft())
    assert countries.check_numbers(raw, FACTS) == []


def test_number_check_rejects_invented_figures():
    d = clash_draft()
    d["scenes"][3]["say"] = "Yet a baby born in Canada can expect about ninety one years, or 91 to be exact."
    d["scenes"][1]["params"]["value"] = 15000
    issues = countries.check_numbers(raw_for(d), FACTS)
    assert any("91" in i for i in issues) and any("15000" in i for i in issues)


def test_number_check_wants_digits_not_words():
    d = clash_draft()
    d["scenes"][3]["say"] = "Yet a baby born in Canada can expect about eighty two years of life."
    assert any("digits" in i for i in countries.check_numbers(raw_for(d), FACTS))
    d["scenes"][3]["say"] = "Canada has about 40 million people, not a billion."
    assert any("digits" in i for i in countries.check_numbers(raw_for(d), FACTS))
    d["scenes"][3]["say"] = "Canada: about 41.3 million people."
    assert not any("digits" in i for i in countries.check_numbers(raw_for(d), FACTS))


def test_clash_draft_passes_all_writer_checks():
    raw = raw_for(clash_draft())
    assert writer.check(raw, []) == []


def test_prompt_uses_fact_sheet_and_non_finance_wording():
    p = {"theme": "navy_gold", "category": "health and lifespan", "hook": "versus", "style": "hybrid",
         "niche": niches.NICHES["country_vs"], "facts": FACTS, "slot_index": 0}
    pr = writer.build_prompt(p, [])
    assert "FACT SHEET" in pr and "Canada 81.7 years" in pr
    assert "viewers worldwide" in pr and '"country comparison"' in pr
    assert '"personal finance", "money tips", "usa"' not in pr
    assert "Topic area:" not in pr


# ---------------------------------------------------------------- the channel runner
ENV = {"YT_CLIENT_ID": "cid", "YT_CLIENT_SECRET": "sec", "YT_REFRESH_TOKEN": "MAIN", "YT_CHANNEL_ID": "UCmain",
       "CLASH_YT_REFRESH_TOKEN": "CLASH", "CLASH_YT_CHANNEL_ID": "UCclash", "FB_PAGE_TOKEN": "fb",
       "TT_REFRESH_TOKEN": "tt"}


def test_channel_env_swaps_in_this_channels_login_only():
    ch = channels.get_channel("clash")
    e = channels.channel_env(ch, ENV)
    assert e["YT_REFRESH_TOKEN"] == "CLASH" and e["YT_CHANNEL_ID"] == "UCclash"
    assert e["YT_CLIENT_ID"] == "cid"
    assert not any(k.startswith(("FB_", "TT_")) for k in e)
    assert channels.channel_env(ch, {"YT_CHANNEL_ID": "UCmain"}).get("YT_CHANNEL_ID") is None


def test_next_topic_rotates_least_recent():
    import random
    cats = niches.NICHES["country_vs"]["categories"]
    hist = [{"category": c} for c in cats[1:]]
    assert channels.next_topic(hist, cats, random.Random(1)) == cats[0]


def test_not_connected_yet_is_a_quiet_skip():
    env = {k: v for k, v in ENV.items() if not k.startswith("CLASH_")}
    res = channels.run(FakeGem([]), "clash", env=env, log=lambda m: None)
    assert res[0]["status"] == "skipped"


def test_refuses_main_channel_id():
    env = dict(ENV, CLASH_YT_CHANNEL_ID="UCmain")
    with pytest.raises(Exception, match="SAFETY STOP"):
        channels.run(FakeGem([]), "clash", env=env, log=lambda m: None)


def test_run_writes_with_facts_uploads_with_channel_login_and_records_pair(tmp_path, monkeypatch):
    import datetime as dt
    monkeypatch.setattr(countries, "gather", lambda history, topic, _req, rng=None, **k: copy.deepcopy(FACTS))
    monkeypatch.setattr(channels, "next_topic", lambda h, c, r: "health and lifespan")
    review_ok = {"approve": True, "hook_score": 9, "issues": []}
    gem = FakeGem([clash_draft(), review_ok])
    seen = {}

    def render(raw, out_root, log=print):
        seen["raw"] = raw
        return str(tmp_path)

    def upload(outdir, env, unscheduled=False):
        seen["env"] = env
        return {"video_id": "vid1", "url": "https://youtube.com/shorts/vid1", "publish_at": "2026-12-11T13:30:00Z"}

    def req(method, url, headers=None, data=None, timeout=120):
        if "oauth2" in url or "token" in url:
            return 200, {}, json.dumps({"access_token": "AT"}).encode()
        if "playlists?" in url and method == "GET":
            return 200, {}, json.dumps({"items": []}).encode()
        if "playlists?" in url:
            return 200, {}, json.dumps({"id": "PL1"}).encode()
        return 200, {}, json.dumps({"id": "item1"}).encode()

    hist = tmp_path / "history_clash.json"
    now = dt.datetime(2026, 12, 10, 10, 17, tzinfo=dt.timezone.utc)
    res = channels.run(gem, "clash", env=ENV, now=now, _req=req, render=render, upload=upload,
                       log=lambda m: None, hist_path=str(hist))
    assert res[0]["status"] == "ok", res
    assert seen["env"]["YT_REFRESH_TOKEN"] == "CLASH" and seen["env"]["YT_CHANNEL_ID"] == "UCclash"
    assert seen["raw"]["style"] == "hybrid"
    assert "Source: World Bank Open Data" in seen["raw"]["meta"]["description"]
    assert "FACT SHEET" in gem.prompts[0]
    h = json.loads(hist.read_text())
    assert h[0]["pair"] == "CAN-USA" and h[0]["category"] == "health and lifespan"
    assert h[0]["video_id"] == "vid1" and h[0]["playlist_id"] == "PL1" and h[0]["slot"] == "05:30"
    # a second run for the same day does nothing
    res2 = channels.run(FakeGem([]), "clash", env=ENV, now=now, _req=req, render=render, upload=upload,
                        log=lambda m: None, hist_path=str(hist))
    assert res2[0]["status"] == "skipped"


def test_extra_channel_signin_runs_without_video_packages(tmp_path):
    """The sign-in job installs only PyNaCl: it must not import Pillow, numpy or cairosvg."""
    import subprocess
    import sys
    script = tmp_path / "s.py"
    script.write_text('''
import os, sys
for m in ("PIL", "numpy", "cairosvg"):
    sys.modules[m] = None
sys.path.insert(0, os.getcwd())
from wcs import cli, ghadmin, youtube
saved = {}
youtube.exchange_pasted = lambda *a, **k: {"access_token": "AT", "refresh_token": "RT", "scope": " ".join(youtube.SCOPES)}
youtube.my_channel = lambda tok, *a: ("UCclash", "Country Clash")
youtube.update_branding = lambda *a, **k: None
ghadmin.save_secret = lambda repo, name, val, tok, *a: saved.setdefault(name, val)
os.environ.update(YT_CLIENT_ID="c", YT_CLIENT_SECRET="s", YT_CHANNEL_ID="UCmain", REDIRECT_URL="x")
os.environ.pop("CLASH_YT_CHANNEL_ID", None)
assert cli.main(["signin-finish", "--channel", "clash"]) == 0
assert saved == {"CLASH_YT_REFRESH_TOKEN": "RT", "CLASH_YT_CHANNEL_ID": "UCclash"}, saved
print("OK")
''')
    env = {k: v for k, v in __import__("os").environ.items() if k != "GITHUB_STEP_SUMMARY"}
    r = subprocess.run([sys.executable, str(script)], capture_output=True, text=True, env=env)
    assert r.returncode == 0 and "OK" in r.stdout, r.stderr[-800:]


def test_dead_world_bank_falls_back_to_a_topic_with_saved_numbers(tmp_path):
    """17 Dec 2026: World Bank timed out and 'money and income' had nothing saved, so the whole day was skipped.
    Now another topic area with saved numbers is used instead, and saved topics are tried first."""
    import datetime as dt
    import random
    import shutil
    calls = []

    def down(method, url, headers=None, data=None, timeout=None):
        calls.append(url)
        raise TimeoutError("The read operation timed out")

    path = tmp_path / "wb.json"
    shutil.copy("data/worldbank_cache.json", path)
    # the real cache fills up over time (it gained 'money and income' on 20 Dec and this test broke every run after):
    # build the 17 Dec situation explicitly - nothing saved for 'money and income'
    import json
    cache = json.loads(path.read_text())
    for ind in countries.TOPICS["money and income"]:
        cache.pop(ind, None)
    path.write_text(json.dumps(cache))
    logs = []
    cats = list(countries.TOPICS)
    facts, used = channels.gather_with_fallback([], "money and income", cats, down, random.Random(1), logs.append,
                                                cache_path=str(path), today=dt.date(2026, 12, 15))
    assert used != "money and income" and facts["topic"] == used and len(facts["facts"]) >= countries.MIN_FACTS
    assert any("using '" in m for m in logs)
    assert len(calls) <= 3  # only the first topic touched the dead API; the fallback came from saved numbers


def test_no_topic_with_numbers_is_still_a_clear_error(tmp_path):
    import datetime as dt
    import random

    def down(method, url, headers=None, data=None, timeout=None):
        raise OSError("network unreachable")

    with pytest.raises(countries.FactsError):
        channels.gather_with_fallback([], "money and income", list(countries.TOPICS), down, random.Random(1),
                                      lambda m: None, cache_path=str(tmp_path / "none.json"),
                                      today=dt.date(2026, 12, 15))


def test_a_day_already_scheduled_on_youtube_is_skipped():
    """The PC studio and GitHub run the same channel: whoever comes second sees the scheduled Short and stops."""
    import datetime as dt
    j = lambda o: (200, {}, json.dumps(o).encode())  # noqa: E731

    def req(method, url, headers=None, data=None, timeout=None):
        if "oauth2" in url:
            return j({"access_token": "A"})
        if "playlistItems" in url:
            return j({"items": [{"snippet": {"title": "x", "resourceId": {"videoId": "v"}}}]})
        assert "/videos?part=status" in url, url
        return j({"items": [{"id": "v", "status": {"publishAt": "2026-12-26T00:00:00Z"}}]})  # 05:30 on the 26th in Colombo

    env = {"YT_CLIENT_ID": "c", "YT_CLIENT_SECRET": "s", "CLASH_YT_REFRESH_TOKEN": "R", "CLASH_YT_CHANNEL_ID": "UCclash"}
    now = dt.datetime(2026, 12, 25, 12, tzinfo=dt.timezone.utc)
    res = channels.run(FakeGem([]), "clash", env=env, now=now, _req=req, log=lambda m: None)
    assert res[0]["status"] == "skipped" and res[0]["reason"] == "already scheduled"
    day = dt.date(2026, 12, 27)
    cenv = channels.channel_env(channels.get_channel("clash"), env)
    assert not channels.already_scheduled(cenv, day, "Asia/Colombo", req, lambda m: None)


def test_windows_svg_renderer_draws_the_same_flag():
    pytest.importorskip("resvg_py")
    from PIL import ImageChops, ImageStat
    from wcs import svg
    if svg.engine() != "cairo":
        pytest.skip("cairo not here")
    try:
        a = svg.rasterize(400, 300, path="fonts/flags/us.svg").convert("RGB")
        svg._ENGINE["e"] = "resvg"
        b = svg.rasterize(400, 300, path="fonts/flags/us.svg").convert("RGB")
    finally:
        svg._ENGINE["e"] = "cairo"
    assert max(ImageStat.Stat(ImageChops.difference(a, b)).mean) < 6
