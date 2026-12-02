# SPDX-License-Identifier: AGPL-3.0-or-later
"""Render component templates from tokens into build/.

Build output never depends on the user's paths, so it can be shipped in a
release archive. Raster images are produced with rsvg-convert and cached by
the hash of the rendered SVG.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import tomllib
from pathlib import Path

from . import tokens as tokens_mod
from .manifest import Component
from .paths import Env
from .render import render


class BuildError(RuntimeError):
    pass


def local_logo(env: Env) -> Path | None:
    """Private-edition logo from ~/.config/sako-os-theme/local.toml, if set.

    The file is referenced in place and copied only into build/ (gitignored),
    never into the repository.
    """
    if not env.local_config.exists():
        return None
    with open(env.local_config, "rb") as fh:
        data = tomllib.load(fh)
    path = data.get("logo", {}).get("svg")
    if not path:
        return None
    p = Path(path).expanduser()
    if not p.is_file() or p.suffix != ".svg":
        raise BuildError(f"local.toml logo.svg is not an SVG file: {p}")
    return p


def _template_path(env: Env, comp: Component, template: str) -> Path:
    if template.startswith("assets:"):
        base, rel = env.repo / "assets", template.split(":", 1)[1]
    else:
        base, rel = comp.path, template
    path = (base / rel).resolve()
    if base.resolve() not in path.parents:
        raise BuildError(f"template escapes its directory: {template}")
    return path


def build_component(env: Env, comp: Component, tokens_path: Path | None = None) -> list[Path]:
    tokens_path = tokens_path or env.repo / "tokens" / "sako.toml"
    data = tokens_mod.load_data(tokens_path)
    logo = local_logo(env)
    written: list[Path] = []
    for r in comp.renders:
        tokens = tokens_mod.Tokens(data, r.variant)
        if r.role == "logo" and logo is not None:
            text = logo.read_text(encoding="utf-8")
        else:
            text = render(_template_path(env, comp, r.template).read_text(encoding="utf-8"), tokens)
        if r.layout == "splash-watermark":
            svg, size = splash_watermark(text, tokens)
            written += _rasterize(env, svg, r.output, [size])
        elif r.rasterize:
            written += _rasterize(env, text, r.output, r.rasterize)
        else:
            out = env.build_dir / r.output
            out.parent.mkdir(parents=True, exist_ok=True)
            out.write_text(text, encoding="utf-8")
            written.append(out)
    return written


_SVG_ROOT = re.compile(r"<svg\s[^>]*>")
_COMMENT = re.compile(r"<!--.*?-->", re.S)


def _svg_root(svg: str) -> str:
    """The root <svg ...> tag, ignoring comments (they may mention <svg>)."""
    m = _SVG_ROOT.search(_COMMENT.sub("", svg))
    if not m:
        raise BuildError("no <svg> root element")
    return m.group(0)
_VIEWBOX = re.compile(r'viewBox="\s*([-\d.]+)\s+([-\d.]+)\s+([\d.]+)\s+([\d.]+)\s*"')


def splash_geometry(logo_svg: str, tokens) -> dict[str, int]:
    """Shared Plymouth/KDE splash layout in px at scale 1 (see [splash] tokens).

    The progress line sits on the vertical centre of the screen, the logo
    `gap` px above it. Plymouth's two-step module places an image at
    (screen - size) * alignment, so a watermark canvas whose centre is the
    line's centre, drawn with alignment 0.5 like the line itself, keeps the
    gap exact on every resolution.
    """
    m = _VIEWBOX.search(_svg_root(logo_svg))
    if not m:
        raise BuildError("logo SVG needs a viewBox")
    vw, vh = float(m.group(3)), float(m.group(4))
    width = int(tokens.get("splash.logo_width"))
    height = round(width * vh / vw)
    gap, bar_h = int(tokens.get("splash.gap")), int(tokens.get("splash.bar_height"))
    return {"logo_width": width, "logo_height": height, "gap": gap, "bar_height": bar_h,
            "bar_width": int(tokens.get("splash.bar_width")),
            "canvas_width": width, "canvas_height": 2 * (height + gap) + bar_h}


def splash_watermark(logo_svg: str, tokens) -> tuple[str, tuple[int, int]]:
    """Wrap the logo in a transparent canvas: logo at the top, centred."""
    g = splash_geometry(logo_svg, tokens)
    root = _svg_root(logo_svg)
    inner_root = re.sub(r'\s(width|height|x|y)="[^"]*"', "", root)
    inner_root = inner_root.replace("<svg", f'<svg x="0" y="0" width="{g["logo_width"]}" '
                                            f'height="{g["logo_height"]}"', 1)
    inner = logo_svg.replace(root, inner_root, 1)
    cw, ch = g["canvas_width"], g["canvas_height"]
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" width="{cw}" height="{ch}" '
           f'viewBox="0 0 {cw} {ch}">\n{inner}\n</svg>\n')
    return svg, (cw, ch)


def _from_prebuilt(env: Env, rel: str, digest: str, out: Path, stamp: Path) -> bool:
    """Copy one raster file from the package's prebuilt output if it was
    rendered from exactly the same SVG (same digest)."""
    pre = env.prebuilt_dir
    if pre is None:
        return False
    src = pre / rel
    pre_stamp = pre / ".cache" / "stamps" / stamp.name
    try:
        if not (src.is_file() and not src.is_symlink() and pre_stamp.read_text() == digest):
            return False
    except OSError:
        return False
    out.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, out)
    stamp.write_text(digest)
    return True


def _rasterize(env: Env, svg: str, output: str, sizes) -> list[Path]:
    digest = hashlib.sha256(svg.encode()).hexdigest()
    cache = env.build_dir / ".cache"
    cache.mkdir(parents=True, exist_ok=True)
    src = cache / f"{digest}.svg"
    src.write_text(svg, encoding="utf-8")
    written = []
    if not (output.endswith(".png") or output.endswith(".jpg")):
        raise BuildError(f"raster output must be .png or .jpg: {output}")
    for w, h in sizes:
        out = env.build_dir / output.replace("{w}", str(w)).replace("{h}", str(h))
        stamp = cache / "stamps" / (out.relative_to(env.build_dir).as_posix().replace("/", "__") + ".src")
        stamp.parent.mkdir(parents=True, exist_ok=True)
        if out.exists() and stamp.exists() and stamp.read_text() == digest:
            written.append(out)
            continue
        if _from_prebuilt(env, out.relative_to(env.build_dir).as_posix(), digest, out, stamp):
            written.append(out)
            continue
        if not shutil.which("rsvg-convert"):
            raise BuildError("rsvg-convert is required to build raster assets (package: librsvg)")
        out.parent.mkdir(parents=True, exist_ok=True)
        png = out if out.suffix == ".png" else cache / f"{digest}-{w}x{h}.png"
        proc = subprocess.run(["rsvg-convert", "-w", str(w), "-h", str(h), "-o", str(png), str(src)],
                              capture_output=True, text=True)
        if proc.returncode != 0:
            raise BuildError(f"rsvg-convert failed for {out.name}: {proc.stderr.strip()}")
        if out.suffix == ".jpg":
            # JPEG keeps grain-dithered wallpapers small; 4:4:4 keeps thin
            # coloured lines free of chroma bleeding.
            if not shutil.which("magick"):
                raise BuildError("ImageMagick (magick) is required to build JPEG assets")
            proc = subprocess.run(["magick", str(png), "-quality", "92", "-sampling-factor", "4:4:4",
                                   "-strip", str(out)], capture_output=True, text=True)
            png.unlink(missing_ok=True)
            if proc.returncode != 0:
                raise BuildError(f"magick failed for {out.name}: {proc.stderr.strip()}")
        stamp.write_text(digest)
        written.append(out)
    return written
