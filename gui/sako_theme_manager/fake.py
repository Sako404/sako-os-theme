# SPDX-License-Identifier: AGPL-3.0-or-later
"""A stand-in for CliRunner with canned `sako-theme --json` answers, for GUI
tests and screenshots. It never starts a process. The data follows
docs/architecture/JSON_CONTRACT.md and contains no personal data."""

from __future__ import annotations

import copy

from PySide6.QtCore import QObject, QTimer, Signal

from .runner import REPO

BUILD = REPO / "build"
HOME = "/home/user"

COMPONENTS = [
    {"id": "colors", "name": "SAKO colour scheme", "scope": "user", "version": "0.1.0", "depends_on": [],
     "optional": False, "description": "Named KDE colour scheme (plus a high-contrast variant)."},
    {"id": "cursor", "name": "Breeze cursors", "scope": "user", "version": "0.1.0", "depends_on": [],
     "optional": True, "description": "Switches the pointer to KDE's packaged Breeze cursors."},
    {"id": "fonts", "name": "Monospace font", "scope": "user", "version": "0.1.0", "depends_on": [],
     "optional": True, "description": "Sets the KDE fixed-width font to JetBrains Mono."},
    {"id": "lockscreen", "name": "Lock screen wallpaper", "scope": "user", "version": "0.1.0",
     "depends_on": ["wallpapers"], "optional": False, "description": "Uses the SAKO wallpaper on the lock screen."},
    {"id": "logout", "name": "SAKO logout screen", "scope": "user", "version": "0.1.0", "depends_on": [],
     "optional": True, "explicit": True,
     "description": "SAKO background and logo for KDE's logout, restart and shutdown confirmation."},
    {"id": "plymouth", "name": "SAKO boot splash (Plymouth)", "scope": "system", "version": "0.1.0",
     "depends_on": [], "optional": False, "description": "Two-step Plymouth theme. System component."},
    {"id": "splash", "name": "SAKO splash and Global Theme", "scope": "user", "version": "0.1.0",
     "depends_on": [], "optional": False, "description": "Look-and-Feel package with a static splash screen."},
    {"id": "wallpapers", "name": "SAKO wallpapers", "scope": "user", "version": "0.1.0", "depends_on": [],
     "optional": False, "description": "Original SAKO circuit wallpaper (16:10 and 16:9, up to 5K)."},
]
USER = sorted(c["id"] for c in COMPONENTS if c["scope"] == "user")


def _status(installed: dict) -> dict:
    comps = {}
    for c in COMPONENTS:
        if c["scope"] == "system":
            comps[c["id"]] = {"name": c["name"], "installed": False, "scope": "system",
                              "see": "sako-theme system plymouth status"}
        elif c["id"] in installed:
            comps[c["id"]] = {"name": c["name"], "installed": True, "drift": [], **installed[c["id"]]}
        else:
            comps[c["id"]] = {"name": c["name"], "installed": False}
    return {"components": comps, "interrupted": [], "busy": False}


def _images(rel: str) -> list[dict]:
    d = BUILD / rel
    return [{"path": str(p), "label": p.name} for p in sorted(d.glob("*.jpg"))] if d.is_dir() else []


TERMINAL_CHECKOUT = f"{HOME}/src/sako-terminal-theme"


