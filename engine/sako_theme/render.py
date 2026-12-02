# SPDX-License-Identifier: AGPL-3.0-or-later
"""Render @@token@@ templates.

  @@brand.cyan@@       -> #00A6C8
  @@rgb:brand.cyan@@   -> 0,166,200   (KDE colour scheme format)
  @@ply:brand.cyan@@   -> 0x00A6C8    (Plymouth colour format)
  @@meta.slogan@@      -> any scalar token as text
"""

from __future__ import annotations

import re

from .tokens import TokenError, Tokens

_PLACEHOLDER = re.compile(r"@@(?:(rgb|hex|ply):)?([a-z_]+\.[a-z_]+)@@")
_LEFTOVER = re.compile(r"@@[^@\s]*@@")


def render(text: str, tokens: Tokens, extra: dict[str, str] | None = None) -> str:
    extra = extra or {}

    def sub(match: re.Match) -> str:
        fmt, key = match.group(1), match.group(2)
        if key in extra:
            return extra[key]
        if fmt == "rgb":
            return ",".join(str(c) for c in tokens.rgb(key))
        if fmt == "hex":
            return tokens.hex(key)
        if fmt == "ply":
            return "0x" + tokens.hex(key)[1:]
        value = tokens.get(key)
        if isinstance(value, (list, dict)):
            raise TokenError(f"{key} is not a scalar and cannot be rendered")
        return str(value)

    out = _PLACEHOLDER.sub(sub, text)
    leftover = _LEFTOVER.search(out)
    if leftover:
        raise TokenError(f"unrendered placeholder {leftover.group(0)}")
    return out
