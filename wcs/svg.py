"""SVG -> RGBA picture. cairosvg where the cairo library exists (Linux, GitHub); resvg (one self-contained wheel) where it
doesn't (Windows). Both draw the same flags and emoji."""
from __future__ import annotations

import io

_ENGINE = {}


def engine():
    """'cairo', 'resvg' or None (nothing can draw SVG here)."""
    if "e" not in _ENGINE:
        _ENGINE["e"] = None
        try:
            import cairosvg  # noqa: F401 - raises OSError on Windows without the cairo DLL
            _ENGINE["e"] = "cairo"
        except Exception:  # noqa: BLE001
            try:
                import resvg_py  # noqa: F401
                _ENGINE["e"] = "resvg"
            except Exception:  # noqa: BLE001
                pass
    return _ENGINE["e"]


def rasterize(width, height, svg=None, path=None):
    """An RGBA image of exactly width x height."""
    from PIL import Image
    e = engine()
    if e == "cairo":
        import cairosvg
        src = {"url": path} if path else {"bytestring": svg.encode()}
        png = cairosvg.svg2png(output_width=width, output_height=height, **src)
    elif e == "resvg":
        import resvg_py
        if path:
            with open(path, encoding="utf-8") as f:
                svg = f.read()
        png = bytes(resvg_py.svg_to_bytes(svg_string=svg, width=width, height=height, skip_system_fonts=True))
    else:
        raise RuntimeError("no SVG renderer: pip install resvg_py")
    im = Image.open(io.BytesIO(png)).convert("RGBA")
    return im if im.size == (width, height) else im.resize((width, height), Image.LANCZOS)
