# SPDX-License-Identifier: AGPL-3.0-or-later
"""Code origin check for privileged runs (`sudo sako-theme system ...`).

Root may only execute SAKO code that no unprivileged account can change:
every file of the engine, the launcher and the system components, and every
directory above them up to "/", must be owned by root and not writable by
group or others, and none of them may be a symlink. That is what an
installed package under /usr provides.

A development checkout in a home directory fails that rule by design. The
maintainer can still run the helpers from it with --development-checkout,
which only relaxes ownership to "root or the account that ran sudo"
(SUDO_UID). It never accepts files owned by a third account, anything
writable by group or others, or symlinks, and it is refused for an
installed copy. It does not make user-writable code trustworthy: whoever
can write to that checkout can run code as root through it. Use it only on
the maintainer's own machine or in a test VM (SECURITY.md). git is deliberately not run as root to "verify" the checkout:
repository configuration such as core.fsmonitor can execute commands.
"""

from __future__ import annotations

import os
import stat as stat_mod
from pathlib import Path
from typing import Callable, Iterable

WRITABLE_BY_OTHERS = stat_mod.S_IWGRP | stat_mod.S_IWOTH


def code_paths(repo: Path, helpers: Iterable[str] = ("plymouth", "login")) -> list[Path]:
    """Everything root would execute or trust as code for a system step."""
    paths: list[Path] = [repo / "bin" / "sako-theme"]
    engine = repo / "engine" / "sako_theme"
    paths.append(engine)
    for root, dirs, files in os.walk(engine, followlinks=False):
        dirs[:] = [d for d in dirs if d != "__pycache__"]
        base = Path(root)
        paths += [base / d for d in dirs] + [base / f for f in files if f.endswith(".py")]
    for helper in helpers:
        comp = repo / "components" / helper
        if comp.is_dir():
            paths.append(comp)
            paths += sorted(p for p in comp.rglob("*"))
    # Every directory above the checkout or package, up to "/".
    parent = repo
    while True:
        paths.append(parent)
        if parent.parent == parent:
            break
        parent = parent.parent
    return list(dict.fromkeys(paths))


def origin_problems(paths: Iterable[Path], allowed_uids: set[int],
                    lstat: Callable[[Path], os.stat_result] = os.lstat) -> list[str]:
    problems = []
    for p in paths:
        try:
            st = lstat(p)
        except FileNotFoundError:
            continue
        except OSError as exc:
            problems.append(f"{p}: cannot check ({exc})")
            continue
        if stat_mod.S_ISLNK(st.st_mode):
            problems.append(f"{p} is a symlink")
            continue
        if st.st_uid not in allowed_uids:
            problems.append(f"{p} is owned by uid {st.st_uid}")
        if st.st_mode & WRITABLE_BY_OTHERS and not (stat_mod.S_ISDIR(st.st_mode) and st.st_mode & stat_mod.S_ISVTX
                                                    and st.st_uid == 0):
            problems.append(f"{p} is writable by group or others")
    return problems


def check_root_invocation(mode: str, repo: Path, euid: int, sudo_uid: str | None, development_checkout: bool,
                          lstat: Callable[[Path], os.stat_result] = os.lstat) -> tuple[bool, str]:
    """(allowed, message). Message is an explanation when refused and a
    warning when allowed through --development-checkout; empty otherwise."""
    if euid != 0:
        return True, ""  # no privilege, nothing to protect
    paths = code_paths(repo)
    if development_checkout:
        if mode != "development":
            return False, ("--development-checkout is only for a development checkout; this is an installed "
                           "copy, which must pass the normal root-owned check")
        allowed = {0}
        if sudo_uid and sudo_uid.isdigit() and int(sudo_uid) != 0:
            allowed.add(int(sudo_uid))
        problems = origin_problems(paths, allowed, lstat)
        if problems:
            return False, "refusing to run as root from this checkout: " + "; ".join(problems[:5])
        return True, (f"WARNING: running SAKO system code as root from the development checkout {repo} "
                      "(--development-checkout). Anyone who can write to it can run code as root. "
                      "Use only on your own machine or in a test VM.")
    problems = origin_problems(paths, {0}, lstat)
    if problems:
        hint = (" This is a development checkout: install the package and use the packaged "
                "'sako-theme', or, on your own machine or a test VM only, add --development-checkout."
                if mode == "development" else " Reinstall the package.")
        return False, "refusing to run as root: SAKO code is not root-owned and protected: " \
                      + "; ".join(problems[:5]) + "." + hint
    return True, ""
