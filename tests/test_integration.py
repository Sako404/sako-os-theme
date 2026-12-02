# SPDX-License-Identifier: AGPL-3.0-or-later
"""Integration tests against an isolated HOME.

* HOME and XDG_* point into a temporary directory.
* plasma-apply-*, dbus-send, plasmashell and fc-list are fakes earlier on
  PATH; the test refuses to run if the real tools would be picked up.
* DBUS_SESSION_BUS_ADDRESS points to a non-existent socket, so
  `kwriteconfig6 --notify` cannot reach the live desktop session.
* The real kwriteconfig6 is used on purpose: restore fidelity depends on how
  KConfig writes files.
"""

import json
import os
import shutil
import stat
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from sako_theme import engine, kconfig  # noqa: E402
from sako_theme.detect import font_families  # noqa: E402
from sako_theme.paths import Env  # noqa: E402

FAKE_TOOL = r"""#!/usr/bin/env python3
import json, os, subprocess, sys
name = os.path.basename(sys.argv[0])
with open(os.environ["SAKO_TEST_LOG"], "a") as fh:
    fh.write(json.dumps([name] + sys.argv[1:]) + "\n")
def kw(file, groups, key, value):
    cmd = ["kwriteconfig6", "--file", file]
    for g in groups:
        cmd += ["--group", g]
    subprocess.run(cmd + ["--key", key, value], check=True)
if os.environ.get("SAKO_FAKE_FAIL") == name:
    sys.exit(3)
if name == "plasma-apply-colorscheme":
    scheme = sys.argv[1]
    # Mimic the real tool: copy the scheme's colours into kdeglobals.
    path = os.path.join(os.environ["XDG_DATA_HOME"], "color-schemes", scheme + ".colors")
    group = None
    for line in open(path):
        line = line.strip()
        if line.startswith("["):
            group = [g for g in line.strip("[]").split("][")]
        elif "=" in line and group and (group[0].startswith("Colors:") or group[0] in ("WM",)):
            k, v = line.split("=", 1)
            kw("kdeglobals", group, k, v)
    kw("kdeglobals", ["General"], "ColorScheme", scheme)
elif name == "plasma-apply-cursortheme":
    kw("kcminputrc", ["Mouse"], "cursorTheme", sys.argv[1])
    kw("gtk-3.0/settings.ini".replace("/", "_"), ["Settings"], "gtk-cursor-theme-name", sys.argv[1])
elif name == "plasma-apply-wallpaperimage":
    import re
    path = os.path.join(os.environ["XDG_CONFIG_HOME"], "plasma-org.kde.plasma.desktop-appletsrc")
    text = open(path).read()
    for cid in re.findall(r"\[Containments\]\[(\d+)\]\n(?:[^\[].*\n)*?plugin=org.kde.plasma.folder", text):
        kw("plasma-org.kde.plasma.desktop-appletsrc",
           ["Containments", cid, "Wallpaper", "org.kde.image", "General"], "Image", "file://" + sys.argv[1])
elif name == "dbus-send" and sys.argv[-1] == "org.freedesktop.DBus.ReloadConfig":
    pass  # logout component: the session bus re-reads its service files
elif name == "dbus-send":
    # Emulate plasmashell applying the restore script to the desktops.
    script = sys.argv[-1].split(":", 1)[1]
    mapping = json.loads(script[len("var m = "):script.index(";")])
    for cid, e in mapping.items():
        kw("plasma-org.kde.plasma.desktop-appletsrc",
           ["Containments", cid, "Wallpaper", "org.kde.image", "General"], "Image", e["image"] or "")
elif name == "plasmashell":
    print("plasmashell 6.8.2")
elif name == "fc-list":
    print("Noto Sans\nJetBrains Mono\nJetBrainsMono Nerd Font,JetBrainsMono NF")
"""

