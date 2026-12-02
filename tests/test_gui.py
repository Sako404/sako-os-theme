# SPDX-License-Identifier: AGPL-3.0-or-later
"""SAKO Theme Manager (M4) tests. Offscreen Qt, temporary XDG config with a
known colour scheme, dead D-Bus. The GUI talks to FakeRunner (canned JSON,
no process is started), so nothing here can change the desktop.

Skipped when PySide6 or Kirigami is missing (the CLI does not need them).
"""

import ast
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GUI = ROOT / "gui" / "sako_theme_manager"
sys.path.insert(0, str(ROOT / "gui"))

_TMP = tempfile.mkdtemp(prefix="sako-gui-test-")
shutil.copy("/usr/share/color-schemes/BreezeDark.colors" if Path("/usr/share/color-schemes/BreezeDark.colors").exists()
            else ROOT / "build/colors/SAKO.colors", Path(_TMP) / "kdeglobals")
os.environ.update(QT_QPA_PLATFORM="offscreen", QT_QPA_PLATFORMTHEME="kde", XDG_CONFIG_HOME=_TMP,
                  XDG_CONFIG_DIRS=_TMP, DBUS_SESSION_BUS_ADDRESS=f"unix:path={_TMP}/no-bus")

try:
    from PySide6.QtCore import Q_ARG, QMetaObject, Qt
    from PySide6.QtTest import QTest
    HAVE_QT = (Path("/usr/lib/qt6/qml/org/kde/kirigami/qmldir").exists())
except ImportError:  # pragma: no cover
    HAVE_QT = False

# Emitted by Kirigami's PageRow for every pushed page; harmless (the page is
# placed right after creation). Any other QML warning fails the tests.
KNOWN = re.compile(r"Created graphical object was not placed in the graphics scene")


class StaticRulesTest(unittest.TestCase):
    """Project rule (CONTRIBUTING.md): no install logic and no file writes in gui/."""

    FORBIDDEN_CALLS = {"open", "write_text", "write_bytes", "unlink", "rmtree", "remove", "rename", "replace",
                       "mkdir", "copy", "copy2", "copytree", "move", "system", "popen", "run", "call",
                       "check_call", "check_output", "Popen", "execv", "execvp", "chmod"}

    def py_files(self):
        return sorted(GUI.rglob("*.py"))

    def test_no_engine_imports_or_process_modules(self):
        for f in self.py_files():
            tree = ast.parse(f.read_text(), str(f))
            for node in ast.walk(tree):
                if isinstance(node, (ast.Import, ast.ImportFrom)):
                    names = [a.name for a in node.names] + ([node.module] if isinstance(node, ast.ImportFrom) and node.module else [])
                    for n in names:
                        self.assertFalse(n.startswith("sako_theme") and not n.startswith("sako_theme_manager"),
                                         f"{f.name}: imports the engine ({n})")
                        self.assertNotIn(n.split(".")[0], {"subprocess", "shutil", "tempfile", "pty"},
                                         f"{f.name}: imports {n}")

    def test_no_file_writing_calls(self):
        for f in self.py_files():
            tree = ast.parse(f.read_text(), str(f))
            for node in ast.walk(tree):
                if isinstance(node, ast.Call):
                    fn = node.func
                    name = fn.attr if isinstance(fn, ast.Attribute) else fn.id if isinstance(fn, ast.Name) else ""
                    if name in self.FORBIDDEN_CALLS:
                        # str.replace on plain strings is fine; allow only that form.
                        if name == "replace" and isinstance(fn, ast.Attribute) and not isinstance(fn.value, ast.Name):
                            continue
                        self.fail(f"{f.name}:{node.lineno}: call to {name}()")

    def test_no_sudo_or_privileged_calls(self):
        for f in self.py_files():
            text = f.read_text()
            self.assertNotRegex(text, r"""["'](sudo|pkexec|doas|run0)["']""", f.name)
        for f in GUI.rglob("*.qml"):
            text = f.read_text()
            self.assertNotIn("Qt.openUrlExternally", text, f.name)
            self.assertNotRegex(text, r"\bXMLHttpRequest\b", f.name)

    def test_runner_only_starts_the_cli(self):
        text = (GUI / "runner.py").read_text()
        self.assertIn("proc.setProgram(sys.executable)", text)
        self.assertEqual(text.count("setProgram("), 1)


