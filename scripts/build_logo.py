"""Build the MemoryForge logo SVGs. Wordmark glyphs come from Fraunces 600 as paths.

Run: uv run --with fonttools --with brotli python scripts/build_logo.py
PNG exports and favicon.ico are rendered from logo-mark.svg (any SVG rasterizer).
"""

import re
from pathlib import Path

from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "assets"
STATIC = ROOT / "src" / "memoryforge" / "static"
ACCENT, TILE = "#ff7a1a", "#14161b"

# Mark on a 32-unit grid: ring = durable memory, spark in its gap = the forge,
# core dot = one fact.
MARK_INNER = (
    f'<path d="M23.19 14.6A8.4 8.4 0 1 1 17.8 9.21" fill="none" stroke="{ACCENT}" stroke-width="2.4" stroke-linecap="round"/>'
    f'<path d="M22.8 6.5 23.6 8.6 25.7 9.4 23.6 10.2 22.8 12.3 22 10.2 19.9 9.4 22 8.6Z" fill="{ACCENT}"/>'
    f'<circle cx="15.2" cy="17.2" r="2.7" fill="{ACCENT}"/>'
)
TILE_RECT = f'<rect width="32" height="32" rx="8" fill="{TILE}"/>'


def mark(size=None, tile=True):
    dims = f' width="{size}" height="{size}"' if size else ""
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 32 32"{dims} role="img" aria-label="MemoryForge">'
        f"{TILE_RECT if tile else ''}{MARK_INNER}</svg>\n"
    )


def wordmark_paths(text, font_path, height):
    font = TTFont(font_path)
    glyphs = font.getGlyphSet()
    cmap = font.getBestCmap()
    upm = font["head"].unitsPerEm
    ascent = font["hhea"].ascent
    scale = height / upm
    x = 0.0
    parts = []
    for ch in text:
        name = cmap[ord(ch)]
        pen = SVGPathPen(glyphs)
        # Flip y and move the baseline down to the ascent.
        tp = TransformPen(pen, (scale, 0, 0, -scale, x, ascent * scale))
        glyphs[name].draw(tp)
        parts.append(pen.getCommands())
        x += glyphs[name].width * scale
    d = re.sub(r"-?\d+\.\d+", lambda m: f"{float(m.group()):.1f}".rstrip("0").rstrip("."), " ".join(parts))
    return d, x, ascent * scale


def lockup(text_color, path):
    d, width, baseline = wordmark_paths("MemoryForge", STATIC / "fonts" / "fraunces-600.woff2", 30)
    # mark 48 tall, wordmark baseline aligned to visual centre
    gap = 14
    total_w = 48 + gap + width
    svg = (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {total_w:.1f} 48" width="{total_w * 2:.0f}" height="96" role="img" aria-label="MemoryForge">'
        f'<g transform="scale(1.5)">{TILE_RECT}{MARK_INNER}</g>'
        f'<g transform="translate({48 + gap} {24 - baseline * 0.62:.2f})"><path d="{d}" fill="{text_color}"/></g>'
        "</svg>\n"
    )
    Path(path).write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    for target in (OUT / "logo-mark.svg", STATIC / "logo-mark.svg", STATIC / "favicon.svg"):
        target.write_text(mark(), encoding="utf-8")
    lockup("#f4f6fb", OUT / "logo-dark.svg")  # for dark backgrounds
    lockup("#14161b", OUT / "logo-light.svg")  # for light backgrounds
    print("ok")
