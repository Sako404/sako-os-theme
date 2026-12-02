# SPDX-License-Identifier: AGPL-3.0-or-later
"""Engine against the REAL KDE command-line tools, in a full sandbox.

Real binaries: plasma-apply-colorscheme, plasma-apply-cursortheme,
kwriteconfig6, kreadconfig6, fc-list, plasmashell --version.
Not covered here: plasma-apply-wallpaperimage and the plasmashell scripting
API (they need a running plasmashell; tested with fakes only).

Sandbox:
* the environment is rebuilt from scratch (no DISPLAY/WAYLAND_DISPLAY,
  QT_QPA_PLATFORM=offscreen), HOME/XDG_* incl. XDG_RUNTIME_DIR and
  XDG_CONFIG_DIRS point into a temp dir, the session D-Bus address points at
  a socket that does not exist. The tools therefore cannot reach the live
  Plasma session (they report success but only write files).
* every test checks at the end that the real user's KDE config files were
  not modified.
"""

import os
import pwd
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from sako_theme import engine, kconfig  # noqa: E402
from sako_theme.detect import font_families  # noqa: E402
from sako_theme.paths import Env  # noqa: E402

REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
GUARDED = [".config/kdeglobals", ".config/kcminputrc", ".config/ksplashrc", ".config/kscreenlockerrc",
           ".config/gtk-3.0/settings.ini", ".local/share/color-schemes"]
TOOLS = ["plasma-apply-colorscheme", "plasma-apply-cursortheme", "kwriteconfig6", "kreadconfig6"]


def _stamp(path: Path):
    try:
        st = path.stat()
        return (st.st_mtime_ns, st.st_size)
    except FileNotFoundError:
        return None


@unittest.skipUnless(all(shutil.which(t) for t in TOOLS) and Path("/usr/share/icons/breeze_cursors").is_dir(),
                     "real KDE tools not available")