@unittest.skipUnless(HAVE_QT, "PySide6/Kirigami not installed")
class RunnerTest(unittest.TestCase):
    def test_changing_commands(self):
        from sako_theme_manager.runner import is_changing
        self.assertTrue(is_changing(["install", "--yes", "colors"]))
        self.assertTrue(is_changing(["restore", "1"]))
        self.assertFalse(is_changing(["restore", "1", "--dry-run"]))
        self.assertFalse(is_changing(["plan", "colors"]))
        self.assertFalse(is_changing(["status"]))
        for args in (["terminal", "install", "--core-only", "--yes", "--expect-plan", "c" * 64],
                     ["terminal", "restore", "1", "--yes"], ["terminal", "uninstall", "--yes"]):
            self.assertTrue(is_changing(args), args)
        for args in (["terminal"], ["terminal", "status"], ["terminal", "verify"], ["terminal", "plan", "--core-only"],
                     ["terminal", "backups"], ["terminal", "restore", "1", "--dry-run"],
                     ["terminal", "uninstall", "--dry-run"]):
            self.assertFalse(is_changing(args), args)

    def test_parse(self):
        from sako_theme_manager.runner import parse
        self.assertEqual(parse('{"a": 1}', "", 0), ({"a": 1}, ""))
        self.assertEqual(parse('{"error": "boom"}', "", 1), (None, "boom"))
        self.assertEqual(parse("not json", "trace", 1), (None, "trace"))
        self.assertEqual(parse("", "", 2)[1], "no output (exit code 2)")

    def test_privileged_system_actions_are_refused(self):
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from sako_theme_manager.runner import CliRunner
        r = CliRunner("/nonexistent")
        for action in ("apply", "restore", "preflight"):
            with self.assertRaises(ValueError):
                r.request(["system", "plymouth", action])

    def test_real_cli_round_trip(self):
        """One real read-only call through QProcess (about: reads tokens only)."""
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])
        from sako_theme_manager.runner import CliRunner
        r, got = CliRunner(), []
        r.finished.connect(lambda *a: got.append(a))
        r.request(["about"])
        for _ in range(100):
            if got:
                break
            QTest.qWait(50)
        self.assertTrue(got, "no answer from sako-theme about")
        _, args, code, data, error = got[0]
        self.assertEqual((args, code, error), (["about"], 0, ""))
        self.assertEqual(data["json_contract"], 1)


