"""Benchmark free local image generation (SD-Turbo on CPU) and save samples to samples/."""
import os
import sys
import time

import torch
from diffusers import AutoPipelineForText2Image

MODEL = os.environ.get("IMG_MODEL", "stabilityai/sd-turbo")
STYLE = os.environ.get("IMG_STYLE") or ("flat 2D cartoon illustration, centered composition, medium shot, bold "
         "clean outlines, expressive character, vibrant colors, simple background, high contrast, editorial "
         "explainer style, no text")
PROMPTS = [
    "a worried young man looking at a long shopping receipt in a supermarket aisle",
    "a giant bank building with a sly smiling face swallowing coins",
    "a woman cutting up a credit card with scissors, relieved expression",
    "a piggy bank on a table with a stack of bills, cozy kitchen",
    "a young man in a blue hoodie looking horrified at his phone screen",
    "a calendar on a wall with one day circled in red",
]
torch.set_num_threads(os.cpu_count() or 2)
t0 = time.time()
kw = {"variant": "fp16"} if "sdxl" in MODEL else {}
pipe = AutoPipelineForText2Image.from_pretrained(MODEL, torch_dtype=torch.float32, **kw)
pipe.set_progress_bar_config(disable=True)
print(f"load {time.time() - t0:.1f}s", flush=True)
os.makedirs("samples", exist_ok=True)
W, H = int(os.environ.get("IMG_W", 576)), int(os.environ.get("IMG_H", 1024))
for steps in [int(x) for x in os.environ.get("IMG_STEPS", "1,2").split(",")]:
    for i, p in enumerate(PROMPTS):
        t = time.time()
        img = pipe(prompt=f"{p}, {STYLE}", num_inference_steps=steps, guidance_scale=0.0,
                   width=W, height=H, generator=torch.Generator().manual_seed(i)).images[0]
        img.save(f"samples/{MODEL.split('/')[-1]}_s{steps}_{i}.jpg", quality=90)
        print(f"steps={steps} img{i} {time.time() - t:.1f}s", flush=True)
print(f"total {time.time() - t0:.1f}s")
