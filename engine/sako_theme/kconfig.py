# SPDX-License-Identifier: AGPL-3.0-or-later
"""Read KDE config files directly; write them only through kwriteconfig6.

Reading parses the *user* file only (not the system cascade), so a backup
records exactly what the user file contained, including "key absent".
Writing goes through kwriteconfig6 so KConfig handles escaping, locking and
change notification.
"""

from __future__ import annotations

import re
import subprocess
from pathlib import Path

from .paths import Env

_FILE = re.compile(r"^[A-Za-z0-9._-]+$")
_HEADER = re.compile(r"\[([^\]]*)\]")
_FLAG = re.compile(r"\[\$[a-z]+\]$")

Group = tuple[str, ...]


class KConfigError(RuntimeError):
    pass


def _unescape(value: str) -> str:
    out, i = [], 0
    while i < len(value):
        ch = value[i]
        if ch == "\\" and i + 1 < len(value):
            nxt = value[i + 1]
            out.append({"n": "\n", "t": "\t", "r": "\r", "s": " ", "\\": "\\"}.get(nxt, "\\" + nxt))
            i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


class Parsed(dict):
    """Group -> {key: value}, plus `flagged`: (group, key) pairs written with
    KConfig flags such as [$e] (shell expansion) or [$i] (immutable). Those
    flags cannot be reproduced through kwriteconfig6, so such keys must not
    be overwritten by the installer."""

    def __init__(self):
        super().__init__()
        self.flagged: set[tuple[Group, str]] = set()


def parse_text(text: str) -> Parsed:
    data = Parsed()
    group: Group = ("<default>",)
    for line in text.splitlines():
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if stripped.startswith("["):
            parts = _HEADER.findall(stripped)
            if parts and not stripped.startswith("[$"):
                group = tuple(parts)
                data.setdefault(group, {})
            continue
        key, sep, value = line.partition("=")
        if not sep:
            continue
        raw_key = key.strip()
        key = _FLAG.sub("", raw_key)
        if key != raw_key:
            data.flagged.add((group, key))
        data.setdefault(group, {})[key] = _unescape(value.strip())
    return data


def config_path(env: Env, file: str) -> Path:
    if not _FILE.match(file):
        raise KConfigError(f"invalid config file name: {file!r}")
    return env.config_home / file


def parse(env: Env, file: str) -> Parsed:
    path = config_path(env, file)
    if not path.exists():
        return Parsed()
    return parse_text(path.read_text(encoding="utf-8", errors="replace"))


def read_key(env: Env, file: str, group: Group, key: str) -> str | None:
    """Return the value from the user file, or None when the key is absent."""
    return parse(env, file).get(tuple(group), {}).get(key)


def is_flagged(env: Env, file: str, group: Group, key: str) -> bool:
    return (tuple(group), key) in parse(env, file).flagged


def read_group(env: Env, file: str, group: Group) -> dict[str, str]:
    return dict(parse(env, file).get(tuple(group), {}))


_ABSENT = "__SAKO_ABSENT__"


def read_effective(env: Env, file: str, group: Group, key: str) -> str | None:
    """Value as KDE sees it: user file plus the XDG_CONFIG_DIRS cascade
    (e.g. ~/.config/kdedefaults, /etc/xdg). KConfig does not store a value in
    the user file when it equals the cascaded default, so verification must
    use this, while backup/restore work on the user file only."""
    config_path(env, file)
    cmd = ["kreadconfig6", "--file", file]
    for g in group:
        cmd += ["--group", g]
    cmd += ["--key", key, "--default", _ABSENT]
    proc = subprocess.run(cmd, env=env.subprocess_env(), capture_output=True, text=True)
    if proc.returncode != 0:
        raise KConfigError(f"kreadconfig6 failed for {file} {list(group)} {key}: {proc.stderr.strip()}")
    value = proc.stdout.rstrip("\n")
    return None if value == _ABSENT else value


def write_key(env: Env, file: str, group: Group, key: str, value: str | None,
              notify: bool = False) -> None:
    """Write (or delete, when value is None) one key via kwriteconfig6."""
    config_path(env, file)  # validates the name
    cmd = ["kwriteconfig6", "--file", file]
    for g in group:
        cmd += ["--group", g]
    cmd += ["--key", key]
    if notify:
        cmd.append("--notify")
    # "--" ends option parsing: a value such as "-1" or "--delete" (e.g. a
    # restored user value) must never be read as an option.
    if value is None:
        cmd += ["--delete", "--", ""]
    else:
        cmd += ["--", value]
    proc = subprocess.run(cmd, env=env.subprocess_env(), capture_output=True, text=True)
    if proc.returncode != 0:
        raise KConfigError(f"kwriteconfig6 failed for {file} {list(group)} {key}: {proc.stderr.strip()}")
