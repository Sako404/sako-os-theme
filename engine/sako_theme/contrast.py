# SPDX-License-Identifier: AGPL-3.0-or-later
"""WCAG 2.x contrast checks driven by the [[contrast]] contract in the tokens."""

from __future__ import annotations

from dataclasses import dataclass

from .tokens import Tokens, variants


def _channel(c: int) -> float:
    s = c / 255
    return s / 12.92 if s <= 0.03928 else ((s + 0.055) / 1.055) ** 2.4


def luminance(rgb: tuple[int, int, int]) -> float:
    r, g, b = (_channel(c) for c in rgb)
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


def ratio(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    la, lb = sorted((luminance(a), luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


@dataclass
class Result:
    variant: str
    fg: str
    bg: str
    role: str
    ratio: float
    minimum: float | None  # None for forbidden pairs
    ok: bool


def check(data: dict) -> list[Result]:
    """Check every contract pair in the default and every variant."""
    results: list[Result] = []
    for variant in [None, *variants(data)]:
        tokens = Tokens(data, variant)
        name = variant or "default"
        for rule in data.get("contrast", []):
            fg, bg = tokens.rgb(rule["fg"]), tokens.rgb(rule["bg"])
            if "alpha" in rule:  # fg is painted translucently over bg (measured)
                a = rule["alpha"]
                fg = tuple(round(f * a + b * (1 - a)) for f, b in zip(fg, bg))
            r = ratio(fg, bg)
            results.append(Result(name, rule["fg"], rule["bg"], rule["role"], r,
                                  rule["min"], r >= rule["min"]))
        if variant is None:
            # Forbidden pairs are documented failures; they only apply to the
            # default palette, where the "never do this" rule is stated.
            for rule in data.get("forbidden", []):
                r = ratio(tokens.rgb(rule["fg"]), tokens.rgb(rule["bg"]))
                results.append(Result(name, rule["fg"], rule["bg"], "FORBIDDEN: " + rule["role"],
                                      r, None, r < 3.0))
    return results
