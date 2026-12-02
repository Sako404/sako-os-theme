# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unit tests: tokens, contrast contract, rendering, manifests, KDE config parsing, paths."""

import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from sako_theme import contrast, kconfig, manifest, render, tokens  # noqa: E402
from sako_theme.paths import Env, PathError  # noqa: E402

TOKENS = ROOT / "tokens" / "sako.toml"


class TokensTest(unittest.TestCase):
    def test_resolves_references(self):
        t = tokens.load(TOKENS)
        self.assertEqual(t.hex("surface.base"), t.hex("brand.background"))
        self.assertEqual(t.hex("state.focus"), "#00A6C8")
        self.assertEqual(t.rgb("brand.cyan"), (0, 166, 200))

    def test_variant_overrides_and_inherits(self):
        hc = tokens.load(TOKENS, "high_contrast")
        self.assertEqual(hc.hex("fg.primary"), "#FFFFFF")
        self.assertEqual(hc.get("meta.scheme_id"), "SAKO-HighContrast")
        self.assertEqual(hc.hex("brand.cyan"), "#00A6C8")

    def test_cycle_and_unknown_reference(self):
        with self.assertRaises(tokens.TokenError):
            tokens.Tokens({"brand": {"a": "{brand.b}", "b": "{brand.a}"}})
        with self.assertRaises(tokens.TokenError):
            tokens.Tokens({"brand": {"a": "{brand.nope}"}})
        with self.assertRaises(tokens.TokenError):
            tokens.Tokens({"brand": {"a": "#000000"}, "variant": {"x": {"brand.zzz": "#000000"}}}, "x")

    def test_rejects_non_hex(self):
        t = tokens.Tokens({"brand": {"a": "blue"}})
        with self.assertRaises(tokens.TokenError):
            t.hex("brand.a")


class ContrastTest(unittest.TestCase):
    def test_reference_values(self):
        self.assertAlmostEqual(contrast.ratio((255, 255, 255), (0, 0, 0)), 21.0, places=2)
        self.assertAlmostEqual(contrast.ratio((0, 166, 200), (11, 17, 24)), 6.58, places=2)

    def test_contract_holds_in_every_variant(self):
        results = contrast.check(tokens.load_data(TOKENS))
        failures = [f"{r.variant}: {r.fg} on {r.bg} = {r.ratio:.2f} ({r.role})" for r in results if not r.ok]
        self.assertEqual(failures, [])
        variants = {r.variant for r in results}
        self.assertEqual(variants, {"default", "high_contrast"})

    def test_audit_finding_is_encoded(self):
        # The original problem from the audit must stay a forbidden pair.
        results = contrast.check(tokens.load_data(TOKENS))
        forbidden = [r for r in results if r.minimum is None]
        self.assertTrue(any(r.fg == "brand.deep_blue" for r in forbidden))


class RenderTest(unittest.TestCase):
    def test_formats(self):
        t = tokens.load(TOKENS)
        self.assertEqual(render.render("@@rgb:brand.cyan@@ @@hex:brand.cyan@@", t), "0,166,200 #00A6C8")
        self.assertEqual(render.render("@@ply:brand.cyan@@", t), "0x00A6C8")
        self.assertEqual(render.render("@@meta.slogan@@", t), "Build • Automate • Solve")
        self.assertEqual(render.render("@@path.x@@", t, {"path.x": "/p"}), "/p")

    def test_unknown_and_leftover_placeholders_fail(self):
        t = tokens.load(TOKENS)
        with self.assertRaises(tokens.TokenError):
            render.render("@@brand.nope@@", t)
        with self.assertRaises(tokens.TokenError):
            render.render("@@BAD@@", t)

    def test_every_template_renders(self):
        data = tokens.load_data(TOKENS)
        comps = manifest.discover()
        for comp in comps.values():
            for r in comp.renders:
                if r.template.startswith("assets:"):
                    path = ROOT / "assets" / r.template.split(":", 1)[1]
                else:
                    path = comp.path / r.template
                render.render(path.read_text(), tokens.Tokens(data, r.variant))