def _terminal(installed: bool) -> dict:
    co = TERMINAL_CHECKOUT
    none = "SAKO Terminal Theme 1.x has no machine-readable interface for this yet; "
    return {
        "project": "SAKO Terminal Theme", "repository": "https://github.com/Sako404/sako-terminal-theme",
        "contract": None, "contract_supported": False,
        "checkout": {"path": co, "found_by": "install-record", "version": "1.0.0", "kind": "git"},
        "problems": [], "installed": installed, "installed_version": "1.0.0" if installed else None,
        "installed_date": "2026-11-09T19:23:40+00:00" if installed else None, "update_available": False,
        "compatible": True, "compatibility": "version 1.0.0 is supported (major 1, audited 1.0.0)",
        "programs": {"fish": "fish, version 4.9.3", "starship": "starship 1.27.0"},
        "managed": [{"kind": "file", "path": f"{HOME}/.config/starship.toml", "state": "ok"},
                    {"kind": "file", "path": f"{HOME}/.config/fish/conf.d/sako-theme.fish", "state": "ok"},
                    {"kind": "ini", "path": f"{HOME}/.local/share/konsole/Sako.profile", "state": "present"}]
        if installed else [],
        "backups": [{"id": "20261109-192232", "date": "2026-11-09T19:22:32+00:00", "reason": "install",
                     "version": "1.0.0", "files": 4}] if installed else [],
        "brand": [{"token": "brand.background", "terminal_key": "SAKO_BACKGROUND", "os": "#0B1118",
                   "terminal": "#0B1118", "match": True},
                  {"token": "brand.cyan", "terminal_key": "SAKO_CYAN", "os": "#00A6C8", "terminal": "#00A6C8",
                   "match": True},
                  {"token": "brand.deep_blue", "terminal_key": "SAKO_NAVY", "os": "#0D567A", "terminal": "#0D567A",
                   "match": True},
                  {"token": "brand.slate", "terminal_key": "SAKO_GREY", "os": "#94A3B8", "terminal": "#94A3B8",
                   "match": True}],
        "palette": [{"key": k, "hex": v} for k, v in (
            ("SAKO_TERM_BG", "#141B24"), ("SAKO_TERM_FG", "#C5D1DE"), ("SAKO_NAVY", "#0D567A"),
            ("SAKO_CYAN", "#00A6C8"), ("SAKO_GIT_ORANGE", "#FCA17D"), ("SAKO_COLOR1", "#E57373"),
            ("SAKO_COLOR2", "#81C784"), ("SAKO_COLOR3", "#FFD54F"))],
        "local_overrides": [], "screenshot": None,
        "capabilities": {
            "detect": {"available": True, "how": "reads its install record and manifest"},
            "version": {"available": True, "how": "VERSION in the checkout, version in the install record"},
            "compatibility": {"available": True, "how": "major version 1 (audited 1.0.0)"},
            "preview": {"available": True, "how": "palette from config/theme.conf + local.conf, screenshot from its docs"},
            "verify": {"available": True, "how": "runs its scripts/doctor.sh (read-only); the exit code is the result"},
            "plan": {"available": False, "how": none + "its dry run prints text and detects the terminal from its "
                     "own process tree, so run it in the terminal you want to theme"},
            "install": {"available": False, "how": none + "run its installer in a terminal (it asks once, backs up, "
                        "verifies and restores on failure itself)"},
            "restore": {"available": False, "how": none + "restore with its scripts/restore.sh in a terminal; "
                        "its backups are listed here read-only"}},
        "commands": {"plan": f"{co}/install.sh --dry-run", "install": f"{co}/install.sh",
                     "update": f"{co}/update.sh", "verify": f"{co}/scripts/doctor.sh",
                     "backups": f"{co}/scripts/restore.sh --list", "restore": f"{co}/scripts/restore.sh <ID>",
                     "uninstall": f"{co}/uninstall.sh"},
    }


TT_FP = "c" * 64


def _terminal_contract(installed: bool, backups: list[dict]) -> dict:
    """SAKO Terminal Theme 1.1.0 with its contract v1 (an unpacked release)."""
    data = _terminal(installed)
    co = f"{HOME}/Downloads/sako-terminal-theme-1.1.0"
    data.update({
        "contract": 1, "contract_supported": True, "driver": {"ready": True, "reason": ""},
        "contract_status": {"version": "1.1.0", "busy": False,
                            "installed": {"version": "1.1.0", "date": "2026-12-02T08:28:01+00:00", "source": co,
                                          "commit": ""} if installed else None},
        "terminals": ["konsole", "kitty", "alacritty", "wezterm"],
        "checkout": {"path": co, "found_by": "install-record", "version": "1.1.0", "kind": "folder"},
        "installed_version": "1.1.0" if installed else None,
        "compatibility": "version 1.1.0 is supported (major 1, audited 1.1.0)",
        "backups": backups,
    })
    for name, how in (("plan", "its install.sh --dry-run --json"), ("install", "its install.sh"),
                      ("restore", "its scripts/restore.sh"), ("uninstall", "its uninstall.sh")):
        data["capabilities"][name] = {"available": True, "how": how}
    return data


