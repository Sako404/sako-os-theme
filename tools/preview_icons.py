#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Legibility sheet for the SAKO Theme Manager icon (developer tool, PySide6).

    QT_QPA_PLATFORM=offscreen tools/preview_icons.py OUT.png

Loads build/icons/hicolor (run `tools/gen_icons.py build` first) into a QIcon
with one file per optical size, exactly as an application would, and lets
Qt pick and render the variant for each logical size at scale 1.0, 1.2 and
2.0, on a Breeze light and a Breeze dark panel. Icons are drawn at their
physical pixel size (plus a 2x pixel zoom for small ones). The symbolic
variant is recoloured the way Plasma does it (ColorScheme-Text = panel
text colour). The printed table is the source a size-matching loader such
as KIconLoader would use (smallest optical size >= physical size); the
picture itself is what QIcon rendered.
"""

import sys
from pathlib import Path

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QGuiApplication, QIcon, QImage, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

REPO = Path(__file__).resolve().parents[1]
HICOLOR = REPO / "build" / "icons" / "hicolor"
NAME = "sako-theme-manager"
# Breeze panel and text colours (KDE's own, used only as a test background).
PANELS = {"Breeze light": ("#EFF0F1", "#232629"), "Breeze dark": ("#202326", "#FCFCFC")}
SCALES = (1.0, 1.2, 2.0)
LOGICAL = (16, 22, 24, 32, 48, 64)
OPTICAL = (16, 22, 24, 32, 48)


def app_icon() -> QIcon:
    icon = QIcon()
    for n in OPTICAL:
        icon.addFile(str(HICOLOR / f"{n}x{n}/apps/{NAME}.svg"), QSize(n, n))
    icon.addFile(str(HICOLOR / f"scalable/apps/{NAME}.svg"), QSize(64, 64))
    return icon


def source_for(px: int) -> str:
    """Which optical source a size-matching loader uses (smallest >= px)."""
    for n in OPTICAL:
        if n >= px:
            return f"{n}" if n == px else f"{n} scaled to {px}"
    return f"scalable at {px}"


def symbolic(px: int, colour: str) -> QImage:
    n = min((s for s in (16, 22, 24) if s >= px), default=24)
    svg = (HICOLOR / f"{n}x{n}/apps/{NAME}-symbolic.svg").read_text()
    svg = svg.split("<style")[0] + svg.split("</style>")[1]  # drop default colour
    svg = svg.replace('fill="currentColor"', f'fill="{colour}"')
    img = QImage(px, px, QImage.Format_ARGB32_Premultiplied)
    img.fill(Qt.transparent)
    p = QPainter(img)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, px, px))
    p.end()
    return img


def main(out: str) -> int:
    app = QGuiApplication(sys.argv[:1])  # noqa: F841
    icon = app_icon()
    cell, label_w, gap = 150, 150, 16
    rows = [(panel, scale, kind) for panel in PANELS for kind in ("app", "symbolic") for scale in SCALES]
    w = label_w + len(LOGICAL) * cell + 60
    h = 40 + len(rows) * (cell + gap)
    sheet = QImage(w, h, QImage.Format_RGB32)
    sheet.fill(QColor("#2a2f36"))
    p = QPainter(sheet)
    font = QFont("Noto Sans", 10)
    p.setFont(font)
    p.setPen(QColor("#CBD5E1"))
    for i, n in enumerate(LOGICAL):
        p.drawText(label_w + i * cell + 8, 26, f"{n} px logical")
    print(f"{'scale':>6} " + " ".join(f"{n:>14}" for n in LOGICAL))
    for r, (panel, scale, kind) in enumerate(rows):
        bg, fg = PANELS[panel]
        y = 40 + r * (cell + gap)
        p.fillRect(0, y, w, cell, QColor(bg))
        p.setPen(QColor(fg))
        p.drawText(8, y + 24, panel)
        p.drawText(8, y + 44, f"scale {scale}")
        p.drawText(8, y + 64, kind)
        line = []
        for i, n in enumerate(LOGICAL):
            px = round(n * scale)
            if kind == "app":
                img = icon.pixmap(QSize(n, n), scale).toImage()
                img.setDevicePixelRatio(1.0)  # show physical pixels
                line.append(source_for(px))
            else:
                img = symbolic(px, fg)
                line.append("sym")
            x0 = label_w + i * cell
            # Actual physical pixels, then a 2x nearest-neighbour zoom beside it
            # for small sizes so pixel sharpness can be judged.
            p.drawImage(x0 + 6, y + (cell - img.height()) // 2, img)
            if px <= 40:
                z = img.scaled(img.width() * 2, img.height() * 2, Qt.IgnoreAspectRatio, Qt.FastTransformation)
                p.drawImage(x0 + 12 + img.width(), y + (cell - z.height()) // 2, z)
        if kind == "app":
            print(f"{scale:>6} " + " ".join(f"{s:>14}" for s in line))
    p.end()
    sheet.save(out)
    print("wrote", out)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))
