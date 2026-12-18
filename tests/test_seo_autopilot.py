import datetime as dt
import json

from wcs import events, keywords, seofresh, writer

FED_HTML = """
<div class="panel"><h4><a id="1">2026 FOMC Meetings</a></h4>
<div class="fomc-meeting__month col-xs-5"><strong>December</strong></div>
<div class="fomc-meeting__date col-xs-4">8-9*</div></div>
<div class="panel"><h4><a id="2">2027 FOMC Meetings</a></h4>
<div class="fomc-meeting__month col-xs-5"><strong>January</strong></div>
<div class="fomc-meeting__date col-xs-4">26-27</div>
<div class="fomc-meeting__month col-xs-5"><strong>Apr/May</strong></div>
<div class="fomc-meeting__date col-xs-4">30-1</div>
<div class="fomc-meeting__month col-xs-5"><strong>March</strong></div>
<div class="fomc-meeting__date col-xs-4">16-17*</div></div>
"""

BANK = {"areas": {
    "debt and credit cards": [
        {"phrase": "credit card debt", "searches": 60000, "competition": 40},
        {"phrase": "minimum payment", "searches": 9000, "competition": 20, "needs": ["minimum"]},
    ],
    "spending psychology and marketing tricks": [
        {"phrase": "decoy effect", "searches": 8000, "competition": 15, "needs": ["decoy"]},
        {"phrase": "frugal living", "searches": 90000, "competition": 60},
    ]},
    "general": [{"phrase": "money tips", "searches": 500000, "competition": 41}]}


def test_fixed_dates():
    d = events.fixed_dates(2026)
    assert d["black_friday"] == dt.date(2026, 11, 27) and d["cyber_monday"] == dt.date(2026, 11, 30)
    assert d["christmas"] == dt.date(2026, 12, 25)


def test_parse_fomc_decision_days():
    got = events.parse_fomc(FED_HTML)
    assert "2026-12-09" in got and "2027-01-27" in got and "2027-03-17" in got and "2027-05-01" in got


def test_refresh_fomc_keeps_cache_on_failure():
    data = {"fomc": {"dates": ["2027-01-27"], "fetched": "2026-01-01"}}

    def boom(url):
        raise OSError("offline")
    assert not events.refresh_fomc(data, dt.date(2026, 12, 14), fetch=boom, log=lambda m: None)
    assert data["fomc"]["dates"] == ["2027-01-27"]
    assert events.refresh_fomc(data, dt.date(2026, 12, 14), fetch=lambda u: FED_HTML, log=lambda m: None)
    assert "2027-03-17" in data["fomc"]["dates"]


def test_active_window_and_cpi_warning():
    data = {"fomc": {"dates": ["2027-01-27"]}, "cpi": {"dates": ["2027-01-13"]}}
    kinds = [e["kind"] for e in events.active(dt.date(2027, 1, 26), data)]
    assert "fomc" in kinds and "cpi" not in kinds
    assert events.active(dt.date(2027, 1, 12), data)[0]["kind"] == "cpi"
    assert events.cpi_runs_out(data, dt.date(2026, 12, 14))
    assert not events.cpi_runs_out({"cpi": {"dates": ["2027-12-10"]}}, dt.date(2026, 12, 14))


def test_every_event_area_is_a_writer_category():
    for k in events.KINDS.values():
        assert set(k["areas"]) <= set(writer.CATEGORIES)


def test_specific_phrase_wins_when_video_matches():
    c = keywords.candidates(BANK, "spending psychology and marketing tricks", "the decoy price trick")
    assert c[0][1] == "decoy effect"
    c2 = keywords.candidates(BANK, "spending psychology and marketing tricks", "why stores play music")
    assert "decoy effect" not in [x[1] for x in c2]


def test_apply_keeps_story_and_changes_search_parts():
    meta = {"title": "She paid $900 for a $300 couch (Buy Now Pay Later) #debt #shorts",
            "description": "Story text.\n#money #debt #shorts #finance", "tags": ["debt", "bnpl"]}
    new, ch = keywords.apply(meta, "credit card debt")
    assert new["title"].startswith("She paid $900 for a $300 couch (Credit Card Debt)")
    assert new["title"].endswith("#shorts")
    assert new["description"].startswith("Credit card debt in 30 seconds.\nStory text.")
    assert "#creditcarddebt" in new["description"]
    assert new["tags"][0] == "credit card debt" and ch
    again, ch2 = keywords.apply(new, "credit card debt")
    assert again == new and not ch2  # idempotent
    third, _ = keywords.apply(new, "minimum payment")
    assert third["description"].startswith("Minimum payment in 30 seconds.\nStory text.")
    assert "(Minimum Payment)" in third["title"]


