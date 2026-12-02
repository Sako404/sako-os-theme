#!/usr/bin/env python3
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Safe preview and layout check of the SAKO logout screen (PySide6).

    tools/preview_logout.py OUT_DIR [--json]

Renders the built Logout.qml (component "logout"; `bin/sako-theme build
logout` first) offscreen, the way the greeter does: one window per screen in
one QML engine, KDE's real Logout.qml as the base type, the greeter's context
properties mocked with the values it sets (ksmserver logout-greeter
shutdowndlg.cpp, Plasma 6.8). Nothing is connected to the session: the
buttons' signals are only counted here, never acted on, so no logout,
restart or shutdown can happen. Never use the real greeter's --windowed mode
for a preview: its buttons act.

For every screen size and Plasma scale in SCREENS it writes
OUT_DIR/<name>-primary.png (KDE's controls) and -secondary.png (another
monitor: SAKO background and logo only), and checks:

  * the QML loads without errors and the root still has KDE's signals;
  * the logo block lies above KDE's controls and inside the screen;
  * the slogan, when shown, is below KDE's last button;
  * a click on the background reaches KDE's cancel area (cancelRequested);
  * with a specific action (shut down) KDE's countdown is running;
  * the SAKO QML logs no warning at all (e.g. a binding loop).

Exit code 1 on any failed check. The images show the account name of the
user running the tool (KDE's own avatar box): keep them out of the
repository and of published screenshots. Each scale runs in its own process
(QT_SCALE_FACTOR is read once at start-up).
"""

import json
import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "engine"))
from sako_theme.paths import Env  # noqa: E402

# The engine's build directory: build/ in a checkout, the user's cache for an
# unpacked archive (same rule as `sako-theme build`).
QML = Env.from_environ().build_dir / "logout/org.sako.os.logout/contents/logout/Logout.qml"

# name, logical width x height at scale 1 is physical / scale
SCREENS = [
    ("internal-2560x1600-s1.2", 2560, 1600, 1.2),
    ("external-2560x1440-s1.0", 2560, 1440, 1.0),
    ("1920x1080-s1.0", 1920, 1080, 1.0),
    ("1920x1200-s1.25", 1920, 1200, 1.25),
    ("1366x768-s1.0", 1366, 768, 1.0),
    ("1280x800-s1.0", 1280, 800, 1.0),
    ("hidpi-3840x2400-s2.0", 3840, 2400, 2.0),
    ("4k-3840x2160-s1.5", 3840, 2160, 1.5),
]

# KWorkSpace::ShutdownType (libkworkspace/kworkspace.h)
SHUTDOWN_TYPE = {"ShutdownTypeDefault": -1, "ShutdownTypeNone": 0, "ShutdownTypeReboot": 1,
                 "ShutdownTypeHalt": 2, "ShutdownTypeLogout": 3}
KDE_SIGNALS = ["logoutRequested()", "haltRequested()", "rebootRequested()", "suspendRequested(int)",
               "cancelRequested()", "lockScreenRequested()"]


def child(name: str):
    """Run one scale in this process (environment already set)."""
    from PySide6.QtCore import QObject, QPoint, QPointF, Qt, QTimer, Slot, QUrl
    from PySide6.QtGui import QGuiApplication
    from PySide6.QtQml import QQmlEngine, QQmlPropertyMap
    from PySide6.QtQuick import QQuickView
    from PySide6.QtTest import QTest

    out_dir = Path(sys.argv[2])
    spec = next(s for s in SCREENS if s[0] == name)
    _, pw, ph, scale = spec
    from PySide6.QtCore import qInstallMessageHandler
    qml_warnings = []

    def on_message(mode, context, message):
        # Every warning that names the SAKO QML (binding loops, type errors)
        # is a failure; KDE's own files and Qt's internals are reported only.
        if str(QML) in message or "org.sako.os.logout" in message:
            qml_warnings.append(message.strip().replace("\n", " "))
    qInstallMessageHandler(on_message)
    app = QGuiApplication(sys.argv[:1])

    class I18n(QObject):
        """Stands in for KLocalizedContext: English text, %1.. filled in."""

        @staticmethod
        def fill(text, *args):
            for i, a in enumerate(args, 1):
                text = text.replace(f"%{i}", str(a))
            return text.replace("&", "")

        @Slot(str, str, result=str)
        def i18nd(self, domain, text):
            return self.fill(text)

        @Slot(str, str, str, result=str)
        def i18ndc(self, domain, ctx, text):
            return self.fill(text)

        @Slot(str, str, str, str, result=str)
        def i18ndc4(self, domain, ctx, text, a1):
            return self.fill(text, a1)

        @Slot(str, str, str, int, result=str)
        def i18ndp(self, domain, singular, plural, n):
            return self.fill(singular if n == 1 else plural, n)

    engine = QQmlEngine()
    i18n = I18n()
    engine.rootContext().setContextObject(i18n)
    maps = []

    def context(sdtype):
        ctx = engine.rootContext()
        st = QQmlPropertyMap()
        for k, v in SHUTDOWN_TYPE.items():
            st.insert(k, v)
        spd = QQmlPropertyMap()
        for k, v in (("StandbyState", True), ("SuspendState", True), ("HibernateState", False)):
            spd.insert(k, v)
        ro = QQmlPropertyMap()
        ro.insert("options", [])
        ro.insert("default", 0)
        maps.extend([st, spd, ro])
        for k, v in (("maysd", True), ("sdtype", sdtype), ("ShutdownType", st), ("spdMethods", spd),
                     ("canLogout", True), ("rebootToFirmwareSetup", False), ("isUefi", True),
                     ("rebootToBootLoaderMenu", False), ("rebootToBootLoaderEntry", ""),
                     ("softwareUpdatePending", False), ("bootManager", "None"), ("choose", False),
                     ("rebootOptions", ro)):
            ctx.setContextProperty(k, v)

    problems, result = [], {"screen": name, "physical": [pw, ph], "scale": scale}
    lw, lh = round(pw / scale), round(ph / scale)

    def load(sdtype):
        context(sdtype)
        view = QQuickView(engine, None)
        view.setResizeMode(QQuickView.SizeRootObjectToView)
        view.resize(lw, lh)
        view.setSource(QUrl.fromLocalFile(str(QML)))
        if view.errors():
            problems.append("QML errors: " + "; ".join(e.toString() for e in view.errors()))
            return None, None
        view.show()
        for _ in range(20):
            app.processEvents()
        return view, view.rootObject()

    primary, root = load(SHUTDOWN_TYPE["ShutdownTypeDefault"])
    if root is None:
        result["problems"] = problems
        print(json.dumps(result))
        return 1
    secondary, root2 = load(SHUTDOWN_TYPE["ShutdownTypeDefault"])

    mo = root.metaObject()
    missing = [s for s in KDE_SIGNALS if mo.indexOfSignal(s) < 0]
    if missing:
        problems.append(f"root lost KDE signals: {missing}")

    def rect(item, ref):
        p = item.mapToItem(ref, QPointF(0, 0))
        return p.x(), p.y(), item.width(), item.height()

    def visual(item):
        for c in item.childItems():
            yield c
            yield from visual(c)

    def buttons_in(r):
        return [b for b in visual(r) if (b.objectName() or "").endswith("Button") and b.property("visible")]

    # KDE creates its controls once and moves them to the window under the
    # pointer (Logout.qml HoverHandler: controls.parent = root). Offscreen the
    # "pointer" hovers whichever window was shown last, so put them where a
    # real pointer on the primary screen would: the same assignment KDE makes.
    cancel = root.findChild(QObject, "cancelButton")
    holder = cancel
    while holder is not None and holder.parentItem() not in (root, root2):
        holder = holder.parentItem()
    if holder is None:
        problems.append("KDE controls not found")
    else:
        holder.setParentItem(root)
        for _ in range(40):  # KDE fades its controls in on every move
            app.processEvents()
            if holder.property("opacity") >= 0.99:
                break
            QTest.qWait(50)
        result["controls_opacity"] = round(holder.property("opacity"), 2)
        if holder.property("opacity") < 0.99:
            problems.append(f"KDE controls not shown (opacity {holder.property('opacity'):.2f})")

    brand = root.findChild(QObject, "sakoBrand")
    slogan = root.findChild(QObject, "sakoSlogan")
    buttons = buttons_in(root)
    controls_top = root.property("controlsTop")
    bx, by, bw, bh = rect(brand, root)
    result.update(logical=[lw, lh], brand=[round(bx), round(by), round(bw), round(bh)],
                  brand_visible=brand.property("visible"), controls_top=round(controls_top),
                  buttons=len(buttons))
    if brand.property("visible"):
        if by + bh > controls_top + 0.5:
            problems.append(f"logo block bottom {by + bh:.0f} below KDE controls top {controls_top:.0f}")
        if bx < 0 or by < 0 or bx + bw > lw:
            problems.append("logo block outside the screen")
    if not buttons:
        problems.append("no KDE buttons visible on the primary screen")
    else:
        # Every button must be drawn above the SAKO layers (later sibling or
        # higher z on the path to the root) - checked on the pixels below.
        top = min(rect(b, root)[1] for b in buttons)
        if top < controls_top:
            problems.append(f"KDE buttons start at {top:.0f}, above the reserved controls area")
    if slogan.property("visible") and buttons:
        last = max(rect(b, root)[1] + rect(b, root)[3] for b in buttons)
        sy = rect(slogan, root)[1]
        if sy < last:
            problems.append(f"slogan at {sy:.0f} overlaps KDE buttons ending at {last:.0f}")
    result["slogan_visible"] = slogan.property("visible")
    # The other monitor: SAKO background + logo, no KDE controls.
    if not root2.findChild(QObject, "sakoBrand").property("visible"):
        problems.append("secondary screen: logo hidden")
    if buttons_in(root2):
        problems.append("secondary screen still shows KDE controls")

    img = primary.grabWindow()
    img.save(str(out_dir / f"{name}-primary.png"))
    secondary.grabWindow().save(str(out_dir / f"{name}-secondary.png"))
    if buttons:
        # Pixels, not properties: the button icons must actually be painted
        # (not hidden under the SAKO background).
        b = buttons[0]
        x, y, w, h = rect(b, root)
        dpr = img.width() / lw  # physical pixels per logical pixel
        bg = img.pixelColor(2, 2)
        painted = sum(1 for px in range(int(x * dpr), int((x + w) * dpr), 2)
                      for py in range(int(y * dpr), int((y + h) * dpr), 2)
                      if img.pixelColor(px, py) != bg)
        result["button_pixels"] = painted
        if painted < 20:
            problems.append("KDE buttons are not visible in the rendered image")

    # A click on the background (top-left corner, away from controls) must
    # reach KDE's cancel area through the SAKO layers.
    cancelled = []
    root.cancelRequested.connect(lambda: cancelled.append(1))
    QTest.mouseClick(primary, Qt.LeftButton, Qt.NoModifier, QPoint(5, 5))
    app.processEvents()
    result["background_click_cancels"] = bool(cancelled)
    if not cancelled:
        problems.append("click on the background did not reach KDE's cancel area")

    # Countdown with a specific action (power button / "Shut Down" menu entry).
    halt, root3 = load(SHUTDOWN_TYPE["ShutdownTypeHalt"])
    if root3 is not None:
        result["halt_countdown"] = bool(root3.property("countingDown"))
        if not root3.property("countingDown"):
            problems.append("KDE countdown not running for a shutdown request")
    app.processEvents()
    for w in dict.fromkeys(qml_warnings):
        problems.append("QML warning: " + w[:300])
    result["problems"] = problems
    print(json.dumps(result))
    QTimer.singleShot(0, app.quit)
    return 1 if problems else 0


def main() -> int:
    if len(sys.argv) >= 3 and sys.argv[1] == "--child":
        return child(sys.argv[3])
    if len(sys.argv) < 2:
        raise SystemExit(__doc__)
    out_dir = Path(sys.argv[1])
    out_dir.mkdir(parents=True, exist_ok=True)
    if not QML.exists():
        raise SystemExit(f"{QML} missing: run 'bin/sako-theme build logout' first")
    results, failed = [], False
    for name, pw, ph, scale in SCREENS:
        # Offscreen, no session bus (nothing can reach ksmserver or the
        # desktop), no QML disk cache written into the user's ~/.cache.
        env = dict(os.environ, QT_QPA_PLATFORM="offscreen", QT_SCALE_FACTOR=str(scale),
                   QML_DISABLE_DISK_CACHE="1", DBUS_SESSION_BUS_ADDRESS=f"unix:path={out_dir}/no-bus",
                   QT_QUICK_CONTROLS_STYLE=os.environ.get("QT_QUICK_CONTROLS_STYLE", "org.kde.desktop"))
        env.pop("WAYLAND_DISPLAY", None)
        env.pop("DISPLAY", None)
        proc = subprocess.run([sys.executable, __file__, "--child", str(out_dir), name],
                              env=env, capture_output=True, text=True, timeout=120)
        line = next((ln for ln in reversed(proc.stdout.splitlines()) if ln.startswith("{")), None)
        data = json.loads(line) if line else {"screen": name, "problems": [proc.stderr.strip()[-400:]]}
        results.append(data)
        failed |= proc.returncode != 0 or bool(data.get("problems"))
    if "--json" in sys.argv:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            status = "FAIL " + "; ".join(r["problems"]) if r.get("problems") else "ok"
            print(f"{r['screen']:<26} logical {r.get('logical')} brand {r.get('brand')} "
                  f"controls_top {r.get('controls_top')} slogan {r.get('slogan_visible')}: {status}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
