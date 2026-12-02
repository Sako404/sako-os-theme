# SPDX-License-Identifier: AGPL-3.0-or-later
"""Load and resolve design tokens from tokens/sako.toml."""

from __future__ import annotations

import re
import tomllib
from pathlib import Path

TOKEN_GROUPS = ("meta", "brand", "surface", "fg", "state", "font", "motion", "radius", "splash")
_REF = re.compile(r"^\{([a-z_]+\.[a-z_]+)\}$")
_HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


class TokenError(ValueError):
    pass


class Tokens:
    """Flat, resolved view of the token file: keys look like "brand.cyan"."""

    def __init__(self, data: dict, variant: str | None = None):
        self.raw = data
        self.variant = variant
        flat: dict[str, object] = {}
        for group in TOKEN_GROUPS:
            for name, value in data.get(group, {}).items():
                flat[f"{group}.{name}"] = value
        if variant:
            overrides = data.get("variant", {}).get(variant)
            if overrides is None:
                raise TokenError(f"unknown variant: {variant}")
            for key, value in overrides.items():
                if key not in flat:
                    raise TokenError(f"variant {variant} overrides unknown token {key}")
                flat[key] = value
        self._values = {key: self._resolve(flat, key, ()) for key in flat}

    @staticmethod
    def _resolve(flat: dict, key: str, seen: tuple) -> object:
        if key in seen:
            raise TokenError("reference cycle: " + " -> ".join(seen + (key,)))
        value = flat[key]
        if isinstance(value, str):
            match = _REF.match(value)
            if match:
                target = match.group(1)
                if target not in flat:
                    raise TokenError(f"{key} references unknown token {target}")
                return Tokens._resolve(flat, target, seen + (key,))
        return value

    def __contains__(self, key: str) -> bool:
        return key in self._values

    def get(self, key: str) -> object:
        try:
            return self._values[key]
        except KeyError:
            raise TokenError(f"unknown token: {key}") from None

    def hex(self, key: str) -> str:
        value = self.get(key)
        if not isinstance(value, str) or not _HEX.match(value):
            raise TokenError(f"{key} is not a #RRGGBB colour: {value!r}")
        return value.upper()

    def rgb(self, key: str) -> tuple[int, int, int]:
        h = self.hex(key)
        return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)

    def keys(self):
        return self._values.keys()


def load_data(path: Path) -> dict:
    with open(path, "rb") as fh:
        return tomllib.load(fh)


def load(path: Path, variant: str | None = None) -> Tokens:
    return Tokens(load_data(path), variant)


def variants(data: dict) -> list[str]:
    return sorted(data.get("variant", {}).keys())
