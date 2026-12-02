# Design tokens — rationale

**Canonical values live in [`tokens/sako.toml`](../../tokens/sako.toml).** This
document explains the choices; it does not repeat the values, so the two
cannot drift. Run `bin/sako-theme contrast` for the current numbers.

## Ownership

| Token group | Owner |
|---|---|
| `meta`, `brand`, `surface`, `fg`, `state`, `font`, `motion`, `radius`, `variant.*` | this project (`tokens/sako.toml`) |
| Terminal ANSI palette, terminal font | `sako-terminal-theme/config/theme.conf` |

Four brand colours (background, cyan, deep blue, slate) and the slogan match
the terminal theme by value; purple is OS-only. They are not synchronised
mechanically yet; `sako-theme doctor` reports a difference
(`terminal:brand`). If they ever must be, the terminal theme reads this file
at install time (proposal in architecture/TERMINAL_INTEGRATION.md). Nobody
copies values by hand.

## Approved palette (2026-11-13)

Background `#0B1118`, interactive cyan `#00A6C8`, deep blue `#0D567A`,
slate `#94A3B8`, decorative purple `#8B5CF6`.

## Roles and why

- **Cyan = indicator.** `DecorationFocus`/`DecorationHover` (view frames,
  hover outlines), `ForegroundActive`, splash progress. 4.9–6.4:1 on every
  surface (old accent: 1.98:1).
  **Measured in the VM:** Breeze 6 draws the *keyboard focus frame on
  buttons and fields* in the **selection colour**, not in
  `DecorationFocus`. With `#1178A3` that frame is 3.23:1 against the button
  background (passes 3:1). So the selection token carries two jobs; both
  are in the contract.
- **Deep blue family = fill.** Selection background with white text.
- **`state.selection_bg` is `#0E6E96`, not `#0D567A`.** [verified]
  Breeze paints a selected row in item views as a translucent tint (~40 %
  alpha, measured from a Dolphin screenshot) plus an outline in the
  selection colour. The tint is never strong on a dark theme; the outline is
  what identifies the selection, so WCAG 1.4.11 (3:1) applies to it.
  `#0D567A` gives 2.30:1, `#0E6E96` gives 3.23:1 while white text on a solid
  selection stays 5.69:1. Offscreen render with real Breeze widgets:
  `previews/widgets-current-vs-sako.png` (left: current desktop, right: SAKO).
  Reverting is a one-line change in `tokens/sako.toml`; the contract test
  would then fail on purpose.
  **Update after the VM run:** the rendered outline of `#0E6E96` measured
  2.75:1 (Breeze paints it at ~87 % opacity). Selection is now
  **`#1178A3`: 3.09:1 measured in a live session**, white text 4.95:1. The
  contract entry carries `alpha = 0.87`, so the test checks the rendered
  value. Status: **approved for testing**, re-confirm on the desktop. The real
  `plasma-apply-colorscheme` writes exactly these values into `kdeglobals`
  (real-tool test, `tests/test_real_tools.py`); the contrast *as
  rendered by Breeze in a live session* is still to be measured in the VM
  and on the desktop (sample the selection outline in Dolphin as in the
  original audit).
- **Never white on cyan** (2.88:1) and **never deep blue as a line**
  (2.20:1 on the window). Both are encoded as `[[forbidden]]` pairs, so a
  future edit that makes them "pass" is noticed.
- **Surfaces** are Breeze Dark greys shifted towards navy, so windows sit
  on the brand background without a hue jump.
- **Purple** has 4.48:1 on the background: decoration only.

## Contrast contract

`[[contrast]]` entries in `tokens/sako.toml` define every pair that matters
and its minimum (4.5 text, 3.0 indicators). `tests/test_unit.py` and
`sako-theme contrast` check all pairs in the default and every variant.
Current result: 20 pairs × 2 variants pass, 2 forbidden pairs stay forbidden.

## Variants

- **High contrast** (`variant.high_contrast`): overrides only; installed as
  `SAKO-HighContrast.colors` next to the default, selectable in System
  Settings. Preview: `previews/widgets-high-contrast.png`.
- **Light**: not provided (no stated need; doubles the test matrix).

## Known limits of a `.colors` file

- Breeze derives frame/separator colours from foreground, background and
  `frameContrast`; they cannot be set per token. Text-field borders looked
  adequate in the offscreen render; confirm on the real desktop.
- Breeze uses the selection colour for progress bars, checkboxes and the
  active-tab line, so those are deep blue in Qt apps, not cyan.
- libadwaita apps ignore the scheme except dark preference.

## Typography, spacing, motion

- UI font Noto Sans 10 (unchanged), monospace JetBrains Mono 10 (first
  installed of `font.mono_families`; the fonts component is blocked, not
  silently skipped, if none is installed).
- Spacing and radii follow Breeze/Kirigami units; tokens exist only for
  custom QML (splash, GUI).
- Motion: custom QML uses `Kirigami.Units.longDuration`, so the user's
  global animation speed (currently 0.25×) and "animations off" apply.

## Splash geometry (`[splash]`, 2026-11-14)

Plymouth (boot) and the KDE splash (session start) are one composition:
progress line on the vertical centre of the screen, logo `gap` px above it,
slogan only in the KDE splash. The values are the approved KDE splash's
(logo 21, line 14 and gap 2 Kirigami grid units at the default font), so
the look did not change; the KDE splash no longer depends on the font size
through `gridUnit`.

- Plymouth's two-step module places images at `(screen - size) × alignment`
  and cannot position one element relative to another. The watermark is
  therefore a transparent canvas, logo at the top, whose centre is the
  line's centre; with alignment 0.5 for both, the gap is exact on every
  resolution (`build.splash_geometry`).
- Plymouth only uses integer device scales. The KDE splash uses logical
  pixels, so both are the same size at Plasma scale 1 and 2; at a fractional
  scale (internal panel 1.2) the KDE splash is that much larger. A
  physical-size correction in QML was tried and dropped: under Wayland with
  fractional scaling `Screen.devicePixelRatio` does not report the fraction.
- Checked with `tools/preview_boot.py` (all screens in one sheet:
  `docs/design/previews/splash-plymouth-vs-kde.png`) and on a real VM boot.