class ManifestTest(unittest.TestCase):
    def _write(self, body: str, cid: str = "x") -> Path:
        d = Path(tempfile.mkdtemp()) / cid
        d.mkdir()
        (d / "component.toml").write_text(textwrap.dedent(body))
        return d / "component.toml"

    BASE = 'id = "x"\nname = "x"\ndescription = "x"\nscope = "user"\nversion = "0"\n'

    def test_repository_manifests_are_valid(self):
        comps = manifest.discover()
        self.assertEqual(set(comps), {"colors", "cursor", "fonts", "wallpapers", "lockscreen", "splash",
                                      "plymouth", "login", "logout"})
        for cid in ("plymouth", "login"):
            self.assertEqual(comps[cid].scope, "system")
            self.assertEqual(comps[cid].helper, cid)
        self.assertEqual(manifest.order(comps, ["lockscreen"]), ["wallpapers", "lockscreen"])

    def test_rejects_unknown_tool(self):
        p = self._write(self.BASE + '[[action]]\ntool = "bash"\nargs = ["-c", "rm -rf ~"]\n')
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(p)

    def test_rejects_shell_metacharacters_in_args(self):
        p = self._write(self.BASE + '[[action]]\ntool = "plasma-apply-colorscheme"\nargs = ["SAKO; rm -rf ~"]\n')
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(p)

    def test_rejects_wrong_arity(self):
        p = self._write(self.BASE + '[[action]]\ntool = "plasma-apply-colorscheme"\nargs = ["A", "B"]\n')
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(p)

    def test_rejects_unknown_fields_and_system_scope(self):
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(self._write(self.BASE + 'run = "anything"\n'))
        system = self.BASE.replace('"user"', '"system"')
        # A system component needs a known privileged helper ...
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(self._write(system))
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(self._write(system + '[system]\nhelper = "grub"\n'))
        ok = manifest.parse(self._write(system + '[system]\nhelper = "plymouth"\n'))
        self.assertEqual(ok.helper, "plymouth")
        # ... and may not describe user-level changes.
        for extra in ('[[asset]]\nsrc = "build:x"\ndest = "data:x"\n',
                      '[[setting]]\nfile = "f"\ngroup = ["g"]\nkey = "k"\nvalue = "v"\n',
                      'optional = true\n', 'depends_on = ["colors"]\n'):
            with self.assertRaises(manifest.ManifestError):
                manifest.parse(self._write(system + extra + '[system]\nhelper = "plymouth"\n'))
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(self._write(self.BASE + '[system]\nhelper = "plymouth"\n'))

    def test_rejects_bad_asset_prefixes(self):
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(self._write(self.BASE + '[[asset]]\nsrc = "/etc/passwd"\ndest = "data:x"\n'))
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(self._write(self.BASE + '[[asset]]\nsrc = "build:x"\ndest = "/usr/share/x"\n'))

    def test_rejects_template_escape(self):
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(self._write(self.BASE + '[[render]]\ntemplate = "../../etc/passwd"\noutput = "x"\n'))
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(self._write(self.BASE + '[[render]]\ntemplate = "t"\noutput = "../x"\n'))

    def test_dependency_cycle(self):
        d = Path(tempfile.mkdtemp())
        for a, b in (("a", "b"), ("b", "a")):
            (d / a).mkdir()
            (d / a / "component.toml").write_text(self.BASE.replace('"x"', f'"{a}"') + f'depends_on = ["{b}"]\n')
        with self.assertRaises(manifest.ManifestError):
            manifest.discover(d)


class KConfigParseTest(unittest.TestCase):
    def test_nested_groups_escapes_and_flags(self):
        text = textwrap.dedent("""\
            # comment
            [General]
            ColorScheme=SAKO
            Path[$e]=$HOME/x
            Spaces=\\sleading
            Back=a\\\\b
            [Containments][1][Wallpaper][org.kde.image][General]
            Image=file:///x.jpg
            [Colors:Header][Inactive]
            BackgroundNormal=1,2,3
            """)
        data = kconfig.parse_text(text)
        self.assertEqual(data[("General",)]["ColorScheme"], "SAKO")
        self.assertEqual(data[("General",)]["Path"], "$HOME/x")
        self.assertEqual(data[("General",)]["Spaces"], " leading")
        self.assertEqual(data[("General",)]["Back"], "a\\b")
        self.assertEqual(data[("Containments", "1", "Wallpaper", "org.kde.image", "General")]["Image"], "file:///x.jpg")
        self.assertEqual(data[("Colors:Header", "Inactive")]["BackgroundNormal"], "1,2,3")

    def test_invalid_file_names(self):
        env = Env.from_environ({"HOME": "/tmp/nowhere"})
        for bad in ("../kdeglobals", "a/b", ""):
            with self.assertRaises(kconfig.KConfigError):
                kconfig.config_path(env, bad)


