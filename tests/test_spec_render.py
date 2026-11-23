import glob
import os

import pytest

from wcs import qa, spec as specmod, timing
from wcs.canvas import THEMES
from wcs.render import Composer
from wcs.scenes import REGISTRY

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def test_bad_specs_rejected():
    with pytest.raises(specmod.SpecError):
        specmod.load({"id": "x", "scenes": [{"type": "nope", "say": "hi"}]})
    with pytest.raises(specmod.SpecError):
        specmod.load({"id": "x", "scenes": [{"type": "cta", "say": ""}]})
    with pytest.raises(specmod.SpecError):
        specmod.load({"id": "x", "theme": "neon", "scenes": [{"type": "cta", "say": "hi"}]})


@pytest.mark.parametrize("path", sorted(glob.glob(os.path.join(ROOT, "specs", "*.json"))))
def test_example_specs_have_no_qa_errors(path):
    sp = specmod.load(path)
    comp = Composer(sp, timing.estimate(sp))
    issues = qa.check(comp, step=1.0)
    assert not [i for i in issues if i["level"] == "error"], issues


SAMPLE_PARAMS = {
    "story_text": {"lines": [{"text": "A line"}, {"text": "Another", "tone": "accent"}]},
    "big_number": {"value": 67066, "prefix": "$", "label_top": "Top", "label_bottom": "Bottom"},
    "versus": {"left": {"label": "A", "value": "$5"}, "right": {"label": "B", "value": "$10"},
               "highlight": "left", "verdict": {"text": "Pay the $5"}},
    "checklist": {"items": [{"text": "One"}, {"text": "Two"}, {"text": "Three"}]},
    "line_chart": {"series": [{"label": "Paid", "tone": "bad", "kind": "linear", "monthly": 45},
                              {"label": "Invested", "tone": "good", "kind": "compound", "monthly": 45,
                               "rate": 0.08}], "note": "Assumes 8%"},
    "bar_chart": {"bars": [{"label": "$20", "value": 3}, {"label": "$40", "value": 8}, {"label": "$60", "value": 2}],
                  "highlight": 1, "threshold": {"value": 6, "label": "Free at $50"}},
    "statement": {"rows": [{"name": "Rent", "amount": "-$900"}, {"name": "App", "amount": "-$9.99"}],
                  "highlight": 1, "total": {"amount": "-$909.99"}},
    "tile_grid": {"count": 12, "cols": 4, "labels": list("JFMAMJJASOND"), "tile_text": "$45",
                  "per_tile": 45, "counter": {"label": "Spent"}, "total": {"text": "$540 a year"}},
    "progress": {"from": 42, "to": 52, "target": 50, "need_fmt": "Add {need} for free shipping",
                 "done_text": "Unlocked!"},
    "flow": {"from": {"label": "You", "icon": "wallet"}, "to": {"label": "Bank", "icon": "bank"},
             "counter": {"to": 35, "label": "Fees"}},
    "phone_feed": {"posts": 4, "counter_fmt": "x{n}", "side_text": {"text": "Seen 4 times"}},
    "talk": {"bubble": "I deserve it...", "mood": "happy", "thought": True},
    "cta": {"line1": "Which one", "line2": "got you?"},
}


@pytest.mark.parametrize("theme", sorted(THEMES))
def test_every_scene_type_renders_in_every_theme(theme):
    assert set(SAMPLE_PARAMS) == set(REGISTRY), "add sample params for new scene types"
    scenes = [{"type": k, "say": f"Scene about {k} with a few words here.", "params": v,
               "headline": "A headline" if k in ("versus", "checklist") else None}
              for k, v in SAMPLE_PARAMS.items()]
    sp = specmod.load({"id": "all", "theme": theme, "scenes": scenes})
    comp = Composer(sp, timing.estimate(sp))
    issues = qa.check(comp, step=0.7)
    errors = [i for i in issues if i["level"] == "error"]
    assert not errors, errors
    im = comp.frame(comp.tl.duration - 0.1)
    assert im.size == (1080, 1920)
