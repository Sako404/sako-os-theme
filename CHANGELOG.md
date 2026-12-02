# Changelog

All notable changes. Versions follow [Semantic Versioning](https://semver.org/);
the package version is the release version, each component keeps its own
version (shown by `sako-theme list`).

## [1.0.0] — 2026-12-02

First public release.

### Desktop (level A, no root)

- `colors`: SAKO colour scheme and SAKO High Contrast for KDE Plasma 6;
  WCAG contrast contract checked at build time (`sako-theme contrast`).
- `wallpapers`: original SAKO circuit wallpaper, 16:10 and 16:9 up to 5K.
- `lockscreen`: the SAKO wallpaper on the Breeze lock screen.
- `splash`: SAKO KDE splash screen (Look-and-Feel package without a
  layout script).
- `cursor` (optional): KDE's Breeze cursors.
- `fonts` (optional): JetBrains Mono as the KDE fixed-width font.
- Breeze stays the Plasma style and icon theme and follows the SAKO
  colours.

### Integrations (level B, no root)

- `logout` (explicit, 0.1.1): SAKO background and logo for KDE's logout,
  restart and shutdown confirmation; KDE's own controls and actions are
  unchanged; falls back to KDE's look when anything it relies on changes.
- SAKO Terminal Theme: status, preview and check for every version; plan,
  install, restore and uninstall through its contract v1 (SAKO Terminal
  Theme 1.1.0 and newer). Its installer, backups and transactions stay its
  own.

### System (level C, separate `sudo` step)

- `plymouth`: SAKO boot and shutdown screen. Only proven configurations
  (CachyOS with GRUB + mkinitcpio, or Limine + limine-mkinitcpio);
  everything else is blocked before any change. One image rebuilt on
  apply; restore covers every image that contains the theme.
- `login`: SAKO wallpaper and your Plasma settings on the Plasma Login
  Manager greeter, with the same files as KDE's Login Screen settings.
  Blocked unless Plasma Login Manager is the active display manager.
- System helpers run as root only from the root-owned installed package.

### Engine, CLI and GUI

- Transactions for every change: plan → confirm → backup → apply → verify
  → automatic restore on failure; key-level restore; `recover` after an
  interruption; one lock for all changing runs.
- `sako-theme` CLI with `--json` on every command; SAKO Theme Manager
  (PySide6 + Kirigami) drives the same CLI and never writes files itself.
- `status` reports components for which the package ships a newer version.
- Arch packages `sako-os-theme` and `sako-theme-manager` with prebuilt
  raster images.
