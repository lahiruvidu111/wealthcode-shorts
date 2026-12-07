"""Video spec: the single JSON file that describes one Short.

Minimal example:
{
  "id": "d07_price_99",
  "theme": "paper",
  "scenes": [
    {"type": "big_number", "say": "Your brain reads nine ninety-nine as nine dollars.",
     "params": {"value": 9.99, "prefix": "$", "decimals": 2}}
  ]
}

The narration of the whole video is the scenes' "say" texts joined with single
spaces (see full_script). Each scene starts when its first word is spoken.
"""
from __future__ import annotations

import json
from dataclasses import dataclass, field

from .canvas import THEMES


class SpecError(ValueError):
    pass


@dataclass
class Scene:
    type: str
    say: str
    params: dict = field(default_factory=dict)
    headline: str | None = None
    tag: str | None = None
    overlays: list = field(default_factory=list)
    character: dict | None = None
    brand: bool = True
    image: str | None = None  # illustrated style: path of this scene's picture
    emoji: str | None = None  # emoji / hybrid styles: the scene's picture as one emoji


@dataclass
class Spec:
    id: str
    theme: str
    scenes: list
    meta: dict = field(default_factory=dict)
    voice: dict = field(default_factory=dict)
    publish: dict = field(default_factory=dict)
    emphasis: list = field(default_factory=list)
    tail: float = 0.6  # seconds of hold after the last word
    style: str = "classic"  # classic (drawn), hybrid (drawn + bright colour + emoji), illustrated, emoji

    @property
    def full_script(self) -> str:
        return " ".join(s.say.strip() for s in self.scenes)

    def scene_char_ranges(self):
        """(start, end) char offsets of each scene inside full_script."""
        out, pos = [], 0
        for i, s in enumerate(self.scenes):
            txt = s.say.strip()
            out.append((pos, pos + len(txt)))
            pos += len(txt) + 1  # the joining space
        return out


def load(path_or_dict) -> Spec:
    from .scenes import REGISTRY  # late import to avoid cycles

    raw = path_or_dict
    if not isinstance(raw, dict):
        with open(path_or_dict, encoding="utf-8") as f:
            raw = json.load(f)
    for k in ("id", "scenes"):
        if k not in raw:
            raise SpecError(f"spec missing '{k}'")
    theme = raw.get("theme", "navy_gold")
    if theme not in THEMES:
        raise SpecError(f"unknown theme '{theme}', choose from {sorted(THEMES)}")
    scenes = []
    for i, s in enumerate(raw["scenes"]):
        t = s.get("type")
        if t not in REGISTRY:
            raise SpecError(f"scene {i}: unknown type '{t}', choose from {sorted(REGISTRY)}")
        say = (s.get("say") or "").strip()
        if not say:
            raise SpecError(f"scene {i}: 'say' (narration) is required")
        scenes.append(Scene(type=t, say=say, params=s.get("params", {}), headline=s.get("headline"),
                            tag=s.get("tag"), overlays=s.get("overlays", []), character=s.get("character"),
                            brand=s.get("brand", i > 0), image=s.get("image"), emoji=s.get("emoji")))
    if not scenes:
        raise SpecError("spec has no scenes")
    return Spec(id=raw["id"], theme=theme, scenes=scenes, meta=raw.get("meta", {}), voice=raw.get("voice", {}),
                publish=raw.get("publish", {}), emphasis=[e.lower() for e in raw.get("emphasis", [])],
                tail=float(raw.get("tail", 0.6)), style=raw.get("style", "classic"))