class FakeRunner(QObject):
    finished = Signal(int, list, int, object, str)

    def __init__(self, installed: bool = False, parent=None, terminal_contract: bool = False):
        super().__init__(parent)
        self.calls: list[list[str]] = []
        self._next = 0
        self.installed = {} if not installed else {c: {"tx": "20261113-200731", "version": "0.1.0"} for c in USER}
        self.backups = [] if not installed else [
            {"id": "20261113-200731", "components": USER, "status": "applied",
             "created": "2026-11-13T20:07:31", "updated": "2026-11-13T20:07:32"}]
        self.interrupted: list[str] = []
        self.fail_install = False
        self.terminal_installed = installed
        self.terminal_contract = terminal_contract
        self.terminal_backups: list[dict] = []
        self.terminal_fp = TT_FP

    def running(self) -> int:
        return 0

    def request(self, args: list[str]) -> int:
        self._next += 1
        req = self._next
        self.calls.append(list(args))
        code, data, error = self.answer(list(args))
        QTimer.singleShot(0, lambda: self.finished.emit(req, list(args), code, copy.deepcopy(data), error))
        return req

    # ------------------------------------------------------------------
    def _plan(self, ids: list[str]) -> dict:
        ordered = []
        for cid in ids:
            dep = next(c for c in COMPONENTS if c["id"] == cid)["depends_on"]
            for d in dep + [cid]:
                if d not in ordered:
                    ordered.append(d)
        steps, up = [], []
        for cid in ordered:
            if cid in self.installed:
                up.append(cid)
            elif cid == "colors":
                steps += [{"component": cid, "kind": "asset", "target": f"{HOME}/.local/share/color-schemes/SAKO.colors",
                           "current": None, "desired": "build:colors/SAKO.colors"},
                          {"component": cid, "kind": "setting", "target": "kdeglobals [General] AccentColor",
                           "current": "61,174,233", "desired": None},
                          {"component": cid, "kind": "action", "target": "plasma-apply-colorscheme SAKO",
                           "current": None, "desired": None}]
            elif cid == "cursor":
                steps.append({"component": cid, "kind": "action", "target": "plasma-apply-cursortheme breeze_cursors",
                              "current": None, "desired": None})
            else:
                steps.append({"component": cid, "kind": "setting", "target": f"{cid}rc [General] Example",
                              "current": "old", "desired": "SAKO"})
        blockers = ["plymouth: system component; the user-level installer never installs it."] if "plymouth" in ids else []
        fp = "f" * 16 if not blockers else "b" * 16
        return {"components": ordered, "steps": steps, "up_to_date": up, "blockers": blockers,
                "warnings": [], "needs_root": False, "fingerprint": fp}

    def answer(self, args: list[str]):
        cmd = args[0]
        if cmd == "about":
            return 0, {"name": "SAKO Theme Manager", "project": "SAKO OS Theme", "slogan": "Build • Automate • Solve",
                       "version": "1.0.0", "tokens_version": "0.1.0", "json_contract": 1,
                       "license": "AGPL-3.0-or-later (code); CC BY-SA 4.0 (wallpapers, artwork); LicenseRef-SAKO-Brand (logo, symbol, icon); see assets/LICENSES.toml",
                       "copyright": "© 2026 Marcin Sakowski (Sako404)",
                       "homepage": "https://github.com/Sako404/sako-os-theme", "homepage_published": True,
                       "python": "3.14", "components": {c["id"]: c["version"] for c in COMPONENTS},
                       "mode": "installed", "data_dir": "/usr/share/sako-os-theme",
                       "build_dir": f"{HOME}/.cache/sako-os-theme/build", "docs_dir": "/usr/share/doc/sako-os-theme",
                       "terminal_repository": "https://github.com/Sako404/sako-terminal-theme",
                       "assets": [{"path": "assets/source/sako-logo.svg.in", "licence": "LicenseRef-SAKO-Brand",
                                   "status": "approved"},
                                  {"path": "components/wallpapers/sako-circuit-16x10.svg.in",
                                   "licence": "CC-BY-SA-4.0", "status": "approved"}]}, ""
        if cmd == "list":
            return 0, COMPONENTS, ""
        if cmd == "status":
            st = _status(self.installed)
            st["interrupted"] = list(self.interrupted)
            return 0, st, ""
        if cmd == "backups":
            return 0, self.backups, ""
        if cmd == "doctor":
            checks = [{"id": "engine", "level": "ok", "detail": "sako-theme 1.0.0", "hint": None},
                      {"id": "plasma", "level": "ok", "detail": "Plasma 6.8.2", "hint": None},
                      {"id": "transactions", "level": "fail" if self.interrupted else "ok",
                       "detail": "interrupted: " + ", ".join(self.interrupted) if self.interrupted else "no interrupted transaction",
                       "hint": "run 'sako-theme recover'" if self.interrupted else None},
                      {"id": "build:magick", "level": "warn", "detail": "magick not found",
                       "hint": "only needed to render wallpapers from source"},
                      {"id": "plymouth", "level": "info", "detail": "boot splash theme: cachyos-bootanimation",
                       "hint": "system component"}]
            return (1 if self.interrupted else 0), {"ok": not self.interrupted, "overall": "warn", "checks": checks}, ""
        if cmd == "audit":
            on = bool(self.installed)
            return 0, {"settings": [
                {"area": "Colour scheme", "file": "kdeglobals", "group": ["General"], "key": "ColorScheme",
                 "value": "SAKO" if on else "BreezeDark", "sako": ["colors"] if on else []},
                {"area": "Cursor theme", "file": "kcminputrc", "group": ["Mouse"], "key": "cursorTheme",
                 "value": "breeze_cursors", "sako": ["cursor"] if on else []},
                {"area": "Splash", "file": "ksplashrc", "group": ["KSplash"], "key": "Theme",
                 "value": "org.sako.os.desktop" if on else None, "sako": ["splash"] if on else []}],
                "desktop_wallpapers": [], "boot_splash": "cachyos-bootanimation",
                "display_manager": "plasmalogin.service", "session_type": "wayland"}, ""
        if cmd == "detect":
            return 0, {"session_type": "wayland", "desktop": "KDE", "plasma": "6.8.2", "bootloader": "GRUB",
                       "display_manager": "plasmalogin.service", "plymouth_theme": "cachyos-bootanimation",
                       "sako_terminal_theme": True,
                       "paths": {"state": f"{HOME}/.local/state/sako-os-theme"}}, ""
        if cmd == "system":
            return 0, {"configured_theme": "cachyos-bootanimation", "backend": "mkinitcpio",
                       "sako_installed": False, "transactions": "unreadable (run with sudo)"}, ""
        if cmd == "terminal" and self.terminal_contract and len(args) > 1 and args[1] not in ("status", "verify"):
            return self._terminal_action(args[1:])
        if cmd == "terminal":
            if self.terminal_contract and (len(args) == 1 or args[1] == "status"):
                return 0, _terminal_contract(self.terminal_installed, self.terminal_backups), ""
            if len(args) > 1 and args[1] == "verify":
                return 0, {"ok": True, "exit_code": 0, "error": None,
                           "output": "SAKO Terminal Theme doctor (checkout 1.0.0)\n  ✔ All checks passed."}, ""
            return 0, _terminal(self.terminal_installed), ""
        if cmd == "preview":
            cid = args[1]
            base = {"id": cid, "name": next(c["name"] for c in COMPONENTS if c["id"] == cid), "scope": "user",
                    "description": next(c["description"] for c in COMPONENTS if c["id"] == cid),
                    "notes": ["Example note."], "images": [], "qml": [], "swatches": [], "settings": [],
                    "actions": [], "dependency_images": {}, "build_dir": str(BUILD)}
            if cid == "colors":
                base["swatches"] = [{"scheme": "SAKO", "colors": [
                    {"role": "Window", "hex": "#121A23"}, {"role": "View", "hex": "#0E151D"},
                    {"role": "Text", "hex": "#E2E8F0"}, {"role": "Selection", "hex": "#1178A3"},
                    {"role": "Focus", "hex": "#00A6C8"}]}]
                base["actions"] = ["plasma-apply-colorscheme SAKO"]
            elif cid == "wallpapers":
                base["images"] = _images("wallpapers/SAKO-OS/contents/images")
            elif cid == "splash":
                qml = BUILD / "lookandfeel/org.sako.os.desktop/contents/splash/Splash.qml"
                base["qml"] = [str(qml)] if qml.exists() else []
            elif cid == "lockscreen":
                base["dependency_images"] = {"wallpapers": _images("wallpapers/SAKO-OS/contents/images")}
                base["settings"] = [{"key": "kscreenlockerrc [Greeter] WallpaperPlugin", "value": "org.kde.image"},
                                    {"key": "kscreenlockerrc [Greeter][Wallpaper][org.kde.image][General] Image",
                                     "value": f"file://{HOME}/.local/share/wallpapers/SAKO-OS/"}]
            return 0, base, ""
        if cmd == "plan":
            ids = [a for a in args[1:] if not a.startswith("-")]
            plan = self._plan(ids)
            return (4 if plan["blockers"] else 3 if not plan["steps"] else 0), plan, ""
        if cmd == "install":
            if "--yes" not in args:
                return 1, None, "refusing to install without --yes in non-interactive mode"
            i = args.index("--expect-plan")
            fp, ids = args[i + 1], [a for a in args[i + 2:]]
            plan = self._plan(ids)
            if plan["fingerprint"] != fp:
                return 5, {"status": "plan-changed", "plan": plan}, ""
            if self.fail_install:
                return 2, {"status": "failed-restored", "tx": "20261114-120000", "error": "colors: verification failed",
                           "restore": {"tx": "20261114-120000", "restored": ["colors: kdeglobals restored"],
                                       "skipped": [], "errors": []}, "log": []}, ""
            tx = "20261114-120000"
            for cid in plan["components"]:
                self.installed[cid] = {"tx": tx, "version": "0.1.0"}
            self.backups.append({"id": tx, "components": plan["components"], "status": "applied",
                                 "created": "2026-11-14T12:00:00", "updated": "2026-11-14T12:00:00"})
            return 0, {"status": "installed", "tx": tx, "plan": plan, "log": []}, ""
        if cmd == "restore":
            tx, dry = args[1], "--dry-run" in args
            meta = next((b for b in self.backups if b["id"] == tx), None)
            if meta is None:
                return 1, None, f"unknown transaction {tx}"
            rep = {"tx": tx, "restored": [f"{c}: settings restored" for c in meta["components"]],
                   "skipped": ["cursor: kcminputrc [Mouse] cursorTheme changed after install (now 'Mine'); left as is"],
                   "errors": [], "dry_run": dry}
            if not dry:
                meta["status"] = "restored"
                for c in meta["components"]:
                    self.installed.pop(c, None)
            else:
                rep["components"] = meta["components"]
            return 0, rep, ""
        if cmd == "uninstall":
            ids = [a for a in args[1:] if not a.startswith("-")]
            if "--dry-run" in args:
                return 0, {"dry_run": True, "transactions": [{"tx": b["id"], "components": [c for c in ids if c in b["components"]]}
                                                             for b in reversed(self.backups) if set(ids) & set(b["components"])]}, ""
            for c in ids:
                self.installed.pop(c, None)
            return 0, [{"tx": "x", "restored": ids, "skipped": [], "errors": [], "dry_run": False}], ""
        if cmd == "recover":
            done, self.interrupted = self.interrupted, []
            return 0, [{"tx": t, "restored": ["fonts: restored"], "skipped": [], "errors": [], "dry_run": False}
                       for t in done], ""
        return 1, None, f"fake runner: unsupported command {cmd}"

    def _terminal_action(self, args: list[str]):
        co = f"{HOME}/Downloads/sako-terminal-theme-1.1.0"
        action = args[0]

        def wrap(name, rc, doc):
            return rc, {"action": name, "terminal_theme": {"path": co, "version": "1.1.0"}, "exit_code": rc,
                        "status": doc.get("status"), "result": doc, "error": doc.get("error"), "log": ""}, ""
        sel = [a for a in args if a in ("konsole", "kitty", "alacritty", "wezterm")]
        files = [{"path": f"{HOME}/.config/starship.toml", "action": "remove"},
                 {"path": f"{HOME}/.local/share/konsole/SAKO.profile", "action": "remove"}]
        if action == "plan":
            steps = [{"kind": "file", "target": f"{HOME}/.config/starship.toml", "status": "create",
                      "label": "Starship prompt"},
                     {"kind": "file", "target": f"{HOME}/.config/fish/conf.d/sako-theme.fish", "status": "create",
                      "label": "Fish module"}]
            if "konsole" in sel:
                steps.append({"kind": "file", "target": f"{HOME}/.local/share/konsole/SAKO.profile",
                              "status": "create", "label": "Konsole profile"})
            return wrap("plan", 0, {"contract": 1, "status": "planned", "version": "1.1.0", "terminals": sel,
                                    "deps": {"decision": "check", "missing": [], "would_install": []},
                                    "steps": steps, "pending": len(steps), "problems": [], "busy": False,
                                    "fingerprint": self.terminal_fp})
        if action == "install":
            fp = args[args.index("--expect-plan") + 1]
            if fp != self.terminal_fp:
                return wrap("install", 5, {"contract": 1, "status": "plan-changed", "fingerprint": self.terminal_fp,
                                           "steps": [], "terminals": sel})
            self.terminal_installed = True
            self.terminal_backups.append({"id": "20261202-082801", "date": "2026-12-02T08:28:01+00:00",
                                          "reason": "install", "version": "1.1.0", "files": 3})
            return wrap("install", 0, {"contract": 1, "status": "installed", "version": "1.1.0", "terminals": sel,
                                       "backup_id": "20261202-082801", "verify": [], "fingerprint": fp})
        if action == "restore":
            bid = args[1]
            if "--dry-run" in args:
                return wrap("restore-preview", 0, {"contract": 1, "id": bid,
                                                   "files": [{**f, "action": "restore"} for f in files]})
            self.terminal_installed = True
            return wrap("restore", 0, {"contract": 1, "status": "restored", "id": bid, "restored": [f["path"] for f in files],
                                       "errors": [], "pre_restore_backup": "20261202-090000"})
        if action == "uninstall":
            if "--dry-run" in args:
                return wrap("uninstall-preview", 0, {"contract": 1, "status": "planned", "files": files, "kept": [],
                                                     "errors": []})
            self.terminal_installed = False
            self.terminal_backups.append({"id": "20261202-082801-1", "date": "2026-12-02T08:30:00+00:00",
                                          "reason": "uninstall", "version": "1.1.0", "files": 2})
            return wrap("uninstall", 0, {"contract": 1, "status": "uninstalled", "backup_id": "20261202-082801-1",
                                         "files": files, "kept": [], "errors": []})
        return 1, None, f"fake runner: unsupported terminal action {action}"
