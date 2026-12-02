# SPDX-License-Identifier: AGPL-3.0-or-later
"""Login screen helper (Plasma Login Manager, system scope) in a sandbox root.

The sandbox stands in for "/": /etc/plasmalogin.conf, the greeter home and
the user's home are temp directories; the real kwriteconfig6/kreadconfig6
edit only the sandbox's plasmalogin.conf. Ownership changes are skipped in
sandbox mode. Nothing outside the temp directory is touched.
"""

import hashlib
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from sako_theme import login  # noqa: E402

CONF = """[Greeter]
Theme=default

[Greeter][Wallpaper][org.kde.image][General]
Image=file:///usr/share/wallpapers/Next/
PreviewImage=file:///usr/share/wallpapers/Next/preview.png

[Autologin]
Session=
"""


def conf_values_text(text: str) -> dict:
    out, group = {}, None
    for line in text.splitlines():
        line = line.strip()
        if line.startswith("["):
            group = line
        elif "=" in line:
            k, v = line.split("=", 1)
            out[(group, k)] = v
    return out


def conf_values(path: Path) -> dict:
    return conf_values_text(path.read_text())


def tree(root: Path) -> dict:
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file():
            out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


@unittest.skipUnless(shutil.which("kwriteconfig6") and shutil.which("kreadconfig6"), "KDE config tools missing")
class LoginHelperTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sako-login-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)
        r = self.tmp
        (r / "etc").mkdir()
        (r / "etc/plasmalogin.conf").write_text(CONF)
        (r / "etc/systemd/system").mkdir(parents=True)
        (r / "etc/systemd/system/display-manager.service").symlink_to("/usr/lib/systemd/system/plasmalogin.service")
        self.greeter = r / "var/lib/plasmalogin"
        (self.greeter / ".config").mkdir(parents=True)
        (self.greeter / ".config/kdeglobals").write_text("[General]\nColorScheme=BreezeDark\n")
        (self.greeter / ".cache/qmlcache").mkdir(parents=True)
        self.user = r / "home/user"
        wp = self.user / ".local/share/wallpapers/SAKO-OS"
        (wp / "contents/images").mkdir(parents=True)
        (wp / "metadata.json").write_text('{"KPlugin": {"Id": "SAKO-OS"}}')
        (wp / "contents/images/2560x1600.jpg").write_bytes(b"jpeg")
        cfg = self.user / ".config"
        (cfg / "fontconfig").mkdir(parents=True)
        (cfg / "kdeglobals").write_text("[General]\nColorScheme=SAKO\n")
        (cfg / "kcminputrc").write_text("[Mouse]\ncursorTheme=breeze_cursors\n")
        (cfg / "fontconfig/fonts.conf").write_text("<fontconfig/>\n")
        os.environ.update(SAKO_LOGIN_SANDBOX=str(r), SAKO_LOGIN_USER_HOME="/home/user",
                          SAKO_LOGIN_GREETER_HOME="/var/lib/plasmalogin")
        os.environ.pop("SAKO_LOGIN_FAIL_AT", None)
        self.addCleanup(lambda: [os.environ.pop(k, None) for k in
                                 ("SAKO_LOGIN_SANDBOX", "SAKO_LOGIN_USER_HOME", "SAKO_LOGIN_GREETER_HOME",
                                  "SAKO_LOGIN_FAIL_AT")])
        self.before = tree(r)

    def sys(self):
        return login.Sys.from_environ()

    def key(self, k):
        return login.read_key(self.sys(), k)

    def test_plan_changes_nothing(self):
        p = login.plan(self.sys())
        self.assertFalse(p["blocked"], p["checks"])
        kinds = [s["kind"] for s in p["steps"]]
        self.assertEqual(kinds.count("sync"), 3)  # only the files the user has
        self.assertEqual(tree(self.tmp), self.before)

    def test_apply_verify_restore_exact(self):
        res = login.apply(self.sys())
        self.assertEqual(res["status"], "applied", res)
        s = self.sys()
        self.assertEqual(self.key("Image"), "file:///var/lib/plasmalogin/wallpapers/SAKO-OS")
        self.assertIsNone(self.key("PreviewImage"))
        self.assertTrue((self.greeter / "wallpapers/SAKO-OS/metadata.json").is_file())
        self.assertIn("ColorScheme=SAKO", (self.greeter / ".config/kdeglobals").read_text())
        self.assertTrue((self.greeter / ".config/fontconfig/fonts.conf").is_file())
        self.assertFalse((self.greeter / ".cache").exists(), "greeter cache is cleared, like KDE's helper")
        self.assertTrue(login.verify(s)["ok"])
        # Theme setting outside the managed keys survives in the conf.
        self.assertIn("Theme=default", (self.tmp / "etc/plasmalogin.conf").read_text())
        self.assertEqual(login.apply(self.sys())["status"], "nothing-to-do")

        rep = login.restore(self.sys())
        self.assertEqual(rep["errors"], [], rep)
        self.assertEqual(self.key("Image"), "file:///usr/share/wallpapers/Next/")
        self.assertEqual(self.key("PreviewImage"), "file:///usr/share/wallpapers/Next/preview.png")
        self.assertEqual((self.greeter / ".config/kdeglobals").read_text(), "[General]\nColorScheme=BreezeDark\n")
        self.assertFalse((self.greeter / ".config/kcminputrc").exists())
        self.assertFalse((self.greeter / "wallpapers/SAKO-OS").exists())
        self.assertFalse(login.verify(self.sys())["ok"])
        # Everything outside the backup directory is back (the cache is not
        # restored: KDE's own helper clears it too).
        # plasmalogin.conf is compared by value: kwriteconfig6 rewrites the
        # file's layout (key-level restore, like the user-level engine).
        skip = ("var/backups/", "etc/plasmalogin.conf")
        after = {k: v for k, v in tree(self.tmp).items() if not k.startswith(skip)}
        self.assertEqual(after, {k: v for k, v in self.before.items() if ".cache" not in k and not k.startswith(skip)})
        self.assertEqual(conf_values(self.tmp / "etc/plasmalogin.conf"), conf_values_text(CONF))
        with self.assertRaises(login.HelperError):
            login.restore(self.sys())  # nothing applied any more

    def test_changes_made_after_apply_are_kept(self):
        login.apply(self.sys())
        login.write_key(self.sys(), "Image", "file:///home/user/Pictures/own.jpg")
        (self.greeter / ".config/kcminputrc").write_text("[Mouse]\ncursorTheme=other\n")
        rep = login.restore(self.sys())
        self.assertEqual(self.key("Image"), "file:///home/user/Pictures/own.jpg")
        self.assertIn("cursorTheme=other", (self.greeter / ".config/kcminputrc").read_text())
        self.assertEqual(len([x for x in rep["skipped"]]), 2, rep)
        self.assertEqual((self.greeter / ".config/kdeglobals").read_text(), "[General]\nColorScheme=BreezeDark\n")

    def test_interrupted_apply_is_recovered(self):
        os.environ["SAKO_LOGIN_FAIL_AT"] = "file:kdeglobals"
        with self.assertRaises(login.SimulatedCrash):
            login.apply(self.sys())
        os.environ.pop("SAKO_LOGIN_FAIL_AT")
        s = self.sys()
        self.assertTrue(login.interrupted(s))
        self.assertTrue(login.plan(s)["blocked"], "a new apply must wait for recovery")
        rep = login.restore(s)
        self.assertEqual(rep["errors"], [])
        self.assertEqual(login.interrupted(self.sys()), [])
        self.assertEqual((self.greeter / ".config/kdeglobals").read_text(), "[General]\nColorScheme=BreezeDark\n")
        self.assertFalse((self.greeter / "wallpapers/SAKO-OS").exists())
        self.assertEqual(self.key("Image"), "file:///usr/share/wallpapers/Next/")

    def test_crash_after_keys_is_recovered(self):
        os.environ["SAKO_LOGIN_FAIL_AT"] = "keys"
        with self.assertRaises(login.SimulatedCrash):
            login.apply(self.sys())
        os.environ.pop("SAKO_LOGIN_FAIL_AT")
        self.assertEqual(login.restore(self.sys())["errors"], [])
        self.assertEqual(self.key("Image"), "file:///usr/share/wallpapers/Next/")

    def test_blocked_without_the_wallpaper_component(self):
        shutil.rmtree(self.user / ".local/share/wallpapers/SAKO-OS")
        before = tree(self.tmp)
        res = login.apply(self.sys())
        self.assertEqual(res["status"], "blocked")
        self.assertEqual({k: v for k, v in tree(self.tmp).items() if not k.startswith("var/backups/")}, before)

    def test_blocked_unless_plasma_login_manager_is_active(self):
        link = self.tmp / "root/etc/systemd/system/display-manager.service" \
            if (self.tmp / "root").exists() else None
        link = link or next(self.tmp.rglob("display-manager.service"))
        for target in ("/usr/lib/systemd/system/sddm.service", "/usr/lib/systemd/system/gdm.service",
                       "/usr/lib/systemd/system/plasmalogin-old.service", None):
            with self.subTest(target):
                link.unlink()
                if target:
                    link.symlink_to(target)
                outside = lambda: {k: v for k, v in tree(self.tmp).items() if not k.startswith("var/backups/")}
                before = outside()
                res = login.apply(self.sys())
                self.assertEqual(res["status"], "blocked", res)
                checks = {c["id"]: c["level"] for c in res["plan"]["checks"]}
                self.assertEqual(checks["display-manager"], "fail")
                self.assertEqual(outside(), before)
                self.assertFalse(list((self.tmp).rglob("login-*/state.json")), "no transaction for a blocked apply")
        link.symlink_to("/usr/lib/systemd/system/plasmalogin.service")

    def test_lock_refuses_a_parallel_change(self):
        import fcntl
        s = self.sys()
        s.backups.mkdir(parents=True)
        with open(s.backups / "login.lock", "w") as fh:
            fcntl.flock(fh, fcntl.LOCK_EX)
            with self.assertRaises(login.HelperError):
                login.apply(self.sys())
        self.assertEqual(login.apply(self.sys())["status"], "applied")

    def test_symlinked_targets_are_not_followed(self):
        # A link planted in the greeter's home must not redirect writes.
        outside = self.tmp / "outside.txt"
        outside.write_text("keep")
        (self.greeter / ".config/kcminputrc").symlink_to(outside)
        self.assertEqual(login.apply(self.sys())["status"], "applied")
        self.assertEqual(outside.read_text(), "keep")
        self.assertFalse((self.greeter / ".config/kcminputrc").is_symlink())

    def test_invalid_transaction_ids(self):
        for bad in ("../x", "login-1", "--force", "plymouth-20261114-204524"):
            with self.assertRaises(login.HelperError):
                login.restore(self.sys(), bad)


if __name__ == "__main__":
    unittest.main()
