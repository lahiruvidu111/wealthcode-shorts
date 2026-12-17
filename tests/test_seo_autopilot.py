import pytest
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
    keywords.learn_weekly(bank, [{"insightTrafficSourceDetail": "latte factor myth", "views": 3}])
    assert any(g["phrase"] == "latte factor myth" for g in bank["general"])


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


def test_event_rests_after_a_recent_video_covered_it():
    """16-17 Dec 2026: Christmas was forced as the timely angle every day, every draft was 'too similar' to the
    last Christmas video, and two days were skipped. An event now rests while the last 3 videos covered it."""
    xmas = {"kind": "christmas", "label": "Christmas", "angle": "Christmas (December 25): how holiday spending...",
            "areas": ["saving habits"]}
    cpi = {"kind": "cpi", "label": "CPI inflation report", "angle": "The new US inflation (CPI) numbers ...",
           "areas": ["saving habits"]}
    hist = [{"title": "Rent vs buy"}, {"title": "Liam Spent $800 on Christmas (Christmas Shopping) #shorts",
                                       "trend": "Christmas (December 25)"}]
    assert writer.fresh_events([xmas, cpi], hist) == [cpi]
    old = [{"title": "Christmas gifts"}] + [{"title": f"t{i}"} for i in range(writer.EVENT_REST)]
    assert writer.fresh_events([xmas], old) == [xmas]  # covered longer ago than the rest window


def test_timely_topic_is_dropped_when_it_keeps_matching_a_past_video(monkeypatch):
    prompts, logs = [], []

    class G:
        usage = {}

        def ask(self, prompt):
            prompts.append(prompt)
            return "{}"
    monkeypatch.setattr(writer, "extract_json", lambda t: {})
    monkeypatch.setattr(writer, "to_spec", lambda d, p, i, pub: {"meta": {"title": "T"}, "scenes": []})
    monkeypatch.setattr(writer, "fix_cues", lambda raw, log: None)
    monkeypatch.setattr(writer, "fill_emoji", lambda raw: 0)
    monkeypatch.setattr(writer, "check", lambda raw, h: ["too similar to a past video: 'X'; choose a different angle"])
    p_events = [{"kind": "fomc", "label": "Fed", "angle": "The Fed decides on Jan 27", "areas": ["debt and credit cards"]}]
    with pytest.raises(writer.WriterError):
        writer.write(G(), [], "x", attempts=2, log=logs.append, events=p_events)
    assert "TIMELY" in prompts[0] and "TIMELY" not in prompts[1]
    assert any("dropping the timely topic" in m for m in logs)
