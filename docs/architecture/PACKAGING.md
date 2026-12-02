# Packaging and distribution

How SAKO OS Theme reaches a user who does not have the source repository:
Arch/CachyOS packages built from the public release archive, published on
GitHub Releases with `SHA256SUMS`. AUR and an own package repository may
follow later; the PKGBUILD is kept AUR-ready.

## Decision

Native Arch packages, two of them from one source (`packaging/arch/PKGBUILD`):

| Package | Contents | Depends on |
|---|---|---|
| `sako-os-theme` | engine, `sako-theme` CLI, components, tokens, artwork sources, prebuilt raster output, licence register, recovery notes | `python plasma-workspace kconfig breeze librsvg` |
| `sako-theme-manager` | GUI, `.desktop` launcher, app icons (hicolor, optical sizes, symbolic) | `sako-os-theme pyside6 kirigami qqc2-desktop-style` |

Why two: the CLI must work on a system without the Qt/Python bindings
(`pyside6` is large), and the GUI is one consumer of the CLI, not part of the
engine. Splitting further (tokens, artwork, components) would add packages
without a dependency benefit. **SAKO Terminal Theme stays its own package from
its own repository**; here it is only an optional dependency. Its packaging is
a proposal for that repository (see "Terminal Theme" below), not code here.

Not chosen: a Flatpak (the engine drives `plasma-apply-*` and `kwriteconfig6`
on the host session; a sandbox would need holes for exactly those), a pip
package (users should not manage Python environments), `curl | bash`
(never).

## Layout

```
/usr/bin/sako-theme            -> /usr/share/sako-os-theme/bin/sako-theme
/usr/bin/sako-theme-manager    -> /usr/share/sako-os-theme/bin/sako-theme-manager
/usr/share/sako-os-theme/
    bin/  engine/sako_theme/  gui/sako_theme_manager/
    components/  tokens/  assets/{source,LICENSES.toml}  prebuilt/
/usr/share/applications/sako-theme-manager.desktop
/usr/share/icons/hicolor/<size>/apps/sako-theme-manager{,-symbolic}.{svg,png}
/usr/share/doc/sako-os-theme/   README, CHANGELOG, SECURITY, CONTRIBUTING and docs/*.md (same layout as docs/)
/usr/share/licenses/<pkg>/      LICENSE, LICENSES/*.txt, TRADEMARKS.md, LICENSING.md, LICENSES.toml
```

The Python package lives next to its data instead of in `site-packages`, so a
Python minor upgrade does not orphan it and the launchers find everything
relative to their own (resolved) path. No path in the code names a user,
a home folder or a checkout.

## Runtime discovery: development vs installed

`engine/sako_theme/paths.py` decides once, from where the code runs:

| | development | installed |
|---|---|---|
| when | the program folder is a git checkout (`.git` exists) | anything else: `/usr/share/sako-os-theme`, an unpacked release archive |
| program data | the checkout | `/usr/share/sako-os-theme` |
| generated files (build) | `<checkout>/build` (gitignored; tools and tests use it) | `$XDG_CACHE_HOME/sako-os-theme/build` |
| docs | `docs/` next to the program (a checkout or an unpacked archive) | `/usr/share/doc/sako-os-theme` |
| commands shown in the GUI | `bin/sako-theme …` | `sako-theme …` |

`sako-theme about --json` reports `mode`, `data_dir`, `build_dir`, `docs_dir`;
About and Diagnostics show them. User state is always XDG: transactions in
`$XDG_STATE_HOME/sako-os-theme`, the optional `local.toml` in
`$XDG_CONFIG_HOME/sako-os-theme`. Installed assets are copied into
`$XDG_DATA_HOME` (colour schemes, wallpaper, look-and-feel), so removing the
package or clearing the cache does not break an applied theme; `restore`
works from the transaction record.

Prebuilt rasters: rendering the 5K wallpapers took ~25 s on first use (measured
2026-11-17), so the package renders them once at build time into
`/usr/share/sako-os-theme/prebuilt`. The engine copies a file from there only
when the SVG it would render has the same SHA-256 as the one the package used
(stamp files); a private-edition logo or locally changed tokens are rendered
as before. ImageMagick is then only optional.

The GUI never computes paths itself: previews are accepted only from the
`build_dir` the engine reports, and the icon comes from the hicolor theme
(installed) or the checkout's `build/icons` (development).

System helper (`sudo sako-theme system plymouth …`): it reads what the user
built with `sako-theme build plymouth`; in installed mode that is the
invoking user's cache (`SUDO_USER`), not root's.

## Building

```sh
# in the public tree (exported by allowlist, has .public-manifest.json):
tools/make-dist.sh        # dist/sako-os-theme-<ver>.tar.gz, SHA256SUMS, PKGBUILD with that sum
cd dist && makepkg        # sako-os-theme-<ver>-1-any.pkg.tar.zst, sako-theme-manager-…
tools/check-package.sh dist/sako-os-theme-*.pkg.tar.zst dist/sako-theme-manager-*.pkg.tar.zst
```

The archive is reproducible: the manifest's files only, sorted, owner
root, one fixed modification time, gzip without a timestamp.
`make-dist.sh` refuses a tree without `.public-manifest.json`.

`check()` runs the unit, integration, JSON-contract, Plymouth, login,
code-origin and logout suites, the contrast contract and the licence
check, with `HOME` and all `XDG_*` inside `$srcdir`.
`tools/check-package.sh` unpacks the built packages (nothing is
installed) and verifies the documentation paths the program prints, the
licence files, the absence of private files, and that the packaged CLI
runs in installed mode with the right version.

## Install for a user

Offline, from verified local files:

```sh
sha256sum -c --ignore-missing SHA256SUMS
sudo pacman -U sako-os-theme-1.0.0-1-any.pkg.tar.zst sako-theme-manager-1.0.0-1-any.pkg.tar.zst
```

Then *SAKO Theme Manager* is in the application launcher (Settings).
Nothing changes until the user reviews a plan and confirms it. Uninstall:
restore first ([docs/recovery/README.md](../recovery/README.md)), then
`sudo pacman -R sako-theme-manager sako-os-theme`.

## Trust

- A checksum downloaded from the same place as the archive proves only
  integrity, not origin. Releases carry a signed git tag and a detached
  signature over `SHA256SUMS` once a signing key is published; an AUR
  `PKGBUILD` would pin it with `validpgpkeys`.
- The app never downloads or updates itself. Updates come from the package
  manager. No background service, no telemetry.
- As root the program runs only its root-owned packaged code
  ([SECURITY.md](../../SECURITY.md)).

## SAKO Terminal Theme

A separate project with its own releases. SAKO Theme Manager finds an
unpacked release through its install record, a package in
`$XDG_DATA_DIRS/sako-terminal-theme`, or a path in `local.toml`, and drives
it through its contract v1 ([TERMINAL_INTEGRATION.md](TERMINAL_INTEGRATION.md)).
Here it is only an optional dependency.