KDEGLOBALS = """\
[Colors:View]
BackgroundAlternate=29,31,34
BackgroundNormal=20,22,24
DecorationFocus=13,86,122
ForegroundNormal=252,252,252

[Colors:Window]
BackgroundNormal=32,35,38
DecorationFocus=13,86,122

[General]
AccentColor=13,86,122
LastUsedCustomAccentColor=13,86,122

[KDE]
AnimationDurationFactor=0.25
LookAndFeelPackage=org.kde.breezedark.desktop

[WM]
activeBackground=39,44,49
"""

KCMINPUTRC = "[Keyboard]\nNumLock=0\n\n[Mouse]\ncursorTheme=Sweet-cursors\n"
LOCKRC = ("[Greeter][Wallpaper][org.kde.image][General]\nDynamicMode=2\n"
          "Image=file:///usr/share/wallpapers/Old/old.jpg\nPreviewImage=file:///usr/share/wallpapers/Old/old.jpg\n")
APPLETSRC = """\
[Containments][1]
activityId=a
formfactor=0
plugin=org.kde.plasma.folder
wallpaperplugin=org.kde.image

[Containments][1][Wallpaper][org.kde.image][General]
Image=file:///home/user/Pictures/one.jpg

[Containments][2]
formfactor=0
plugin=org.kde.plasma.folder
wallpaperplugin=org.kde.image

[Containments][2][Wallpaper][org.kde.image][General]
Image=/usr/share/wallpapers/cachyos-wallpapers/north.png

[Containments][23]
formfactor=2
plugin=org.kde.panel

[Containments][43]
formfactor=0
plugin=org.kde.plasma.folder
"""

WATCHED = ["kdeglobals", "kcminputrc", "kscreenlockerrc", "ksplashrc", "gtk-3.0_settings.ini"]


class IsolatedTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sako-it-"))
        self.home = self.tmp / "home"
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        for name in ("plasma-apply-colorscheme", "plasma-apply-cursortheme", "plasma-apply-wallpaperimage",
                     "dbus-send", "plasmashell", "fc-list"):
            p = self.bin / name
            p.write_text(FAKE_TOOL)
            p.chmod(p.stat().st_mode | stat.S_IEXEC)
        self.saved_env = dict(os.environ)
        os.environ.update(
            HOME=str(self.home), XDG_CONFIG_HOME=str(self.home / ".config"),
            XDG_DATA_HOME=str(self.home / ".local/share"), XDG_STATE_HOME=str(self.home / ".local/state"),
            XDG_CACHE_HOME=str(self.home / ".cache"),
            PATH=f"{self.bin}:{os.environ['PATH']}", SAKO_TEST_LOG=str(self.tmp / "tools.log"),
            DBUS_SESSION_BUS_ADDRESS=f"unix:path={self.tmp}/no-bus",
            # The real session has ~/.config/kdedefaults in XDG_CONFIG_DIRS;
            # it must not leak into the test. A cascaded default is simulated
            # instead (KDE does the same with kdedefaults).
            XDG_CONFIG_DIRS=str(self.tmp / "xdg"),
        )
        (self.tmp / "xdg").mkdir()
        (self.tmp / "xdg" / "ksplashrc").write_text("[KSplash]\nEngine=KSplashQML\n")
        os.environ.pop("SAKO_FAKE_FAIL", None)
        font_families.cache_clear()
        for tool in ("plasma-apply-colorscheme", "plasma-apply-cursortheme", "plasma-apply-wallpaperimage", "dbus-send"):
            self.assertEqual(shutil.which(tool), str(self.bin / tool), "refusing to run with real Plasma tools")
        if shutil.which("kwriteconfig6") is None:
            self.skipTest("kwriteconfig6 not installed")
        cfg = self.home / ".config"
        cfg.mkdir(parents=True)
        (cfg / "kdeglobals").write_text(KDEGLOBALS)
        (cfg / "kcminputrc").write_text(KCMINPUTRC)
        (cfg / "kscreenlockerrc").write_text(LOCKRC)
        (cfg / "plasma-org.kde.plasma.desktop-appletsrc").write_text(APPLETSRC)
        self.env = Env.from_environ()
        self.assertTrue(str(self.env.config_home).startswith(str(self.tmp)))
        self.ctx = engine.load_context(self.env)
        self.before = self.snapshot()

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved_env)
        font_families.cache_clear()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # helpers
    def snapshot(self):
        return {f: kconfig.parse(self.env, f) for f in WATCHED}

    def tool_calls(self):
        log = self.tmp / "tools.log"
        return [json.loads(line) for line in log.read_text().splitlines()] if log.exists() else []

    def install(self, ids=None, **kw):
        return engine.install(engine.load_context(self.env), ids or self.user_ids(), **kw)

    def user_ids(self):
        """Same set as `install --all`: system and explicit-only components
        (logout screen) are never included."""
        return sorted(c for c, comp in self.ctx.components.items() if comp.scope == "user" and not comp.explicit)

    def key(self, file, group, key):
        return kconfig.read_key(self.env, file, tuple(group), key)


