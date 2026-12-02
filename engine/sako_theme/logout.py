# SPDX-License-Identifier: AGPL-3.0-or-later
"""KDE logout screen (component "logout"): read-only checks.

The component itself is plain data installed by the normal engine: a Plasma
shell package used only by the logout greeter, and a per-user D-Bus service
file that starts KDE's own greeter through a small launcher. This module
answers what the manifest cannot express:

  * where KDE's service file says the greeter is, and whether it exists;
  * whether KDE's logout screen is one the SAKO look was tested with
    (fingerprint of its QML sources, the same one the launcher computes);
  * whether the greeter would honour PLASMA_DEFAULT_SHELL at all (it does
    not when plasmashellrc names a ShellPackage);
  * whether a per-user override of the service that SAKO did not write
    already exists.

Nothing here writes anything. See docs/recovery/LOGOUT.md.
"""

from __future__ import annotations

import hashlib
import re
from pathlib import Path

from . import kconfig
from .manifest import Component
from .paths import Env, doc

# Module-level so tests can point them at a sandbox (never read from the
# environment: production always checks the real system files).
KDE_SERVICE = Path("/usr/share/dbus-1/services/org.kde.LogoutPrompt.service")
KDE_LOGOUT_DIR = Path("/usr/share/plasma/shells/org.kde.plasma.desktop/contents/logout")
USER_SERVICE = "data:dbus-1/services/org.kde.LogoutPrompt.service"
MARKER = 'SAKO OS Theme, component "logout"'
LAUNCHER_TEMPLATE = "sako-launch.sh.in"

_TESTED_BLOCK = re.compile(r'^tested="\n(.*?)^"', re.S | re.M)
_TESTED_LINE = re.compile(r"^([0-9a-f]{64})\s+(.*)$")


def fingerprint(directory: Path | None = None) -> str | None:
    """SHA-256 over KDE's logout QML/JS sources, names in byte order,
    contents concatenated. Same algorithm as the launcher (sako-launch.sh)."""
    d = directory or KDE_LOGOUT_DIR
    if not (d / "Logout.qml").is_file():
        return None
    names = sorted((p.name for p in d.iterdir() if p.is_file() and p.name.endswith((".qml", ".js"))),
                   key=lambda n: n.encode())
    h = hashlib.sha256()
    for n in names:
        h.update((d / n).read_bytes())
    return h.hexdigest()


def tested(comp: Component) -> dict[str, str]:
    """Fingerprints the SAKO look was tested with -> description. Single
    source: the launcher template (it enforces the same list at runtime)."""
    text = (comp.path / LAUNCHER_TEMPLATE).read_text(encoding="utf-8")
    m = _TESTED_BLOCK.search(text)
    result = {}
    for line in (m.group(1) if m else "").splitlines():
        lm = _TESTED_LINE.match(line.strip())
        if lm:
            result[lm.group(1)] = lm.group(2)
    return result


def greeter_command(service: Path | None = None) -> str | None:
    """The Exec line of KDE's own service file (what the launcher runs)."""
    path = service or KDE_SERVICE
    try:
        for line in path.read_text(encoding="utf-8").splitlines():
            if line.startswith("Exec="):
                return line[len("Exec="):].strip() or None
    except OSError:
        return None
    return None


def shell_override(env: Env) -> str | None:
    """plasmashellrc [Shell] ShellPackage. When set, the greeter ignores
    PLASMA_DEFAULT_SHELL (and plasmashell uses it too: never change it)."""
    value = kconfig.read_key(env, "plasmashellrc", ("Shell",), "ShellPackage")
    return value or None


def foreign_override(env: Env) -> Path | None:
    """A per-user org.kde.LogoutPrompt service file not written by SAKO."""
    path = env.resolve(USER_SERVICE)
    if not path.exists():
        return None
    try:
        return None if MARKER in path.read_text(encoding="utf-8", errors="replace") else path
    except OSError:
        return path


def state(env: Env, comp: Component) -> dict:
    greeter = greeter_command()
    binary = greeter.split()[0] if greeter else None
    fp = fingerprint()
    known = tested(comp)
    return {"kde_service": str(KDE_SERVICE), "greeter": greeter,
            "greeter_exists": bool(binary and Path(binary).is_file()),
            "kde_logout_dir": str(KDE_LOGOUT_DIR), "fingerprint": fp,
            "tested": fp in known if fp else False, "tested_as": known.get(fp) if fp else None,
            "shell_override": shell_override(env), "foreign_override": str(foreign_override(env) or "") or None}


def blockers(env: Env, comp: Component) -> list[str]:
    """Reasons not to install now. Each one would make the SAKO look
    inactive (the launcher falls back to KDE's default) or unsafe."""
    s, out = state(env, comp), []
    if not s["greeter"]:
        out.append(f"KDE's logout greeter service file {s['kde_service']} not found or has no Exec line")
    elif not s["greeter_exists"]:
        out.append(f"KDE's logout greeter {s['greeter']} not found")
    if s["fingerprint"] is None:
        out.append(f"KDE's logout screen ({s['kde_logout_dir']}/Logout.qml) not found")
    elif not s["tested"]:
        out.append(f"KDE's logout screen ({s['fingerprint'][:12]}…) has not been tested with SAKO; "
                   f"it would keep KDE's default look (see {doc('recovery/LOGOUT.md')}, new KDE version)")
    if s["shell_override"]:
        out.append(f"plasmashellrc [Shell] ShellPackage={s['shell_override']}: the logout greeter "
                   "would ignore the SAKO look")
    if s["foreign_override"]:
        out.append(f"{s['foreign_override']} exists and was not written by SAKO; "
                   "not overwriting another override of the logout service")
    return out


def doctor_checks(env: Env, comp: Component, installed: bool) -> list[tuple[str, str, str, str | None]]:
    """(id, level, detail, hint) for `sako-theme doctor`."""
    s, out = state(env, comp), []
    if not installed:
        reasons = blockers(env, comp)
        out.append(("logout", "info" if not reasons else "warn",
                    "not installed" + (f"; would be blocked: {'; '.join(reasons)}" if reasons
                                       else f"; KDE logout screen {s['fingerprint'][:12]}… is a tested version"),
                    None))
        return out
    out.append(("logout:greeter", "ok" if s["greeter_exists"] else "fail",
                f"KDE greeter: {s['greeter'] or 'unknown'}",
                None if s["greeter_exists"] else "KDE's greeter is missing: the logout screen cannot appear "
                "with or without SAKO; check the plasma-workspace package"))
    if s["tested"]:
        out.append(("logout:kde", "ok", f"KDE logout screen {s['fingerprint'][:12]}…: {s['tested_as']}", None))
    else:
        out.append(("logout:kde", "warn",
                    f"KDE logout screen {(s['fingerprint'] or 'missing')[:12]} is not a tested version: "
                    "KDE's default look is shown (by design)",
                    "keep it, or 'sako-theme uninstall logout'; a SAKO update adds tested versions"))
    if s["shell_override"]:
        out.append(("logout:shell", "warn", f"plasmashellrc ShellPackage={s['shell_override']}: "
                    "KDE's default look is shown", "SAKO never changes that key"))
    service = env.resolve(USER_SERVICE)
    out.append(("logout:service", "ok" if service.exists() else "fail",
                f"per-user service file {'present' if service.exists() else 'missing'}: {service}",
                None if service.exists() else "run 'sako-theme status'; re-install or restore"))
    return out
