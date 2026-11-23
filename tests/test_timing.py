import base64
import os
import subprocess
import tempfile

import pytest

from wcs import spec as specmod
from wcs import timing

DAY2_MP3 = "/home/claude/day2/voice.mp3"


def mk(scenes, **kw):
    return specmod.load({"id": "t", "theme": "navy_gold",
                         "scenes": [{"type": "story_text", "say": s, "params": {"lines": []}} for s in scenes], **kw})


def test_full_script_and_ranges():
    sp = mk(["Hello there.", "Second scene here."])
    assert sp.full_script == "Hello there. Second scene here."
    a, b = sp.scene_char_ranges()
    assert sp.full_script[a[0]:a[1]] == "Hello there."
    assert sp.full_script[b[0]:b[1]] == "Second scene here."


def test_estimate_monotonic_and_windows():
    sp = mk(["One two three.", "Four five, six.", "Seven."])
    tl = timing.estimate(sp)
    starts = [w.start for w in tl.words]
    assert starts == sorted(starts)
    assert len(tl.windows) == 3
    assert tl.windows[0][0] == 0.0
    for (a0, b0), (a1, b1) in zip(tl.windows, tl.windows[1:]):
        assert b0 == a1 and a1 > a0
    # each scene starts no later than its first word
    for i, (a, _) in enumerate(tl.windows):
        assert a <= tl.scene_words[i][0].start


def test_cue_lookup():
    sp = mk(["Pay the fee, then the fee again.", "Done."])
    tl = timing.estimate(sp)
    t1 = tl.cue(0, "@fee")
    t2 = tl.cue(0, "@fee#2")
    assert 0 < t1 < t2
    assert tl.cue(0, 1.25) == 1.25
    assert tl.cue(0, "@missing", default=9) == 9
    assert tl.cue(0, "end") > t2


def test_elevenlabs_mocked():
    sp = mk(["Hi you.", "Bye."], voice={"voice_id": "abc"})
    text = sp.full_script
    starts = [i * 0.1 for i in range(len(text))]
    ends = [s + 0.1 for s in starts]
    # a tiny silent mp3 as the "audio"
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "s.mp3")
        subprocess.run(["ffmpeg", "-loglevel", "error", "-f", "lavfi", "-i", "anullsrc=r=44100:cl=mono", "-t",
                        "1.2", src], check=True)
        audio_b64 = base64.b64encode(open(src, "rb").read()).decode()
        seen = {}

        def fake_post(url, headers, body):
            seen.update(url=url, headers=headers, body=body)
            return {"audio_base64": audio_b64,
                    "alignment": {"characters": list(text), "character_start_times_seconds": starts,
                                  "character_end_times_seconds": ends}}

        out = os.path.join(d, "v.mp3")
        tl = timing.elevenlabs(sp, "KEY", out, _post=fake_post)
        assert os.path.getsize(out) > 0
    assert "/abc/with-timestamps" in seen["url"]
    assert seen["headers"]["xi-api-key"] == "KEY"
    assert seen["body"]["text"] == text
    assert [w.text for w in tl.words] == ["Hi", "you.", "Bye."]
    assert tl.words[2].start == pytest.approx(0.8)  # "Bye." starts at char 8


def test_alignment_length_mismatch_is_tolerated():
    text = "abc def"
    al = {"characters": list("abcdef"), "character_start_times_seconds": [0, 1, 2, 3, 4, 5],
          "character_end_times_seconds": [1, 2, 3, 4, 5, 6]}
    s, e = timing.char_times_from_alignment(text, al)
    assert len(s) == len(text) and s == sorted(s)


def test_invert_silences():
    sp = timing.invert_silences([(1.0, 1.5), (3.0, 3.4)], 5.0)
    assert sp == [(0.0, 1.0), (1.5, 3.0), (3.4, 5.0)]


DAY2_SCENES = [
    "Your bank makes more money from you when you're broke. Here's how.",
    "One: overdraft fees. Spend five dollars more than you have, and some banks still charge you up to thirty-five.",
    "Two: monthly fees. Keep a big balance, and your account is free. Keep a small one, and you pay every single month.",
    "Three: credit card minimums. Pay only the minimum, and a small balance can take years to clear, with interest added every month.",
    "Four: your savings. Your bank pays you almost nothing on it, then lends that same money out at much higher rates.",
    "The fix: turn off overdraft, pick a no-fee account, pay your card in full, and move your savings to a high-yield account. Which fee has hit you? Comment below.",
]
# scene starts I measured by hand for Day 2 (first word of each scene)
DAY2_TRUTH = [0.0, 4.30, 12.28, 20.49, 29.15, 37.24]


@pytest.mark.skipif(not os.path.exists(DAY2_MP3), reason="Day 2 voice file not available")
def test_audio_alignment_matches_hand_timing():
    sp = mk(DAY2_SCENES)
    tl = timing.from_audio(sp, DAY2_MP3)
    firsts = [ws[0].start for ws in tl.scene_words]
    for got, want in zip(firsts[1:], DAY2_TRUTH[1:]):
        assert abs(got - want) < 0.35, (firsts, DAY2_TRUTH)


DAY3 = ("/home/claude/day3/voice.mp3", [
    "Your cart says forty-two dollars. Free shipping starts at fifty. So you add a ten-dollar item… to save a five-dollar fee.",
    "One: the word \"free\" hits your brain harder than any discount. People will often spend more just to avoid a small fee.",
    "Two: that limit is set on purpose, usually just above what most people already spend.",
    "Three: shipping isn't really free. The cost is often built into the prices you're already paying.",
    "Four: the item you add to reach the limit usually wasn't on your list, and it's often something you'll barely use.",
    "The fix: compare the fee with the extra item. If shipping is five dollars and the extra item is ten, just pay the shipping. Or wait, and add it to an order you actually need. Have you ever added something just for free shipping? Comment below.",
], [0.0, 9.16, 17.83, 24.22, 30.77, 37.94])
DAY5 = ("/home/claude/day5/voice.mp3", [
    "You didn't want it… until you saw it four times. Here's how social media empties your wallet.",
    "One: the algorithm learns what you can't resist, then shows you more of it.",
    "Two: influencers make spending look normal. A new haul every week starts to feel like everyone's life.",
    "Three: \"shop now\" buttons remove every pause. From seeing it to buying it takes seconds.",
    "Four: comparison. You see everyone's highlights, and your normal life starts to feel like falling behind.",
    "The fix: unfollow accounts that make you want to buy, turn off shopping ads where you can, and wait a day before buying anything you saw online. What's the last thing social media sold you? Comment below.",
], [0.0, 7.41, 12.66, 20.20, 27.02, 34.33])


@pytest.mark.parametrize("case", [DAY3, DAY5], ids=["day3", "day5"])
def test_audio_alignment_other_days(case):
    mp3, scenes, truth = case
    if not os.path.exists(mp3):
        pytest.skip("voice file not available")
    tl = timing.from_audio(mk(scenes), mp3)
    firsts = [ws[0].start for ws in tl.scene_words]
    for got, want in zip(firsts[1:], truth[1:]):
        assert abs(got - want) < 0.35, (firsts, truth)
