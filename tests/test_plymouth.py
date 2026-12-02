# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tests for the privileged Plymouth helper, in a sandbox root.

Nothing here touches the real system: SAKO_PLYMOUTH_SANDBOX points the
helper at a temporary directory used as "/", and every external tool
(plymouth-set-default-theme, mkinitcpio, limine-mkinitcpio, lsinitcpio,
snapper, journalctl) is a fake from SAKO_PLYMOUTH_FAKE_TOOLS. The helper
calls tools by absolute path from that directory only, never through PATH.

A fake initramfs is a text file listing its contents plus the theme that
was configured at build time, so tests can see exactly which theme ended up
in which image and whether an image was rebuilt.
"""

import json
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from sako_theme import build, manifest, plymouth  # noqa: E402
from sako_theme.paths import Env  # noqa: E402

FAKE = r"""#!/usr/bin/env python3
import json, os, re, sys
name = os.path.basename(sys.argv[0])
root = os.environ["SAKO_PLYMOUTH_SANDBOX"]
with open(os.environ["SAKO_TEST_LOG"], "a") as fh:
    fh.write(json.dumps([name] + sys.argv[1:]) + "\n")
def p(path): return os.path.join(root, path.lstrip("/"))
def theme():
    for line in open(p("/etc/plymouth/plymouthd.conf")):
        if line.startswith("Theme="):
            return line.strip().split("=", 1)[1]
    return "text"
def build_image(kernel):
    preset = p(f"/etc/mkinitcpio.d/{kernel}.preset")
    if os.path.isfile(preset):
        text = open(preset).read()
        img = re.search(r'default_image="([^"]+)"', text)
        kver = re.search(r'ALL_kver="([^"]+)"', text).group(1)
    else:
        # limine-mkinitcpio without a preset (after a kernel update on a
        # Limine system): the image and kernel live in <esp>/<machine-id>/<kernel>/.
        import glob
        found = glob.glob(p(f"/boot/*/{kernel}/initramfs"))
        if name != "limine-mkinitcpio" or not found:
            sys.exit(8)
        img = re.match(r"(.*)", found[0][len(p("/")) - 1:] if p("/") != "/" else found[0])
        kver = img.group(1).rsplit("/", 1)[0] + "/vmlinuz"
    t = theme()
    if not os.path.isfile(p(f"/usr/share/plymouth/themes/{t}/{t}.plymouth")):
        print(f"theme {t} not installed", file=sys.stderr); sys.exit(1)
    if os.environ.get("SAKO_FAKE_FAIL") == name:
        open(p(img.group(1)), "w").write("half-written")   # a crash mid-write
        sys.exit(1)
    lines = [f"kernel {open(p(kver)).read().strip()}", "usr/lib/modules/x/kernel.ko",
             f"usr/share/plymouth/themes/{t}/{t}.plymouth", "etc/plymouth/plymouthd.conf"]
    open(p(img.group(1)), "w").write("\n".join(lines) + "\n")
if name == "plymouth-set-default-theme":
    if any(a in ("-R", "--rebuild-initrd") for a in sys.argv[1:]):
        sys.exit(9)
    t = sys.argv[1]
    if not os.path.isfile(p(f"/usr/share/plymouth/themes/{t}/{t}.plymouth")):
        sys.exit(1)
    conf = p("/etc/plymouth/plymouthd.conf")
    text = open(conf).read()
    text = re.sub(r"^Theme=.*$", f"Theme={t}", text, flags=re.M)
    open(conf, "w").write(text)
elif name == "mkinitcpio":
    if sys.argv[1:2] != ["-p"] or len(sys.argv) != 3:
        sys.exit(9)
    build_image(sys.argv[2])
elif name == "limine-mkinitcpio":
    if len(sys.argv) != 2:
        sys.exit(9)
    build_image(sys.argv[1])
elif name == "lsinitcpio":
    path = sys.argv[2]
    data = open(path).read()
    if data == "half-written":
        sys.exit(1)
    print(data, end="")
elif name == "snapper":
    print("42")
elif name == "journalctl":
    if "--list-boots" in sys.argv:
        print(json.dumps([{"boot_id": "a" * 32}]))
    elif "-k" in sys.argv:
        if os.environ.get("SAKO_FAKE_LTS_BOOTED", "1") == "1":
            kver = os.environ.get("SAKO_FAKE_BOOTED_KVER", "6.18.60-2-cachyos-lts")
            print(f"Linux version {kver} (builder) #1 SMP")
    else:
        print("Reached target Graphical Interface.")
