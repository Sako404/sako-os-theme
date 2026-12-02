#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Screenshot SAKO Theme Manager offscreen (developer tool, needs PySide6 + Kirigami).

Usage:
  tools/preview_gui.py <out.png> [--scheme FILE.colors] [--size WxH] [--scale F]
                       [--page overview|components|backups|diagnostics|about]
                       [--open preview:<id>|review:<ids,...>|restore:<tx>]
                       [--installed] [--real] [--terminal-contract]
                       [--terminal-plan NAME,...|core]

Default data: the fake runner (demo data, no personal data, no process
started). --real uses the real `sako-theme --json` read-only commands; its
screenshots can show local paths, keep them out of the repository.
The colour scheme is applied through a temporary XDG_CONFIG_HOME, like
tools/preview_widgets.py; the real configuration is never read or written.
Exit code 1 on QML errors.
"""
import argparse
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

ap = argparse.ArgumentParser()
ap.add_argument("out")
ap.add_argument("--scheme", default="/usr/share/color-schemes/BreezeDark.colors")
ap.add_argument("--size", default="1280x800")
ap.add_argument("--scale", default="1")
ap.add_argument("--page", default="overview")
ap.add_argument("--open")
ap.add_argument("--installed", action="store_true")
ap.add_argument("--real", action="store_true")
ap.add_argument("--terminal-contract", action="store_true", help="fake SAKO Terminal Theme 1.1.0 (contract v1)")
ap.add_argument("--terminal-plan", help="show its plan for these terminals (or 'core') on the terminal page")
args = ap.parse_args()

if os.environ.get("SAKO_GUI_PREVIEW_CHILD") != "1":
    tmp = tempfile.mkdtemp(prefix="sako-gui-preview-")
    shutil.copy(args.scheme, os.path.join(tmp, "kdeglobals"))
    with open(os.path.join(tmp, "kdeglobals"), "a") as fh:
        fh.write("\n[KDE]\nwidgetStyle=Breeze\n[Icons]\nTheme=breeze\n")
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_QPA_PLATFORMTHEME="kde",
               QT_SCALE_FACTOR=args.scale, SAKO_GUI_PREVIEW_CHILD="1")
    if not args.real:
        # Real runs keep the user's config so the CLI reads the real state;
        # the window colours then come from the given scheme only via kdeglobals.
        env.update(XDG_CONFIG_HOME=tmp, XDG_CONFIG_DIRS=tmp, DBUS_SESSION_BUS_ADDRESS=f"unix:path={tmp}/no-bus")
    rc = subprocess.call([sys.executable, "-I", __file__, *sys.argv[1:]], env=env)
    shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(rc)

sys.path.insert(0, str(ROOT / "gui"))
from PySide6.QtCore import Q_ARG, QMetaObject, QTimer  # noqa: E402

from sako_theme_manager import app as app_mod  # noqa: E402
from sako_theme_manager.backend import Backend  # noqa: E402
from sako_theme_manager.fake import FakeRunner  # noqa: E402
from sako_theme_manager.runner import CliRunner  # noqa: E402

errors = []
backend = Backend(CliRunner() if args.real else FakeRunner(installed=args.installed,
                                                                     terminal_contract=args.terminal_contract))
application, engine, backend = app_mod.create(backend)
engine.warnings.connect(lambda ws: errors.extend(w.toString() for w in ws))
if not engine.rootObjects():
    print("QML failed to load", file=sys.stderr)
    sys.exit(1)
root = engine.rootObjects()[0]
w, h = (int(x) for x in args.size.split("x"))
root.setProperty("width", w)
root.setProperty("height", h)
backend.refresh()


def step1():
    QMetaObject.invokeMethod(root, "navigate", Q_ARG("QVariant", args.page), Q_ARG("QVariant", args.open or ""))
    if args.terminal_plan:
        from PySide6.QtCore import QObject
        core = args.terminal_plan == "core"
        names = [] if core else args.terminal_plan.split(",")
        page = root.findChild(QObject, "terminalPage")
        if page is not None:
            page.setProperty("chosen", names)
            page.setProperty("coreOnly", core)
        backend.makeTerminalPlan(names, core)
    QTimer.singleShot(1500, grab)


def grab():
    img = root.grabWindow()
    img.save(args.out)
    for e in errors:
        print("QML warning:", e, file=sys.stderr)
    application.exit(1 if any("rror" in e for e in errors) else 0)


QTimer.singleShot(600, step1)
sys.exit(application.exec())