class InstallRestoreTest(IsolatedTest):
    def test_install_applies_and_verifies(self):
        result = self.install()
        self.assertEqual(result["status"], "installed", result)
        self.assertEqual(self.key("kdeglobals", ["General"], "ColorScheme"), "SAKO")
        self.assertIsNone(self.key("kdeglobals", ["General"], "AccentColor"))
        self.assertEqual(self.key("kdeglobals", ["Colors:View"], "DecorationFocus"), "0,166,200")
        self.assertEqual(self.key("kcminputrc", ["Mouse"], "cursorTheme"), "breeze_cursors")
        self.assertTrue(self.key("kdeglobals", ["General"], "fixed").startswith("JetBrains Mono,10,"))
        self.assertEqual(self.key("ksplashrc", ["KSplash"], "Theme"), "org.sako.os.desktop")
        # Equal to the cascaded default, so KConfig keeps it out of the user
        # file; verification must still pass (it did, or status would differ).
        self.assertEqual(kconfig.read_effective(self.env, "ksplashrc", ("KSplash",), "Engine"), "KSplashQML")
        self.assertTrue((self.env.data_home / "color-schemes/SAKO.colors").is_file())
        self.assertTrue((self.env.data_home / "wallpapers/SAKO-OS/metadata.json").is_file())
        self.assertTrue((self.env.data_home / "plasma/look-and-feel/org.sako.os.desktop/contents/splash/Splash.qml").is_file())
        # Unrelated keys untouched.
        self.assertEqual(self.key("kdeglobals", ["KDE"], "AnimationDurationFactor"), "0.25")
        self.assertEqual(self.key("kcminputrc", ["Keyboard"], "NumLock"), "0")
        status = engine.status(engine.load_context(self.env))
        user = {c: e for c, e in status["components"].items()
                if e.get("scope") != "system" and c in self.user_ids()}
        self.assertEqual(sorted(user), self.user_ids())
        self.assertFalse(status["components"]["logout"]["installed"], "explicit-only: not part of --all")
        self.assertTrue(all(c["installed"] and not c["drift"] for c in user.values()), status)
        self.assertFalse(status["components"]["plymouth"]["installed"])

    def test_second_install_is_a_no_op(self):
        self.assertEqual(self.install()["status"], "installed")
        changing = lambda: [c for c in self.tool_calls() if c[0].startswith("plasma-apply") or c[0] == "dbus-send"]
        calls = len(changing())
        self.assertEqual(self.install()["status"], "nothing-to-do")
        self.assertEqual(len(changing()), calls)
        self.assertEqual(len(engine.transactions(self.env)), 1)

    def test_restore_returns_exact_previous_state(self):
        tx = self.install()["tx"]
        report = engine.restore(engine.load_context(self.env), tx)
        self.assertEqual(report["errors"], [])
        self.assertEqual(report["skipped"], [])
        after = self.snapshot()
        for f in ("kdeglobals", "kcminputrc", "kscreenlockerrc", "ksplashrc"):
            self.assertEqual(after[f], self.before[f], f)
        self.assertFalse((self.env.data_home / "color-schemes/SAKO.colors").exists())
        self.assertFalse((self.env.data_home / "wallpapers/SAKO-OS").exists())
        self.assertFalse((self.env.data_home / "plasma/look-and-feel/org.sako.os.desktop").exists())
        calls = self.tool_calls()
        self.assertIn(["plasma-apply-cursortheme", "Sweet-cursors"], calls)
        wallpaper_calls = [c for c in calls if c[0] == "dbus-send"]
        self.assertEqual(len(wallpaper_calls), 1)
        script = wallpaper_calls[0][-1]
        self.assertIn("file:///home/user/Pictures/one.jpg", script)
        self.assertIn("north.png", script)
        # A desktop that showed the default wallpaper goes back to default ("").
        self.assertEqual(self.key("plasma-org.kde.plasma.desktop-appletsrc",
                                  ["Containments", "43", "Wallpaper", "org.kde.image", "General"], "Image"), "")
        self.assertFalse((self.home / ".config/ksplashrc").exists(), "empty ksplashrc left behind")
        self.assertEqual(engine.status(engine.load_context(self.env))["components"]["colors"]["installed"], False)

    def test_restore_preserves_changes_made_after_install(self):
        tx = self.install()["tx"]
        ctx = engine.load_context(self.env)
        # Unrelated change: must survive.
        kconfig.write_key(self.env, "kdeglobals", ("KDE",), "AnimationDurationFactor", "0.5")
        # Change to a key SAKO set: must be left alone and reported.
        kconfig.write_key(self.env, "kscreenlockerrc", ("Greeter", "Wallpaper", "org.kde.image", "General"),
                          "Image", "file:///mine.png")
        # User edited an installed file: must be left alone and reported.
        (self.env.data_home / "color-schemes/SAKO-HighContrast.colors").write_text("[General]\nName=Mine\n")
        report = engine.restore(ctx, tx)
        self.assertEqual(report["errors"], [])
        self.assertEqual(self.key("kdeglobals", ["KDE"], "AnimationDurationFactor"), "0.5")
        self.assertEqual(self.key("kscreenlockerrc", ["Greeter", "Wallpaper", "org.kde.image", "General"], "Image"),
                         "file:///mine.png")
        self.assertTrue(any("Image changed after install" in s for s in report["skipped"]), report)
        self.assertTrue(any("SAKO-HighContrast.colors changed" in s for s in report["skipped"]), report)
        self.assertTrue((self.env.data_home / "color-schemes/SAKO-HighContrast.colors").exists())
        # Everything else is back.
        self.assertEqual(self.key("kdeglobals", ["General"], "AccentColor"), "13,86,122")
        self.assertIsNone(self.key("kdeglobals", ["General"], "ColorScheme"))
        self.assertIsNone(self.key("kdeglobals", ["General"], "fixed"))
        self.assertEqual(self.key("kdeglobals", ["Colors:View"], "DecorationFocus"), "13,86,122")

    def test_force_reverts_changed_keys(self):
        tx = self.install()["tx"]
        kconfig.write_key(self.env, "ksplashrc", ("KSplash",), "Theme", "Other")
        engine.restore(engine.load_context(self.env), tx, force=True)
        self.assertIsNone(self.key("ksplashrc", ["KSplash"], "Theme"))

    def test_existing_file_is_backed_up_and_restored(self):
        dest = self.env.data_home / "color-schemes/SAKO.colors"
        dest.parent.mkdir(parents=True)
        dest.write_text("[General]\nName=Old SAKO\n")
        tx = self.install(["colors"])["tx"]
        self.assertNotIn("Old SAKO", dest.read_text())
        engine.restore(engine.load_context(self.env), tx)
        self.assertEqual(dest.read_text(), "[General]\nName=Old SAKO\n")

    def test_uninstall_single_component(self):
        self.install()
        engine.uninstall(engine.load_context(self.env), ["fonts"])
        self.assertIsNone(self.key("kdeglobals", ["General"], "fixed"))
        self.assertEqual(self.key("kdeglobals", ["General"], "ColorScheme"), "SAKO")
        st = engine.status(engine.load_context(self.env))["components"]
        self.assertFalse(st["fonts"]["installed"])
        self.assertTrue(st["colors"]["installed"])

    def test_safety_copies_are_kept(self):
        tx = self.install(["colors"])["tx"]
        copy = self.env.state_dir / "transactions" / tx / "files" / "colors" / "kdeglobals"
        self.assertEqual(copy.read_text(), KDEGLOBALS)