"""

ORIGINAL_CONF = "# Administrator customizations go in this file\n[Daemon]\nTheme=cachyos-bootanimation\n"


class Sandbox(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        # Build the real theme once into a temporary build dir.
        cls.build_tmp = Path(tempfile.mkdtemp(prefix="sako-ply-build-"))
        env = Env(home=cls.build_tmp, config_home=cls.build_tmp / "c", data_home=cls.build_tmp / "d",
                  state_home=cls.build_tmp / "s", repo=ROOT)
        comp = manifest.discover()["plymouth"]
        real_build = env.build_dir
        cls.build_dir = cls.build_tmp / "build"
        # build_component writes to env.build_dir; use a repo-shaped Env whose
        # build dir is temporary by copying the result afterwards.
        build.build_component(env, comp)
        shutil.copytree(real_build / "plymouth", cls.build_dir / "plymouth")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.build_tmp, ignore_errors=True)

    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sako-ply-"))
        self.root = self.tmp / "root"
        self.tools = self.tmp / "tools"
        self.log = self.tmp / "log"
        self.tools.mkdir()
        for t in plymouth.TOOLS:
            f = self.tools / t
            f.write_text(FAKE)
            f.chmod(0o755)
        r = self.root
        for d in ("etc/plymouth", "etc/mkinitcpio.d", "boot", "usr/lib/plymouth", "var/lib/pacman",
                  "usr/share/plymouth/themes/cachyos-bootanimation", "usr/share/plymouth/themes/text",
                  "etc/snapper/configs", "usr/bin", "usr/lib/modules/7.3.4-1-cachyos",
                  "usr/lib/modules/6.18.60-2-cachyos-lts", "boot/grub", "proc/sys/kernel",
                  "usr/share/libalpm/hooks"):
            (r / d).mkdir(parents=True, exist_ok=True)
        (r / "etc/plymouth/plymouthd.conf").write_text(ORIGINAL_CONF)
        (r / "usr/lib/plymouth/two-step.so").write_text("")
        (r / "usr/share/plymouth/themes/cachyos-bootanimation/cachyos-bootanimation.plymouth").write_text("x")
        (r / "usr/share/plymouth/themes/text/text.plymouth").write_text("x")
        (r / "etc/snapper/configs/root").write_text("")
        (r / "usr/bin/grub-btrfsd").write_text("")
        (r / "usr/lib/modules/7.3.4-1-cachyos/pkgbase").write_text("linux-cachyos\n")
        (r / "usr/lib/modules/6.18.60-2-cachyos-lts/pkgbase").write_text("linux-cachyos-lts\n")
        # The proven configuration (SUPPORTED): CachyOS, GRUB, mkinitcpio,
        # Plymouth enabled by the system (hook + 'splash'), running main kernel.
        (r / "etc/os-release").write_text('NAME="CachyOS Linux"\nID=cachyos\nID_LIKE=arch\n')
        (r / "boot/grub/grub.cfg").write_text("# grub\n")
        (r / "etc/mkinitcpio.conf").write_text(
            "MODULES=()\nHOOKS=(base systemd autodetect microcode kms modconf block keyboard "
            "sd-vconsole plymouth filesystems)\n")
        (r / "proc/cmdline").write_text("BOOT_IMAGE=/boot/vmlinuz-linux-cachyos root=UUID=x rw splash quiet\n")
        (r / "proc/sys/kernel/osrelease").write_text("7.3.4-1-cachyos\n")
        (r / "usr/share/libalpm/hooks/90-mkinitcpio-install.hook").write_text("")
        for k in ("linux-cachyos", "linux-cachyos-lts"):
            (r / f"etc/mkinitcpio.d/{k}.preset").write_text(
                f'ALL_kver="/boot/vmlinuz-{k}"\nPRESETS=(\'default\')\ndefault_image="/boot/initramfs-{k}.img"\n')
            (r / f"boot/vmlinuz-{k}").write_text(f"{k} v1\n")
        os.environ.update(SAKO_PLYMOUTH_SANDBOX=str(self.root), SAKO_PLYMOUTH_FAKE_TOOLS=str(self.tools),
                          SAKO_TEST_LOG=str(self.log))
        for k in ("SAKO_PLYMOUTH_FAIL_AT", "SAKO_FAKE_FAIL", "SAKO_FAKE_LTS_BOOTED", "SAKO_FAKE_BOOTED_KVER"):
            os.environ.pop(k, None)
        # Initial images, built with the original theme.
        for k in ("linux-cachyos", "linux-cachyos-lts"):
            self.sys().run("mkinitcpio", "-p", k)
        self.log.unlink()
        self.original = self.snapshot()

    def tearDown(self):
        for k in ("SAKO_PLYMOUTH_SANDBOX", "SAKO_PLYMOUTH_FAKE_TOOLS", "SAKO_TEST_LOG",
                  "SAKO_PLYMOUTH_FAIL_AT", "SAKO_FAKE_FAIL", "SAKO_FAKE_LTS_BOOTED", "SAKO_FAKE_BOOTED_KVER"):
            os.environ.pop(k, None)
        shutil.rmtree(self.tmp, ignore_errors=True)

    def sys(self) -> plymouth.Sys:
        return plymouth.Sys.from_environ(self.build_dir)

    def snapshot(self) -> dict:
        """Every file outside the backup directory, with content."""
        out = {}
        for p in sorted(self.root.rglob("*")):
            rel = p.relative_to(self.root).as_posix()
            if rel.startswith("var/backups"):
                continue
            out[rel] = p.read_bytes() if p.is_file() else None
        return out

    def calls(self) -> list[list[str]]:
        if not self.log.exists():
            return []
        return [json.loads(line) for line in self.log.read_text().splitlines()]

    def image(self, k="linux-cachyos") -> str:
        return (self.root / f"boot/initramfs-{k}.img").read_text()

    def assert_original(self):
        self.assertEqual(self.snapshot(), self.original)


class PreflightTest(Sandbox):
    def test_clean_system_passes(self):
        checks = plymouth.preflight(self.sys())
        self.assertEqual(plymouth.blocking(checks), [], [c for c in checks if c.level != "pass"])
        self.assert_original()  # preflight is read-only
        self.assertFalse((self.root / "var/backups").exists())

    def test_blocks(self):
        cases = {
            "build": lambda: (self.build_dir / "plymouth/sako/lock.png").rename(self.tmp / "lock.png"),
            "theme-dir": lambda: (self.root / "usr/share/plymouth/themes/sako").mkdir(),
            "fallback-kernel": lambda: (self.root / "boot/initramfs-linux-cachyos-lts.img").unlink(),
            "fallback-boot": lambda: os.environ.__setitem__("SAKO_FAKE_LTS_BOOTED", "0"),
            "pacman-lock": lambda: (self.root / "var/lib/pacman/db.lck").write_text(""),
            "kernel": lambda: (self.root / "boot/vmlinuz-linux-cachyos").unlink(),
        }
        for cid, breaker in cases.items():
            with self.subTest(cid):
                self.tearDown()
                self.setUp()
                breaker()
                try:
                    failed = {c.id for c in plymouth.blocking(plymouth.preflight(self.sys()))}
                    self.assertIn(cid, failed)
                    self.assertEqual(plymouth.apply(self.sys())["status"], "blocked")
                finally:
                    if (self.tmp / "lock.png").exists():
                        (self.tmp / "lock.png").rename(self.build_dir / "plymouth/sako/lock.png")


class ApplyRestoreTest(Sandbox):
    def test_apply_rebuilds_only_the_main_kernel(self):
        lts_before = self.image("linux-cachyos-lts")
        result = plymouth.apply(self.sys())
        self.assertEqual(result["status"], "applied", result)
        self.assertIn("themes/sako/sako.plymouth", self.image())
        self.assertEqual(self.image("linux-cachyos-lts"), lts_before)
        self.assertEqual(plymouth.configured_theme(self.sys()), "sako")
        self.assertTrue((self.root / "usr/share/plymouth/themes/cachyos-bootanimation").is_dir())
        calls = self.calls()
        self.assertIn(["mkinitcpio", "-p", "linux-cachyos"], calls)
        self.assertIn(["plymouth-set-default-theme", "sako"], calls)
        flat = [a for c in calls for a in c]
        for forbidden in ("-P", "--allpresets", "-R", "--rebuild-initrd", "linux-cachyos-lts"):
            self.assertNotIn(forbidden, flat)
        txd = self.root / "var/backups/sako-os-theme" / result["tx"]
        self.assertEqual((txd / "plymouthd.conf").read_text(), ORIGINAL_CONF)
        self.assertEqual((txd / "initramfs.img").read_bytes(),
                         self.original["boot/initramfs-linux-cachyos.img"])
        self.assertEqual(json.loads((txd / "state.json").read_text())["snapshot"], "42")

    def test_restore_returns_exact_original(self):
        plymouth.apply(self.sys())
        report = plymouth.restore(self.sys())
        self.assertEqual(report["errors"], [])
        self.assert_original()
        # Idempotent: the same transaction again changes nothing.
        again = plymouth.restore(self.sys(), report["tx"])
        self.assertEqual(again["restored"], [])
        self.assert_original()
        with self.assertRaises(plymouth.HelperError):
            plymouth.restore(self.sys())  # nothing left to restore

    def test_second_apply_is_refused_until_restore(self):
        plymouth.apply(self.sys())
        result = plymouth.apply(self.sys())
        self.assertEqual(result["status"], "blocked")
        failed = {c["id"] for c in result["checks"] if c["level"] == "fail"}
        self.assertTrue({"current-theme", "theme-dir"} <= failed)

    def test_kernel_update_after_apply_rebuilds_instead_of_copying(self):
        plymouth.apply(self.sys())
        (self.root / "boot/vmlinuz-linux-cachyos").write_text("linux-cachyos v2\n")
        report = plymouth.restore(self.sys())
        self.assertEqual(report["errors"], [])
        self.assertIn("rebuilt", " ".join(report["restored"]))
        self.assertIn("themes/cachyos-bootanimation/", self.image())
        self.assertIn("kernel linux-cachyos v2", self.image())
        self.assertEqual((self.root / "etc/plymouth/plymouthd.conf").read_text(), ORIGINAL_CONF)
        self.assertFalse((self.root / "usr/share/plymouth/themes/sako").exists())

    def test_modified_theme_dir_is_left_alone(self):
        plymouth.apply(self.sys())
        (self.root / "usr/share/plymouth/themes/sako/watermark.png").write_bytes(b"edited")
        report = plymouth.restore(self.sys())
        self.assertTrue(any("modified" in e for e in report["errors"]))
        self.assertTrue((self.root / "usr/share/plymouth/themes/sako").exists())
        # Config and image are back regardless.
        self.assertEqual((self.root / "etc/plymouth/plymouthd.conf").read_text(), ORIGINAL_CONF)
        self.assertEqual(self.image(), self.original["boot/initramfs-linux-cachyos.img"].decode())

    def test_damaged_conf_backup_is_not_restored(self):
        result = plymouth.apply(self.sys())
        txd = self.root / "var/backups/sako-os-theme" / result["tx"]
        (txd / "plymouthd.conf").write_text("[Daemon]\nTheme=evil\n")
        report = plymouth.restore(self.sys())
        self.assertTrue(any("damaged" in e for e in report["errors"]))
        self.assertNotIn("evil", (self.root / "etc/plymouth/plymouthd.conf").read_text())


class FailureTest(Sandbox):
    def test_rebuild_failure_restores_automatically(self):
        os.environ["SAKO_FAKE_FAIL"] = "mkinitcpio"
        result = plymouth.apply(self.sys())
        self.assertEqual(result["status"], "failed-restored", result)
        self.assert_original()

    def test_verification_failure_restores(self):
        os.environ["SAKO_PLYMOUTH_FAIL_AT"] = "initramfs"
        result = plymouth.apply(self.sys())
        self.assertEqual(result["status"], "failed-restored")
        self.assert_original()

    def test_crash_at_every_point_is_recoverable(self):
        for point in ("backup", "theme-dir", "conf", "before-initramfs", "initramfs"):
            with self.subTest(point):
                self.tearDown()
                self.setUp()
                os.environ["SAKO_PLYMOUTH_FAIL_AT"] = "crash:" + point
                with self.assertRaises(plymouth.SimulatedCrash):
                    plymouth.apply(self.sys())
                os.environ.pop("SAKO_PLYMOUTH_FAIL_AT")
                # A crash leaves an interrupted transaction: apply is blocked ...
                blocked = {c.id: c.detail for c in plymouth.blocking(plymouth.preflight(self.sys()))}
                self.assertIn("interrupted", blocked)
                self.assertNotIn("no SAKO transaction", blocked.get("current-theme", ""))
                # ... and restore converges on the original state.
                report = plymouth.restore(self.sys())
                self.assertEqual(report["errors"], [], report)
                self.assert_original()
                self.assertEqual(plymouth.interrupted(self.sys()), [])

    def test_half_written_image_is_replaced_from_backup(self):
        os.environ["SAKO_PLYMOUTH_FAIL_AT"] = "crash:before-initramfs"
        with self.assertRaises(plymouth.SimulatedCrash):
            plymouth.apply(self.sys())
        os.environ.pop("SAKO_PLYMOUTH_FAIL_AT")
        (self.root / "boot/initramfs-linux-cachyos.img").write_text("half-written")
        report = plymouth.restore(self.sys())
        self.assertIn("copy from backup", " ".join(report["restored"]))
        self.assert_original()

    def test_crash_during_restore_converges(self):
        for point in ("restore-conf", "restore-image"):
            with self.subTest(point):
                self.tearDown()
                self.setUp()
                plymouth.apply(self.sys())
                os.environ["SAKO_PLYMOUTH_FAIL_AT"] = "crash:" + point
                with self.assertRaises(plymouth.SimulatedCrash):
                    plymouth.restore(self.sys())
                os.environ.pop("SAKO_PLYMOUTH_FAIL_AT")
                report = plymouth.restore(self.sys())
                self.assertEqual(report["errors"], [])
                self.assert_original()


class GuardTest(Sandbox):
    def test_forbidden_rebuild_options_are_refused(self):
        s = self.sys()
        for name, args in (("mkinitcpio", ["-P"]), ("mkinitcpio", ["--allpresets"]),
                           ("plymouth-set-default-theme", ["sako", "-R"]),
                           ("plymouth-set-default-theme", ["--rebuild-initrd"])):
            with self.assertRaises(plymouth.HelperError):
                s.run(name, *args)
        with self.assertRaises(plymouth.HelperError):
            s.tool("bash")
        self.assertEqual(self.calls(), [])

    def test_real_mode_uses_absolute_tool_paths_and_needs_root(self):
        real = plymouth.Sys(Path("/"), self.build_dir)
        self.assertEqual(real.tool("mkinitcpio"), Path("/usr/bin/mkinitcpio"))
        if os.geteuid() != 0:
            with self.assertRaises(plymouth.HelperError):
                plymouth.apply(real)
            with self.assertRaises(plymouth.HelperError):
                plymouth.restore(real)

    def test_limine_backend_rebuilds_one_kernel(self):
        (self.root / "boot/grub/grub.cfg").unlink()
        (self.root / "etc/default").mkdir(parents=True)
        (self.root / "etc/default/limine").write_text('ESP_PATH="/boot"\n')
        for k in ("linux-cachyos", "linux-cachyos-lts"):
            d = self.root / f"boot/0123456789abcdef/{k}"
            d.mkdir(parents=True)
            (d / "initramfs").write_text("x")
        boot = plymouth.detect_boot(self.sys())
        self.assertEqual(boot.backend, "limine")
        self.assertEqual(boot.rebuild_args("linux-cachyos"), ("limine-mkinitcpio", ["linux-cachyos"]))
        self.assertEqual(boot.kernels["linux-cachyos"].images,
                         [self.root / "boot/0123456789abcdef/linux-cachyos/initramfs"])

    def test_limine_restore_rebuilds_and_never_copies(self):
        # The fake limine-mkinitcpio writes the preset image; point the
        # preset at the ESP path so the same file is checked.
        (self.root / "boot/grub/grub.cfg").unlink()
        (self.root / "etc/default").mkdir(parents=True)
        (self.root / "etc/default/limine").write_text('ESP_PATH="/boot"\n')
        for k in ("linux-cachyos", "linux-cachyos-lts"):
            d = self.root / f"boot/0123456789abcdef/{k}"
            d.mkdir(parents=True)
            preset = self.root / f"etc/mkinitcpio.d/{k}.preset"
            preset.write_text(preset.read_text().replace(f"/boot/initramfs-{k}.img",
                                                         f"/boot/0123456789abcdef/{k}/initramfs"))
            self.sys().run("limine-mkinitcpio", k)
        self.log.unlink()
        lts = (self.root / "boot/0123456789abcdef/linux-cachyos-lts/initramfs").read_text()
        result = plymouth.apply(self.sys())
        self.assertEqual(result["status"], "applied", result)
        self.assertEqual((self.root / "boot/0123456789abcdef/linux-cachyos-lts/initramfs").read_text(), lts)
        report = plymouth.restore(self.sys())
        self.assertEqual(report["errors"], [])
        self.assertIn("rebuilt", " ".join(report["restored"]))
        calls = self.calls()
        self.assertEqual([c for c in calls if c[0] in ("mkinitcpio", "limine-mkinitcpio")],
                         [["limine-mkinitcpio", "linux-cachyos"]] * 2)

    def test_limine_without_presets_after_a_kernel_update(self):
        # Found in the VM (2026-12-02): on CachyOS with Limine a kernel update
        # removes /etc/mkinitcpio.d/*.preset and limine-mkinitcpio writes no
        # new ones. Kernels must still be found by their image on the ESP, so
        # that status sees them and restore rebuilds every image with 'sako'.
        (self.root / "boot/grub/grub.cfg").unlink()
        (self.root / "etc/default").mkdir(parents=True)
        (self.root / "etc/default/limine").write_text('ESP_PATH="/boot"\n')
        for k in ("linux-cachyos", "linux-cachyos-lts"):
            d = self.root / f"boot/0123456789abcdef/{k}"
            d.mkdir(parents=True)
            (d / "vmlinuz").write_text(f"{k} v1\n")
            preset = self.root / f"etc/mkinitcpio.d/{k}.preset"
            preset.write_text(preset.read_text().replace(f"/boot/initramfs-{k}.img", f"/boot/0123456789abcdef/{k}/initramfs")
                              .replace(f"/boot/vmlinuz-{k}", f"/boot/0123456789abcdef/{k}/vmlinuz"))
            self.sys().run("limine-mkinitcpio", k)
        self.assertEqual(plymouth.apply(self.sys())["status"], "applied")
        # The update: new kernels, presets gone, every image rebuilt with the
        # configured theme ('sako').
        for k in ("linux-cachyos", "linux-cachyos-lts"):
            (self.root / f"etc/mkinitcpio.d/{k}.preset").unlink()
            (self.root / f"boot/0123456789abcdef/{k}/vmlinuz").write_text(f"{k} v2\n")
            self.sys().run("limine-mkinitcpio", k)
        boot = plymouth.detect_boot(self.sys())
        self.assertEqual(sorted(boot.kernels), ["linux-cachyos", "linux-cachyos-lts"])
        self.assertEqual(boot.kernels["linux-cachyos"].vmlinuz,
                         self.root / "boot/0123456789abcdef/linux-cachyos/vmlinuz")
        self.assertEqual(len(plymouth.status(self.sys())["images_with_sako"]), 2)
        self.log.unlink()
        report = plymouth.restore(self.sys())
        self.assertEqual(report["errors"], [], report)
        self.assertEqual(plymouth.status(self.sys())["images_with_sako"], [])
        self.assertEqual(sorted(c for c in self.calls() if c[0] == "limine-mkinitcpio"),
                         [["limine-mkinitcpio", "linux-cachyos"], ["limine-mkinitcpio", "linux-cachyos-lts"]])
        # Stale image folders of removed kernels are ignored.
        stale = self.root / "boot/0123456789abcdef/linux-old/initramfs"
        stale.parent.mkdir()
        stale.write_text("x")
        self.assertNotIn("linux-old", plymouth.detect_boot(self.sys()).kernels)

    def test_cli_install_all_never_includes_system_components(self):
        from sako_theme import cli, engine
        ctx = engine.load_context()
        args = SimpleNamespace(all=True, components=[], cmd="install")
        self.assertNotIn("plymouth", cli._ids(ctx, args))
        plan = engine.plan(ctx, ["plymouth"], do_build=False)
        self.assertTrue(any("system component" in b for b in plan.blockers))
        self.assertEqual(plan.steps, [])

    def test_built_theme_is_valid(self):
        self.assertEqual(plymouth.check_source(self.sys()), [])
        text = (self.build_dir / "plymouth/sako/sako.plymouth").read_text()
        self.assertIn("BackgroundStartColor=0x0B1118", text)
        self.assertIn("ModuleName=two-step", text)
        self.assertNotIn("@@", text)


class HardeningTest(Sandbox):
    """W1 (M6): only proven configurations, Plymouth enabled by the system,
    main kernel = running kernel, restore covers every image with 'sako'."""

    def blocked_before_change(self, cid):
        failed = {c.id: c.detail for c in plymouth.blocking(plymouth.preflight(self.sys()))}
        self.assertIn(cid, failed, failed)
        self.assertEqual(plymouth.apply(self.sys())["status"], "blocked")
        self.assert_original()
        self.assertFalse((self.root / "var/backups").exists(), "a blocked apply must not create a backup")
        self.assertEqual([c for c in self.calls() if c[0] in ("mkinitcpio", "limine-mkinitcpio",
                                                               "plymouth-set-default-theme")], [])
        return failed[cid]

    def case(self, breaker, cid):
        self.tearDown()
        self.setUp()
        breaker(self.root)
        self.original = self.snapshot()  # the broken setup is the baseline
        return self.blocked_before_change(cid)

    def test_unsupported_configurations_are_blocked(self):
        r = None
        cases = {
            "distro arch": (lambda r: (r / "etc/os-release").write_text("ID=arch\n"), "config"),
            "distro unknown": (lambda r: (r / "etc/os-release").unlink(), "config"),
            "no boot loader": (lambda r: (r / "boot/grub/grub.cfg").unlink(), "config"),
            "systemd-boot": (lambda r: ((r / "boot/grub/grub.cfg").unlink(),
                                        (r / "boot/loader").mkdir(),
                                        (r / "boot/loader/loader.conf").write_text("")), "config"),
            "refind": (lambda r: ((r / "boot/grub/grub.cfg").unlink(),
                                  (r / "boot/refind_linux.conf").write_text("")), "config"),
            "two loaders": (lambda r: ((r / "boot/loader").mkdir(),
                                       (r / "boot/loader/loader.conf").write_text("")), "config"),
            "dracut hook": (lambda r: (r / "usr/share/libalpm/hooks/90-dracut-install.hook").write_text(""),
                            "backend-support"),
            "booster": (lambda r: (r / "usr/bin/booster").write_text(""), "backend-support"),
            "uki preset": (lambda r: (r / "etc/mkinitcpio.d/linux-cachyos.preset").write_text(
                (r / "etc/mkinitcpio.d/linux-cachyos.preset").read_text()
                + 'default_uki="/efi/EFI/Linux/arch.efi"\n'), "backend-support"),
        }
        for name, (breaker, cid) in cases.items():
            with self.subTest(name):
                self.case(breaker, cid)

    def test_plymouth_must_be_enabled_by_the_system(self):
        conf = "etc/mkinitcpio.conf"
        cases = {
            "no plymouth hook": (lambda r: (r / conf).write_text("HOOKS=(base systemd autodetect filesystems)\n"),
                                 "plymouth-hook"),
            "drop-in removes it": (lambda r: ((r / "etc/mkinitcpio.conf.d").mkdir(),
                                              (r / "etc/mkinitcpio.conf.d/90-x.conf").write_text(
                                                  "HOOKS=(base udev autodetect filesystems)\n")), "plymouth-hook"),
            "no splash": (lambda r: (r / "proc/cmdline").write_text("root=UUID=x rw quiet\n"), "splash-param"),
            "nosplash": (lambda r: (r / "proc/cmdline").write_text("rw splash nosplash\n"), "splash-param"),
            "plymouth disabled": (lambda r: (r / "proc/cmdline").write_text("rw splash plymouth.enable=0\n"),
                                  "splash-param"),
            "custom preset config without hook": (lambda r: (
                (r / "etc/mkinitcpio-custom.conf").write_text("HOOKS=(base udev filesystems)\n"),
                (r / "etc/mkinitcpio.d/linux-cachyos.preset").write_text(
                    (r / "etc/mkinitcpio.d/linux-cachyos.preset").read_text()
                    + 'ALL_config="/etc/mkinitcpio-custom.conf"\n')), "plymouth-hook"),
        }
        for name, (breaker, cid) in cases.items():
            with self.subTest(name):
                self.case(breaker, cid)

    def test_hook_variants_that_pass(self):
        cases = {
            "sd-plymouth": lambda r: (r / "etc/mkinitcpio.conf").write_text(
                "HOOKS=(base systemd sd-plymouth autodetect filesystems)\n"),
            "added by a drop-in": lambda r: ((r / "etc/mkinitcpio.conf").write_text(
                "HOOKS=(base systemd autodetect filesystems)\n"),
                (r / "etc/mkinitcpio.conf.d").mkdir(),
                (r / "etc/mkinitcpio.conf.d/50-ply.conf").write_text("HOOKS+=(plymouth)\n")),
        }
        for name, breaker in cases.items():
            with self.subTest(name):
                self.tearDown()
                self.setUp()
                breaker(self.root)
                checks = {c.id: c.level for c in plymouth.preflight(self.sys())}
                self.assertEqual(checks["plymouth-hook"], "pass")

    def test_main_kernel_is_the_running_kernel(self):
        (self.root / "proc/sys/kernel/osrelease").write_text("6.18.60-2-cachyos-lts\n")
        os.environ["SAKO_FAKE_BOOTED_KVER"] = "7.3.4-1-cachyos"  # the other kernel was booted once
        self.original = self.snapshot()
        main_before = self.image()
        result = plymouth.apply(self.sys())
        self.assertEqual(result["status"], "applied", result)
        self.assertEqual(result["kernel"], "linux-cachyos-lts")
        self.assertIn("themes/sako/sako.plymouth", self.image("linux-cachyos-lts"))
        self.assertEqual(self.image(), main_before)
        self.assertEqual(plymouth.restore(self.sys())["errors"], [])
        self.assert_original()

    def test_unknown_running_kernel_or_bad_choice_is_blocked(self):
        self.case(lambda r: (r / "proc/sys/kernel/osrelease").write_text("9.9.9-unknown\n"), "kernel-choice")
        self.tearDown()
        self.setUp()
        failed = {c.id for c in plymouth.blocking(plymouth.preflight(self.sys(), "bad name!"))}
        self.assertIn("kernel-choice", failed)
        failed = {c.id for c in plymouth.blocking(plymouth.preflight(self.sys(), "linux-zen"))}
        self.assertIn("kernel", failed)
        self.assert_original()

    def simulate_kernel_update(self):
        """What pacman's mkinitcpio hook does after a kernel update: every
        preset is rebuilt with the theme plymouthd.conf names (here: sako)."""
        for k in ("linux-cachyos", "linux-cachyos-lts"):
            (self.root / f"boot/vmlinuz-{k}").write_text(f"{k} v2\n")
            self.sys().run("mkinitcpio", "-p", k)

    def test_restore_covers_every_image_after_an_update(self):
        self.assertEqual(plymouth.apply(self.sys())["status"], "applied")
        self.simulate_kernel_update()
        st = plymouth.status(self.sys())
        self.assertEqual(len(st["images_with_sako"]), 2, st)
        self.log.unlink()
        report = plymouth.restore(self.sys())
        self.assertEqual(report["errors"], [], report)
        for k in ("linux-cachyos", "linux-cachyos-lts"):
            self.assertNotIn("themes/sako/", self.image(k), k)
            self.assertIn("cachyos-bootanimation", self.image(k))
        self.assertEqual(plymouth.status(self.sys())["images_with_sako"], [])
        rebuilds = [c for c in self.calls() if c[0] == "mkinitcpio"]
        self.assertEqual(sorted(rebuilds), [["mkinitcpio", "-p", "linux-cachyos"],
                                            ["mkinitcpio", "-p", "linux-cachyos-lts"]])
        self.assertFalse((self.root / "usr/share/plymouth/themes/sako").exists())
        self.assertEqual(plymouth.configured_theme(self.sys()), "cachyos-bootanimation")
        # Idempotent.
        again = plymouth.restore(self.sys(), report["tx"])
        self.assertEqual(again["errors"], [])

    def test_restore_of_other_images_needs_the_original_conf(self):
        result = plymouth.apply(self.sys())
        self.simulate_kernel_update()
        txd = self.root / "var/backups/sako-os-theme" / result["tx"]
        (txd / "plymouthd.conf").write_text("damaged")
        report = plymouth.restore(self.sys())
        self.assertTrue(any("plymouthd.conf is not original" in e for e in report["errors"]), report)
        self.assertIn("themes/sako/", self.image("linux-cachyos-lts"), "must not rebuild with sako configured")

    def test_failed_rebuild_of_another_image_is_reported_and_converges(self):
        plymouth.apply(self.sys())
        self.simulate_kernel_update()
        os.environ["SAKO_PLYMOUTH_FAIL_AT"] = "crash:restore-other-image"
        with self.assertRaises(plymouth.SimulatedCrash):
            plymouth.restore(self.sys())
        os.environ.pop("SAKO_PLYMOUTH_FAIL_AT")
        self.assertTrue(plymouth.interrupted(self.sys()))
        report = plymouth.restore(self.sys())
        self.assertEqual(report["errors"], [], report)
        self.assertEqual(plymouth.status(self.sys())["images_with_sako"], [])
        self.assertEqual(plymouth.interrupted(self.sys()), [])

    def test_never_rebuilds_all_presets(self):
        plymouth.apply(self.sys())
        self.simulate_kernel_update()
        plymouth.restore(self.sys())
        flat = [a for c in self.calls() for a in c]
        for forbidden in ("-P", "--allpresets", "-R", "--rebuild-initrd"):
            self.assertNotIn(forbidden, flat)

if __name__ == "__main__":
    unittest.main()
