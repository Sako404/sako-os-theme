# SPDX-License-Identifier: AGPL-3.0-or-later
"""Logout screen component (variant C): files, launcher, engine, layout.

Nothing here touches the real session:
* the launcher and the D-Bus Exec line run under /bin/sh with every system
  path rewritten into a sandbox and a fake greeter that only prints its
  environment (the real greeter is never started);
* install/restore run in the isolated HOME of test_integration (fake
  dbus-send, dead session bus);
* the layout test renders the built QML offscreen with no session bus
  (tools/preview_logout.py); skipped without PySide6 or KDE's Logout.qml.
"""

import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))
sys.path.insert(0, str(ROOT / "tests"))

from sako_theme import build, engine, logout, manifest  # noqa: E402
from sako_theme.paths import Env  # noqa: E402
from test_integration import IsolatedTest  # noqa: E402

COMP_DIR = ROOT / "components" / "logout"
TESTED = next(iter(logout.tested(manifest.parse(COMP_DIR / "component.toml"))))
SH = shutil.which("sh") or "/bin/sh"


def built(tmp: Path) -> Path:
    """Build the component into a throwaway build dir; returns that dir."""
    env = Env(home=tmp, config_home=tmp / "cfg", data_home=tmp / "data", state_home=tmp / "state",
              repo=ROOT, cache_home=tmp / "cache", mode="installed")
    build.build_component(env, manifest.parse(COMP_DIR / "component.toml"))
    return env.build_dir / "logout"


def kde_fixture(base: Path, extra: str = "") -> Path:
    """A KDE logout folder whose fingerprint is chosen by the test."""
    d = base / "kde-logout"
    d.mkdir(parents=True, exist_ok=True)
    (d / "Logout.qml").write_text("Item {}\n" + extra)
    (d / "timer.js").write_text("// timer\n")
    return d


