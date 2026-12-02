#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Render a small Breeze widget gallery offscreen with a given colour scheme.

Developer tool for manual inspection of focus/selection states without
changing the desktop. Needs PySide6 and the KDE platform theme plugin.

Usage: tools/preview_widgets.py <scheme.colors> <out.png>
It creates a throw-away XDG_CONFIG_HOME containing only kdeglobals with the
scheme, so the real configuration is never read or written.
"""
import os
import shutil
import subprocess
import sys
import tempfile

if os.environ.get("SAKO_PREVIEW_CHILD") != "1":
    scheme, out = sys.argv[1], sys.argv[2]
    tmp = tempfile.mkdtemp(prefix="sako-preview-")
    shutil.copy(scheme, os.path.join(tmp, "kdeglobals"))
    with open(os.path.join(tmp, "kdeglobals"), "a") as fh:
        fh.write("\n[KDE]\nwidgetStyle=Breeze\n[Icons]\nTheme=breeze\n")
    env = dict(os.environ, XDG_CONFIG_HOME=tmp, XDG_CONFIG_DIRS=tmp, QT_QPA_PLATFORM="offscreen",
               QT_QPA_PLATFORMTHEME="kde", SAKO_PREVIEW_CHILD="1",
               DBUS_SESSION_BUS_ADDRESS=f"unix:path={tmp}/no-bus")
    rc = subprocess.call([sys.executable, "-I", __file__, scheme, out], env=env)
    shutil.rmtree(tmp, ignore_errors=True)
    sys.exit(rc)

from PySide6.QtCore import QTimer  # noqa: E402
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QGridLayout, QLabel,  # noqa: E402
                               QLineEdit, QListWidget, QProgressBar, QPushButton, QTabWidget, QWidget)

app = QApplication(sys.argv[:1])
app.setStyle("Breeze")
w = QWidget()
grid = QGridLayout(w)
lst = QListWidget()
for name in ("Documents", "Downloads", "Projects (selected)", "Pictures", "Music"):
    lst.addItem(name)
lst.setCurrentRow(2)
lst2 = QListWidget()
for name in ("Inactive selection", "Other", "Third"):
    lst2.addItem(name)
lst2.setCurrentRow(0)
edit = QLineEdit("Focused text field")
edit2 = QLineEdit("Normal text field")
tabs = QTabWidget()
tabs.addTab(QLabel("  Active tab content"), "Active tab")
tabs.addTab(QLabel(""), "Other tab")
bar = QProgressBar()
bar.setValue(62)
btn = QPushButton("Default button")
btn.setDefault(True)
grid.addWidget(QLabel("Focused list"), 0, 0)
grid.addWidget(QLabel("Unfocused list"), 0, 1)
grid.addWidget(lst, 1, 0)
grid.addWidget(lst2, 1, 1)
grid.addWidget(edit, 2, 0)
grid.addWidget(edit2, 2, 1)
grid.addWidget(btn, 3, 0)
grid.addWidget(QPushButton("Button"), 3, 1)
cb = QCheckBox("Checked option")
cb.setChecked(True)
grid.addWidget(cb, 4, 0)
combo = QComboBox()
combo.addItems(["Combo box"])
grid.addWidget(combo, 4, 1)
grid.addWidget(tabs, 5, 0, 1, 2)
grid.addWidget(bar, 6, 0, 1, 2)
link = QLabel('<a href="#">A link</a> and <span style="color: palette(placeholder-text)">secondary</span>')
grid.addWidget(link, 7, 0, 1, 2)
dis = QPushButton("Disabled button")
dis.setEnabled(False)
grid.addWidget(dis, 8, 0)
w.resize(720, 560)
w.show()
lst.setFocus()


def shot():
    lst.setFocus()
    app.processEvents()
    w.grab().save(sys.argv[2])
    edit.setFocus()
    app.processEvents()
    base, ext = os.path.splitext(sys.argv[2])
    w.grab().save(base + "-editfocus" + ext)
    print("theme:", app.style().name(), "| palette highlight:", app.palette().highlight().color().name())
    app.quit()


QTimer.singleShot(500, shot)
app.exec()
