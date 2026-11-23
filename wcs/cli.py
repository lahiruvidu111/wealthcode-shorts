"""Command line.

  python -m wcs render specs/d07.json --estimate            # silent preview
  python -m wcs render specs/d07.json --audio voice.mp3     # your own voiceover
  python -m wcs render specs/d07.json --elevenlabs          # generate voice (needs ELEVENLABS_API_KEY)
  python -m wcs check  specs/d07.json                       # validate + QA only, no video
"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time

from . import qa, spec as specmod, timing
from .render import Composer, render_video

DISCLAIMER = "Not financial advice. For educational purposes only."


def build_meta(sp):
    m = dict(sp.meta)
    desc = m.get("description", "")
    if DISCLAIMER.lower() not in desc.lower():
        desc = (desc.rstrip() + "\n\n" + DISCLAIMER).strip()
    m["description"] = desc
    tags = m.get("tags", [])
    m["tags"] = tags
    m["tags_chars"] = sum(len(t) for t in tags) + max(0, len(tags) - 1)
    if m["tags_chars"] > 480:
        print(f"WARNING: tags use {m['tags_chars']} chars (YouTube limit 500)", file=sys.stderr)
    if len(m.get("title", "")) > 100:
        print("WARNING: title longer than 100 chars", file=sys.stderr)
    m["publish"] = sp.publish
    return m


def get_timeline(sp, args, outdir):
    if args.elevenlabs:
        key = os.environ.get("ELEVENLABS_API_KEY")
        if not key:
            sys.exit("ELEVENLABS_API_KEY is not set")
        mp3 = os.path.join(outdir, "voice.mp3")
        return timing.elevenlabs(sp, key, mp3), mp3
    if args.audio:
        return timing.from_audio(sp, args.audio), args.audio
    return timing.estimate(sp), None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="wcs")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("render", "check"):
        p = sub.add_parser(name)
        p.add_argument("spec")
        g = p.add_mutually_exclusive_group()
        g.add_argument("--audio", help="existing voiceover mp3/wav")
        g.add_argument("--elevenlabs", action="store_true", help="generate voice via ElevenLabs API")
        g.add_argument("--estimate", action="store_true", help="no audio, estimated timing (default)")
        p.add_argument("--out", default="out")
        p.add_argument("--workers", type=int, default=max(1, (os.cpu_count() or 2)))
        p.add_argument("--strict", action="store_true", help="exit non-zero on QA warnings too")
    args = ap.parse_args(argv)

    sp = specmod.load(args.spec)
    outdir = os.path.join(args.out, sp.id)
    os.makedirs(outdir, exist_ok=True)
    t0 = time.time()
    tl, audio = get_timeline(sp, args, outdir)
    with open(os.path.join(outdir, "timeline.json"), "w") as f:
        json.dump(tl.to_json(), f, indent=1)
    comp = Composer(sp, tl)

    issues = qa.check(comp)
    with open(os.path.join(outdir, "qa.json"), "w") as f:
        json.dump(issues, f, indent=1)
    qa.contact_sheet(comp, os.path.join(outdir, "sheet.jpg"))
    with open(os.path.join(outdir, "meta.json"), "w") as f:
        json.dump(build_meta(sp), f, indent=1, ensure_ascii=False)

    errs = [i for i in issues if i["level"] == "error"]
    warns = [i for i in issues if i["level"] == "warning"]
    print(f"timing: {tl.source}, duration {tl.duration:.2f}s, scenes {len(sp.scenes)}")
    print(f"QA: {len(errs)} errors, {len(warns)} warnings")
    for i in issues[:20]:
        print(f"  [{i['level']}] scene {i['scene']} t={i['t']}s {i['issue']}: {i['text']}")

    if args.cmd == "render":
        if errs:
            sys.exit("QA errors found - fix the spec before rendering (see qa.json / sheet.jpg)")
        if args.strict and warns:
            sys.exit("QA warnings found and --strict is set")
        out = render_video(sp, tl, os.path.join(outdir, "video.mp4"), audio=audio, workers=args.workers)
        print(f"rendered {out} in {time.time() - t0:.0f}s")
    return 0
