# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read-only reports: audit (current appearance), doctor (diagnostics),
preview (what a component looks like, from its build output) and about.

Nothing here changes the desktop or the state directory. `preview` may build
the component into build/, like `plan` does.
"""

from __future__ import annotations

import importlib.util
import os
import shutil
import sys
import tomllib
from pathlib import Path

from . import __version__, contrast, detect, kconfig, terminal
from . import build as build_mod
from . import engine
from . import tokens as tokens_mod
from .paths import CLI_NAME, PathError

# Bumped when a JSON field is removed or changes meaning (adding fields is
# compatible). See docs/architecture/JSON_CONTRACT.md.
JSON_CONTRACT = 1

LICENSE = "AGPL-3.0-or-later (code); CC BY-SA 4.0 (wallpapers, artwork); LicenseRef-SAKO-Brand (logo, symbol, icon); see assets/LICENSES.toml"
HOMEPAGE = "https://github.com/Sako404/sako-os-theme"
# Release builds are published there; set False only for a build that is not.
HOMEPAGE_PUBLISHED = True
# Owner decision D2 (2026-12-02). Third-party material keeps its own notices
# (docs/LICENSING.md); this line covers the project's own work only.
COPYRIGHT = "© 2026 Marcin Sakowski (Sako404)"

# KDE appearance settings reported by `audit`: (area, file, group, key).
AUDIT_KEYS = [
    ("Colour scheme", "kdeglobals", ("General",), "ColorScheme"),
    ("Accent colour", "kdeglobals", ("General",), "AccentColor"),
    ("Global theme", "kdeglobals", ("KDE",), "LookAndFeelPackage"),
    ("Widget style", "kdeglobals", ("KDE",), "widgetStyle"),
    ("Icons", "kdeglobals", ("Icons",), "Theme"),
    ("UI font", "kdeglobals", ("General",), "font"),
    ("Fixed-width font", "kdeglobals", ("General",), "fixed"),
    ("Cursor theme", "kcminputrc", ("Mouse",), "cursorTheme"),
    ("Cursor size", "kcminputrc", ("Mouse",), "cursorSize"),
    ("Splash", "ksplashrc", ("KSplash",), "Theme"),
    ("Splash engine", "ksplashrc", ("KSplash",), "Engine"),
    ("Lock screen wallpaper", "kscreenlockerrc", ("Greeter", "Wallpaper", "org.kde.image", "General"), "Image"),
]

_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".svg"}


def about(ctx: engine.Context) -> dict:
    meta = tokens_mod.load_data(ctx.tokens_path).get("meta", {})
    return {
        "name": "SAKO Theme Manager",
        "project": meta.get("name", "SAKO OS Theme"),
        "slogan": meta.get("slogan"),
        "version": __version__,
        "tokens_version": meta.get("version"),
        "json_contract": JSON_CONTRACT,
        "license": LICENSE,
        "copyright": COPYRIGHT,
        "homepage": HOMEPAGE,
        "homepage_published": HOMEPAGE_PUBLISHED,
        "python": sys.version.split()[0],
        "components": {c.id: c.version for c in ctx.components.values()},
        # Where the program runs from; see paths.detect_mode.
        "mode": ctx.env.mode,
        "data_dir": str(ctx.env.repo),
        "build_dir": str(ctx.env.build_dir),
        "docs_dir": str(ctx.env.docs_dir),
        "terminal_repository": terminal.REPOSITORY,
        "assets": _asset_register(ctx.env.repo / "assets" / "LICENSES.toml"),
    }


def _asset_register(path: Path) -> list[dict]:
    """Artwork origin and licence from assets/LICENSES.toml (shown in About).
    Only entries for files this copy contains: the register also lists
    artwork kept in the private repository."""
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError):
        return []
    root = path.parent.parent
    present = [a for a in data.get("asset", [])
               if isinstance(a, dict) and a.get("path") and any(root.glob(a["path"]))]
    return [{"path": a["path"], "licence": a.get("licence", ""), "status": a.get("status", "")} for a in present]


# --------------------------------------------------------------------------
# audit


def _managed(ctx: engine.Context, extra: dict) -> dict[tuple, list[tuple[str, str | None]]]:
    """(file, group, key) -> [(component, desired value)] from the manifests."""
    result: dict[tuple, list] = {}
    for comp in ctx.components.values():
        pairs = [(s.ref, s.value) for s in comp.settings] + list(comp.verify_keys)
        for ref, raw in pairs:
            try:
                want = engine.desired_value(ctx, raw, extra)
            except engine.EngineError:
                want = None
            result.setdefault((ref.file, ref.group, ref.key), []).append((comp.id, want))
    return result


def audit(ctx: engine.Context) -> dict:
    env = ctx.env
    try:
        extra = engine._extra(ctx)
    except Exception:  # noqa: BLE001 - a missing font only affects the SAKO match
        extra = {}
    managed = _managed(ctx, extra)
    settings = []
    for area, file, group, key in AUDIT_KEYS:
        value = kconfig.read_effective(env, file, group, key)
        owners = managed.get((file, group, key), [])
        sako = [cid for cid, want in owners if want is not None and want == value]
        settings.append({"area": area, "file": file, "group": list(group), "key": key,
                         "value": value, "sako": sako})
    wallpapers = [{"desktop": d, **w, "sako": engine.SAKO_WALLPAPER_MARK in (w.get("image") or "")}
                  for d, w in sorted(engine._desktop_wallpapers(env).items())]
    return {
        "settings": settings,
        "desktop_wallpapers": wallpapers,
        "boot_splash": detect.plymouth_theme(),
        "display_manager": detect.display_manager(),
        "session_type": os.environ.get("XDG_SESSION_TYPE"),
    }


# --------------------------------------------------------------------------
# doctor


def _check(checks: list, cid: str, level: str, detail: str, hint: str | None = None) -> None:
    checks.append({"id": cid, "level": level, "detail": detail, "hint": hint})


def _qml_module(name: str) -> bool | None:
    """Whether a QML module is installed; None if the import path is unknown."""
    paths = [Path("/usr/lib/qt6/qml"), Path("/usr/lib64/qt6/qml")]
    paths += [Path(p) for p in os.environ.get("QML_IMPORT_PATH", "").split(":") if p]
    existing = [p for p in paths if p.is_dir()]
    if not existing:
        return None
    rel = Path(*name.split("."))
    return any((p / rel / "qmldir").exists() for p in existing)


def _terminal_checks(ctx: engine.Context, checks: list) -> None:
    t = terminal.status(ctx.env, ctx.tokens_path)
    if t["checkout"] is None and not t["installed"]:
        _check(checks, "terminal", "info", "SAKO Terminal Theme not found (optional, separate project)",
               f"get it from {terminal.REPOSITORY}; set [terminal_theme] path in local.toml for a checkout "
               "elsewhere")
        return
    if t["compatible"] is False:
        _check(checks, "terminal", "warn", t["compatibility"], "status only; update SAKO OS Theme")
    elif not t["installed"]:
        _check(checks, "terminal", "info", f"checkout v{t['checkout']['version']} found, not installed",
               "install it with its own installer: " + t["commands"]["install"])
    else:
        edited = [m["path"] for m in t["managed"] if m["state"] in ("edited", "missing")]
        level = "warn" if edited else "ok"
        detail = f"v{t['installed_version']} installed" + (f"; changed or missing: {', '.join(edited)}" if edited else "")
        hint = ("check with " + t["commands"]["verify"]) if edited else None
        if t["update_available"]:
            detail += f"; its folder has v{t['checkout']['version']}"
            hint = ("update with " + t["commands"]["update"]) if "update" in t["commands"] \
                else "install the newer version with " + t["commands"]["install"]
        _check(checks, "terminal", level, detail, hint)
    differ = [f"{b['token']} {b['os']} vs {b['terminal_key']} {b['terminal']}" for b in t["brand"] if not b["match"]]
    if t["brand"]:
        _check(checks, "terminal:brand", "warn" if differ else "ok",
               "; ".join(differ) if differ else f"{len(t['brand'])} shared brand values match tokens/sako.toml",
               "tokens/sako.toml is canonical for brand values; align config/theme.conf in the terminal theme "
               "(or the overrides in its local.conf)" if differ else None)
    for p in t["problems"]:
        _check(checks, "terminal:location", "warn", p, "fix [terminal_theme] path in local.toml")


def doctor(ctx: engine.Context) -> dict:
    env, checks = ctx.env, []
    _check(checks, "engine", "ok", f"sako-theme {__version__}, Python {sys.version.split()[0]}")

    results = contrast.check(tokens_mod.load_data(ctx.tokens_path))
    bad = [r for r in results if not r.ok]
    _check(checks, "contrast", "fail" if bad else "ok",
           f"{len(results) - len(bad)}/{len(results)} contrast pairs pass",
           "fix tokens/sako.toml; run 'sako-theme contrast'" if bad else None)

    session = os.environ.get("XDG_SESSION_TYPE")
    desktop = os.environ.get("XDG_CURRENT_DESKTOP") or ""
    if "KDE" not in desktop.split(":"):
        _check(checks, "session", "warn", f"desktop {desktop or 'unknown'}, session {session or 'unknown'}",
               "SAKO OS Theme targets KDE Plasma 6")
    else:
        _check(checks, "session", "ok" if session == "wayland" else "warn",
               f"KDE Plasma, {session or 'unknown'} session",
               None if session == "wayland" else "tested on Wayland only")

    plasma = detect.plasma_version()
    if plasma is None:
        _check(checks, "plasma", "warn", "Plasma version unknown (plasmashell not found)")
    else:
        old = detect.version_tuple(plasma) < (6, 0)
        _check(checks, "plasma", "fail" if old else "ok", f"Plasma {plasma}",
               "Plasma 6 is required" if old else None)

    for comp in sorted(ctx.components.values(), key=lambda c: c.id):
        if comp.scope != "user":
            continue
        p = engine.Plan([comp.id])
        engine._check_requirements(ctx, comp, p)
        if p.blockers:
            _check(checks, f"requires:{comp.id}", "warn", "; ".join(p.blockers),
                   "install the missing package with pacman; sako-theme never installs packages")

    stuck = engine.interrupted(env)
    _check(checks, "transactions", "fail" if stuck else "ok",
           f"interrupted: {', '.join(stuck)}" if stuck else "no interrupted transaction",
           "run 'sako-theme recover'" if stuck else None)
    busy = engine.lock_held(env)
    _check(checks, "lock", "warn" if busy else "ok",
           "another sako-theme run is in progress" if busy else "no run in progress")

    st = engine.status(ctx)
    drift = {c: e["drift"] for c, e in st["components"].items() if e.get("installed") and e.get("drift")}
    installed = [c for c, e in st["components"].items() if e.get("installed")]
    if drift:
        _check(checks, "drift", "warn", "; ".join(f"{c}: {len(d)} difference(s)" for c, d in drift.items()),
               "'sako-theme status' lists them; re-install or restore")
    else:
        _check(checks, "drift", "ok", f"{len(installed)} installed component(s) verified")

    if env.state_dir.exists():
        writable = os.access(env.state_dir, os.W_OK)
        _check(checks, "state", "ok" if writable else "fail", str(env.state_dir),
               None if writable else "the state directory must be writable by the user")
    else:
        _check(checks, "state", "ok", "no state yet (nothing installed)")

    if env.local_config.exists():
        try:
            build_mod.local_logo(env)
            _check(checks, "local", "ok", "private-edition local.toml is valid")
        except (build_mod.BuildError, tomllib.TOMLDecodeError, OSError) as exc:
            _check(checks, "local", "warn", f"local.toml: {exc}", "fix or remove it; the public edition is used meanwhile")

    # An installed copy ships prebuilt rasters (wallpapers, splash images);
    # the tools are then needed only for local changes (private logo, tokens).
    prebuilt = env.prebuilt_dir is not None
    for tool in ("rsvg-convert", "magick"):
        if shutil.which(tool) is None:
            _check(checks, f"build:{tool}", "info" if prebuilt else "warn", f"{tool} not found",
                   "not needed: the package ships prebuilt images; only to re-render them after local changes"
                   if prebuilt else "only needed to render wallpapers from source")

    _terminal_checks(ctx, checks)

    if "logout" in ctx.components:
        from . import logout
        installed = bool(st["components"].get("logout", {}).get("installed"))
        for cid, level, detail, hint in logout.doctor_checks(env, ctx.components["logout"], installed):
            _check(checks, cid, level, detail, hint)

    gui = importlib.util.find_spec("PySide6") is not None
    kirigami = _qml_module("org.kde.kirigami")
    _check(checks, "gui", "ok" if gui and kirigami else "warn",
           f"PySide6 {'found' if gui else 'missing'}, Kirigami "
           f"{'found' if kirigami else 'missing' if kirigami is False else 'unknown'}",
           None if gui and kirigami else "the GUI needs the packages pyside6 and kirigami; the CLI does not")

    ply = detect.plymouth_theme()
    _check(checks, "plymouth", "info", f"boot splash theme: {ply or 'unknown'}",
           f"system component; managed with 'sudo {CLI_NAME} system plymouth'")

    levels = [c["level"] for c in checks]
    overall = "fail" if "fail" in levels else "warn" if "warn" in levels else "ok"
    return {"ok": overall != "fail", "overall": overall, "checks": checks}


# --------------------------------------------------------------------------
# preview


def _colors_swatches(path: Path) -> list[dict]:
    """A few roles from a built .colors file (what Plasma will paint)."""
    parsed = kconfig.parse_text(path.read_text(encoding="utf-8"))
    roles = [("Window", ("Colors:Window",), "BackgroundNormal"),
             ("View", ("Colors:View",), "BackgroundNormal"),
             ("Text", ("Colors:View",), "ForegroundNormal"),
             ("Inactive text", ("Colors:View",), "ForegroundInactive"),
             ("Selection", ("Colors:Selection",), "BackgroundNormal"),
             ("Focus", ("Colors:View",), "DecorationFocus"),
             ("Link", ("Colors:View",), "ForegroundLink"),
             ("Negative", ("Colors:View",), "ForegroundNegative"),
             ("Positive", ("Colors:View",), "ForegroundPositive")]
    result = []
    for label, group, key in roles:
        value = parsed.get(group, {}).get(key)
        if value and value.count(",") == 2:
            r, g, b = (int(x) for x in value.split(","))
            result.append({"role": label, "hex": f"#{r:02X}{g:02X}{b:02X}"})
    return result


def preview(ctx: engine.Context, cid: str, do_build: bool = True) -> dict:
    if cid not in ctx.components:
        raise engine.EngineError(f"unknown component {cid!r}")
    comp = ctx.components[cid]
    if do_build:
        try:
            build_mod.build_component(ctx.env, comp, ctx.tokens_path)
        except build_mod.BuildError as exc:
            raise engine.EngineError(f"{cid}: build failed: {exc}") from None
    images, qml, swatches = [], [], []
    for r in comp.renders:
        outputs = ([r.output.format(w=w, h=h) for w, h in r.rasterize] if r.rasterize else [r.output])
        for out in outputs:
            path = ctx.env.build_dir / out
            if not path.exists():
                continue
            if path.suffix in _IMAGE_SUFFIXES:
                images.append({"path": str(path), "label": path.name})
            elif path.suffix == ".qml":
                qml.append(str(path))
            elif path.suffix == ".colors":
                swatches.append({"scheme": path.stem, "colors": _colors_swatches(path)})
    try:
        extra = engine._extra(ctx)
    except Exception:  # noqa: BLE001
        extra = {}
    settings = []
    for s in comp.settings:
        try:
            value = engine.desired_value(ctx, s.value, extra)
        except engine.EngineError as exc:
            value = f"(unavailable: {exc})"
        settings.append({"key": s.ref.label(), "value": value})
    actions = [" ".join([a.tool, *a.args]) for a in comp.actions]
    deps = {}
    for dep in comp.depends_on:
        try:
            deps[dep] = preview(ctx, dep, do_build)["images"]
        except (engine.EngineError, PathError):
            deps[dep] = []
    return {"id": cid, "name": comp.name, "description": comp.description, "scope": comp.scope,
            "notes": list(comp.notes), "images": images, "qml": qml, "swatches": swatches,
            "settings": settings, "actions": actions, "dependency_images": deps,
            "build_dir": str(ctx.env.build_dir)}