class InstalledModeStatusTest(IsolatedTest):
    """Found in the VM with the package (2026-11-17): an installed copy builds
    into ~/.cache, which is empty after installing the package or after the
    user clears it. `status` then reported every installed file as drifted
    ("differs from build output"). Drift means "changed since installation"
    and is measured against the transaction's post-install record."""

    def installed_env(self, cache):
        e = self.env
        return Env(e.home, e.config_home, e.data_home, e.state_home, e.repo, cache, "installed")

    def test_empty_build_cache_is_not_drift_and_real_edits_are(self):
        self.assertEqual(self.install(["colors", "wallpapers"])["status"], "installed")
        env = self.installed_env(self.tmp / "empty-cache")
        self.assertFalse(env.build_dir.exists())
        st = engine.status(engine.load_context(env))["components"]
        self.assertEqual((st["colors"]["drift"], st["wallpapers"]["drift"]), ([], []))
        scheme = self.env.data_home / "color-schemes/SAKO.colors"
        scheme.write_text(scheme.read_text() + "\n# edited\n")
        st = engine.status(engine.load_context(env))["components"]
        self.assertEqual(st["colors"]["drift"], [f"{scheme}: changed since installation"])
        shutil.rmtree(self.env.data_home / "wallpapers/SAKO-OS")
        st = engine.status(engine.load_context(env))["components"]
        self.assertTrue(st["wallpapers"]["drift"][0].endswith(": missing"))
        # A packaged copy ships prebuilt rasters: a missing ImageMagick is
        # information, not a warning (found in the VM: false "1 warning").
        from unittest import mock
        from sako_theme import report
        (self.tmp / "share" / "prebuilt").mkdir(parents=True)
        pkg = Env(env.home, env.config_home, env.data_home, env.state_home, self.tmp / "share", env.cache_home,
                  "installed")
        real_which = shutil.which
        with mock.patch.object(report.shutil, "which", lambda t, *a, **k: None if t == "magick" else real_which(t, *a, **k)):
            ctx = engine.load_context(env)
            ctx.env = pkg
            levels = {c["id"]: c["level"] for c in report.doctor(ctx)["checks"]}
            self.assertEqual(levels["build:magick"], "info")
            ctx.env = self.env  # a checkout without prebuilt output: still a warning
            levels = {c["id"]: c["level"] for c in report.doctor(ctx)["checks"]}
            self.assertEqual(levels["build:magick"], "warn")
        # Development mode with its build/ present says the same.
        st = engine.status(engine.load_context(self.env))["components"]
        self.assertEqual(st["colors"]["drift"], [f"{scheme}: changed since installation"])


