# SPDX-License-Identifier: AGPL-3.0-or-later
"""XDG paths and safe resolution of manifest destinations."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

# The program's own read-only data (components/, tokens/, assets/, docs/):
# the source checkout in development, /usr/share/sako-os-theme when packaged.
REPO_ROOT = Path(__file__).resolve().parents[2]
_REL = re.compile(r"^[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*/?$")


class PathError(ValueError):
    pass


def detect_mode(root: Path = REPO_ROOT) -> str:
    """"development" for a git checkout, "installed" for anything else (a
    package under /usr/share, an unpacked release archive).

    The two modes differ only in where generated files go: a checkout keeps
    them in its own build/ (gitignored, used by the tools and tests); an
    installed copy never writes next to itself and uses the user's
    $XDG_CACHE_HOME/sako-os-theme/build instead. `sako-theme about` reports
    the mode and both locations.
    """
    return "development" if (root / ".git").exists() else "installed"


MODE = detect_mode()
# How the user starts the CLI, for messages: from a checkout the launcher in
# bin/, installed the command on PATH.
CLI_NAME = "bin/sako-theme" if MODE == "development" else "sako-theme"


def docs_root(root: Path = REPO_ROOT) -> Path:
    """Where the documentation is: docs/ next to the program (a checkout or an
    unpacked release archive), else /usr/share/doc/sako-os-theme (package)."""
    if (root / "docs").is_dir():
        return root / "docs"
    return root.parent / "doc" / "sako-os-theme"


def doc(rel: str, root: Path = REPO_ROOT) -> str:
    """Absolute path of a document for messages, e.g. doc("recovery/PLYMOUTH.md").
    Every path used this way is shipped by the package (tests/test_unit.py)."""
    return str(docs_root(root) / rel)


@dataclass(frozen=True)
class Env:
    home: Path
    config_home: Path
    data_home: Path
    state_home: Path
    repo: Path = REPO_ROOT
    cache_home: Path | None = None
    mode: str = MODE

    @classmethod
    def from_environ(cls, environ=None) -> "Env":
        e = os.environ if environ is None else environ
        home = Path(e.get("HOME") or Path.home())
        return cls(
            home=home,
            config_home=Path(e.get("XDG_CONFIG_HOME") or home / ".config"),
            data_home=Path(e.get("XDG_DATA_HOME") or home / ".local/share"),
            state_home=Path(e.get("XDG_STATE_HOME") or home / ".local/state"),
            cache_home=Path(e.get("XDG_CACHE_HOME") or home / ".cache"),
        )

    @property
    def state_dir(self) -> Path:
        return self.state_home / "sako-os-theme"

    @property
    def build_dir(self) -> Path:
        if self.mode == "development":
            return self.repo / "build"
        return (self.cache_home or self.home / ".cache") / "sako-os-theme" / "build"

    @property
    def prebuilt_dir(self) -> Path | None:
        """Raster output rendered when the package was built (installed
        mode only). Used instead of rendering again when the source digest
        matches, so the first preview or install does not rasterize 5K
        wallpapers on the user's machine."""
        if self.mode == "development":
            return None
        d = self.repo / "prebuilt"
        return d if d.is_dir() else None

    @property
    def docs_dir(self) -> Path:
        """docs/ next to the program, or /usr/share/doc/sako-os-theme when packaged."""
        return docs_root(self.repo)

    @property
    def local_config(self) -> Path:
        return self.config_home / "sako-os-theme" / "local.toml"

    def subprocess_env(self) -> dict[str, str]:
        env = dict(os.environ)
        env.update(HOME=str(self.home), XDG_CONFIG_HOME=str(self.config_home),
                   XDG_DATA_HOME=str(self.data_home), XDG_STATE_HOME=str(self.state_home))
        if self.cache_home is not None:
            env["XDG_CACHE_HOME"] = str(self.cache_home)
        return env

    def resolve(self, ref: str, component_dir: Path | None = None, no_symlinks: bool = False) -> Path:
        """Resolve "data:", "config:", "build:" or "component:" references.

        User-scope destinations must stay inside the XDG data or config home;
        sources must stay inside the build dir or the component directory.
        """
        prefix, sep, rel = ref.partition(":")
        if not sep or not _REL.match(rel) or ".." in rel.split("/"):
            raise PathError(f"invalid path reference: {ref!r}")
        bases = {"data": self.data_home, "config": self.config_home, "build": self.build_dir}
        if prefix == "component":
            if component_dir is None:
                raise PathError("component: reference without a component")
            base = component_dir
        elif prefix in bases:
            base = bases[prefix]
        else:
            raise PathError(f"unknown path prefix in {ref!r}")
        if no_symlinks:
            # Destinations: refuse if the target or any directory between the
            # base and the target is a symlink (it could redirect the write to
            # an unrelated file inside the same base).
            probe = base
            for part in rel.rstrip("/").split("/"):
                probe = probe / part
                if probe.is_symlink():
                    raise PathError(f"{ref!r}: {probe} is a symlink; refusing to write through it")
        path = (base / rel.rstrip("/")).resolve() if base.exists() else base / rel.rstrip("/")
        base_resolved = base.resolve() if base.exists() else base
        if base_resolved not in path.parents and path != base_resolved:
            raise PathError(f"{ref!r} escapes {base}")
        return path
