from PIL import Image

from wcs import images, spec as specmod, timing, writer
from wcs.render import Composer
from tests.test_writer_daily import APPROVE, FakeGem, good_draft


def ill_draft():
    d = good_draft()
    d["title_text"] = "WHY $9.99 TRICKS YOUR BRAIN"
    for i, s in enumerate(d["scenes"]):
        s["image_prompt"] = f"a surprised young man in a blue hoodie looking at a price tag, scene {i}"
    return d


def fake_gen(prompt, seed):
    assert prompt.endswith(images.STYLE)
    return Image.new("RGB", images.SIZE, (seed % 255, 90, 160))


def test_writer_asks_for_pictures_and_checks_them():
    gem = FakeGem([good_draft(), ill_draft(), APPROVE])  # first answer lacks pictures/title
    raw, p = writer.write(gem, [], "x", style="illustrated", log=lambda m: None)
    assert "VISUAL STYLE FOR THIS VIDEO: ILLUSTRATED" in gem.prompts[0]
    assert "add title_text" in gem.prompts[1] and "add image_prompt" in gem.prompts[1]
    assert raw["style"] == "illustrated" and raw["meta"]["title_text"] == "WHY $9.99 TRICKS YOUR BRAIN"
    classic = FakeGem([good_draft(), APPROVE])
    raw2, _ = writer.write(classic, [], "y", log=lambda m: None)
    assert raw2["style"] == "classic" and "ILLUSTRATED" not in classic.prompts[0]


def test_pictures_are_made_and_rendered(tmp_path):
    p = writer.plan([])
    p["style"] = "illustrated"
    raw = writer.to_spec(ill_draft(), p, "ill")
    images.ensure(raw, str(tmp_path), gen=fake_gen, log=lambda m: None)
    assert all(s["image"].endswith(".jpg") for s in raw["scenes"])
    sp = specmod.load(raw)
    comp = Composer(sp, timing.estimate(sp))
    im = comp.frame(1.0)
    assert im.size == (1080, 1920)
    owners = {b[5] for b in comp.canvas_at(1.0)[0].text_boxes}
    assert "title" in owners  # the big title is on screen


def test_picture_failure_falls_back_to_classic(tmp_path):
    p = writer.plan([])
    p["style"] = "illustrated"
    raw = writer.to_spec(ill_draft(), p, "ill")

    def broken(prompt, seed):
        raise RuntimeError("model download failed")

    msgs = []
    images.ensure(raw, str(tmp_path), gen=broken, log=msgs.append)
    assert raw["style"] == "classic" and not any("image" in s for s in raw["scenes"])
    assert "classic style" in msgs[-1]