class SafetyTest(IsolatedTest):
    def test_restore_is_idempotent(self):
        tx = self.install()["tx"]
        first = engine.restore(engine.load_context(self.env), tx)
        self.assertEqual(first["errors"], [])
        again = engine.restore(engine.load_context(self.env), tx)
        self.assertEqual((again["restored"], again["skipped"], again["errors"]), ([], [], []))
        # Even with --force a converged state produces no changes or noise.
        forced = engine.restore(engine.load_context(self.env), tx, force=True)
        self.assertEqual(forced["errors"], [])

    def test_restoring_an_older_transaction_again_is_quiet(self):
        first = self.install(["fonts"])["tx"]
        engine.uninstall(engine.load_context(self.env), ["fonts"])
        self.install(["fonts"])
        report = engine.restore(engine.load_context(self.env), first)
        self.assertEqual((report["restored"], report["skipped"]), ([], []))

    def test_crash_during_restore_converges_on_recover(self):
        tx = self.install()["tx"]
        with self.assertRaises(engine.SimulatedCrash):
            engine.restore(engine.load_context(self.env), tx, _crash_after="lockscreen")
        self.assertEqual(engine.interrupted(self.env), [tx])
        reports = engine.recover(engine.load_context(self.env))
        self.assertEqual(reports[0]["errors"], [])
        after = self.snapshot()
        for f in ("kdeglobals", "kcminputrc", "kscreenlockerrc", "ksplashrc"):
            self.assertEqual(after[f], self.before[f], f)
        self.assertEqual(engine.interrupted(self.env), [])

    def test_leftovers_of_interrupted_swap_are_cleaned(self):
        tx = self.install(["splash"])["tx"]
        dest = self.env.data_home / "plasma/look-and-feel/org.sako.os.desktop"
        (dest.parent / ".org.sako.os.desktop.sako-old").mkdir()
        engine.restore(engine.load_context(self.env), tx)
        self.assertFalse(dest.exists())
        self.assertEqual([p.name for p in dest.parent.iterdir()], [])

    def test_damaged_backup_is_not_restored(self):
        dest = self.env.data_home / "color-schemes/SAKO.colors"
        dest.parent.mkdir(parents=True)
        dest.write_text("[General]\nName=Old SAKO\n")
        tx = self.install(["colors"])["tx"]
        backup = next((self.env.state_dir / "transactions" / tx / "assets" / "colors").glob("*SAKO.colors"))
        backup.write_text("corrupted")
        report = engine.restore(engine.load_context(self.env), tx)
        self.assertTrue(any("damaged" in e for e in report["errors"]), report)
        self.assertNotEqual(dest.read_text(), "corrupted")
        self.assertIn(tx, engine.interrupted(self.env) + [t["id"] for t in engine.transactions(self.env)
                                                         if t["status"] == "restore-incomplete"])

    def test_flagged_key_blocks_install(self):
        cfg = self.home / ".config/ksplashrc"
        cfg.write_text("[KSplash]\nTheme[$e]=$HOME/theme\n")
        p = engine.plan(engine.load_context(self.env), ["splash"])
        self.assertTrue(any("KConfig flags" in b for b in p.blockers), p.blockers)
        self.assertEqual(self.install(["splash"])["status"], "blocked")

    def test_symlinked_destination_blocks_install(self):
        target = self.tmp / "elsewhere"
        target.mkdir()
        (self.env.data_home).mkdir(parents=True, exist_ok=True)
        (self.env.data_home / "color-schemes").symlink_to(target)
        p = engine.plan(engine.load_context(self.env), ["colors"])
        self.assertTrue(any("symlink" in b for b in p.blockers), p.blockers)
        self.assertEqual(list(target.iterdir()), [])

    def test_restore_tool_failure_falls_back_to_keys(self):
        tx = self.install(["cursor"])["tx"]
        os.environ["SAKO_FAKE_FAIL"] = "plasma-apply-cursortheme"
        report = engine.restore(engine.load_context(self.env), tx)
        self.assertEqual(report["errors"], [])
        self.assertEqual(self.key("kcminputrc", ["Mouse"], "cursorTheme"), "Sweet-cursors")