def test_optimize_has_margin_and_events_win():
    meta = {"title": "Why $20 turns into $600 (Credit Card Debt) #shorts", "description": "x", "tags": []}
    _, phrase, _ = keywords.optimize(meta, BANK, "debt and credit cards")
    assert phrase == "credit card debt"
    live = [{"kind": "fomc", "areas": ["debt and credit cards"], "phrases": ["fed rate", "interest rates"]}]
    new, phrase, _ = keywords.optimize(meta, BANK, "debt and credit cards", live)
    assert phrase == "fed rate" and "(Fed Rate)" in new["title"]


def test_learn_weekly_counts_growth_only():
    bank = json.loads(json.dumps(BANK))
    rows = [{"insightTrafficSourceDetail": "how to get out of credit card debt fast", "views": 7}]
    assert keywords.learn_weekly(bank, rows)
    e = bank["areas"]["debt and credit cards"][0]
    assert e["earned"] == 7
    keywords.learn_weekly(bank, [dict(rows[0], views=10)])
    assert e["earned"] == 10
    keywords.learn_weekly(bank, [{"insightTrafficSourceDetail": "latte factor money myth", "views": 3}])
    assert any(g["phrase"] == "latte factor money myth" for g in bank["general"])
    junk = [{"insightTrafficSourceDetail": "look at this spider - man", "views": 9},
            {"insightTrafficSourceDetail": "cheap money tips", "views": 1}]  # not money / too few views
    keywords.learn_weekly(bank, junk)
    assert not any(g["phrase"] in ("look at this spider - man", "cheap money tips") for g in bank["general"])


def test_autocomplete_adds_clean_phrases():
    bank = json.loads(json.dumps(BANK))
    fetch = lambda q: [q, q + " explained", "credit card debt singapore", "credit card song lyrics", "x"]
    n = keywords.refresh_autocomplete(bank, fetch=fetch, log=lambda m: None)
    phrases = [e["phrase"] for e in bank["areas"]["debt and credit cards"]]
    assert "credit card debt explained" in phrases and n >= 1
    assert not any("singapore" in p or "lyrics" in p for p in phrases)
    assert bank["areas"]["debt and credit cards"][0]["seen"] == 1


def test_refresher_updates_only_scheduled(tmp_path):
    now = dt.datetime(2026, 12, 14, 12, tzinfo=dt.timezone.utc)
    vids = {
        "S1": {"snippet": {"title": "Why $20 turns into $600 #debt #shorts", "description": "d", "tags": ["a"],
                           "categoryId": "27"}, "privacy": "private", "publish_at": "2026-12-15T00:00:00Z"},
        "P1": {"snippet": {"title": "Old public one #debt #shorts", "description": "d"}, "privacy": "public",
               "publish_at": None},
    }
    puts = []

    def req(method, url, headers=None, data=None, timeout=120):
        if "playlistItems" in url:
            items = [{"snippet": {"resourceId": {"videoId": v}, "title": vids[v]["snippet"]["title"]}} for v in vids]
            return 200, {}, json.dumps({"items": items}).encode()
        if method == "GET" and "/videos?" in url:
            items = [{"id": v, "snippet": i["snippet"], "statistics": {}, "status": {
                "privacyStatus": i["privacy"], **({"publishAt": i["publish_at"]} if i["publish_at"] else {})}}
                for v, i in vids.items()]
            return 200, {}, json.dumps({"items": items}).encode()
        puts.append(json.loads(data))
        return 200, {}, b"{}"
    hist = [{"video_id": "S1", "category": "debt and credit cards", "topic": "credit card interest"}]
    path = tmp_path / "chg.json"
    done = seofresh.refresh("tok", "UCx", hist, BANK, {}, now, req, log=lambda m: None, changes_path=str(path))
    assert [d["video_id"] for d in done] == ["S1"] and len(puts) == 1
    sn = puts[0]["snippet"]
    assert sn["title"].startswith("Why $20 turns into $600 (") and sn["categoryId"] == "27"
    assert json.loads(path.read_text())[0]["video_id"] == "S1"
    md = seofresh.report_section(BANK, {"cpi": {"dates": []}}, now.date(), json.loads(path.read_text()))
    assert "re-pointed this week: 1" in md and "CPI" in md


