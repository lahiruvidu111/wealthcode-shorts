"""Scene pictures for the illustrated style, made for free on the runner's CPU.

Model: Stability AI's open SDXL-Turbo (Stability AI Community License: free incl. commercial use under
$1M yearly revenue), run with Hugging Face diffusers on CPU, 2 steps - about 1.5 minutes per 576x1024
picture on a public repo's GitHub runner (4 CPUs, 16 GB). The writer gives every scene a short, single-subject `image_prompt`; a fixed style suffix
keeps the whole video in one look. If generation fails, the video falls back to the classic style.
"""
from __future__ import annotations

import os
import time
import zlib

MODEL = os.environ.get("IMG_MODEL", "stabilityai/sdxl-turbo")
STEPS = int(os.environ.get("IMG_STEPS", "2"))
SIZE = (576, 1024)  # 9:16, upscaled to 1080x1920 by the renderer
STYLE = ("flat 2D cartoon illustration, medium shot, subject in the lower two thirds of the frame with plain "
         "empty space at the top, whole head visible, bold clean outlines, expressive character, vibrant colors, "
         "simple background, high contrast, editorial explainer style, no text")
_PIPE = {}


def _sd_turbo(prompt, seed, size=SIZE, steps=None):
    import torch
    from diffusers import AutoPipelineForText2Image
    if "p" not in _PIPE:
        torch.set_num_threads(os.cpu_count() or 2)
        kw = {"variant": "fp16"} if "sdxl" in MODEL else {}  # fp16 files (smaller download), run in fp32
        pipe = AutoPipelineForText2Image.from_pretrained(MODEL, torch_dtype=torch.float32, **kw)
        pipe.set_progress_bar_config(disable=True)
        _PIPE["p"] = pipe
    return _PIPE["p"](prompt=prompt, num_inference_steps=steps or STEPS, guidance_scale=0.0, width=size[0],
                      height=size[1], generator=torch.Generator().manual_seed(seed)).images[0]


def full_prompt(p):
    p = " ".join((p or "").split()).rstrip(". ")
    return f"{p}, {STYLE}"


def generate_all(raw, outdir, gen=None, log=print):
    """Make a picture for every scene that has an image_prompt; sets scene['image']. Returns count."""
    gen = gen or _sd_turbo
    os.makedirs(outdir, exist_ok=True)
    n = 0
    base = zlib.crc32(str(raw.get("id", "")).encode()) % 10_000
    for i, sc in enumerate(raw.get("scenes") or []):
        prompt = sc.get("image_prompt")
        if not prompt:
            continue
        path = os.path.join(outdir, f"img_{i:02d}.jpg")
        t = time.time()
        img = gen(full_prompt(prompt), base + i)
        img.convert("RGB").save(path, quality=92)
        sc["image"] = path
        n += 1
        log(f"picture {i + 1}: {time.time() - t:.0f}s - {prompt[:70]}")
    return n


def ensure(raw, outdir, gen=None, log=print):
    """Pictures for an illustrated spec; on any failure switch the spec to the classic style."""
    if raw.get("style") != "illustrated":
        return raw
    try:
        if generate_all(raw, outdir, gen, log) == 0:
            raise RuntimeError("no image prompts in the script")
    except Exception as e:  # noqa: BLE001 - a video in the old style beats no video
        log(f"pictures failed ({type(e).__name__}: {e}) - using the classic style for this video")
        raw["style"] = "classic"
        for sc in raw.get("scenes") or []:
            sc.pop("image", None)
    return raw
