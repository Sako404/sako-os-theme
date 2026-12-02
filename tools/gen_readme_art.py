#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Banners, social previews and screenshots for the README files.

    tools/gen_readme_art.py art OUT_DIR SHOT_OS SHOT_TERMINAL
    tools/gen_readme_art.py shot IN.png OUT.png WIDTH [X Y W H]

`art` draws, for SAKO OS Theme and SAKO Terminal Theme, a README banner
(1600x480, transparent rounded corners) and a GitHub social preview
(1280x640, opaque) from the approved artwork only: the SAKO logo
(assets/source/sako-logo.svg.in), the circuit wallpaper
(components/wallpapers/sako-circuit-16x9.svg.in) and the colours of
tokens/sako.toml. SHOT_OS and SHOT_TERMINAL are real screenshots (made
with `shot`) placed unchanged in the social previews. Nothing here draws
an application interface.

`shot` turns a raw screenshot of a test machine into a README image:
optional crop, resize to WIDTH, all metadata removed, 8-bit palette.
Take screenshots only from a test account on a test machine: no real
user, host or path names may be visible.

Needs rsvg-convert, ImageMagick (`magick`) and the Noto Sans font.
Outputs are licensed like their sources: images that show the logo are
LicenseRef-SAKO-Brand, screenshots CC-BY-SA-4.0 (assets/LICENSES.toml).
"""

from __future__ import annotations

import base64
import subprocess
import sys
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "engine"))

PROJECTS = {  # title, tagline, text scale in the social preview
    "os": ("OS Theme", "A consistent dark look for CachyOS and KDE Plasma 6", 0.8),
    "terminal": ("Terminal Theme", "Fish + Starship prompt for Linux terminals", 0.62),
}


def _tokens():
    from sako_theme import render, tokens
    t = tokens.load(REPO / "tokens" / "sako.toml")
    return t, (lambda path: render.render((REPO / path).read_text(encoding="utf-8"), t))


def _data_uri(data: bytes, mime: str) -> str:
    return f"data:{mime};base64," + base64.b64encode(data).decode("ascii")


def _logo_inner(svg: str) -> str:
    """The drawing of the logo without its <svg> wrapper and comments."""
    start = svg.index("<svg xmlns")
    body = svg[svg.index(">", start) + 1:svg.rindex("</svg>")]
    return body.replace("<title>SAKO</title>", "")


def _text_block(t, x: int, y: int, scale: float, title: str, tagline: list[str], logo: str) -> str:
    fg, cyan, slate = t.hex("fg.primary"), t.hex("brand.cyan"), t.hex("brand.slate")
    logo_h = 64 * scale
    parts = [f'<g transform="translate({x},{y}) scale({logo_h / 64:.4f})">{logo}</g>']
    ty = y + logo_h + 92 * scale
    parts.append(f'<text x="{x}" y="{ty:.1f}" font-family="Noto Sans" font-weight="700" '
                 f'font-size="{84 * scale:.1f}" fill="{fg}">{escape(title)}</text>')
    sy = ty + 58 * scale
    parts.append(f'<text x="{x}" y="{sy:.1f}" font-family="Noto Sans" font-weight="600" '
                 f'font-size="{30 * scale:.1f}" letter-spacing="{1.5 * scale:.1f}" fill="{cyan}">'
                 f'Build • Automate • Solve</text>')
    ly = sy + 50 * scale
    for line in tagline:
        parts.append(f'<text x="{x}" y="{ly:.1f}" font-family="Noto Sans" font-size="{26 * scale:.1f}" '
                     f'fill="{slate}">{escape(line)}</text>')
        ly += 36 * scale
    return "\n".join(parts)


def _render(svg: str, out: Path) -> None:
    with tempfile.TemporaryDirectory() as tmp:
        src = Path(tmp) / "art.svg"
        src.write_text(svg, encoding="utf-8")
        png = Path(tmp) / "art.png"
        subprocess.run(["rsvg-convert", "-o", str(png), str(src)], check=True)
        _magick(png, out, palette=False)  # smooth gradients: keep full colour


def _magick(src: Path, out: Path, extra: list[str] | None = None, palette: bool = True) -> None:
    fmt = ["-colors", "256", "-define", "png:compression-level=9", f"PNG8:{out}"] if palette else \
        ["-define", "png:compression-level=9", f"PNG24:{out}"]
    subprocess.run(["magick", str(src), *(extra or []), "-strip", "-define", "png:exclude-chunks=date,time",
                    *fmt], check=True)


def _png_size(path: Path) -> tuple[int, int]:
    data = path.read_bytes()[16:24]
    return int.from_bytes(data[:4], "big"), int.from_bytes(data[4:], "big")


def art(out_dir: Path, shots: dict[str, Path]) -> list[Path]:
    t, rendered = _tokens()
    bg, deep = t.hex("brand.background"), t.hex("brand.deep_blue")
    logo = _logo_inner(rendered("assets/source/sako-logo.svg.in"))
    wall = _data_uri(rendered("components/wallpapers/sako-circuit-16x9.svg.in").encode("utf-8"), "image/svg+xml")
    out_dir.mkdir(parents=True, exist_ok=True)
    written = []
    for key, (title, tagline, scale) in PROJECTS.items():
        # README banner
        w, h = 1600, 480
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
<defs>
  <clipPath id="r"><rect width="{w}" height="{h}" rx="28"/></clipPath>
  <linearGradient id="fade" x1="0" x2="1" y1="0" y2="0">
    <stop offset="0.30" stop-color="{bg}" stop-opacity="1"/>
    <stop offset="0.72" stop-color="{bg}" stop-opacity="0"/>
  </linearGradient>
</defs>
<g clip-path="url(#r)">
  <rect width="{w}" height="{h}" fill="{bg}"/>
  <image href="{wall}" x="0" y="-330" width="1600" height="900"/>
  <rect width="{w}" height="{h}" fill="url(#fade)"/>
  {_text_block(t, 96, 80, 1.0, title, [tagline], logo)}
</g>
</svg>'''
        path = out_dir / f"{key}-banner.png"
        _render(svg, path)
        written.append(path)
        # Social preview: text on the left, a real screenshot on the right
        w, h = 1280, 640
        shot = _data_uri(shots[key].read_bytes(), "image/png")
        iw, ih = _png_size(shots[key])
        sw, sx = 620, 604
        sh = round(sw * ih / iw)
        sy = (h - sh) // 2
        words = tagline.split(" ")
        half = (len(words) + 1) // 2
        lines = [" ".join(words[:half]), " ".join(words[half:])]
        svg = f'''<svg xmlns="http://www.w3.org/2000/svg" width="{w}" height="{h}" viewBox="0 0 {w} {h}">
<defs>
  <linearGradient id="fade" x1="0" x2="1" y1="0" y2="0">
    <stop offset="0.35" stop-color="{bg}" stop-opacity="1"/>
    <stop offset="0.75" stop-color="{bg}" stop-opacity="0.35"/>
  </linearGradient>
  <clipPath id="s"><rect x="{sx}" y="{sy}" width="{sw}" height="{sh}" rx="14"/></clipPath>
</defs>
<rect width="{w}" height="{h}" fill="{bg}"/>
<image href="{wall}" x="-60" y="-40" width="1400" height="788"/>
<rect width="{w}" height="{h}" fill="url(#fade)"/>
{_text_block(t, 64, 150, scale, title, lines, logo)}
<rect x="{sx - 4}" y="{sy - 4}" width="{sw + 8}" height="{sh + 8}" rx="18" fill="{deep}"/>
<image href="{shot}" x="{sx}" y="{sy}" width="{sw}" height="{sh}" clip-path="url(#s)"/>
</svg>'''
        path = out_dir / f"{key}-social-preview.png"
        _render(svg, path)
        written.append(path)
    return written


def shot(src: Path, out: Path, width: int, crop: list[int] | None) -> None:
    extra = []
    if crop:
        x, y, w, h = crop
        extra += ["-crop", f"{w}x{h}+{x}+{y}", "+repage"]
    extra += ["-resize", f"{width}x>"]
    _magick(src, out, extra)


def main(argv: list[str]) -> int:
    if len(argv) == 4 and argv[0] == "art":
        for p in art(Path(argv[1]), {"os": Path(argv[2]), "terminal": Path(argv[3])}):
            print(p)
        return 0
    if len(argv) in (4, 8) and argv[0] == "shot":
        shot(Path(argv[1]), Path(argv[2]), int(argv[3]), [int(v) for v in argv[4:]] or None)
        print(argv[2])
        return 0
    print(__doc__, file=sys.stderr)
    return 64


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