class PathsTest(unittest.TestCase):
    def test_destinations_cannot_escape(self):
        env = Env.from_environ({"HOME": tempfile.mkdtemp()})
        self.assertEqual(env.resolve("data:color-schemes/X.colors"), env.data_home / "color-schemes/X.colors")
        for bad in ("data:../../etc/passwd", "data:/etc/passwd", "home:x", "data:", "config:a/../../b"):
            with self.assertRaises(PathError):
                env.resolve(bad)

    def test_installed_mode_never_writes_next_to_the_program(self):
        from sako_theme.paths import detect_mode
        home = Path(tempfile.mkdtemp())
        root = home / "usr/share/sako-os-theme"
        root.mkdir(parents=True)
        self.assertEqual(detect_mode(root), "installed")
        (root / ".git").mkdir()
        self.assertEqual(detect_mode(root), "development")
        env = Env.from_environ({"HOME": str(home), "XDG_CACHE_HOME": str(home / "cache")})
        inst = Env(env.home, env.config_home, env.data_home, env.state_home, root, env.cache_home, "installed")
        self.assertEqual(inst.build_dir, home / "cache/sako-os-theme/build")
        self.assertEqual(inst.docs_dir, home / "usr/share/doc/sako-os-theme")
        self.assertEqual(inst.resolve("build:colors/SAKO.colors"), home / "cache/sako-os-theme/build/colors/SAKO.colors")
        dev = Env(env.home, env.config_home, env.data_home, env.state_home, root, env.cache_home, "development")
        self.assertEqual(dev.build_dir, root / "build")
        self.assertEqual(inst.subprocess_env()["XDG_CACHE_HOME"], str(home / "cache"))


class PrebuiltTest(unittest.TestCase):
    """Installed mode: raster output rendered at package build time is used
    when the SVG digest matches (no rsvg-convert/magick needed, no 25 s
    first preview); anything else is rendered as before."""

    def test_wallpapers_come_from_prebuilt_without_raster_tools(self):
        import os
        from sako_theme import build, manifest
        if not (ROOT / "build/wallpapers").is_dir() or not (ROOT / "build/.cache/stamps").is_dir():
            self.skipTest("run 'bin/sako-theme build wallpapers' first")
        tmp = Path(tempfile.mkdtemp())
        repo = tmp / "share"
        repo.mkdir()
        (repo / "prebuilt").symlink_to(ROOT / "build")
        (repo / "assets").symlink_to(ROOT / "assets")
        env = Env(tmp, tmp / "c", tmp / "d", tmp / "s", repo, tmp / "cache", "installed")
        comp = manifest.discover()["wallpapers"]
        saved = os.environ["PATH"]
        os.environ["PATH"] = str(tmp / "no-tools")
        try:
            written = build.build_component(env, comp, TOKENS)
        finally:
            os.environ["PATH"] = saved
        self.assertTrue(written)
        for f in written:
            self.assertTrue(str(f).startswith(str(tmp / "cache")))
            if f.suffix in (".jpg", ".png"):
                rel = f.relative_to(env.build_dir)
                self.assertEqual(f.read_bytes(), (ROOT / "build" / rel).read_bytes())

    def test_a_different_source_is_not_taken_from_prebuilt(self):
        from sako_theme import build
        tmp = Path(tempfile.mkdtemp())
        repo = tmp / "share"
        (repo / "prebuilt/.cache/stamps").mkdir(parents=True)
        (repo / "prebuilt/x.png").write_bytes(b"old")
        (repo / "prebuilt/.cache/stamps/x.png.src").write_text("0" * 64)
        env = Env(tmp, tmp / "c", tmp / "d", tmp / "s", repo, tmp / "cache", "installed")
        out, stamp = env.build_dir / "x.png", env.build_dir / ".cache/stamps/x.png.src"
        stamp.parent.mkdir(parents=True)
        self.assertFalse(build._from_prebuilt(env, "x.png", "1" * 64, out, stamp))
        self.assertFalse(out.exists())
        self.assertTrue(build._from_prebuilt(env, "x.png", "0" * 64, out, stamp))
        self.assertEqual(out.read_bytes(), b"old")


