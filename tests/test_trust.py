# SPDX-License-Identifier: AGPL-3.0-or-later
"""Code origin check for privileged runs (engine/sako_theme/trust.py, M6 B18).

Ownership cannot be changed in an unprivileged test, so file metadata comes
from a fake lstat over a real temporary tree. The CLI test patches geteuid
and replaces the helpers with stubs: nothing here runs as root or reads the
real boot setup.
"""

import io
import os
import shutil
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "engine"))

from sako_theme import cli, trust  # noqa: E402

DIR, FILE, LINK = stat.S_IFDIR | 0o755, stat.S_IFREG | 0o644, stat.S_IFLNK | 0o777


class FakeFS:
    """lstat answers: everything root-owned and protected unless overridden."""

    def __init__(self, default_uid=0):
        self.default_uid = default_uid
        self.override: dict[Path, tuple[int, int]] = {}

    def __call__(self, path):
        path = Path(path)
        if path in self.override:
            uid, mode = self.override[path]
        else:
            uid, mode = self.default_uid, DIR if path.is_dir() else FILE
        return SimpleNamespace(st_uid=uid, st_mode=mode)


class TrustTest(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="sako-trust-"))
        self.repo = self.tmp / "usr/share/sako-os-theme"
        (self.repo / "bin").mkdir(parents=True)
        (self.repo / "bin/sako-theme").write_text("")
        (self.repo / "engine/sako_theme/sub").mkdir(parents=True)
        (self.repo / "engine/sako_theme/__init__.py").write_text("")
        (self.repo / "engine/sako_theme/sub/x.py").write_text("")
        (self.repo / "components/plymouth").mkdir(parents=True)
        (self.repo / "components/plymouth/component.toml").write_text("")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def check(self, fs, mode="installed", flag=False, sudo_uid="1000", euid=0):
        return trust.check_root_invocation(mode, self.repo, euid, sudo_uid, flag, lstat=fs)

    def test_code_paths_cover_engine_components_launcher_and_parents(self):
        paths = set(trust.code_paths(self.repo))
        for p in ("bin/sako-theme", "engine/sako_theme/__init__.py", "engine/sako_theme/sub/x.py",
                  "components/plymouth/component.toml"):
            self.assertIn(self.repo / p, paths)
        self.assertIn(Path("/"), paths)
        self.assertIn(self.repo.parent, paths)

    def test_installed_root_owned_is_allowed(self):
        self.assertEqual(self.check(FakeFS()), (True, ""))

    def test_installed_refuses_tampering(self):
        cases = {
            "file owned by a user": (self.repo / "engine/sako_theme/sub/x.py", (1000, FILE)),
            "group-writable file": (self.repo / "engine/sako_theme/__init__.py", (0, stat.S_IFREG | 0o664)),
            "world-writable parent": (self.repo.parent, (0, stat.S_IFDIR | 0o777)),
            "symlinked component": (self.repo / "components/plymouth/component.toml", (0, LINK)),
            "launcher owned by a user": (self.repo / "bin/sako-theme", (1000, FILE)),
        }
        for name, (path, meta) in cases.items():
            with self.subTest(name):
                fs = FakeFS()
                fs.override[path] = meta
                allowed, msg = self.check(fs)
                self.assertFalse(allowed)
                self.assertIn(str(path), msg)

    def test_sticky_root_directory_above_is_tolerated(self):
        fs = FakeFS()
        fs.override[self.tmp] = (0, stat.S_IFDIR | 0o1777)
        self.assertTrue(self.check(fs)[0])

    def test_development_checkout_needs_the_flag(self):
        allowed, msg = self.check(FakeFS(default_uid=1000), mode="development")
        self.assertFalse(allowed)
        self.assertIn("--development-checkout", msg)

    def test_development_checkout_with_flag(self):
        fs = FakeFS(default_uid=1000)
        for p in (Path("/"), Path("/home") if Path("/home") in trust.code_paths(self.repo) else Path("/")):
            fs.override[p] = (0, DIR)
        allowed, msg = self.check(fs, mode="development", flag=True)
        self.assertTrue(allowed, msg)
        self.assertIn("WARNING", msg)

    def test_flag_does_not_relax_the_other_rules(self):
        cases = {
            "third account": (self.repo / "engine/sako_theme/sub/x.py", (1001, FILE)),
            "writable by others": (self.repo / "engine/sako_theme/__init__.py", (1000, stat.S_IFREG | 0o666)),
            "symlink": (self.repo / "components/plymouth/component.toml", (1000, LINK)),
        }
        for name, (path, meta) in cases.items():
            with self.subTest(name):
                fs = FakeFS(default_uid=1000)
                fs.override[path] = meta
                allowed, msg = self.check(fs, mode="development", flag=True)
                self.assertFalse(allowed, name)
                self.assertIn(str(path), msg)

    def test_flag_without_sudo_uid_accepts_root_only(self):
        allowed, _ = self.check(FakeFS(default_uid=1000), mode="development", flag=True, sudo_uid=None)
        self.assertFalse(allowed)

    def test_flag_refused_for_an_installed_copy(self):
        allowed, msg = self.check(FakeFS(), mode="installed", flag=True)
        self.assertFalse(allowed)
        self.assertIn("only for a development checkout", msg)

    def test_unprivileged_runs_are_not_checked(self):
        self.assertEqual(self.check(FakeFS(default_uid=1000), mode="development", euid=1000), (True, ""))


class CliGuardTest(unittest.TestCase):
    """`sako-theme system ...` as (pretended) root from this user-owned checkout."""

    def run_cli(self, argv, sudo_uid):
        calls = []
        stub = lambda *a, **k: calls.append(a) or 0
        env = dict(os.environ, SUDO_UID=sudo_uid)
        with mock.patch.object(cli.os, "geteuid", return_value=0), \
                mock.patch.dict(os.environ, env, clear=True), \
                mock.patch("sako_theme.plymouth.main", stub), mock.patch("sako_theme.login.main", stub):
            err = io.StringIO()
            with redirect_stderr(err):
                code = cli.main(argv)
        return code, calls, err.getvalue()

    def test_refused_without_flag(self):
        if os.geteuid() == 0:
            self.skipTest("run as an ordinary user")
        for helper in ("plymouth", "login"):
            code, calls, err = self.run_cli(["system", helper, "status"], str(os.getuid()))
            self.assertEqual(code, 1)
            self.assertEqual(calls, [], "the helper must not run")
            self.assertIn("refusing to run as root", err)

    def test_flag_allows_own_checkout_with_warning(self):
        if os.geteuid() == 0:
            self.skipTest("run as an ordinary user")
        from sako_theme import paths
        if paths.MODE != "development":
            self.skipTest("not a git checkout: --development-checkout is refused here by design")
        problems = trust.origin_problems(trust.code_paths(ROOT), {0, os.getuid()})
        if problems:
            self.skipTest(f"checkout permissions do not fit the rule here: {problems[:2]}")
        code, calls, err = self.run_cli(["system", "plymouth", "status", "--development-checkout"],
                                        str(os.getuid()))
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        self.assertIn("WARNING", err)


if __name__ == "__main__":
    unittest.main()