class RealToolsTest(unittest.TestCase):
    COMPONENTS = ["colors", "cursor", "fonts", "splash"]

    def setUp(self):
        self.real_before = {p: _stamp(REAL_HOME / p) for p in GUARDED}
        self.tmp = Path(tempfile.mkdtemp(prefix="sako-real-"))
        h = self.tmp / "home"
        run = self.tmp / "run"
        for d in (h / ".config", h / ".local/share", run, self.tmp / "xdg"):
            d.mkdir(parents=True)
        run.chmod(0o700)
        self.saved = dict(os.environ)
        os.environ.clear()
        os.environ.update(
            PATH="/usr/bin", HOME=str(h), LANG="C.UTF-8",
            XDG_CONFIG_HOME=str(h / ".config"), XDG_DATA_HOME=str(h / ".local/share"),
            XDG_STATE_HOME=str(h / ".local/state"), XDG_CACHE_HOME=str(h / ".cache"),
            XDG_RUNTIME_DIR=str(run), XDG_CONFIG_DIRS=str(self.tmp / "xdg"), XDG_DATA_DIRS="/usr/share",
            DBUS_SESSION_BUS_ADDRESS=f"unix:path={self.tmp}/no-bus", QT_QPA_PLATFORM="offscreen",
        )
        font_families.cache_clear()
        # A realistic starting point: Breeze Dark values with the custom
        # accent, as on a typical desktop, plus a cursor theme that exists
        # only in this sandbox.
        (h / ".config/kdeglobals").write_text(
            "[Colors:View]\nBackgroundNormal=20,22,24\nDecorationFocus=13,86,122\n\n"
            "[General]\nAccentColor=13,86,122\nLastUsedCustomAccentColor=13,86,122\n\n"
            "[KDE]\nAnimationDurationFactor=0.25\nLookAndFeelPackage=org.kde.breezedark.desktop\n")
        (h / ".config/kcminputrc").write_text("[Keyboard]\nNumLock=0\n\n[Mouse]\ncursorTheme=Sweet-cursors\n")
        # Like a typical desktop: a user-installed theme in ~/.icons. The
        # real tool ignores themes whose cursors/ directory is a symlink.
        sweet = h / ".icons/Sweet-cursors"
        sweet.mkdir(parents=True)
        (sweet / "index.theme").write_text("[Icon Theme]\nName=Sweet-cursors\n")
        shutil.copytree("/usr/share/icons/breeze_cursors/cursors", sweet / "cursors", symlinks=True)
        self.env = Env.from_environ()
        self.before = {f: kconfig.parse(self.env, f) for f in ("kdeglobals", "kcminputrc", "ksplashrc")}

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)
        font_families.cache_clear()
        shutil.rmtree(self.tmp, ignore_errors=True)
        after = {p: _stamp(REAL_HOME / p) for p in GUARDED}
        self.assertEqual(after, self.real_before, "the real user configuration changed during the test")

    def ctx(self, repo: Path | None = None):
        if repo is None:
            return engine.load_context(self.env)
        env = Env(self.env.home, self.env.config_home, self.env.data_home, self.env.state_home, repo)
        return engine.load_context(env, repo / "components")

    def key(self, file, group, key):
        return kconfig.read_key(self.env, file, tuple(group), key)

    def test_install_verify_restore_with_real_tools(self):
        result = engine.install(self.ctx(), self.COMPONENTS)
        self.assertEqual(result["status"], "installed", result)
        # Real plasma-apply-colorscheme output, with the accent removed first:
        self.assertEqual(self.key("kdeglobals", ["Colors:View"], "DecorationFocus"), "0,166,200")
        from sako_theme import tokens
        sel = ",".join(map(str, tokens.load(ROOT / "tokens/sako.toml").rgb("state.selection_bg")))
        self.assertEqual(self.key("kdeglobals", ["Colors:Selection"], "BackgroundNormal"), sel)
        self.assertIsNone(self.key("kdeglobals", ["General"], "AccentColor"))
        self.assertEqual(self.key("kcminputrc", ["Mouse"], "cursorTheme"), "breeze_cursors")
        self.assertEqual(self.key("kdeglobals", ["KDE"], "AnimationDurationFactor"), "0.25")
        self.assertEqual(engine.install(self.ctx(), self.COMPONENTS)["status"], "nothing-to-do")

        report = engine.restore(self.ctx(), result["tx"])
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["skipped"], [])
        for f, data in self.before.items():
            self.assertEqual(kconfig.parse(self.env, f), data, f)
        self.assertIn("plasma-apply-cursortheme Sweet-cursors", " ".join(report["restored"]))
        # Second restore converges and reports nothing.
        again = engine.restore(self.ctx(), result["tx"])
        self.assertEqual((again["restored"], again["skipped"], again["errors"]), ([], [], []))

    def test_accent_would_override_scheme_without_reset(self):
        # Documents the real-tool behaviour the colors component works around.
        from sako_theme.build import build_component
        ctx = self.ctx()
        build_component(self.env, ctx.components["colors"], ctx.tokens_path)
        shutil.copy(self.env.build_dir / "colors/SAKO.colors", self.env.data_home / "SAKO.colors")
        (self.env.data_home / "color-schemes").mkdir()
        shutil.move(self.env.data_home / "SAKO.colors", self.env.data_home / "color-schemes/SAKO.colors")
        engine._run_tool(self.ctx(), ["plasma-apply-colorscheme", "SAKO"])
        self.assertEqual(self.key("kdeglobals", ["Colors:View"], "DecorationFocus"), "13,86,122")

    def test_token_change_is_reapplied(self):
        repo = self.tmp / "repo"
        for part in ("components", "assets", "tokens"):
            shutil.copytree(ROOT / part, repo / part)
        self.assertEqual(engine.install(self.ctx(repo), ["colors"])["status"], "installed")
        toml = repo / "tokens/sako.toml"
        toml.write_text(toml.read_text().replace('view = "#0E151D"', 'view = "#0F161E"'))
        # The real tool alone would answer "already set" and keep old colours;
        # the reset + value-based verification make the update effective.
        result = engine.install(self.ctx(repo), ["colors"])
        self.assertEqual(result["status"], "installed", result)
        self.assertEqual(self.key("kdeglobals", ["Colors:View"], "BackgroundNormal"), "15,22,30")

    def test_missing_previous_cursor_falls_back_to_keys(self):
        tx = engine.install(self.ctx(), ["cursor"])["tx"]
        shutil.rmtree(self.env.home / ".icons/Sweet-cursors")  # uninstalled meanwhile
        report = engine.restore(self.ctx(), tx)
        self.assertEqual(report["errors"], [])
        self.assertTrue(any("failed" in s and "config keys only" in s for s in report["skipped"]), report)
        self.assertEqual(self.key("kcminputrc", ["Mouse"], "cursorTheme"), "Sweet-cursors")

    def test_values_starting_with_dash_round_trip(self):
        for value in ("-1", "--delete", "--notify", "a b", " lead"):
            kconfig.write_key(self.env, "sako-test", ("G",), "K", value)
            self.assertEqual(self.key("sako-test", ["G"], "K"), value)
            self.assertEqual(kconfig.read_effective(self.env, "sako-test", ("G",), "K"), value)
        kconfig.write_key(self.env, "sako-test", ("G",), "K", None)
        self.assertIsNone(self.key("sako-test", ["G"], "K"))


if __name__ == "__main__":
    unittest.main()