class SplashConsistencyTest(unittest.TestCase):
    """Plymouth and the KDE splash share one geometry ([splash] tokens)."""

    def setUp(self):
        from sako_theme import build
        self.build = build
        self.t = tokens.load(TOKENS)
        self.logo = (ROOT / "assets/source/sako-logo.svg.in").read_text()

    def test_watermark_canvas_centres_the_line(self):
        g = self.build.splash_geometry(self.logo, self.t)
        self.assertEqual(g["logo_width"], self.t.get("splash.logo_width"))
        self.assertEqual(g["logo_height"], round(g["logo_width"] * 64 / 230.21))
        # two-step: y = (H - h) * 0.5 for the canvas and the line alike, so the
        # distance from canvas top to line top is the same on every screen.
        for screen_h in (480, 768, 1080, 1248, 1440, 1600, 1728, 2400):
            canvas_top = int((screen_h - g["canvas_height"]) * 0.5)
            line_top = int((screen_h - g["bar_height"]) * 0.5)
            self.assertIn(line_top - canvas_top - g["logo_height"], (g["gap"], g["gap"] + 1), screen_h)
        svg, size = self.build.splash_watermark(render.render(self.logo, self.t), self.t)
        self.assertEqual(size, (g["canvas_width"], g["canvas_height"]))
        self.assertEqual(svg.count("<svg "), 2)  # canvas + logo (a comment mentions "<svg>")

    def test_plymouth_and_kde_use_the_same_tokens(self):
        ply = (ROOT / "components/plymouth/sako.plymouth.in").read_text()
        qml = (ROOT / "components/splash/Splash.qml.in").read_text()
        for line in ("WatermarkHorizontalAlignment=.5", "WatermarkVerticalAlignment=.5",
                     "ProgressBarHorizontalAlignment=.5", "ProgressBarVerticalAlignment=.5",
                     "ProgressBarWidth=@@splash.bar_width@@", "ProgressBarHeight=@@splash.bar_height@@",
                     "Transition=none"):
            self.assertIn(line, ply)
        for token in ("splash.logo_width", "splash.gap", "splash.bar_width", "splash.bar_height"):
            self.assertIn("@@" + token + "@@", qml)
        self.assertNotIn("gridUnit", qml)
        self.assertIn("anchors.centerIn: parent", qml)  # line on the vertical centre
        # Slogan: KDE splash only.
        self.assertIn("@@meta.slogan@@", qml)
        self.assertNotIn("slogan", ply.lower())
        self.assertNotIn("Build", ply)

    def test_motion_stays_light(self):
        # Plymouth: no frame animation, no throbber; KDE: one fade + the line.
        comp = manifest.discover()["plymouth"]
        outputs = [r.output for r in comp.renders]
        self.assertFalse(any("animation-" in o or "throbber-" in o or "progress-" in o for o in outputs))
        qml = (ROOT / "components/splash/Splash.qml.in").read_text()
        self.assertEqual(qml.count("OpacityAnimator {"), 1)  # fade-in
        self.assertEqual(qml.count("NumberAnimation {"), 1)  # progress line
        self.assertNotIn("Timer", qml)

    def test_layout_render_validation(self):
        base = 'id = "x"\nname = "x"\ndescription = "x"\nscope = "user"\nversion = "0"\n'
        d = Path(tempfile.mkdtemp()) / "x"
        d.mkdir()
        for bad in ('layout = "nope"\n', 'layout = "splash-watermark"\nrasterize = [[1, 1]]\n'):
            (d / "component.toml").write_text(base + '[[render]]\ntemplate = "a"\noutput = "a.png"\n' + bad)
            with self.assertRaises(manifest.ManifestError):
                manifest.parse(d / "component.toml")


class AppIconTest(unittest.TestCase):
    """SAKO Theme Manager icon sources (tools/gen_icons.py)."""

    def setUp(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("gen_icons", ROOT / "tools/gen_icons.py")
        self.gen = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(self.gen)
        self.dir = ROOT / "assets/icons"

    def test_sources_are_generated_not_hand_edited(self):
        for key in self.gen.APP:
            name = "sako-theme-manager.svg.in" if key == "scalable" else f"sako-theme-manager-{key}.svg.in"
            self.assertEqual((self.dir / name).read_text(), self.gen.app_svg(key), name)
        for n in self.gen.SYMBOLIC:
            self.assertEqual((self.dir / f"sako-theme-manager-symbolic-{n}.svg.in").read_text(),
                             self.gen.symbolic_svg(n))
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()),
                         sorted([f"sako-theme-manager-{k}.svg.in" for k in (16, 22, 24, 32, 48)]
                                + ["sako-theme-manager.svg.in"]
                                + [f"sako-theme-manager-symbolic-{n}.svg.in" for n in (16, 22, 24)]))

    def test_optical_sizes_sit_on_the_pixel_grid(self):
        import re
        for table in (self.gen.APP, self.gen.SYMBOLIC):
            for key, (size, radius, t, c, k, g, x, y) in table.items():
                d, (nx, ny, nw, nh), (w, h) = self.gen.glyph(t, c, k, g, x, y)
                numbers = [float(v) for v in re.findall(r"-?\d+(?:\.\d+)?", d)]
                self.assertTrue(all(v.is_integer() for v in numbers), key)
                # Glyph inside the box with a margin; node clear of the edge.
                self.assertGreaterEqual(min(x, y, size - x - w, size - y - h), 1 if radius == 0 else 2, key)
                self.assertGreaterEqual(nx, 0)
                self.assertLessEqual(nx + nw, size - (1 if radius == 0 else 2))
                # Proportions of the approved symbol: width = 4 bars, bar >= counter.
                self.assertEqual(w, 4 * t)
                self.assertGreaterEqual(t, c)

    def test_colours_are_tokens_and_symbolic_is_recolourable(self):
        import re
        t = tokens.load(TOKENS)
        for f in self.dir.iterdir():
            text = f.read_text()
            self.assertIsNone(re.search(r"#[0-9A-Fa-f]{6}", text), f.name)
            render.render(text, t)
            if "symbolic" in f.name:
                self.assertIn('class="ColorScheme-Text"', text)
                self.assertIn('fill="currentColor"', text)
                self.assertNotIn("brand.cyan", text)  # monochrome