@unittest.skipUnless(HAVE_QT, "PySide6/Kirigami not installed")
class AppTest(unittest.TestCase):
    """The real QML with the fake runner."""

    @classmethod
    def setUpClass(cls):
        from sako_theme_manager import app as app_mod
        from sako_theme_manager.backend import Backend
        from sako_theme_manager.fake import FakeRunner
        cls.warnings = []
        cls.runner = FakeRunner()
        cls.backend = Backend(cls.runner)
        cls.app, cls.engine, _ = app_mod.create(cls.backend)
        cls.engine.warnings.connect(lambda ws: cls.warnings.extend(w.toString() for w in ws))
        cls.root = cls.engine.rootObjects()[0]
        cls.root.setProperty("width", 1280)
        cls.root.setProperty("height", 800)
        cls.root.show()
        cls.backend.refresh()
        QTest.qWait(300)

    def setUp(self):
        QTest.qWait(150)  # let answers of the previous test arrive first
        self.root.setProperty("lastError", "")
        self.runner.calls.clear()
        self.warnings.clear()

    def tearDown(self):
        bad = [w for w in self.warnings if not KNOWN.search(w)]
        self.assertFalse(bad, bad)

    def nav(self, page, open_=""):
        QMetaObject.invokeMethod(self.root, "navigate", Q_ARG("QVariant", page), Q_ARG("QVariant", open_))
        QTest.qWait(300)

    def page(self, name):
        from PySide6.QtCore import QObject
        return self.root.findChild(QObject, name)

    def selection(self):
        v = self.page("componentsPage").property("selectedIds")
        return list(v.toVariant() if hasattr(v, "toVariant") else v)

    def wait(self, cond, ms=3000):
        for _ in range(ms // 25):
            if cond():
                return True
            QTest.qWait(25)
        return cond()

    def test_loads_without_qml_errors_and_reads_status(self):
        self.assertTrue(self.engine.rootObjects())
        self.assertTrue(self.backend.property("components"))
        self.assertIn("components", self.backend.property("status"))
        for page in ("overview", "components", "terminal", "backups", "diagnostics", "about"):
            self.nav(page)
            self.assertEqual(self.root.property("currentPage"), page)
        # Visiting pages only reads.
        self.assertFalse([c for c in self.runner.calls if c[0] in ("install", "restore", "uninstall", "recover")])

    def test_repeated_refresh_and_previews_cause_no_qml_errors(self):
        # Found in a live session: Repeaters inside Kirigami.FormLayout broke
        # ("Cannot read property 'Accessible' of null") on every data refresh.
        for page in ("overview", "about"):
            self.nav(page)
            for _ in range(3):
                self.backend.refresh()
                QTest.qWait(150)
        self.nav("components")
        for cid in ("colors", "lockscreen", "colors", "splash", "wallpapers", "colors"):
            self.nav("components", "preview:" + cid)
            QTest.qWait(150)

    def test_plan_confirm_apply_passes_the_fingerprint(self):
        self.backend.makePlan(["colors", "lockscreen"])
        self.assertTrue(self.wait(lambda: self.backend.property("plan").get("steps")))
        plan = self.backend.property("plan")
        self.assertEqual(plan["components"], ["colors", "wallpapers", "lockscreen"])
        self.assertTrue(self.backend.canApply())
        self.backend.apply()
        self.assertTrue(self.wait(lambda: any(c[0] == "install" for c in self.runner.calls)))
        install = next(c for c in self.runner.calls if c[0] == "install")
        self.assertEqual(install[:3], ["install", "--yes", "--expect-plan"])
        self.assertEqual(install[3], plan["fingerprint"])
        self.assertEqual(install[4:], ["colors", "lockscreen"])
        self.assertTrue(self.wait(lambda: self.backend.property("result").get("data")))
        self.assertEqual(self.backend.property("result")["data"]["status"], "installed")
        # A refresh follows every change.
        self.assertTrue(self.wait(lambda: ["status"] in self.runner.calls))
        for c in ("colors", "wallpapers", "lockscreen"):
            self.runner.installed.pop(c, None)
        self.runner.backups.clear()

    def test_apply_needs_a_plan_without_blockers(self):
        self.backend.clearPlan()
        self.backend.apply()
        self.backend.makePlan(["plymouth"])
        self.assertTrue(self.wait(lambda: self.backend.property("plan").get("blockers")))
        self.assertFalse(self.backend.canApply())
        self.backend.apply()
        QTest.qWait(100)
        self.assertFalse([c for c in self.runner.calls if c[0] == "install"])

    def test_restore_needs_a_dry_run_first(self):
        self.runner.backups.append({"id": "20261101-000000", "components": ["fonts"], "status": "applied",
                                    "created": "x", "updated": "x"})
        try:
            self.backend.restore("20261101-000000")
            QTest.qWait(100)
            self.assertFalse([c for c in self.runner.calls if c[0] == "restore"])
            self.nav("backups", "restore:20261101-000000")
            self.assertTrue(self.wait(lambda: self.backend.property("restorePlan").get("dry_run")))
            self.assertIn(["restore", "20261101-000000", "--dry-run"], self.runner.calls)
            self.backend.restore("20261101-000000")
            self.assertTrue(self.wait(lambda: ["restore", "20261101-000000"] in self.runner.calls))
        finally:
            self.runner.backups[:] = [b for b in self.runner.backups if b["id"] != "20261101-000000"]

    def test_no_second_change_while_one_runs(self):
        self.backend._activity = "Applying the plan"
        try:
            self.backend.recover()
            self.runner.interrupted = ["20261102-000000"]
            self.backend._status = {**self.backend._status, "interrupted": ["20261102-000000"]}
            self.backend.recover()
            QTest.qWait(100)
            self.assertFalse([c for c in self.runner.calls if c[0] == "recover"])
        finally:
            self.backend._activity = ""
            self.runner.interrupted = []

    def test_engine_lock_held_elsewhere_blocks_changes(self):
        self.backend._status = {**self.backend._status, "busy": True}
        try:
            self.assertTrue(self.backend.property("busy"))
            self.backend._restore_plan = {"tx": "x", "dry_run": True}
            self.backend.restore("x")
            QTest.qWait(100)
            self.assertFalse([c for c in self.runner.calls if c[0] == "restore"])
        finally:
            self.backend._status = {**self.backend._status, "busy": False}

    def test_own_dry_run_lock_does_not_leave_the_gui_busy(self):
        # Found in the VM: the start-up `status` ran while our own restore
        # dry run held the engine lock, reported busy, and every change
        # stayed disabled. After the dry run the status is read again.
        self.backend._status = {**self.backend._status, "busy": True}
        self.backend.previewRestore("20261113-200731")
        self.assertTrue(self.wait(lambda: not self.backend.property("restorePlan").get("loading")))
        self.assertTrue(self.wait(lambda: not self.backend.property("busy")))
        calls = [c[0] for c in self.runner.calls]
        self.assertGreater(calls.index("status"), calls.index("restore"))

    def test_window_stays_open_while_a_change_runs(self):
        self.backend._activity = "Applying the plan"
        self.backend.activityChanged.emit()
        try:
            self.root.close()
            QTest.qWait(100)
            self.assertTrue(self.root.isVisible())
            self.assertIn("still running", self.root.property("lastError"))
        finally:
            self.backend._activity = ""
            self.backend.activityChanged.emit()
            self.root.setProperty("lastError", "")
            self.root.show()

    def test_ids_that_look_like_options_are_refused(self):
        self.backend.makePlan(["--force"])
        self.backend.loadPreview("../x")
        self.backend.previewRestore("--component")
        self.backend.previewUninstall(["colors", "-x"])
        QTest.qWait(100)
        self.assertEqual(self.runner.calls, [])

    def test_preview_only_shows_files_from_build(self):
        from sako_theme_manager.backend import _with_urls
        build = Path(_TMP) / "cache" / "sako-os-theme" / "build"
        inside = str(build / "lookandfeel/x/Splash.qml")
        raw = {"images": [{"path": "/etc/passwd", "label": "a"}, {"path": str(build / "a#b.png"), "label": "b"},
                          {"path": str(build / ".." / "evil.png"), "label": "c"}],
               "qml": ["/tmp/evil.qml", inside], "dependency_images": {"w": [{"path": "/x.jpg", "label": "x"}]},
               "build_dir": str(build)}
        data = _with_urls(raw)
        self.assertEqual([i["label"] for i in data["images"]], ["b"])
        self.assertTrue(data["images"][0]["url"].endswith("a%23b.png"))
        self.assertEqual(data["qml"], [Path(inside).as_uri()])
        self.assertEqual(data["dependency_images"], {"w": []})
        # Without a usable build directory from the engine nothing is shown.
        for bad in (None, "relative/build", 5):
            self.assertEqual(_with_urls({**raw, "build_dir": bad})["images"], [])
            self.assertEqual(_with_urls({**raw, "build_dir": bad})["qml"], [])

    def test_system_component_has_no_action_button(self):
        text = (GUI / "qml" / "ComponentsPage.qml").read_text()
        sys_block = text[text.index("System components (advanced"):]
        self.assertNotIn("backend.apply", sys_block)
        self.assertNotIn("makePlan", sys_block)

    def test_keyboard_navigation(self):
        self.nav("components")
        self.backend.clearPlan()
        # Tab moves focus through the page; Space on a focused row selects it.
        seen = set()
        for _ in range(40):
            QTest.keyClick(self.root, Qt.Key_Tab)
            item = self.root.activeFocusItem()
            if item is not None:
                seen.add(item.metaObject().className())
        self.assertTrue(any("CheckBox" in n or "ItemDelegate" in n for n in seen), seen)
        # Ctrl+5 opens Diagnostics, Ctrl+3 Terminal, Ctrl+2 Desktop (drawer shortcuts).
        QTest.keyClick(self.root, Qt.Key_3, Qt.ControlModifier)
        QTest.qWait(200)
        self.assertEqual(self.root.property("currentPage"), "terminal")
        QTest.keyClick(self.root, Qt.Key_5, Qt.ControlModifier)
        QTest.qWait(200)
        self.assertEqual(self.root.property("currentPage"), "diagnostics")
        QTest.keyClick(self.root, Qt.Key_2, Qt.ControlModifier)
        QTest.qWait(200)
        self.assertEqual(self.root.property("currentPage"), "components")

    def test_status_chips_are_not_tab_stops(self):
        # Found in the VM: Tab stopped on the "Applied" chip in Backups.
        saved = self.runner.backups
        self.runner.backups = [{"id": "20261113-200731", "components": ["colors"], "status": "applied",
                                "created": "2026-11-13T20:07:31", "updated": "2026-11-13T20:07:32"}]
        self.addCleanup(setattr, self.runner, "backups", saved)
        self.backend.refresh()
        self.nav("backups")
        self.assertTrue(self.wait(lambda: self.backend.property("backups")))
        seen = []
        for _ in range(12):
            QTest.keyClick(self.root, Qt.Key_Tab)
            item = self.root.activeFocusItem()
            seen.append(item.metaObject().className() if item is not None else "")
        self.assertFalse([n for n in seen if "Chip" in n], seen)
        self.assertTrue([n for n in seen if "Button" in n], seen)

    def test_keyboard_selects_a_component(self):
        self.nav("components")
        before = self.root.activeFocusItem()
        for _ in range(60):
            QTest.keyClick(self.root, Qt.Key_Tab)
            item = self.root.activeFocusItem()
            if item is not None and "CheckBox" in item.metaObject().className():
                break
        else:
            self.fail("no checkbox reachable with Tab")
        self.assertIsNot(item, before)
        self.assertFalse(item.property("checked"))
        QTest.keyClick(self.root, Qt.Key_Space)
        QTest.qWait(50)
        self.assertTrue(item.property("checked"))
        QTest.keyClick(self.root, Qt.Key_Space)
        QTest.qWait(50)
        self.assertFalse(item.property("checked"))

    # ---------------------------------------------------- terminal theme (M4-D)

    def test_terminal_page_reads_only(self):
        self.nav("terminal")
        self.assertTrue(self.wait(lambda: self.page("terminalPage") is not None))
        self.assertEqual(self.backend.property("terminal")["project"], "SAKO Terminal Theme")
        self.assertFalse([c for c in self.runner.calls if c[0] in ("install", "restore", "uninstall", "recover")])

    def test_terminal_page_never_drives_the_desktop_engine(self):
        # The terminal page only uses the terminal actions (its own scripts
        # through `sako-theme terminal`), never the desktop install/restore.
        text = (GUI / "qml" / "TerminalPage.qml").read_text()
        for forbidden in ("backend.apply()", "backend.makePlan(", "backend.restore(", "backend.previewRestore(",
                          "backend.uninstall(", "backend.previewUninstall("):
            self.assertNotIn(forbidden, text)
        # Its commands shown for copying are never run (CommandRow copies).
        for qml in (GUI / "qml").glob("*.qml"):
            text = qml.read_text()
            self.assertNotIn("commands.install", text.replace(" ", ""), qml.name)
        row = (GUI / "qml" / "CommandRow.qml").read_text()
        self.assertIn("copyText", row)
        self.assertNotIn("runner", row)

    def test_terminal_verify_is_one_read_only_call(self):
        self.backend.verifyTerminal()
        self.assertTrue(self.wait(lambda: self.backend.property("terminalVerify").get("ok") is True))
        self.assertEqual([c for c in self.runner.calls if c[0] == "terminal" and c[1:] == ["verify"]],
                         [["terminal", "verify"]])
        from sako_theme_manager.runner import is_changing
        self.assertFalse(is_changing(["terminal", "verify"]))

    def test_terminal_verify_needs_the_capability(self):
        saved = self.backend._terminal
        self.backend._terminal = {**saved, "capabilities": {"verify": {"available": False, "how": "x"}}}
        try:
            self.backend.verifyTerminal()
            QTest.qWait(100)
            self.assertFalse([c for c in self.runner.calls if c[:2] == ["terminal", "verify"]])
        finally:
            self.backend._terminal = saved

    def test_terminal_screenshot_only_from_its_docs(self):
        from sako_theme_manager.backend import _terminal_with_url
        co = Path(_TMP) / "term"
        (co / "docs").mkdir(parents=True, exist_ok=True)
        shot = co / "docs" / "screenshot.png"
        shot.write_bytes(b"x")
        ok = _terminal_with_url({"checkout": {"path": str(co)}, "screenshot": str(shot)})
        self.assertEqual(ok["screenshot_url"], shot.as_uri())
        for bad in ("/etc/passwd", str(co / "evil.qml"), str(co / "docs" / ".." / "screenshot.png")):
            self.assertEqual(_terminal_with_url({"checkout": {"path": str(co)}, "screenshot": bad})["screenshot_url"], "")
        self.assertEqual(_terminal_with_url({"checkout": None, "screenshot": str(shot)})["screenshot_url"], "")

    def test_installation_modes(self):
        self.nav("components", "mode:complete")
        self.assertTrue(self.root.property("includeTerminal"))
        self.assertEqual(sorted(self.selection()), ["colors", "cursor", "fonts", "lockscreen", "splash", "wallpapers"])
        self.nav("components", "mode:desktop")
        self.assertFalse(self.root.property("includeTerminal"))
        self.nav("components", "mode:terminal")
        self.assertTrue(self.root.property("includeTerminal"))
        self.assertEqual(self.root.property("currentPage"), "terminal")
        self.assertIsNotNone(self.page("terminalPage"))
        self.nav("components", "mode:custom")
        self.assertFalse(self.root.property("includeTerminal"))
        self.assertEqual(self.selection(), [])
        # Modes only select; nothing is planned or applied by choosing one.
        self.assertFalse([c for c in self.runner.calls if c[0] in ("plan", "install")])

    def visual_items(self):
        """Every item in the visual tree (Repeater delegates included,
        which are not always QObject children of the window)."""
        stack, out = [self.root.contentItem()], []
        while stack:
            item = stack.pop()
            out.append(item)
            stack.extend(item.childItems())
        return out

    def visible_texts(self):
        out = []
        for item in self.visual_items():
            if not item.isVisible() or item.width() <= 0:
                continue
            text = item.property("text")
            if isinstance(text, str) and text:
                out.append(text)
        return out

    def test_primary_views_show_no_paths_until_details_are_opened(self):
        # Ordinary users should not meet script paths or the home folder on
        # the main screens; they are behind "Details"/"Commands" disclosures.
        from sako_theme_manager.fake import HOME, TERMINAL_CHECKOUT
        for page in ("overview", "components", "terminal", "backups"):
            self.nav(page)
            texts = self.visible_texts()
            self.assertTrue(texts, page)
            leaked = [t for t in texts if TERMINAL_CHECKOUT in t or HOME in t or "install.sh" in t]
            self.assertFalse(leaked, f"{page}: {leaked}")
        # The check itself works: opening the terminal page's disclosures
        # reveals the folder and its commands.
        self.nav("terminal")
        for item in self.visual_items():
            if item.property("expanded") is False and item.property("title"):
                item.setProperty("expanded", True)
        QTest.qWait(200)
        self.assertTrue(any(TERMINAL_CHECKOUT in t for t in self.visible_texts()))

    def test_report_hides_the_home_folder(self):
        saved = self.backend._detect
        self.backend._detect = {"paths": {"state": str(Path.home() / ".local/state/sako-os-theme")}}
        try:
            text = self.backend.report()
            self.assertNotIn(str(Path.home()), text)
            self.assertIn("~/.local/state/sako-os-theme", text)
        finally:
            self.backend._detect = saved


@unittest.skipUnless(HAVE_QT, "PySide6/Kirigami not installed")
class TerminalContractGuiTest(unittest.TestCase):
    """SAKO Terminal Theme 1.1.0 with contract v1 (fake runner): the page
    offers plan -> confirm -> install with the fingerprint, and restore /
    uninstall only after their preview."""

    @classmethod
    def setUpClass(cls):
        from sako_theme_manager import app as app_mod
        from sako_theme_manager.backend import Backend
        from sako_theme_manager.fake import FakeRunner
        cls.warnings = []
        cls.runner = FakeRunner(terminal_contract=True)
        cls.backend = Backend(cls.runner)
        cls.app, cls.engine, _ = app_mod.create(cls.backend)
        cls.engine.warnings.connect(lambda ws: cls.warnings.extend(w.toString() for w in ws))
        cls.root = cls.engine.rootObjects()[0]
        cls.root.setProperty("width", 1280)
        cls.root.setProperty("height", 800)
        cls.root.show()
        cls.backend.refresh()
        QTest.qWait(300)
        QMetaObject.invokeMethod(cls.root, "navigate", Q_ARG("QVariant", "terminal"), Q_ARG("QVariant", ""))
        QTest.qWait(300)

    def setUp(self):
        self.runner.calls.clear()
        self.warnings.clear()

    def tearDown(self):
        bad = [w for w in self.warnings if not KNOWN.search(w)]
        self.assertFalse(bad, bad)

    def wait(self, cond, ms=3000):
        for _ in range(ms // 25):
            if cond():
                return True
            QTest.qWait(25)
        return cond()

    def obj(self, name):
        from PySide6.QtCore import QObject
        return self.root.findChild(QObject, name)

    def test_1_controls_are_offered(self):
        for name in ("terminalCoreOnly", "terminalShowPlan"):
            self.assertIsNotNone(self.obj(name), name)
        self.assertFalse(self.obj("terminalShowPlan").property("enabled"), "no selection yet")
        self.assertTrue(self.obj("terminalShowPlan").property("visible"))

    def test_2_plan_confirm_install_passes_the_fingerprint(self):
        from sako_theme_manager.fake import TT_FP
        self.backend.applyTerminalPlan()  # no plan yet: refused
        QTest.qWait(50)
        self.assertFalse([c for c in self.runner.calls if c[:2] == ["terminal", "install"]])
        self.backend.makeTerminalPlan(["konsole"], False)
        self.assertTrue(self.wait(lambda: self.backend.property("terminalPlan").get("status") == "planned"))
        self.assertEqual(self.runner.calls[-1], ["terminal", "plan", "--terminal", "konsole"])
        self.assertTrue(self.backend.canApplyTerminalPlan())
        self.backend.applyTerminalPlan()
        self.assertTrue(self.wait(lambda: self.runner.terminal_installed))
        install = [c for c in self.runner.calls if c[:2] == ["terminal", "install"]]
        self.assertEqual(install, [["terminal", "install", "--terminal", "konsole", "--yes", "--expect-plan", TT_FP]])
        self.assertTrue(self.wait(lambda: not self.backend.property("terminalPlan")))

    def test_3_changed_plan_is_shown_again_not_applied(self):
        self.backend.makeTerminalPlan([], True)
        self.assertTrue(self.wait(lambda: self.backend.property("terminalPlan").get("status") == "planned"))
        self.runner.terminal_fp = "d" * 64
        try:
            self.backend.applyTerminalPlan()
            self.assertTrue(self.wait(lambda: self.backend.property("terminalPlan").get("result", {})
                                      .get("fingerprint") == "d" * 64))
        finally:
            from sako_theme_manager.fake import TT_FP
            self.runner.terminal_fp = TT_FP

    def test_4_restore_and_uninstall_need_their_preview(self):
        self.backend.confirmTerminalPreview()
        QTest.qWait(50)
        self.assertFalse([c for c in self.runner.calls if "--yes" in c])
        self.backend.previewTerminalUninstall()
        self.assertTrue(self.wait(lambda: self.backend.property("terminalPreview").get("result") is not None))
        self.backend.confirmTerminalPreview()
        self.assertTrue(self.wait(lambda: not self.runner.terminal_installed))
        self.assertIn(["terminal", "uninstall", "--yes"], self.runner.calls)
        self.backend.previewTerminalRestore("--force")
        self.backend.previewTerminalRestore("../x")
        QTest.qWait(50)
        self.assertFalse([c for c in self.runner.calls if c[:2] == ["terminal", "restore"]])
        self.backend.previewTerminalRestore("20261202-082801-1")
        self.assertTrue(self.wait(lambda: self.backend.property("terminalPreview").get("result") is not None))
        self.assertEqual(self.runner.calls[-1], ["terminal", "restore", "20261202-082801-1", "--dry-run"])
        self.backend.confirmTerminalPreview()
        self.assertTrue(self.wait(lambda: self.runner.terminal_installed))
        self.assertIn(["terminal", "restore", "20261202-082801-1", "--yes"], self.runner.calls)

    def test_5_selection_is_validated(self):
        for names, core in ((["xterm"], False), ([], False), (["konsole"], True), (["--yes"], False)):
            self.backend.makeTerminalPlan(names, core)
        QTest.qWait(50)
        self.assertFalse([c for c in self.runner.calls if c[:2] == ["terminal", "plan"]])


class ShutdownTest(unittest.TestCase):
    def test_closing_after_use_prints_no_qml_errors(self):
        # Found in a live session: on exit QML bindings saw `backend` as null.
        script = (
            "import sys; sys.path.insert(0, %r)\n"
            "from sako_theme_manager import app\n"
            "from sako_theme_manager.backend import Backend\n"
            "from sako_theme_manager.fake import FakeRunner\n"
            "sys.exit(app.start([], Backend(FakeRunner(installed=True)), quit_after_ms=1500,"
            " page='components', open_='preview:colors'))\n" % str(ROOT / "gui"))
        proc = subprocess.run([sys.executable, "-I", "-c", script], capture_output=True, text=True, timeout=60)
        bad = [l for l in proc.stderr.splitlines()
               if l.strip() and not KNOWN.search(l) and "qt.qpa.services" not in l]
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertFalse(bad, bad)


@unittest.skipUnless(HAVE_QT, "PySide6/Kirigami not installed")
class RenderTest(unittest.TestCase):
    """Every page at several scales and colour schemes renders without QML
    warnings (tools/preview_gui.py runs in its own process each time)."""

    CASES = [
        ("overview", "", "/usr/share/color-schemes/BreezeDark.colors", "1", "1280x800"),
        ("components", "preview:splash", "build/colors/SAKO.colors", "1.2", "1600x1000"),
        ("components", "review:colors,lockscreen", "/usr/share/color-schemes/BreezeLight.colors", "1", "1280x800"),
        ("backups", "restore:20261113-200731", "build/colors/SAKO-HighContrast.colors", "2", "1000x700"),
        ("diagnostics", "", "build/colors/SAKO.colors", "1", "420x760"),
        ("about", "", "/usr/share/color-schemes/BreezeDark.colors", "1.5", "900x700"),
        ("terminal", "", "/usr/share/color-schemes/BreezeLight.colors", "1.2", "1600x1000"),
        ("terminal", "", "build/colors/SAKO.colors", "1", "420x900"),
        ("components", "mode:complete", "build/colors/SAKO.colors", "1", "420x900"),
    ]

    def test_render(self):
        out = Path(_TMP) / "shots"
        out.mkdir(exist_ok=True)
        for page, open_, scheme, scale, size in self.CASES:
            if not (ROOT / scheme).exists() and not Path(scheme).exists():
                continue
            png = out / f"{page}-{open_.replace(':', '_').replace(',', '_')}-{scale}.png"
            cmd = [sys.executable, str(ROOT / "tools/preview_gui.py"), str(png), "--page", page,
                   "--scheme", str(ROOT / scheme) if not scheme.startswith("/") else scheme,
                   "--scale", scale, "--size", size, "--installed"]
            if open_:
                cmd += ["--open", open_]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            warnings = [line for line in proc.stderr.splitlines() if line.strip() and not KNOWN.search(line)]
            self.assertEqual(proc.returncode, 0, proc.stderr)
            self.assertFalse(warnings, f"{page} @ {scale}: {warnings}")
            self.assertGreater(png.stat().st_size, 10_000, f"{page} @ {scale}: empty screenshot")


@unittest.skipUnless(HAVE_QT, "PySide6/Kirigami not installed")
class EndToEndTest(unittest.TestCase):
    """The GUI backend with the *real* CLI (QProcess -> bin/sako-theme) in the
    isolated HOME of test_integration.py: fake Plasma tools first on PATH, dead
    D-Bus, temp XDG_*. Plan -> apply -> dry-run -> restore, as the GUI does it."""

    def setUp(self):
        sys.path.insert(0, str(ROOT / "tests"))
        sys.path.insert(0, str(ROOT / "engine"))
        from test_integration import IsolatedTest
        from PySide6.QtWidgets import QApplication
        QApplication.instance() or QApplication([])

        class Iso(IsolatedTest):
            def runTest(self):
                pass

        self.iso = Iso()
        self.iso.setUp()
        self.addCleanup(self.iso.tearDown)

    def wait(self, cond, ms=60000):
        for _ in range(ms // 50):
            if cond():
                return True
            QTest.qWait(50)
        return cond()

    def test_plan_apply_restore_through_the_real_cli(self):
        from sako_theme_manager.backend import Backend
        from sako_theme_manager.runner import CliRunner
        iso = self.iso
        messages = []
        b = Backend(CliRunner())
        b.message.connect(lambda kind, text: messages.append((kind, text)))
        b.refresh()
        self.assertTrue(self.wait(lambda: b.property("status").get("components")))
        self.assertFalse(b.property("status")["components"]["fonts"]["installed"])

        b.makePlan(["fonts"])
        self.assertTrue(self.wait(lambda: b.property("plan").get("fingerprint")), messages)
        self.assertTrue(b.canApply())
        b.apply()
        self.assertTrue(self.wait(lambda: b.property("result").get("data")), messages)
        result = b.property("result")["data"]
        self.assertEqual(result["status"], "installed", result)
        self.assertTrue(iso.key("kdeglobals", ["General"], "fixed").startswith("JetBrains Mono,10,"))
        self.assertTrue(self.wait(lambda: (b.property("status").get("components", {}).get("fonts", {})
                                           .get("installed"))))

        tx = result["tx"]
        b.previewRestore(tx)
        self.assertTrue(self.wait(lambda: b.property("restorePlan").get("dry_run")), messages)
        self.assertTrue(iso.key("kdeglobals", ["General"], "fixed").startswith("JetBrains Mono"),
                        "the dry run must not change anything")
        b.restore(tx)
        self.assertTrue(self.wait(lambda: ("positive", "Restored.") in messages), messages)
        self.assertEqual(iso.snapshot()["kdeglobals"], iso.before["kdeglobals"])
        self.assertTrue(str(iso.env.config_home).startswith(str(iso.tmp)))


def tearDownModule():
    shutil.rmtree(_TMP, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
