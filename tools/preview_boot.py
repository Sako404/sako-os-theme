#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Compare the Plymouth boot splash and the KDE splash (developer tool, PySide6).

    QT_QPA_PLATFORM=offscreen tools/preview_boot.py OUT_DIR [--progress 0.5]

For every screen in SCREENS it writes OUT_DIR/<name>.png (Plymouth left, KDE
right, both at physical pixels) and prints measurements of both: logo box,
gap to the progress line, line width and position. Exit code 1 if the line
is not at the same height, if sizes divided by the respective scale differ
by more than 2 px, or if the logo does not fit.

Plymouth is simulated, it is not run: two-step draws an image at
(screen - size) * alignment and scales 1x images by its integer device
scale. That formula was checked against a real Plymouth frame from the VM
(see docs/TESTING.md). The KDE splash is the real
built QML, rendered offscreen with QT_SCALE_FACTOR as the Plasma scale.
Needs `bin/sako-theme build plymouth splash` first.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
BUILD = REPO / "build"

# name, physical size, Plasma scale, Plymouth device scale (expected)
SCREENS = [
    ("internal-2560x1600-s1.2", 2560, 1600, 1.2, 1),
    ("2560x1440-s1.0", 2560, 1440, 1.0, 1),
    ("2560x1440-s1.25", 2560, 1440, 1.25, 1),
    ("external-3072x1728-s1.0", 3072, 1728, 1.0, 1),
    ("1920x1080-s1.0", 1920, 1080, 1.0, 1),
    ("1366x768-s1.0", 1366, 768, 1.0, 1),
    ("1280x800-s1.0", 1280, 800, 1.0, 1),
    ("vm-efifb-640x480", 640, 480, 1.0, 1),
    ("hidpi-3840x2400-s2.0", 3840, 2400, 2.0, 2),
]


def ini(path: Path) -> dict:
    out, section = {}, None
    for line in path.read_text().splitlines():
        line = line.strip()
        if line.startswith("["):
            section = line.strip("[]")
        elif "=" in line and section == "two-step":
            k, v = line.split("=", 1)
            out[k] = v
    return out


def colour(value: str):
    from PySide6.QtGui import QColor
    return QColor("#" + value[2:])


def plymouth_frame(w, h, scale, progress):
    from PySide6.QtCore import QRect, Qt
    from PySide6.QtGui import QImage, QPainter
    conf = ini(BUILD / "plymouth/sako/sako.plymouth")
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(colour(conf["BackgroundStartColor"]))
    p = QPainter(img)
    p.setRenderHint(QPainter.SmoothPixmapTransform)
    # two-step works in logical pixels (physical / device scale).
    lw, lh = w // scale, h // scale
    mark = QImage(str(BUILD / "plymouth/sako/watermark.png"))
    mx = int((lw - mark.width()) * float(conf["WatermarkHorizontalAlignment"]))
    my = int((lh - mark.height()) * float(conf["WatermarkVerticalAlignment"]))
    p.drawImage(QRect(mx * scale, my * scale, mark.width() * scale, mark.height() * scale), mark)
    bw, bh = int(conf["ProgressBarWidth"]), int(conf["ProgressBarHeight"])
    bx = int((lw - bw) * float(conf["ProgressBarHorizontalAlignment"]))
    by = int((lh - bh) * float(conf["ProgressBarVerticalAlignment"]))
    p.fillRect(bx * scale, by * scale, bw * scale, bh * scale, colour(conf["ProgressBarBackgroundColor"]))
    p.fillRect(bx * scale, by * scale, int(bw * progress) * scale, bh * scale,
               colour(conf["ProgressBarForegroundColor"]))
    p.end()
    return img


def kde_frame(w, h, scale, progress, out: Path):
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=str(scale),
               QT_ENABLE_HIGHDPI_SCALING="1")
    stage = max(1, round(progress * 6))
    qml = BUILD / "lookandfeel/org.sako.os.desktop/contents/splash/Splash.qml"
    size = f"{round(w / scale)}x{round(h / scale)}"
    subprocess.run([sys.executable, str(REPO / "tools/preview_splash.py"), str(qml), str(out),
                    str(stage), size], env=env, check=True, capture_output=True)
    from PySide6.QtGui import QImage
    img = QImage(str(out))
    if img.width() != w or img.height() != h:
        img = img.scaled(w, h)
    return img