class AssetRegisterTest(unittest.TestCase):
    def test_every_artwork_file_is_registered(self):
        import fnmatch
        import tomllib
        with open(ROOT / "assets" / "LICENSES.toml", "rb") as fh:
            entries = tomllib.load(fh)["asset"]
        patterns = [e["path"] for e in entries]
        for e in entries:
            self.assertIn(e["status"], ("approved", "candidate", "pending-owner-decision"))
            self.assertTrue(e["licence"] and e["origin"])
        artwork = [p for p in ROOT.glob("assets/source/*")] + list(ROOT.glob("assets/icons/*"))
        artwork += list(ROOT.glob("components/*/*.svg.in"))
        artwork += list(ROOT.glob("components/*/*.png")) + list(ROOT.glob("components/*/*.jpg"))
        artwork += list(ROOT.glob("docs/design/previews/*"))
        artwork += list(ROOT.glob("assets/logo-candidates/**/*.*"))
        for path in artwork:
            rel = path.relative_to(ROOT).as_posix()
            self.assertTrue(any(fnmatch.fnmatch(rel, pat) for pat in patterns), f"{rel} not in assets/LICENSES.toml")


class LogoCandidateTest(unittest.TestCase):
    def test_svgs_are_self_contained(self):
        import xml.etree.ElementTree as ET
        if not (ROOT / "assets/logo-candidates").is_dir():
            self.skipTest("logo candidates are not part of the public tree")
        svgs = list(ROOT.glob("assets/logo-candidates/*/*.svg"))
        self.assertEqual(len(svgs), 18)  # 3 concepts x (3 symbol + 3 lockup) variants
        for path in svgs:
            root = ET.parse(path).getroot()
            self.assertTrue(root.get("viewBox"), path)
            tags = {el.tag.split("}")[-1] for el in root.iter()}
            self.assertFalse(tags & {"text", "image", "script", "foreignObject"}, path)
            body = path.read_text().replace("http://www.w3.org", "")
            self.assertNotIn("http", body, path)
            self.assertIn("CANDIDATE", body, path)


class ReleaseConsistencyTest(unittest.TestCase):
    """B2/B6: printed document paths exist in docs/ (the package ships docs/
    as /usr/share/doc/sako-os-theme with the same layout); versions agree."""

    def test_every_referenced_document_exists(self):
        import re as _re
        refs = set()
        for f in list((ROOT / "engine").rglob("*.py")) + list((ROOT / "components").rglob("component.toml")):
            text = f.read_text(encoding="utf-8")
            refs |= set(_re.findall(r"doc\(['\"]([A-Za-z0-9_./-]+\.md)['\"]\)", text))
            refs |= {m for m in _re.findall(r"docs/((?:recovery|architecture)/[A-Z_]+\.md)", text)}
        for comp in ROOT.glob("components/*/component.toml"):
            m = _re.search(r'^helper = "([a-z]+)"', comp.read_text(), _re.M)
            if m:
                refs.add(f"recovery/{m.group(1).upper()}.md")
        self.assertIn("recovery/PLYMOUTH.md", refs)
        missing = sorted(r for r in refs if not (ROOT / "docs" / r).is_file())
        self.assertEqual(missing, [])

    def test_versions_agree(self):
        import re as _re
        from sako_theme import __version__
        pkgver = _re.search(r"^pkgver=(\S+)", (ROOT / "packaging/arch/PKGBUILD").read_text(), _re.M).group(1)
        self.assertEqual(pkgver, __version__)
        changelog = (ROOT / "CHANGELOG.md").read_text()
        first = _re.search(r"^## \[?([0-9][^\]\s]*)", changelog, _re.M).group(1)
        self.assertEqual(first, __version__)


if __name__ == "__main__":
    unittest.main()