class ReinstallTest(IsolatedTest):
    def test_uninstall_after_token_update_returns_to_original(self):
        repo = self.tmp / "repo"
        for part in ("components", "assets", "tokens"):
            shutil.copytree(ROOT / part, repo / part)
        env = Env(self.env.home, self.env.config_home, self.env.data_home, self.env.state_home, repo)
        ctx = lambda: engine.load_context(env, repo / "components")
        self.assertEqual(engine.install(ctx(), ["colors", "fonts"])["status"], "installed")
        toml = repo / "tokens/sako.toml"
        toml.write_text(toml.read_text().replace('view = "#0E151D"', 'view = "#0F161E"'))
        self.assertEqual(engine.install(ctx(), ["colors"])["status"], "installed")
        self.assertEqual(len(engine.transactions(env)), 2)
        reports = engine.uninstall(ctx(), ["colors", "fonts"])
        self.assertEqual([r["errors"] for r in reports], [[], []])
        after = self.snapshot()
        self.assertEqual(after["kdeglobals"], self.before["kdeglobals"])
        self.assertFalse((self.env.data_home / "color-schemes/SAKO.colors").exists())
        self.assertFalse(any(c["installed"] for c in engine.status(ctx())["components"].values()))


class FailureTest(IsolatedTest):
    def test_tool_failure_restores_automatically(self):
        os.environ["SAKO_FAKE_FAIL"] = "plasma-apply-cursortheme"
        result = self.install()
        self.assertEqual(result["status"], "failed-restored", result)
        after = self.snapshot()
        for f in ("kdeglobals", "kcminputrc", "kscreenlockerrc", "ksplashrc"):
            self.assertEqual(after[f], self.before[f], f)
        self.assertFalse((self.env.data_home / "color-schemes/SAKO.colors").exists())
        self.assertEqual(engine.interrupted(self.env), [])

    def test_verification_failure_restores(self):
        result = self.install(fail_after="fonts")
        self.assertEqual(result["status"], "failed-restored")
        self.assertEqual(self.snapshot()["kdeglobals"], self.before["kdeglobals"])

    def test_crash_mid_install_is_recoverable(self):
        with self.assertRaises(engine.SimulatedCrash):
            self.install(fail_after="crash:fonts")
        stuck = engine.interrupted(self.env)
        self.assertEqual(len(stuck), 1)
        with self.assertRaises(engine.EngineError):
            self.install()  # refuses while a transaction is interrupted
        reports = engine.recover(engine.load_context(self.env))
        self.assertEqual(reports[0]["errors"], [])
        after = self.snapshot()
        for f in ("kdeglobals", "kcminputrc", "kscreenlockerrc", "ksplashrc"):
            self.assertEqual(after[f], self.before[f], f)
        self.assertEqual(engine.interrupted(self.env), [])
        self.assertEqual(self.install()["status"], "installed")

    def test_blocked_without_required_font(self):
        (self.bin / "fc-list").write_text("#!/bin/sh\necho 'Noto Sans'\n")
        font_families.cache_clear()
        result = self.install(["fonts"])
        self.assertEqual(result["status"], "blocked")
        self.assertFalse((self.env.state_dir / "transactions").exists())

    def test_concurrent_run_is_refused(self):
        with engine._lock(self.env):
            with self.assertRaises(engine.EngineError):
                self.install(["fonts"])

    def test_plan_changes_nothing(self):
        p = engine.plan(engine.load_context(self.env), self.user_ids())
        self.assertFalse(p.blockers, p.blockers)
        self.assertTrue(p.steps)
        self.assertEqual(self.snapshot(), self.before)
        self.assertFalse([c for c in self.tool_calls() if c[0].startswith("plasma-apply") or c[0] == "dbus-send"])
        self.assertFalse(self.env.state_dir.exists())


if __name__ == "__main__":
    unittest.main()