def measure(img) -> dict:
    """Logo box (light pixels) and progress line (run crossing the centre column)."""
    from PySide6.QtGui import QImage
    img = img.convertToFormat(QImage.Format_RGB32)
    w, h, stride = img.width(), img.height(), img.bytesPerLine()
    buf = bytes(img.constBits())

    def px(x, y):  # (r, g, b); Format_RGB32 is BGRA in memory on little endian
        i = y * stride + x * 4
        return buf[i + 2], buf[i + 1], buf[i]

    bg = px(0, 0)

    def differs(c, tol=12):
        return sum(abs(a - b) for a, b in zip(c, bg)) > tol

    cx = w // 2
    runs, start = [], None
    for y in range(h):
        hit = differs(px(cx, y))
        if hit and start is None:
            start = y
        if not hit and start is not None:
            runs.append((start, y - 1))
            start = None
    # The line: the lowest run on the centre column in the middle band (the
    # slogan sits near the bottom edge, the logo above the line).
    mid = [r for r in runs if h * 0.3 < r[0] < h * 0.7]
    res = {"w": w, "h": h}
    if not mid:
        return res
    y0, y1 = mid[-1]
    xs = [x for x in range(w) if differs(px(x, y0))]
    res.update(line_top=y0, line_height=y1 - y0 + 1, line_width=xs[-1] - xs[0] + 1,
               line_centre_offset=round((y0 + y1) / 2 - h / 2, 1))
    top, bottom, left, right = h, -1, w, -1
    for y in range(max(0, y0 - h // 2), y0 - 1):
        row = y * stride
        for x in range(w):
            i = row + x * 4
            if buf[i] + buf[i + 1] + buf[i + 2] > 300:  # logo white or cyan, not the background
                if y < top:
                    top = y
                bottom = y
                if x < left:
                    left = x
                if x > right:
                    right = x
    if bottom >= 0:
        res.update(logo_width=right - left + 1, logo_height=bottom - top + 1, logo_left=left,
                   gap=y0 - bottom - 1, fits=left > 0 and right < w - 1)
    return res


def main(argv):
    from PySide6.QtGui import QGuiApplication, QImage, QPainter
    out = Path(argv[1])
    progress = float(argv[argv.index("--progress") + 1]) if "--progress" in argv else 0.5
    out.mkdir(parents=True, exist_ok=True)
    app = QGuiApplication(argv[:1])  # noqa: F841 - needed for QImage text/scaling
    failures, report = [], {}
    for name, w, h, scale, ply_scale in SCREENS:
        ply = plymouth_frame(w, h, ply_scale, progress)
        kde = kde_frame(w, h, scale, progress, out / f".kde-{name}.png")
        m_ply, m_kde = measure(ply), measure(kde)
        report[name] = {"plasma_scale": scale, "plymouth_scale": ply_scale, "plymouth": m_ply, "kde": m_kde}
        # Same proportions everywhere; the same size when the Plasma scale is
        # the Plymouth scale (1 or 2). With a fractional Plasma scale the KDE
        # splash is that factor larger (logical pixels), so compare KDE / scale.
        for key in ("logo_width", "logo_height", "gap", "line_width"):
            a, b = m_ply.get(key), m_kde.get(key)
            if a is None or b is None or abs(a / ply_scale - b / scale) > 2:
                failures.append(f"{name}: {key} plymouth={a} kde={b}")
        for key in ("line_top",):
            a, b = m_ply.get(key), m_kde.get(key)
            if a is None or b is None or abs(a - b) > 2:
                failures.append(f"{name}: {key} plymouth={a} kde={b}")
        if not (m_ply.get("fits") and m_kde.get("fits")):
            failures.append(f"{name}: logo does not fit")
        both = QImage(w * 2 + 8, h, QImage.Format_RGB32)
        both.fill(0x444444)
        p = QPainter(both)
        p.drawImage(0, 0, ply)
        p.drawImage(w + 8, 0, kde)
        p.end()
        both.save(str(out / f"{name}.png"))
        (out / f".kde-{name}.png").unlink(missing_ok=True)
    (out / "measurements.json").write_text(json.dumps(report, indent=2))
    print(f"{'screen':<26}{'scale':>6}  {'logo (ply/kde)':>18}  {'gap':>9}  {'line':>9}  {'line top':>11}")
    for name, r in report.items():
        a, b = r["plymouth"], r["kde"]
        print(f"{name:<26}{r['plasma_scale']:>6}  {a.get('logo_width')}x{a.get('logo_height')}/"
              f"{b.get('logo_width')}x{b.get('logo_height'):<4}  {a.get('gap')}/{b.get('gap'):<5}  "
              f"{a.get('line_width')}/{b.get('line_width'):<5}  {a.get('line_top')}/{b.get('line_top')}")
    for f in failures:
        print("MISMATCH", f)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
