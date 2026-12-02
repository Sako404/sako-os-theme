# SPDX-License-Identifier: AGPL-3.0-or-later
"""Application start-up: QML engine, KDE style, icon, backend."""

from __future__ import annotations

import os
import sys
from pathlib import Path

from PySide6.QtCore import QUrl
from PySide6.QtGui import QIcon
from PySide6.QtQml import QQmlApplicationEngine
from PySide6.QtQuickControls2 import QQuickStyle
from PySide6.QtWidgets import QApplication

from .backend import Backend
from .runner import REPO, CliRunner

QML = Path(__file__).resolve().parent / "qml"
APP_ID = "sako-theme-manager"


def icon() -> QIcon:
    # Development checkout: the generated icons in build/. Installed: the
    # hicolor icon theme (packaging/arch installs them there).
    built = REPO / "build" / "icons" / "hicolor"
    found = QIcon()
    for size_dir in sorted(built.glob("*/apps")) if built.is_dir() else []:
        for name in (f"{APP_ID}.svg", f"{APP_ID}.png"):
            f = size_dir / name
            if f.exists():
                found.addFile(str(f))
    if not found.isNull():
        return found
    return QIcon.fromTheme(APP_ID, QIcon.fromTheme("preferences-desktop-theme-global"))


def create(backend: Backend | None = None, argv=None):
    """Build the application; returns (app, engine, backend). Used by tests."""
    # The desktop style draws Breeze controls in the user's colour scheme, so
    # the window looks native with or without SAKO installed.
    if not os.environ.get("QT_QUICK_CONTROLS_STYLE"):
        QQuickStyle.setStyle("org.kde.desktop")
    app = QApplication.instance() or QApplication(argv or sys.argv[:1])
    app.setApplicationName(APP_ID)
    app.setApplicationDisplayName("SAKO Theme Manager")
    app.setOrganizationDomain("sako.os")
    app.setDesktopFileName(APP_ID)
    app.setWindowIcon(icon())
    backend = backend or Backend(CliRunner())
    engine = QQmlApplicationEngine()
    engine.setInitialProperties({"backend": backend})
    engine.load(QUrl.fromLocalFile(str(QML / "Main.qml")))
    return app, engine, backend


def start(qt_args: list[str], backend: Backend | None = None, page: str = "overview", open_: str = "",
        quit_after_ms: int | None = None) -> int:
    app, engine, backend = create(backend, argv=[sys.argv[0], *qt_args])
    if not engine.rootObjects():
        print("SAKO Theme Manager: QML failed to load (is the 'kirigami' package installed?)",
              file=sys.stderr)
        return 1
    # The QML engine and its windows must go before the backend: parenting
    # the backend to the engine makes Qt destroy it after the QML objects
    # (otherwise bindings briefly see `backend` as null on exit).
    backend.setParent(engine)
    backend.refresh()
    root = engine.rootObjects()[0]
    if page != "overview" or open_:
        from PySide6.QtCore import Q_ARG, QMetaObject
        QMetaObject.invokeMethod(root, "navigate", Q_ARG("QVariant", page), Q_ARG("QVariant", open_))
    if quit_after_ms is not None:  # tests
        from PySide6.QtCore import QTimer
        QTimer.singleShot(quit_after_ms, app.quit)
    code = app.exec()
    del root
    engine.deleteLater()
    del engine, backend
    from PySide6.QtCore import QCoreApplication, QEvent
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    return code


def main(argv=None) -> int:
    import argparse
    parser = argparse.ArgumentParser(prog="sako-theme-manager", description="SAKO Theme Manager")
    parser.add_argument("--page", choices=["overview", "components", "terminal", "backups", "diagnostics", "about"],
                        default="overview")
    parser.add_argument("--open", default="", metavar="preview:<id>|review:<id,...>|restore:<tx>",
                        help="open a detail page; nothing is applied without confirmation")
    args, qt_args = parser.parse_known_args(argv if argv is not None else sys.argv[1:])
    return start(qt_args, page=args.page, open_=args.open)
