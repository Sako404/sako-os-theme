#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Render the built splash QML offscreen to a PNG (developer tool, needs PySide6).

Usage: QT_QPA_PLATFORM=offscreen tools/preview_splash.py <Splash.qml> <out.png> [stage] [WxH]
Exit code 1 if the QML has errors. Never shows anything on screen.
"""
import sys

from PySide6.QtCore import QTimer, QUrl
from PySide6.QtGui import QGuiApplication
from PySide6.QtQuick import QQuickView

qml, out = sys.argv[1], sys.argv[2]
stage = int(sys.argv[3]) if len(sys.argv) > 3 else 4
w, h = (int(x) for x in (sys.argv[4] if len(sys.argv) > 4 else "1600x1000").split("x"))
app = QGuiApplication(sys.argv[:1])
view = QQuickView()
view.setResizeMode(QQuickView.SizeRootObjectToView)
view.resize(w, h)
view.setSource(QUrl.fromLocalFile(qml))
if view.status() != QQuickView.Ready:
    for e in view.errors():
        print("QML error:", e.toString(), file=sys.stderr)
    sys.exit(1)
view.show()
view.rootObject().setProperty("stage", stage)


def grab():
    view.grabWindow().save(out)
    app.quit()


QTimer.singleShot(1500, grab)
app.exec()
print("wrote", out)