class ManifestAndFiles(unittest.TestCase):
    def test_manifest(self):
        comp = manifest.parse(COMP_DIR / "component.toml")
        self.assertEqual(comp.scope, "user")
        self.assertTrue(comp.explicit, "must never be installed by --all")
        self.assertEqual(comp.probe, "kde-logout")
        self.assertEqual([a.dest for a in comp.assets],
                         ["data:plasma/shells/org.sako.os.logout", "data:dbus-1/services/org.kde.LogoutPrompt.service"])
        self.assertEqual(comp.settings, (), "the component changes no KDE setting")
        self.assertEqual([a.tool for a in comp.actions], ["dbus-send"])

    def test_dbus_send_allows_only_reload_config(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        d = tmp / "x"
        d.mkdir()
        text = (COMP_DIR / "component.toml").read_text()
        for bad in ("org.freedesktop.DBus.ReloadConfig\", \"extra", "org.kde.LogoutPrompt.promptAll"):
            (d / "component.toml").write_text(text.replace('id = "logout"', 'id = "x"').replace(
                "org.freedesktop.DBus.ReloadConfig", bad, 1))
            with self.assertRaises(manifest.ManifestError):
                manifest.parse(d / "component.toml")

    def test_unknown_probe_rejected(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        d = tmp / "x"
        d.mkdir()
        (d / "component.toml").write_text('id = "x"\nname = "x"\ndescription = "x"\nscope = "user"\n'
                                          'version = "1"\n[requires]\nprobe = "anything"\n')
        with self.assertRaises(manifest.ManifestError):
            manifest.parse(d / "component.toml")

    def test_built_files_are_consistent(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        out = built(tmp)
        pkg = out / "org.sako.os.logout"
        meta = json.loads((pkg / "metadata.json").read_text())
        comp = manifest.parse(COMP_DIR / "component.toml")
        self.assertEqual(meta["KPackageStructure"], "Plasma/Shell")
        self.assertEqual(meta["KPlugin"]["Id"], "org.sako.os.logout")
        self.assertEqual(meta["KPlugin"]["Version"], comp.version)
        self.assertEqual(meta["X-Plasma-FallbackPackage"], "org.kde.plasma.desktop")
        qml = (pkg / "contents/logout/Logout.qml").read_text()
        self.assertNotIn("@@", qml)
        self.assertIn(f'import "file://{logout.KDE_LOGOUT_DIR}" as Kde', qml)
        self.assertRegex(qml, r"\nKde\.Logout \{")
        self.assertIn('color: "#0B1118"', qml)  # brand.background, from tokens
        launcher = (pkg / "sako-launch.sh").read_text()
        self.assertIn(f"kde_service={logout.KDE_SERVICE}\n", launcher)
        self.assertIn(f"kde_logout={logout.KDE_LOGOUT_DIR}\n", launcher)
        self.assertIn("export PLASMA_DEFAULT_SHELL=org.sako.os.logout", launcher)
        service = (out / "org.kde.LogoutPrompt.service").read_text()
        self.assertIn(logout.MARKER, service)
        self.assertIn("\nName=org.kde.LogoutPrompt\n", service)
        self.assertIn("org.sako.os.logout/sako-launch.sh", service)
        self.assertIn("exec /usr/lib/ksmserver-logout-greeter'", service)
        # Build output never contains the user's paths.
        self.assertNotIn(str(Path.home()), service + launcher + qml)
        self.assertTrue((pkg / "contents/logout/images/logo.svg").read_text().lstrip().startswith("<"))

    def test_python_and_launcher_fingerprints_agree(self):
        tmp = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, tmp)
        d = kde_fixture(tmp, "// é\n")
        (d / "Z.qml").write_text("z")
        (d / "a.js").write_text("a")
        (d / "README").write_text("not part of it")
        sh = subprocess.run([SH, "-c", "cd \"$1\" && ls -1 | LC_ALL=C sort | grep -E '\\.(qml|js)$' | "
                             "while IFS= read -r f; do cat \"$f\"; done | sha256sum | cut -d ' ' -f 1",
                             "sh", str(d)], capture_output=True, text=True, check=True).stdout.strip()
        self.assertEqual(logout.fingerprint(d), sh)

    def test_tested_list_parsed(self):
        comp = manifest.parse(COMP_DIR / "component.toml")
        known = logout.tested(comp)
        self.assertTrue(known)
        self.assertTrue(all(re.fullmatch(r"[0-9a-f]{64}", k) for k in known))


class Launcher(unittest.TestCase):
    """sako-launch.sh and the D-Bus Exec line under /bin/sh, in a sandbox."""

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sako-logout-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        out = self.out = built(self.tmp / "b")
        self.data = self.tmp / "data"
        self.pkg = self.data / "plasma/shells/org.sako.os.logout"
        shutil.copytree(out / "org.sako.os.logout", self.pkg)
        self.kde = kde_fixture(self.tmp)
        self.greeter = self.tmp / "fake-greeter"
        self.greeter.write_text("#!/bin/sh\necho \"GREETER shell=${PLASMA_DEFAULT_SHELL:-} args=$*\"\n")
        self.greeter.chmod(0o755)
        self.service = self.tmp / "org.kde.LogoutPrompt.service"
        self.service.write_text(f"[D-BUS Service]\nName=org.kde.LogoutPrompt\nExec={self.greeter}\n")
        self.default = self.tmp / "default-greeter"
        self.default.write_text("#!/bin/sh\necho \"DEFAULT shell=${PLASMA_DEFAULT_SHELL:-}\"\n")
        self.default.chmod(0o755)
        # Point the launcher's fixed system paths into the sandbox.
        text = (self.pkg / "sako-launch.sh").read_text()
        text = text.replace(f"kde_service={logout.KDE_SERVICE}", f"kde_service={self.service}")
        text = text.replace(f"kde_logout={logout.KDE_LOGOUT_DIR}", f"kde_logout={self.kde}")
        text = text.replace("greeter=/usr/lib/ksmserver-logout-greeter", f"greeter={self.default}")
        fp = logout.fingerprint(self.kde)
        text = text.replace(TESTED, fp)
        (self.pkg / "sako-launch.sh").write_text(text)
        self.env = {"PATH": os.environ["PATH"], "HOME": str(self.tmp / "home"), "XDG_DATA_HOME": str(self.data)}

    def run_launcher(self, env=None):
        p = subprocess.run([SH, str(self.pkg / "sako-launch.sh")], env=env or self.env,
                           capture_output=True, text=True, timeout=20)
        return p.stdout.strip(), p.stderr.strip()

    def test_all_intact_sets_sako_shell(self):
        out, err = self.run_launcher()
        self.assertEqual(out, "GREETER shell=org.sako.os.logout args=")
        self.assertIn("sako-logout: SAKO look", err)

    def test_missing_logout_qml_falls_back(self):
        (self.pkg / "contents/logout/Logout.qml").unlink()
        out, err = self.run_launcher()
        self.assertEqual(out, "GREETER shell= args=")
        self.assertIn("SAKO package incomplete", err)

    def test_missing_metadata_falls_back(self):
        (self.pkg / "metadata.json").unlink()
        self.assertEqual(self.run_launcher()[0], "GREETER shell= args=")

    def test_untested_kde_logout_falls_back(self):
        with open(self.kde / "Logout.qml", "a") as fh:
            fh.write("// changed by a KDE update\n")
        out, err = self.run_launcher()
        self.assertEqual(out, "GREETER shell= args=")
        self.assertIn("not tested with SAKO", err)

    def test_missing_kde_logout_falls_back(self):
        (self.kde / "Logout.qml").unlink()
        out, err = self.run_launcher()
        self.assertEqual(out, "GREETER shell= args=")
        self.assertIn("KDE Logout.qml not found", err)

    def test_no_sha256sum_falls_back(self):
        bin_dir = self.tmp / "bin"
        bin_dir.mkdir()
        for tool in ("sed", "head", "ls", "sort", "grep", "cat", "cut"):
            (bin_dir / tool).symlink_to(shutil.which(tool))
        out, err = self.run_launcher(dict(self.env, PATH=str(bin_dir)))
        self.assertEqual(out, "GREETER shell= args=")
        self.assertIn("cannot fingerprint", err)

    def test_greeter_command_follows_kde_service_file(self):
        self.service.write_text(f"[D-BUS Service]\nName=org.kde.LogoutPrompt\nExec={self.greeter} --x\n")
        self.assertEqual(self.run_launcher()[0], "GREETER shell=org.sako.os.logout args=--x")

    def test_missing_kde_service_uses_default_greeter_path(self):
        self.service.unlink()
        self.assertEqual(self.run_launcher()[0], "DEFAULT shell=org.sako.os.logout")

    def test_missing_greeter_fails_like_kde(self):
        self.greeter.unlink()
        p = subprocess.run([SH, str(self.pkg / "sako-launch.sh")], env=self.env, capture_output=True, text=True)
        self.assertNotEqual(p.returncode, 0, "no greeter: same outcome as KDE's own service file")

    def _exec_line(self):
        text = (self.out / "org.kde.LogoutPrompt.service").read_text()
        line = next(ln for ln in text.splitlines() if ln.startswith("Exec="))[len("Exec="):]
        m = re.fullmatch(r"/bin/sh -c '(.*)'", line)
        self.assertIsNotNone(m, "Exec must be /bin/sh -c '<script>' (verified with dbus-broker in the VM)")
        return m.group(1).replace("exec /usr/lib/ksmserver-logout-greeter", f"exec {self.default}")

    def test_service_exec_runs_launcher(self):
        p = subprocess.run([SH, "-c", self._exec_line()], env=self.env, capture_output=True, text=True)
        self.assertEqual(p.stdout.strip(), "GREETER shell=org.sako.os.logout args=")

    def test_service_exec_without_launcher_starts_kde_greeter(self):
        shutil.rmtree(self.pkg)
        p = subprocess.run([SH, "-c", self._exec_line()], env=self.env, capture_output=True, text=True)
        self.assertEqual(p.stdout.strip(), "DEFAULT shell=")
        self.assertIn("launcher missing", p.stderr)

    def test_service_exec_uses_home_without_xdg_data_home(self):
        env = dict(self.env)
        env.pop("XDG_DATA_HOME")
        home_pkg = Path(env["HOME"]) / ".local/share/plasma/shells/org.sako.os.logout"
        home_pkg.parent.mkdir(parents=True)
        shutil.copytree(self.pkg, home_pkg)
        p = subprocess.run([SH, "-c", self._exec_line()], env=env, capture_output=True, text=True)
        self.assertEqual(p.stdout.strip(), "GREETER shell=org.sako.os.logout args=")


class EngineLogout(IsolatedTest):
    """Install/restore through the real engine in the isolated HOME."""

    def setUp(self):
        super().setUp()
        self.sys = self.tmp / "sys"
        self.kde = kde_fixture(self.sys)
        greeter = self.sys / "ksmserver-logout-greeter"
        greeter.write_text("#!/bin/sh\n")
        greeter.chmod(0o755)
        svc = self.sys / "org.kde.LogoutPrompt.service"
        svc.write_text(f"[D-BUS Service]\nName=org.kde.LogoutPrompt\nExec={greeter}\n")
        self.saved = (logout.KDE_SERVICE, logout.KDE_LOGOUT_DIR, logout.tested)
        logout.KDE_SERVICE, logout.KDE_LOGOUT_DIR = svc, self.kde
        fp = logout.fingerprint(self.kde)
        logout.tested = lambda comp: {fp: "sandbox"}
        cfg = self.home / ".config"
        (cfg / "plasmashellrc").write_text("[PlasmaViews][Panel 23]\nfloating=1\n")
        self.watch = {p: p.read_bytes() for p in cfg.iterdir() if p.is_file()}

    def tearDown(self):
        logout.KDE_SERVICE, logout.KDE_LOGOUT_DIR, logout.tested = self.saved
        super().tearDown()

    def config_unchanged(self):
        cfg = self.home / ".config"
        now = {p: p.read_bytes() for p in cfg.iterdir() if p.is_file()}
        self.assertEqual(now, self.watch, "the logout component must not change any config file")

    def test_install_restore_exact(self):
        result = engine.install(engine.load_context(self.env), ["logout"])
        self.assertEqual(result["status"], "installed", result)
        pkg = self.env.data_home / "plasma/shells/org.sako.os.logout"
        svc = self.env.data_home / "dbus-1/services/org.kde.LogoutPrompt.service"
        self.assertTrue((pkg / "contents/logout/Logout.qml").is_file())
        self.assertTrue(svc.is_file())
        self.assertIn(["dbus-send", "--session", "--type=method_call", "--dest=org.freedesktop.DBus",
                       "/org/freedesktop/DBus", "org.freedesktop.DBus.ReloadConfig"], self.tool_calls())
        self.config_unchanged()  # plasmashellrc, appletsrc, kdeglobals, ...
        st = engine.status(engine.load_context(self.env))["components"]["logout"]
        self.assertTrue(st["installed"])
        self.assertEqual(st["drift"], [])
        calls = len(self.tool_calls())
        report = engine.restore(engine.load_context(self.env), result["tx"])
        self.assertEqual(report["errors"], [])
        self.assertFalse(pkg.exists())
        self.assertFalse(svc.exists())
        self.assertEqual(len(self.tool_calls()), calls, "restore needs no D-Bus call (the bus notices)")
        self.config_unchanged()

    def test_second_install_is_a_no_op(self):
        ctx = engine.load_context(self.env)
        self.assertEqual(engine.install(ctx, ["logout"])["status"], "installed")
        self.assertEqual(engine.install(engine.load_context(self.env), ["logout"])["status"], "nothing-to-do")

    def test_failed_reload_restores_everything(self):
        os.environ["SAKO_FAKE_FAIL"] = "dbus-send"
        result = engine.install(engine.load_context(self.env), ["logout"])
        self.assertEqual(result["status"], "failed-restored", result)
        self.assertFalse((self.env.data_home / "plasma/shells/org.sako.os.logout").exists())
        self.assertFalse((self.env.data_home / "dbus-1/services/org.kde.LogoutPrompt.service").exists())

    def test_changed_file_is_drift(self):
        engine.install(engine.load_context(self.env), ["logout"])
        svc = self.env.data_home / "dbus-1/services/org.kde.LogoutPrompt.service"
        svc.write_text(svc.read_text() + "# edited\n")
        st = engine.status(engine.load_context(self.env))["components"]["logout"]
        self.assertTrue(any("changed since installation" in d for d in st["drift"]), st)

    def blocked(self, needle):
        p = engine.plan(engine.load_context(self.env), ["logout"])
        self.assertTrue(any(needle in b for b in p.blockers), p.blockers)
        self.assertEqual(engine.install(engine.load_context(self.env), ["logout"])["status"], "blocked")
        self.assertFalse((self.env.data_home / "dbus-1/services").exists())

    def test_blocked_untested_kde(self):
        logout.tested = lambda comp: {"0" * 64: "other"}
        self.blocked("has not been tested with SAKO")

    def test_blocked_shell_package_override(self):
        with open(self.home / ".config/plasmashellrc", "a") as fh:
            fh.write("\n[Shell]\nShellPackage=org.kde.plasma.mobileshell\n")
        self.blocked("ShellPackage=org.kde.plasma.mobileshell")

    def test_blocked_foreign_override(self):
        svc = self.env.data_home / "dbus-1/services/org.kde.LogoutPrompt.service"
        svc.parent.mkdir(parents=True)
        svc.write_text("[D-BUS Service]\nName=org.kde.LogoutPrompt\nExec=/opt/other\n")
        p = engine.plan(engine.load_context(self.env), ["logout"])
        self.assertTrue(any("not written by SAKO" in b for b in p.blockers), p.blockers)
        self.assertEqual(svc.read_text(), "[D-BUS Service]\nName=org.kde.LogoutPrompt\nExec=/opt/other\n")

    def test_blocked_missing_greeter(self):
        (self.sys / "ksmserver-logout-greeter").unlink()
        self.blocked("logout greeter")

    def test_not_part_of_all(self):
        from sako_theme import cli
        ns = type("A", (), {"all": True, "cmd": "install", "components": []})()
        self.assertNotIn("logout", cli._ids(self.ctx, ns))

    def test_doctor_reports(self):
        from sako_theme import report
        checks = {c["id"]: c for c in report.doctor(engine.load_context(self.env))["checks"]}
        self.assertEqual(checks["logout"]["level"], "info")
        engine.install(engine.load_context(self.env), ["logout"])
        checks = {c["id"]: c for c in report.doctor(engine.load_context(self.env))["checks"]}
        for cid in ("logout:greeter", "logout:kde", "logout:service"):
            self.assertEqual(checks[cid]["level"], "ok", checks[cid])
        with open(self.kde / "Logout.qml", "a") as fh:
            fh.write("// KDE update\n")
        checks = {c["id"]: c for c in report.doctor(engine.load_context(self.env))["checks"]}
        self.assertEqual(checks["logout:kde"]["level"], "warn")


class Layout(unittest.TestCase):
    """The real built QML on KDE's real Logout.qml, offscreen (no session)."""

    def test_layout_on_screens_and_scales(self):
        try:
            import PySide6  # noqa: F401
        except ImportError:
            self.skipTest("PySide6 not installed")
        if not (logout.KDE_LOGOUT_DIR / "Logout.qml").is_file():
            self.skipTest("KDE's Logout.qml not installed")
        tmp = Path(tempfile.mkdtemp(prefix="sako-logout-preview-"))
        self.addCleanup(shutil.rmtree, tmp)
        # A copy without .git builds into $XDG_CACHE_HOME: keep it in tmp.
        env = dict(os.environ, XDG_CACHE_HOME=str(tmp / "cache"))
        subprocess.run([sys.executable, str(ROOT / "bin/sako-theme"), "build", "logout"], check=True,
                       capture_output=True, cwd=ROOT, env=env)
        p = subprocess.run([sys.executable, str(ROOT / "tools/preview_logout.py"), str(tmp / "out"), "--json"],
                           capture_output=True, text=True, timeout=600, env=env)
        data = json.loads(p.stdout[p.stdout.index("["):])
        self.assertEqual(p.returncode, 0, [r for r in data if r.get("problems")])
        self.assertTrue(all(r["background_click_cancels"] and r["halt_countdown"] for r in data))


if __name__ == "__main__":
    unittest.main()
