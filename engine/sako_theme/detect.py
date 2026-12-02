# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read-only platform detection. Never needs root; tolerates missing tools."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
from functools import lru_cache
from pathlib import Path

from .manifest import INTERNAL_TOOLS, TOOLS
from .paths import Env


def _run(cmd: list[str], env: Env | None = None, any_exit: bool = False) -> str | None:
    if not shutil.which(cmd[0]):
        return None
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=10,
                              env=env.subprocess_env() if env else None)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return proc.stdout if proc.returncode == 0 or any_exit else None


def plasma_version() -> str | None:
    out = _run(["plasmashell", "--version"])
    m = re.search(r"(\d+\.\d+(?:\.\d+)?)", out or "")
    return m.group(1) if m else None


def version_tuple(v: str) -> tuple[int, ...]:
    return tuple(int(x) for x in v.split("."))


def tools() -> dict[str, bool]:
    return {t: shutil.which(t) is not None for t in sorted(set(TOOLS) | INTERNAL_TOOLS)}


def icon_themes(env: Env) -> set[str]:
    dirs = [env.data_home / "icons", env.home / ".icons"]
    for d in os.environ.get("XDG_DATA_DIRS", "/usr/local/share:/usr/share").split(":"):
        if d:
            dirs.append(Path(d) / "icons")
    found = set()
    for d in dirs:
        if d.is_dir():
            found.update(p.name for p in d.iterdir() if (p / "index.theme").exists())
    return found


@lru_cache(maxsize=1)
def font_families() -> frozenset[str]:
    out = _run(["fc-list", ":", "family"]) or ""
    fams = set()
    for line in out.splitlines():
        for name in line.split(","):
            if name.strip():
                fams.add(name.strip())
    return frozenset(fams)


def first_font(candidates: list[str]) -> str | None:
    fams = font_families()
    return next((c for c in candidates if c in fams), None)


def bootloader() -> str | None:
    # Without root bootctl cannot read the ESP and exits non-zero, but still
    # reports the loader from EFI variables.
    out = _run(["bootctl", "status"], any_exit=True) or ""
    m = re.search(r"Current Boot Loader:\s*Product:\s*(.+)", out)
    return m.group(1).strip() if m else None


def display_manager() -> str | None:
    out = _run(["systemctl", "show", "-p", "Id", "--value", "display-manager.service"])
    return out.strip() if out and out.strip() else None


def plymouth_theme() -> str | None:
    out = _run(["plymouth-set-default-theme"])
    return out.strip() if out else None


def report(env: Env) -> dict:
    """Everything `sako-theme detect` prints. All read-only."""
    return {
        "session_type": os.environ.get("XDG_SESSION_TYPE"),
        "desktop": os.environ.get("XDG_CURRENT_DESKTOP"),
        "plasma": plasma_version(),
        "tools": tools(),
        "breeze_cursors": "breeze_cursors" in icon_themes(env),
        "mono_font": first_font(["JetBrains Mono", "JetBrainsMono Nerd Font"]),
        "bootloader": bootloader(),
        "display_manager": display_manager(),
        "plymouth_theme": plymouth_theme(),
        "sako_terminal_theme": (env.state_home / "sako-terminal-theme").is_dir(),
        "paths": {"config": str(env.config_home), "data": str(env.data_home), "state": str(env.state_dir)},
    }