def test_writer_uses_event_angle_on_first_slot():
    p_events = [{"kind": "fomc", "angle": "The Fed decides on Jan 27", "areas": ["debt and credit cards"]}]

    class G:
        usage = {}

        def generate(self, *a, **k):
            raise RuntimeError("stop")  # we only need the plan
    logs = []
    try:
        writer.write(G(), [], "x", attempts=1, log=logs.append, events=p_events)
    except Exception:  # noqa: BLE001
        pass
    assert any("timely (1 trends)" in m and "debt and credit cards" in m for m in logs)


def test_exact_brand_phrase_wins_only_when_video_names_it():
    bank = json.loads(json.dumps(BANK))
    bank["areas"]["spending psychology and marketing tricks"].append(
        {"phrase": "how does costco make money", "searches": None, "competition": None, "seen": 3, "exact": True,
         "needs": ["costco"]})
    area = "spending psychology and marketing tricks"
    assert keywords.candidates(bank, area, "Mia pays $65 at Costco every year")[0][1] == "how does costco make money"
    assert "how does costco make money" not in [c[1] for c in keywords.candidates(bank, area, "Mia buys a couch")]
    live = [{"kind": "christmas", "areas": [area], "phrases": ["christmas shopping"]}]
    assert keywords.candidates(bank, area, "Mia at Costco", live)[0][1] == "christmas shopping"
    assert keywords.title_case("how mcdonald's makes money") == "How McDonald's Makes Money"


def test_new_formats_pair_only_with_fitting_areas_and_carry_fact_rules():
    import random
    for seed in range(200):
        p = writer.plan([], random.Random(seed), hooks=writer.PERSON_HOOKS)
        if p["hook"] in writer.HOOK_AREAS:
            assert p["category"] in writer.HOOK_AREAS[p["hook"]]
    brand = writer.PERSON_HOOKS[4]
    p = dict(writer.plan([], random.Random(0), hooks=writer.PERSON_HOOKS), hook=brand,
             category="spending psychology and marketing tricks")
    prompt = writer.build_prompt(p, [])
    assert "Never accuse the company" in prompt and brand in prompt
    p2 = dict(p, hook=writer.PERSON_HOOKS[0])
    assert "Never accuse the company" not in writer.build_prompt(p2, [])
    seen = {writer.plan([], random.Random(s), hooks=writer.PERSON_HOOKS)["hook"] for s in range(300)}
    assert set(writer.HOOK_AREAS) <= seen  # every new format does get picked


def test_refresher_does_not_touch_an_already_optimised_video(tmp_path):
    now = dt.datetime(2026, 3, 1, 12, tzinfo=dt.timezone.utc)  # no money event live
    meta = {"title": "Why $20 turns into $600 #debt #shorts", "description": "d", "tags": ["a"]}
    done, _ = keywords.apply(meta, keywords.optimize(meta, BANK, "debt and credit cards")[1])
    from wcs import youtube
    sn = dict(done, tags=youtube.clean_tags(done["tags"]), categoryId="27")
    puts = []

    def req(method, url, headers=None, data=None, timeout=120):
        if "playlistItems" in url:
            return 200, {}, json.dumps({"items": [{"snippet": {"resourceId": {"videoId": "S1"}}}]}).encode()
        if method == "GET":
            return 200, {}, json.dumps({"items": [{"id": "S1", "snippet": sn, "status": {
                "privacyStatus": "private", "publishAt": "2026-03-02T00:00:00Z"}}]}).encode()
        puts.append(data)
        return 200, {}, b"{}"
    hist = [{"video_id": "S1", "category": "debt and credit cards"}]
    out = seofresh.refresh("t", "UCx", hist, BANK, {}, now, req, log=lambda m: None,
                           changes_path=str(tmp_path / "c.json"))
    assert out == [] and puts == []


def test_switching_phrase_drops_the_old_hashtag():
    meta = {"title": "Why $20 turns into $600 #shorts", "description": "Story.\n#money #shorts", "tags": []}
    a, _ = keywords.apply(meta, "credit card debt")
    b, _ = keywords.apply(a, "christmas shopping")
    assert "#creditcarddebt" not in b["description"] and "#christmasshopping" in b["description"]
    assert b["description"].startswith("Christmas shopping in 30 seconds.\nStory.")
